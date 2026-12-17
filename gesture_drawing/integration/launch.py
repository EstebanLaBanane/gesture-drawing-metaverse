"""Command line options and camera selection (Astra 3D or webcam 2D)."""
import argparse
import json
from pathlib import Path

from ..paths import BUNDLED_OPENNI, CAMERA_CONFIG
from .rgbd_adapter import AlignedRgbdSource

DEFAULT_CONFIG = CAMERA_CONFIG


def openni_directory(option, config, config_path):
    """OpenNI2 folder: --openni, else the config (relative to the config file), else the bundled copy."""
    if option:
        return option
    configured = config.get("openni")
    if configured:
        return str((Path(config_path).parent / Path(configured).expanduser()).resolve())
    if (BUNDLED_OPENNI / "OpenNI2.dll").is_file():
        return str(BUNDLED_OPENNI)
    return None  # load_sdk then tries the OPENNI2_REDIST environment variables


def parse_options(argv=None):
    parser = argparse.ArgumentParser(description="Gesture drawing with webcam or Orbbec Astra RGB-D")
    parser.add_argument("--camera", choices=["auto", "astra", "webcam"], default="auto")
    parser.add_argument("--mode", choices=["2D", "3D"])
    parser.add_argument("--openni", help="OpenNI2 runtime directory containing OpenNI2.dll")
    parser.add_argument("--color-index", type=int, help="Astra UVC RGB index (DirectShow); default 0")
    parser.add_argument("--uri", help="OpenNI device URI; default first device")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--load", type=Path, help="Open this saved drawing (.json) at start")
    parser.add_argument(
        "--export",
        type=Path,
        nargs="+",
        metavar="DRAWING",
        help="Export saved drawings (.json files or folders of them) to 3D models and exit; no camera",
    )
    parser.add_argument(
        "--formats",
        default="glb,ply,obj",
        help="With --export: comma-separated list among glb, ply, obj (default all)",
    )
    parser.add_argument(
        "--output", type=Path, help="With --export: folder for the models (default: next to each .json)"
    )
    parser.add_argument("--headless", action="store_true", help="Process frames without opening a window")
    parser.add_argument("--frames", type=int, help="Stop after this many processed frames")
    args = parser.parse_args(argv)
    if args.frames is not None and args.frames <= 0:
        parser.error("--frames must be positive")
    if args.headless and args.frames is None:
        args.frames = 30
    names = [name.strip().lower().lstrip(".") for name in args.formats.split(",")]
    args.formats = [f".{name}" for name in names if name]
    if not set(args.formats) <= {".glb", ".ply", ".obj"} or not args.formats:
        parser.error("--formats must list glb, ply and/or obj")
    if args.export is None and args.output is not None:
        parser.error("--output is only used with --export")
    return args


def open_source(args):
    """(RGB-D source or None for the webcam, initial mode).

    `auto` falls back to the webcam in 2D when the Astra is unavailable; an explicit
    Astra or 3D request reports the error instead.
    """
    config = json.loads(args.config.read_text(encoding="utf-8-sig")) if args.config.is_file() else {}
    source = None
    if args.camera != "webcam":
        from .astra_openni import AstraOpenNIProvider

        color_index = args.color_index if args.color_index is not None else config.get("color_index", 0)
        try:
            provider = AstraOpenNIProvider(
                openni_directory(args.openni, config, args.config),
                uri=args.uri,
                color_index=color_index,
                mirrored=config.get("mirrored", True),
            )
            source = AlignedRgbdSource(provider)
        except (RuntimeError, OSError) as error:
            if args.camera == "astra" or args.mode == "3D":
                raise
            print(f"Astra unavailable: {error}\nStarting webcam in 2D.")
    mode = args.mode or ("3D" if source is not None else "2D")
    if mode == "3D" and source is None:
        raise RuntimeError("3D requires --camera astra and a working RGB-D source")
    return source, mode
