"""Main loop: capture, hand tracking, editing and display, one camera frame at a time.

Geometry stays in unmirrored camera coordinates; the image is mirrored once, at the
end, for display. Hands: the right one draws; the left one presses buttons and erases;
two open palms move and rotate the drawing.
"""
import time

import cv2
import numpy as np

from gesture_drawing.application.coordinator import Coordinator
from gesture_drawing.application.tracking.gestures import Gesture
from gesture_drawing.application.tracking.hand_depth import HandDepth
from gesture_drawing.application.tracking.tracker import HandTracker
from gesture_drawing.contracts import AppCommand, CommandKind
from gesture_drawing.data.model_export import export_saved
from gesture_drawing.integration.launch import open_source, parse_options
from gesture_drawing.integration.rgbd_adapter import reconstruct
from gesture_drawing.paths import FROZEN, MODEL_PATH
from gesture_drawing.presentation.spatial_renderer import composite, depth_gauge, drawing_layer
from gesture_drawing.presentation.ui.controls import Controls
from gesture_drawing.presentation.ui.menu import build_menu
from gesture_drawing.presentation.visible_selection import visible_ids

WINDOW = "Camera Feed"
WEBCAM_SIZE = (840, 480)
GESTURE_LABELS = {
    Gesture.POINT: "Pointing",
    Gesture.PEACE: "Erase",
    Gesture.OPEN: "Open Palm",
    Gesture.FIST: "Fist",
}
HAND_COLORS = {"Right": (0, 0, 255), "Left": (255, 0, 0), "held": (0, 180, 255)}  # BGR
TRANSFORM_BORDER = (0, 255, 0)


def tracked_observations(hands, mode, depth=None, calibration=None, geometry=None):
    """Coordinator input: side -> (gesture label, open palm, landmarks of the mode).

    Only measured hands are used; hands kept through a brief dropout are display-only.
    `geometry` maps track id to mm landmarks from HandDepth; without it, 3D landmarks
    are read directly from the depth image. MediaPipe's relative Z is never used as mm.
    """
    observations = {}
    for hand in sorted(hands, key=lambda h: (h.held, h.id)):
        if hand.held or hand.label in observations:  # Keep one hand per side
            continue
        if mode == "2D":
            points = hand.landmarks[:, :2].copy()
        elif geometry is not None and hand.id in geometry:
            points = geometry[hand.id]
        else:
            points = reconstruct(hand.landmarks[:, :2], depth, calibration)
        label = GESTURE_LABELS.get(hand.gesture, "Undetermined")
        observations[hand.label] = (label, hand.gesture == Gesture.OPEN, points)
    return observations


def measured_hand(hands, side):
    """(measured hand of this side or None, True if that side is only briefly lost)."""
    hand = next((h for h in hands if h.label == side and not h.held), None)
    held = hand is None and any(h.label == side and h.held for h in hands)
    return hand, held


def pointing_tip(hand):
    """Index fingertip in camera pixels if `hand` is pointing, else None."""
    return hand.index_tip if hand is not None and hand.gesture == Gesture.POINT else None


def erase_3d(app, left, geometry, calibration, scene):
    """3D eraser: delete the visible stroke parts under the left two-finger gesture."""
    if left is None or left.gesture != Gesture.PEACE or left.id not in geometry:
        return
    if not np.isfinite(geometry[left.id][8]).all():
        return
    ids, positions, _ = app.arrays()
    selected = visible_ids(
        ids,
        positions,
        calibration,
        scene,
        left.index_tip,
        sizes=app.sizes(ids),
        strokes=app.store.stroke_paths(ids),
    )
    app.erase_visible(selected)


def draw_hands(frame, hands):
    """Landmark dots; hands kept through a brief dropout are shown in orange."""
    h, w = frame.shape[:2]
    for hand in hands:
        color = HAND_COLORS["held" if hand.held else hand.label]
        for x, y in hand.landmarks[:, :2]:
            if 0 <= x < w and 0 <= y < h:
                cv2.circle(frame, (int(x), int(y)), 5, color, -1)


def read_frame(capture, rgbd_source):
    """(color, depth or None, calibration or None), or None when the camera stops."""
    if rgbd_source is None:
        ok, frame = capture.read()
        return (frame, None, None) if ok else None
    return rgbd_source.read()


