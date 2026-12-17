"""Drawing layer (2D and 3D with occlusion), final composition and depth gauge."""
import cv2
import numpy as np

from gesture_drawing.contracts import DEFAULT_BRUSH_SIZE
from gesture_drawing.presentation.stroke_geometry import chaikin, rasterize
from gesture_drawing.presentation.ui.menu import MENU_BOTTOM

OCCLUSION_TOLERANCE = 10  # mm: a real surface must be this much closer to hide a stroke
GAUGE_GRAY, GAUGE_WHITE, GAUGE_GREEN = (180, 180, 180), (255, 255, 255), (0, 255, 0)


def _draw_2d(layer, positions, colors, sizes, strokes):
    h, w = layer.shape[:2]
    if strokes is None:  # Separate points
        for point, color, size in zip(positions, colors, sizes):
            if np.isfinite(point).all() and -8 <= point[0] < w + 8 and -8 <= point[1] < h + 8:
                center = tuple(np.rint(point).astype(int))
                fill = 3 if size <= DEFAULT_BRUSH_SIZE else -1
                cv2.circle(layer, center, max(1, int(round(size))), (*map(int, color), 255), fill)
        return
    for indices in strokes:
        points = positions[indices]
        if not len(points) or not np.isfinite(points).all():
            continue
        color = (*map(int, colors[indices[0]]), 255)
        size = sizes[indices[0]]
        path = np.rint(np.clip(chaikin(points), -1e6, 1e6)).astype(np.int32)
        if len(path) == 1:
            cv2.circle(layer, tuple(path[0]), max(1, int(round(size))), color, -1)
        else:
            cv2.polylines(layer, [path], False, color, max(1, int(round(2 * size))), cv2.LINE_AA)


def drawing_layer(shape, positions, colors, calibration=None, depth=None, strokes=None, sizes=None):
    """RGBA layer of the drawing. 3D needs `calibration`; `depth` hides what is behind."""
    h, w = shape[:2]
    layer = np.zeros((h, w, 4), np.uint8)
    if sizes is None:
        sizes = np.full(len(positions), DEFAULT_BRUSH_SIZE, float)
    sizes = np.asarray(sizes, float)
    if positions.shape[1] == 2:
        _draw_2d(layer, positions, colors, sizes, strokes)
        return layer
    if calibration is None:
        return layer
    zbuffer, owner, _ = rasterize(positions, calibration, (h, w), sizes, strokes)
    shown = owner >= 0
    layer[shown, :3] = colors[owner[shown]]
    layer[shown, 3] = 255
    if depth is not None:
        hidden = np.isfinite(depth) & (depth > 0) & (depth + OCCLUSION_TOLERANCE < zbuffer)
        layer[hidden] = 0
    return layer


def composite(bgr, rgba):
    """Blend an RGBA layer over a BGR image."""
    alpha = rgba[:, :, 3:4].astype(float) / 255
    return np.rint(bgr * (1 - alpha) + rgba[:, :, :3][:, :, ::-1] * alpha).astype(np.uint8)


def depth_gauge(frame, positions, depth, finger=None):
    """Vertical scale from 0 to the farthest depth in view: stroke marks and fingertip."""
    if depth is None:
        return
    valid = depth[np.isfinite(depth) & (depth > 0)]
    if not len(valid):
        return
    far = float(valid.max())
    h, w = frame.shape[:2]
    top, bottom = MENU_BOTTOM + 20, h - 25  # Below the buttons, which use the top-right corner
    if bottom <= top:
        return
    to_y = lambda z: int(top + np.clip(z / far, 0, 1) * (bottom - top))
    cv2.line(frame, (w - 20, top), (w - 20, bottom), GAUGE_GRAY, 3)
    for z in positions[:, 2]:
        if np.isfinite(z) and z > 0:
            cv2.line(frame, (w - 25, to_y(z)), (w - 15, to_y(z)), GAUGE_WHITE, 1)
    if finger is not None and np.isfinite(finger).all():
        z = finger[2]
        cv2.line(frame, (w - 20, top), (w - 20, to_y(z)), GAUGE_GREEN, 5)
        cv2.putText(frame, f"{z:.0f} mm", (max(0, w - 150), to_y(z)), 0, 0.5, GAUGE_GREEN, 1)
