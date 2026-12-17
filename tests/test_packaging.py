"""File locations that must also work in the packaged executable."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gesture_drawing import paths
from gesture_drawing.integration import launch


class Paths(unittest.TestCase):
    def test_source_layout(self):
        root = Path(__file__).resolve().parents[1]
        self.assertFalse(paths.FROZEN)
        self.assertEqual(paths.MODEL_PATH, root / "models" / "hand_landmarker.task")
        self.assertTrue(paths.MODEL_PATH.is_file())
        self.assertEqual(paths.CAMERA_CONFIG, root / "camera.local.json")

    def test_openni_option_wins_over_config(self):
        found = launch.openni_directory("C:/sdk", {"openni": "other"}, "x/camera.local.json")
        self.assertEqual(found, "C:/sdk")

    def test_relative_config_path_is_relative_to_the_config_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "camera.local.json"
            found = launch.openni_directory(None, {"openni": "openni"}, config_path)
            self.assertEqual(Path(found), (Path(tmp) / "openni").resolve())

    def test_bundled_runtime_is_the_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(launch, "BUNDLED_OPENNI", Path(tmp)):
                self.assertIsNone(launch.openni_directory(None, {}, "camera.local.json"))
                (Path(tmp) / "OpenNI2.dll").write_bytes(b"")
                self.assertEqual(launch.openni_directory(None, {}, "camera.local.json"), tmp)

    def test_executable_layout(self):
        """Simulate PyInstaller: resources in _MEIPASS, user files next to the .exe."""
        import importlib

        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "GestureDrawing.exe"
            bundle = Path(tmp) / "_internal"
            with patch.object(sys, "frozen", True, create=True), \
                    patch.object(sys, "_MEIPASS", str(bundle), create=True), \
                    patch.object(sys, "executable", str(exe)):
                frozen = importlib.reload(paths)
                self.assertEqual(frozen.MODEL_PATH, bundle / "models" / "hand_landmarker.task")
                self.assertEqual(frozen.CAMERA_CONFIG, exe.parent / "camera.local.json")
                self.assertEqual(frozen.BUNDLED_OPENNI, exe.parent / "openni")
        importlib.reload(paths)


if __name__ == "__main__":
    unittest.main()