def main_loop(rgbd_source=None, initial_mode="2D", frame_limit=None, display=True, load=None):
    """Run until quit, camera loss or `frame_limit` frames; returns a short summary."""
    capture = tracker = None
    app = Coordinator(depth_available=rgbd_source is not None)
    app.submit(AppCommand(CommandKind.SET_MODE, initial_mode))
    if load is not None:
        app.submit(AppCommand(CommandKind.LOAD, load))
    controls = Controls(app.submit)
    processed, started = 0, time.monotonic()
    try:
        if rgbd_source is None:
            capture = cv2.VideoCapture(0)
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, WEBCAM_SIZE[0])
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, WEBCAM_SIZE[1])
        # An already mirrored source (Astra) must not have its hand labels swapped.
        mirrored = getattr(rgbd_source, "mirrored", False)
        tracker = HandTracker(mirrored_input=mirrored, backend="tasks", model_path=str(MODEL_PATH))
        menu = build_menu(app)
        hand_depth = HandDepth()
        last_shape = None
        if display:
            cv2.namedWindow(WINDOW)
        while True:
            data = read_frame(capture, rgbd_source)
            if data is None:
                app.camera_available = False
                print("Camera frame unavailable")
                break
            frame, depth, calibration = data
            timestamp = time.monotonic()
            skip_edits = app.commands()
            if app.quit:
                break
            h, w = frame.shape[:2]
            if last_shape not in (None, (h, w)):  # Pixel-space state is no longer valid
                app.finish()
                tracker.reset_tracking()
                hand_depth.reset()
                skip_edits = True
            last_shape = (h, w)

            hands = tracker.process(frame, timestamp)
            # One hand geometry per frame for drawing, transforms, eraser and gauge.
            # `scene` adds the hands too close for the sensor, so they hide the points
            # behind them; `depth` stays the raw sensor frame.
            geometry = hand_depth.update(hands, depth, calibration, timestamp)
            scene = None if depth is None else hand_depth.fill(hands, depth)
            observations = tracked_observations(hands, app.mode, depth, calibration, geometry)
            right, held_right = measured_hand(hands, "Right")
            left, held_left = measured_hand(hands, "Left")

            # Buttons: pressed by the left hand; the right hand cannot draw over them.
            frame = menu.draw(frame)
            menu.update(pointing_tip(left), frame)
            captured = menu.contains(pointing_tip(right))

            # Commands from this frame are applied before any edit, so a mode change or
            # Undo blocks drawing and erasing on this frame.
            skip_edits = app.commands() or skip_edits
            was_transforming = app.session is not None
            app.step(
                observations,
                timestamp,
                captured,
                skip=skip_edits,
                held_right=held_right,
                held_left=held_left,
            )
            # The 2D eraser runs inside step; the 3D one needs the visible points.
            if (
                app.mode == "3D"
                and not (skip_edits or was_transforming or app.queue)
                and app.session is None
                and not app.suppressed
            ):
                erase_3d(app, left, geometry, calibration, scene)
            if app.quit:
                break

            ids, positions, colors = app.arrays()
            layer = drawing_layer(
                frame.shape,
                positions,
                colors,
                calibration,
                scene,
                app.store.stroke_paths(ids),
                app.sizes(ids),
            )
            frame = composite(frame, layer)
            draw_hands(frame, hands)
            frame = cv2.flip(frame, 1)  # Everything below is drawn in display coordinates
            if app.session is not None:
                cv2.rectangle(frame, (1, 1), (w - 2, h - 2), TRANSFORM_BORDER, 3)
            if app.mode == "3D":
                # A command may have changed the mode during this frame: recompute.
                pen = tracked_observations(hands, app.mode, depth, calibration, geometry).get("Right")
                depth_gauge(frame, positions, depth, None if pen is None else pen[2][8])
            controls.draw(frame, app.get_ui_state())
            processed += 1

            if display:
                cv2.imshow(WINDOW, frame)
                controls.key(cv2.waitKey(1) & 0xFF, app.get_ui_state())
                if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    break
            if frame_limit is not None and processed >= frame_limit:
                break
    finally:
        app.finish()
        if capture is not None:
            capture.release()
        if rgbd_source is not None:
            rgbd_source.release()
        if tracker is not None:
            tracker.close()
        if display:
            cv2.destroyAllWindows()
    return {"frames": processed, "elapsed_s": time.monotonic() - started, "mode": app.mode}


def export_command(options):
    """--export: convert saved drawings to 3D models without a camera; returns the exit code."""
    written, failures = export_saved(options.export, options.output, options.formats)
    for path in written:
        print(f"Exported: {path}")
    for file, message in failures:
        print(f"Skipped {file}: {message}")
    if not written and not failures:
        print("No saved drawing (.json) found")
    return 1 if failures or not written else 0


def main(argv=None):
    """Command line entry point: open the selected camera, then run the main loop."""
    options = parse_options(argv)
    if options.export is not None:
        raise SystemExit(export_command(options))
    try:
        source, mode = open_source(options)
        print(main_loop(source, mode, options.frames, not options.headless, options.load))
    except (RuntimeError, OSError, ValueError) as error:
        message = f"Camera/application error: {error}"
        if FROZEN:  # Double-clicked executable: keep the console open so the error can be read
            print(message)
            input("Press Enter to close.")
        raise SystemExit(message)
