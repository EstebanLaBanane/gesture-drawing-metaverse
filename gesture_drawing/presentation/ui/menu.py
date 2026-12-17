"""Drawing menu: color buttons, brush size, Undo and Clear; Save, Load and Export below.

Buttons never touch the drawing storage: each press enqueues an AppCommand on the
Coordinator, so the core stays the only owner of points, colors and history.

A button is pressed by holding the pointer on it (the left index fingertip, in camera
pixels) for `hold_time` seconds. Leaving the button re-arms it. Short tracking dropouts
and jitter are tolerated (grace period, smoothing, slightly larger hitbox while held).
"""
import time
from dataclasses import dataclass, field
from typing import Callable

import cv2
import numpy as np

from gesture_drawing.contracts import MAX_BRUSH_SIZE, MIN_BRUSH_SIZE, AppCommand, CommandKind

COLORS = {  # RGB, the order the core's SET_COLOR command uses
    "White": (255, 255, 255),
    "Red": (255, 0, 0),
    "Green": (0, 200, 0),
    "Blue": (0, 0, 255),
}
BUTTON_HEIGHT, MARGIN, MAX_BUTTON_WIDTH = 55, 10, 80
MENU_BOTTOM = 2 * (BUTTON_HEIGHT + MARGIN)  # Lowest pixel row used by the two button rows
SIZE_STEP = 1  # Size - / Size + change the brush by this much
HITBOX_TOLERANCE = 5  # Pixels inside the edges that do not start a press
ACTIVE_COLOR = (0, 255, 255)  # BGR frame around the current pen color


@dataclass
class Button:
    name: str
    action: Callable[[str], None]
    fill_color: tuple  # BGR
    hover_color: tuple  # BGR
    hold_time: float = 1.0
    min_x: int = 0
    max_x: int = 1
    min_y: int = 0
    max_y: int = 1
    hover_start: float | None = None
    pressed: bool = False  # True until the pointer leaves the button
    rgb: tuple | None = field(default=None)  # Pen color selected by this button, if any
    row: int = 0  # 0: top row from the screen's left edge; 1: second row at the right edge

    @property
    def polygon(self):
        return np.array(
            [
                [self.min_x, self.min_y],
                [self.max_x, self.min_y],
                [self.max_x, self.max_y],
                [self.min_x, self.max_y],
            ],
            np.int32,
        )

    def contains(self, point, margin=0):
        """True if `point` is inside the button shrunk by `margin` (grown if negative)."""
        x, y = point
        return (
            self.min_x + margin <= x <= self.max_x - margin
            and self.min_y + margin <= y <= self.max_y - margin
        )


