"""Save and reload drawings as JSON, keeping the exact stored points.

File format (version 1):
    {"format": "gesture-drawing", "version": 1, "mode": "2D" | "3D",
     "units": "px" | "mm",
     "strokes": [{"points": [[x, y(, z)], ...], "colors": [[r, g, b], ...], "sizes": [s, ...]}]}

3D points are in the color camera frame, in mm: x to the right and y down in the image,
z away from the camera. 2D points are image pixels. Colors are RGB.
"""
import json
from datetime import datetime
from pathlib import Path

import numpy as np

FORMAT, VERSION = "gesture-drawing", 1
UNITS = {"2D": "px", "3D": "mm"}


def timestamped_path(folder, mode, extension):
    """drawings/drawing_3D_20261217_153000.json (milliseconds added if needed to stay unique)."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = Path(folder) / f"drawing_{mode}_{stamp}{extension}"
    if path.exists():
        path = path.with_name(f"drawing_{mode}_{stamp}_{datetime.now():%f}{extension}")
    return path


def latest_save(folder, mode):
    """Most recent saved drawing of this mode in `folder`, or None."""
    saves = sorted(Path(folder).glob(f"drawing_{mode}_*.json"), key=lambda p: p.stat().st_mtime)
    return saves[-1] if saves else None


def save_drawing(path, mode, strokes):
    """Write `strokes` (DrawingStore.snapshot format) to `path`; returns the path."""
    document = {
        "format": FORMAT,
        "version": VERSION,
        "mode": mode,
        "units": UNITS[mode],
        "strokes": [
            {
                "points": np.round(stroke["positions"], 3).tolist(),
                "colors": np.asarray(stroke["colors"], int).tolist(),
                "sizes": np.asarray(stroke["sizes"], float).tolist(),
            }
            for stroke in strokes
        ],
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, separators=(",", ":")), encoding="utf-8")
    return path


def load_drawing(path):
    """(mode, strokes in DrawingStore.snapshot format). Raises ValueError on a bad file."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Cannot read drawing {path}: {error}") from error
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise ValueError(f"{path} is not a gesture drawing")
    if document.get("version") != VERSION:
        raise ValueError(f"Unsupported drawing version: {document.get('version')}")
    mode = document.get("mode")
    if mode not in UNITS:
        raise ValueError(f"Unknown drawing mode: {mode}")
    dimensions = 2 if mode == "2D" else 3
    strokes = []
    for stroke in document.get("strokes", []):
        try:
            positions = np.asarray(stroke["points"], float).reshape(-1, dimensions)
            colors = np.asarray(stroke["colors"], int).reshape(-1, 3)
            sizes = np.asarray(stroke["sizes"], float).reshape(-1)
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Corrupted stroke in {path}: {error}") from error
        if not (len(positions) == len(colors) == len(sizes)) or not np.isfinite(positions).all():
            raise ValueError(f"Corrupted stroke in {path}")
        if ((colors < 0) | (colors > 255)).any() or (sizes <= 0).any():
            raise ValueError(f"Invalid color or size in {path}")
        strokes.append({"positions": positions, "colors": colors, "sizes": sizes})
    return mode, strokes
