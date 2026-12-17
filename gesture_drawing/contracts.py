"""Types shared by the core and the UI: commands, read-only UI state and calibration."""
from dataclasses import dataclass
from enum import Enum

import numpy as np

# Brush size: radius in pixels of a 2D point, and the scale (size / default) of a 3D disk.
DEFAULT_BRUSH_SIZE, MIN_BRUSH_SIZE, MAX_BRUSH_SIZE = 3, 1, 21


def disk_radii(z, sizes=None):
    """Displayed radius (px) of 3D points at depth z (mm); shared by renderer and eraser."""
    scale = 1.0 if sizes is None else np.asarray(sizes, float) / DEFAULT_BRUSH_SIZE
    return np.clip(np.clip(1800 / z, 10, 400) * scale, 1, 400)


class CommandKind(str, Enum):
    SET_MODE = "SET_MODE"
    SET_FILTER_MODE = "SET_FILTER_MODE"
    SET_COLOR = "SET_COLOR"
    SET_BRUSH_SIZE = "SET_BRUSH_SIZE"
    UNDO = "UNDO"
    DELETE_POINTS = "DELETE_POINTS"
    SAVE = "SAVE"  # payload: file path, or None for a new file in the drawings folder
    LOAD = "LOAD"  # payload: file path, or None for the latest save of the current mode
    EXPORT = "EXPORT"  # payload: base path, or None; writes .glb, .ply and .obj
    QUIT = "QUIT"


@dataclass(frozen=True)
class AppCommand:
    kind: CommandKind
    payload: object = None


@dataclass(frozen=True)
class UiState:
    mode: str
    filter_mode: str
    pending_filter_mode: str | None
    current_color: tuple
    is_transforming: bool
    tracking_status: str
    point_count: int
    can_undo: bool
    camera_available: bool
    diagnostic: str = ""
    brush_size: int = DEFAULT_BRUSH_SIZE


@dataclass(frozen=True)
class Calibration:
    """Pinhole intrinsics of the color image, in pixels."""

    fx: float
    fy: float
    cx: float
    cy: float