class CommandMenu:
    def __init__(self, app, buttons, grace_time=0.5, hover_margin=4, smoothing=0.4):
        self.app = app
        self.buttons = buttons
        self.grace_time = grace_time  # Seconds the pointer may vanish before a hold is cancelled
        self.hover_margin = hover_margin  # Extra pixels around a button already being held
        self.smoothing = smoothing  # 1 = raw pointer, lower = steadier but slower
        self._width = None
        self._smoothed = None
        self._last_seen = 0.0

    def contains(self, point):
        """True if `point` (camera pixels) is on any button."""
        return point is not None and any(button.contains(point) for button in self.buttons)

    # ----- layout -----
    def _layout(self, width):
        """Place the buttons as seen on screen: the top row from the left, the second row
        under it at the right (away from the brush preview).

        The output frame is mirrored after the menu is drawn, so the button coordinates
        (also used for hit testing in camera pixels) are mirrored here.
        """
        if width == self._width:
            return
        self._width = width
        top = [button for button in self.buttons if button.row == 0]
        second = [button for button in self.buttons if button.row == 1]
        button_width = max(30, min(MAX_BUTTON_WIDTH, (width - MARGIN) // max(len(top), 1) - MARGIN))
        for index, button in enumerate(top):
            screen_x = MARGIN + index * (button_width + MARGIN)
            button.min_x = width - screen_x - button_width
            button.max_x = button.min_x + button_width
            button.min_y, button.max_y = MARGIN, MARGIN + BUTTON_HEIGHT
        for index, button in enumerate(reversed(second)):  # Right-aligned, in list order
            screen_x = width - (index + 1) * (button_width + MARGIN)
            button.min_x = width - screen_x - button_width
            button.max_x = button.min_x + button_width
            button.min_y, button.max_y = BUTTON_HEIGHT + 2 * MARGIN, MENU_BOTTOM

    # ----- drawing -----
    @staticmethod
    def _mirrored_text(frame, text, x0, x1, y0, y1, dark_text):
        """Centered text, drawn mirrored so that it reads correctly after the final flip."""
        height, width = y1 - y0, x1 - x0
        (text_w, text_h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        origin = ((width - text_w) // 2, (height + text_h) // 2)
        outline = np.zeros((height, width), np.uint8)
        glyphs = np.zeros((height, width), np.uint8)
        cv2.putText(outline, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 255, 3, cv2.LINE_AA)
        cv2.putText(glyphs, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 255, 1, cv2.LINE_AA)
        roi = frame[y0:y1, x0:x1]
        roi[cv2.flip(outline, 1) > 0] = (255, 255, 255) if dark_text else (0, 0, 0)
        roi[cv2.flip(glyphs, 1) > 0] = (0, 0, 0) if dark_text else (255, 255, 255)

    def _draw_brush_preview(self, frame):
        """Current pen color and size, under the buttons at the left of the screen."""
        width = frame.shape[1]
        radius = min(self.app.brush_size, 15)
        center = (width - 1 - (MARGIN + 20), BUTTON_HEIGHT + 2 * MARGIN + 18)
        bgr = tuple(int(c) for c in self.app.color[::-1])
        cv2.circle(frame, center, radius, bgr, -1, cv2.LINE_AA)
        cv2.circle(frame, center, radius + 1, (255, 255, 255), 1, cv2.LINE_AA)
        x_screen, y = MARGIN + 40, center[1] - 10
        self._mirrored_text(
            frame,
            f"Size {self.app.brush_size}",
            width - (x_screen + 70),
            width - x_screen,
            y,
            y + 20,
            dark_text=False,
        )

    def draw(self, frame):
        """Draw the buttons and the pen preview on the (not yet mirrored) frame."""
        self._layout(frame.shape[1])
        for button in self.buttons:
            color = button.fill_color if button.hover_start is None else button.hover_color
            cv2.fillPoly(frame, [button.polygon.reshape(-1, 1, 2)], color=color)
            light_button = sum(button.fill_color) / 3 > 200  # Dark text on a light button
            self._mirrored_text(
                frame,
                button.name,
                button.min_x,
                button.max_x,
                button.min_y,
                button.max_y,
                dark_text=light_button,
            )
            if button.rgb is not None and button.rgb == tuple(self.app.color):
                corners = (button.min_x, button.min_y), (button.max_x, button.max_y)
                cv2.rectangle(frame, *corners, ACTIVE_COLOR, 3)
        self._draw_brush_preview(frame)
        return frame

    # ----- interaction -----
    def update(self, pointer, frame):
        """Call once per frame; `pointer` is (x, y) in camera pixels, or None."""
        now = time.time()
        position = None if pointer is None else (int(pointer[0]), int(pointer[1]))
        recent = self._smoothed is not None and now - self._last_seen < self.grace_time
        if position is not None:
            if recent:  # Smooth out jitter
                sx, sy = self._smoothed
                position = (
                    int(sx + self.smoothing * (position[0] - sx)),
                    int(sy + self.smoothing * (position[1] - sy)),
                )
            self._smoothed, self._last_seen = position, now
        elif recent:
            position = self._smoothed  # Pointer lost for a moment: keep the last position
        else:
            self._smoothed = None

        for button in self.buttons:
            # While held, the hitbox grows a little so jitter at the edge does not cancel it
            margin = -self.hover_margin if button.hover_start is not None else HITBOX_TOLERANCE
            if position is None or not button.contains(position, margin):
                button.hover_start = None
                button.pressed = False  # Leaving the button re-arms it
                continue
            if button.pressed:
                continue
            if button.hover_start is None:
                button.hover_start = now
            progress = min((now - button.hover_start) / button.hold_time, 1)
            cv2.ellipse(frame, position, (11, 11), 270, 0, 360 * progress + 1, (0, 255, 0), 3, cv2.LINE_AA)
            if progress >= 1:
                button.action(button.name)
                button.pressed = True


def build_menu(app) -> CommandMenu:
    """Menu whose buttons send commands to `app` (a Coordinator)."""

    def set_color(name):
        app.submit(AppCommand(CommandKind.SET_COLOR, COLORS[name]))

    def resize(step):
        size = min(MAX_BRUSH_SIZE, max(MIN_BRUSH_SIZE, app.brush_size + step))
        app.submit(AppCommand(CommandKind.SET_BRUSH_SIZE, size))

    def undo(_):
        app.submit(AppCommand(CommandKind.UNDO))

    def clear(_):
        ids = tuple(app.store.records)
        if ids:
            app.submit(AppCommand(CommandKind.DELETE_POINTS, ids))

    def command(kind):
        return lambda _: app.submit(AppCommand(kind))

    specs = [(name, rgb, set_color, rgb) for name, rgb in COLORS.items()]
    specs += [
        ("Size -", (90, 90, 90), lambda _: resize(-SIZE_STEP), None),
        ("Size +", (90, 90, 90), lambda _: resize(SIZE_STEP), None),
        ("Undo", (90, 90, 90), undo, None),
        ("Clear", (40, 40, 40), clear, None),
    ]
    files = [  # Second row
        ("Save", (30, 90, 150), command(CommandKind.SAVE), None),
        ("Load", (30, 90, 150), command(CommandKind.LOAD), None),
        ("Export", (30, 90, 150), command(CommandKind.EXPORT), None),
    ]
    buttons = []
    for row, row_specs in enumerate((specs, files)):
        for name, rgb, action, pen in row_specs:
            bgr = rgb[::-1]  # OpenCV draws in BGR
            hover = tuple(int(c * 0.6) for c in bgr)
            buttons.append(Button(name, action, bgr, hover, rgb=pen, row=row))
    return CommandMenu(app, buttons)
