"""Build the Windows executable: dist/GestureDrawing/GestureDrawing.exe and dist/GestureDrawing.zip.

    pip install -r requirements-dev.txt
    python tools/build_exe.py [--openni "C:/path/to/OpenNI2/libs"] [--no-zip]

The OpenNI2 runtime (OpenNI2.dll + OpenNI2/Drivers) is copied into dist/GestureDrawing/openni,
from --openni or from camera.local.json. Without it the executable still runs with a webcam
in 2D. The Orbbec Astra USB driver cannot be bundled: install it on the target PC.
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "GestureDrawing"
DIST = ROOT / "dist"
APP = DIST / NAME

RUN_NOTES = """Gesture drawing - Windows executable

Start GestureDrawing.exe. It uses the Orbbec Astra in 3D when one is found, otherwise
the first webcam in 2D. Options (from a terminal in this folder):

    GestureDrawing.exe --camera astra      force the Astra (3D), report the error if missing
    GestureDrawing.exe --camera webcam     force the webcam (2D)
    GestureDrawing.exe --help              all options

Astra: install the Orbbec Astra USB driver first. The OpenNI2 runtime is in openni/.
If the wrong color camera opens (laptop webcam instead of the Astra), change "color_index"
(0, 1, 2...) in camera.local.json. "openni" may also be set there, relative to this folder.

In 3D, at every launch, hold both hands still at 50-80 cm for about 1 second.
Right hand: index finger draws. Left hand: index held 1 s on a button presses it,
index + middle fingers erase. Two open palms move and rotate. Keys: Z undo, Q quit.

Save / Load / Export (buttons in the second row, or keys S / L / E) use the drawings folder
here. Export writes .glb (3D tubes, Windows 3D Viewer, Blender), .ply and .obj files.
Open a saved drawing at start: GestureDrawing.exe --load drawings\drawing_3D_....json
Export earlier saves without a camera: GestureDrawing.exe --export drawings
  (options: --formats glb,ply,obj  --output FOLDER)
"""


def local_config():
    """This machine's camera.local.json, or {}."""
    config = ROOT / "camera.local.json"
    return json.loads(config.read_text(encoding="utf-8-sig")) if config.is_file() else {}


def openni_source(option, config):
    """The OpenNI2 runtime folder to bundle, or None."""
    if option:
        return Path(option)
    if config.get("openni"):
        return (ROOT / config["openni"]).resolve()
    return None


def run_pyinstaller():
    import PyInstaller.__main__

    # Conda-based Pythons keep DLLs such as libffi (needed by ctypes) in Library/bin, which
    # PyInstaller only searches when it is on PATH; without it the .exe fails at startup.
    conda_bin = Path(sys.base_prefix) / "Library" / "bin"
    if conda_bin.is_dir():
        os.environ["PATH"] = str(conda_bin) + os.pathsep + os.environ.get("PATH", "")
    model = ROOT / "models" / "hand_landmarker.task"
    PyInstaller.__main__.run([
        str(ROOT / "detector.py"),
        "--name", NAME,
        "--onedir",
        "--console",  # Keeps status and error messages visible
        "--noconfirm",
        "--clean",
        "--distpath", str(DIST),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
        "--add-data", f"{model}{os.pathsep}models",
        "--collect-all", "mediapipe",  # Native libraries and data used by the Tasks API
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--openni", help="OpenNI2 runtime folder containing OpenNI2.dll")
    parser.add_argument("--no-zip", action="store_true", help="Do not create dist/GestureDrawing.zip")
    args = parser.parse_args()

    run_pyinstaller()

    config = local_config()
    runtime = openni_source(args.openni, config)
    if runtime and (runtime / "OpenNI2.dll").is_file():
        shutil.copytree(runtime, APP / "openni", dirs_exist_ok=True)
        print(f"OpenNI2 runtime bundled from {runtime}")
    else:
        print("OpenNI2 runtime NOT bundled (use --openni): the executable will only use a webcam.")
    # Shipped config: this machine's Astra color index, no SDK path (the bundled openni/ is used)
    shipped = {"color_index": config.get("color_index", 0)}
    (APP / "camera.local.json").write_text(json.dumps(shipped, indent=2) + "\n", encoding="utf-8")
    (APP / "README.txt").write_text(RUN_NOTES, encoding="utf-8")

    if not args.no_zip:
        archive = shutil.make_archive(str(DIST / NAME), "zip", DIST, NAME)
        print(f"Archive: {archive}")
    print(f"Executable: {APP / (NAME + '.exe')}")


if __name__ == "__main__":
    sys.exit(main())
