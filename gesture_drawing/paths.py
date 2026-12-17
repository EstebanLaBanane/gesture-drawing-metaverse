"""Where the program finds its files, both from source and as a packaged executable.

From source, everything is relative to the repository root. In the PyInstaller build
(see tools/build_exe.py), read-only resources such as the model are unpacked in the
bundle folder (sys._MEIPASS), while files the user may edit or add (camera.local.json,
the OpenNI2 runtime) sit next to the executable.
"""
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)

# Read-only files shipped with the program
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
# Folder the user sees: configuration and the optional OpenNI2 runtime
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parents[1]

MODEL_PATH = RESOURCE_DIR / "models" / "hand_landmarker.task"
CAMERA_CONFIG = APP_DIR / "camera.local.json"
# OpenNI2 runtime copied beside the executable by the build (OpenNI2.dll + OpenNI2/Drivers)
BUNDLED_OPENNI = APP_DIR / "openni"
# Saved drawings and exported 3D models
DRAWINGS_DIR = APP_DIR / "drawings"
