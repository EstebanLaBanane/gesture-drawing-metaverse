"""Application core: consumes commands and hand observations, owns all drawing edits."""
from collections import deque
from pathlib import Path

import numpy as np

from gesture_drawing.contracts import (
    DEFAULT_BRUSH_SIZE,
    MAX_BRUSH_SIZE,
    MIN_BRUSH_SIZE,
    CommandKind,
    UiState,
)
from gesture_drawing.data.drawing_file import latest_save, load_drawing, save_drawing, timestamped_path
from gesture_drawing.data.drawing_store import DrawingStore
from gesture_drawing.data.model_export import export_drawing
from gesture_drawing.paths import DRAWINGS_DIR

from .transform.engine import TransformSession
from .transform.pose import wheel_pose

ERASER_RADIUS_2D = 20  # px
COMMAND_PRIORITY = {CommandKind.QUIT: 0, CommandKind.SET_MODE: 1, CommandKind.UNDO: 2}
FILE_COMMANDS = {CommandKind.SAVE, CommandKind.LOAD, CommandKind.EXPORT}


class Coordinator:
    def __init__(self, depth_available=False, drawings_dir=DRAWINGS_DIR):
        self.drawings_dir = Path(drawings_dir)  # Where Save, Load and Export look by default
        self.stores = {"2D": DrawingStore(2, min_step=3), "3D": DrawingStore(3)}
        self.mode = "2D"
        self.filter_mode = "EMA"
        self.pending = None  # Filter mode requested during a transform
        self.color = (255, 255, 255)
        self.brush_size = DEFAULT_BRUSH_SIZE
        self.session = None  # Active TransformSession
        self.queue = deque()
        self.depth_available = depth_available
        self.camera_available = True
        self.quit = False
        self.suppressed = False  # Edits blocked after Undo until the gesture is released
        self.diagnostic = ""
        self.tracking = "missing"

    @property
    def store(self):
        return self.stores[self.mode]

    def submit(self, command):
        self.queue.append(command)

    def finish(self):
        """End the current stroke, erase action or transform, and apply a pending filter."""
        if self.session:
            self.session.commit(self.store)
            self.session = None
        self.store.finish()
        if self.pending:
            self.filter_mode = self.pending
            self.pending = None

    def get_ui_state(self):
        return UiState(
            self.mode,
            self.filter_mode,
            self.pending,
            self.color,
            self.session is not None,
            self.tracking,
            len(self.store.records),
            bool(self.store.history),
            self.camera_available,
            self.diagnostic,
            self.brush_size,
        )

    def arrays(self):
        """(ids, positions, colors) to display: the transform preview while one is active."""
        if self.session:
            return self.session.ids, self.session.preview.copy(), self.session.colors.copy()
        return self.store.arrays()

    def sizes(self, ids):
        return self.store.sizes_for(ids)

    def erase_visible(self, ids):
        """Delete 3D points selected by the visible-point eraser, as one Undo action."""
        if self.mode == "3D" and self.session is None and not self.suppressed and not self.quit:
            self.store.delete(ids)

    def commands(self):
        """Apply queued commands (quit, mode and Undo first). True if edits must be skipped."""
        commands = list(self.queue)
        self.queue.clear()
        skip = False
        for command in sorted(commands, key=lambda c: COMMAND_PRIORITY.get(c.kind, 3)):
            self.diagnostic = ""  # Save, Load and Export report their result here
            try:
                if self._apply(CommandKind(command.kind), command.payload):
                    skip = True
                if self.quit:
                    return True
            except (ValueError, TypeError, OSError) as error:
                self.diagnostic = str(error)
                if command.kind in FILE_COMMANDS:  # Also visible in the console (and headless)
                    print(f"{CommandKind(command.kind).value} failed: {error}")
        return skip

    def _apply(self, kind, value):
        """Apply one command; return True if it must block edits for this frame."""
        if kind == CommandKind.QUIT:
            self.finish()
            self.quit = True
            return True
        if kind == CommandKind.SET_MODE:
            if value not in self.stores:
                raise ValueError("Unknown mode")
            if value == "3D" and not self.depth_available:
                raise ValueError("3D requires an aligned RGB-D source")
            self.finish()
            self.mode = value
            return True
        if kind == CommandKind.UNDO:
            self.finish()
            self.store.undo()
            self.suppressed = True
            return True
        if kind == CommandKind.SET_FILTER_MODE:
            if value not in ("EMA", "ONE_EURO"):
                raise ValueError("Unknown filter")
            if self.session:
                self.pending = value
            else:
                self.filter_mode = value
        elif kind == CommandKind.SET_COLOR:
            if len(value) != 3 or any(type(v) is not int or not 0 <= v <= 255 for v in value):
                raise ValueError("Invalid RGB")
            self.store.finish()
            self.color = tuple(value)
        elif kind == CommandKind.SET_BRUSH_SIZE:
            if type(value) is not int or not MIN_BRUSH_SIZE <= value <= MAX_BRUSH_SIZE:
                raise ValueError("Invalid brush size")
            self.store.finish()  # The next stroke starts with the new size
            self.brush_size = value
        elif kind == CommandKind.DELETE_POINTS:
            ids = tuple(value)
            if any(i not in self.store.records for i in ids):
                raise ValueError("Unknown point ID")
            self.finish()
            self.store.delete(ids)
            self.store.finish()
            return True
        elif kind == CommandKind.SAVE:
            self.finish()
            path = Path(value) if value else timestamped_path(self.drawings_dir, self.mode, ".json")
            save_drawing(path, self.mode, self.store.snapshot())
            self._report("Saved", path)
        elif kind == CommandKind.LOAD:
            return self._load(value)
        elif kind == CommandKind.EXPORT:
            self.finish()
            base = Path(value) if value else timestamped_path(self.drawings_dir, self.mode, "")
            base.parent.mkdir(parents=True, exist_ok=True)
            paths = export_drawing(base, self.mode, self.store.snapshot())
            self._report("Exported", *paths)
        return False

    def _load(self, value):
        """Replace the drawing by a saved one (one Undo action), switching mode if needed."""
        path = Path(value) if value else latest_save(self.drawings_dir, self.mode)
        if path is None:
            raise ValueError(f"No saved {self.mode} drawing in {self.drawings_dir}")
        mode, strokes = load_drawing(path)
        if mode == "3D" and not self.depth_available:
            raise ValueError("This drawing is 3D: start with the Astra to open it")
        self.finish()
        self.mode = mode
        self.store.replace(strokes)
        self.suppressed = True  # Do not draw before the hands are released, as after Undo
        self._report("Loaded", path)
        return True

    def _report(self, action, *paths):
        """Short message on screen (file names only), full paths in the console."""
        paths = [Path(path) for path in paths]
        if len(paths) > 1 and len({path.stem for path in paths}) == 1:  # name (.glb .ply .obj)
            names = f"{paths[0].stem} ({' '.join(path.suffix for path in paths)})"
        else:
            names = ", ".join(path.name for path in paths)
        self.diagnostic = f"{action} {names}"
        print(f"{action}: " + ", ".join(str(path) for path in paths))

    def step(self, hands, t, captured=False, skip=False, held_right=False, held_left=False):
        """Advance one frame.

        hands: side -> (gesture label, open palm, landmarks of the current mode), using
        gestures already confirmed by the tracker. `captured` means the right fingertip
        is on a button; `held_*` means that hand is only briefly lost.
        """
        skip = self.commands() or skip
        labels = {side: hand[0] for side, hand in hands.items()}
        both_open = len(hands) == 2 and all(hands.get(s, (0, False))[1] is True for s in ("Left", "Right"))
        right, left = hands.get("Right"), hands.get("Left")
        # The right hand only draws, the left hand only erases (and presses buttons).
        drawing = right is not None and labels.get("Right") == "Pointing"
        erasing = left is not None and labels.get("Left") == "Erase"
        if self.suppressed:
            if not (both_open or drawing or erasing or held_right or held_left):
                self.suppressed = False
            skip = True
        if self.quit or skip:
            return
        self.tracking = "valid" if hands else "missing"
        if self.session and not both_open:
            self.finish()
            return
        if both_open:
            self._transform(hands["Left"][2], hands["Right"][2], t)
            return
        # One action at a time: erasing pauses drawing, including during a brief loss
        # of the left hand, so each gesture stays a single Undo step.
        pending = self.store.pending[0] if self.store.pending else None
        if erasing:
            tip = left[2][8]
            # In 3D the visible IDs are deleted through erase_visible after this step.
            if self.mode == "2D" and np.isfinite(tip).all():
                ids, positions, _ = self.store.arrays()
                near = np.linalg.norm(positions - tip, axis=1) <= ERASER_RADIUS_2D if len(ids) else []
                self.store.delete([i for i, hit in zip(ids, near) if hit])
            return
        if held_left and pending == "delete":
            return
        if drawing and not captured:
            tip = right[2][8]
            if np.isfinite(tip).all():
                self.store.add(tip, self.color, self.brush_size)
            return
        if not (held_right and pending == "add"):
            self.store.finish()

    def _transform(self, left, right, t):
        """Start or update the two-palm rotate/translate session."""
        try:
            pose = wheel_pose(left, right)
        except ValueError:
            self.tracking = "invalid"
            return
        if not self.session:
            self.session = TransformSession(self.store, pose, t, self.filter_mode)
            return
        try:
            self.session.update(pose, t)
        except ValueError:
            self.tracking = "invalid"
