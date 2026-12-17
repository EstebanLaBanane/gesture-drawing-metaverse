"""Saving, reloading and exporting drawings."""
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np

from gesture_drawing.application.coordinator import Coordinator
from gesture_drawing.contracts import AppCommand, CommandKind
from gesture_drawing.data.drawing_file import load_drawing, save_drawing
from gesture_drawing.data.model_export import export_drawing, export_frame, export_saved, tube_mesh
from gesture_drawing.presentation.ui.controls import Controls
from gesture_drawing.presentation.ui.menu import build_menu

RED, BLUE = (255, 0, 0), (0, 0, 255)


def draw_3d(store):
    """Two strokes, then erase one point in the middle of the first (splits it)."""
    for i in range(5):
        store.add([10.0 * i, 5.0, 800 + i], RED, 3)
    store.finish()
    store.add([0.0, 50.0, 900], BLUE, 6)
    store.add([20.0, 60.0, 900], BLUE, 6)
    store.finish()
    store.delete([2])
    store.finish()


def read_glb(path):
    data = Path(path).read_bytes()
    magic, version, total = struct.unpack_from("<4sII", data, 0)
    json_length, json_type = struct.unpack_from("<I4s", data, 12)
    document = json.loads(data[20 : 20 + json_length])
    bin_length, bin_type = struct.unpack_from("<I4s", data, 20 + json_length)
    return magic, version, total, len(data), json_type, bin_type, bin_length, document


class SaveAndLoad(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.app = Coordinator(depth_available=True, drawings_dir=self.folder)
        self.app.submit(AppCommand(CommandKind.SET_MODE, "3D"))
        self.app.commands()

    def tearDown(self):
        self.tmp.cleanup()

    def run_command(self, kind, payload=None):
        self.app.submit(AppCommand(kind, payload))
        self.app.commands()
        return self.app.diagnostic

    def test_round_trip_keeps_points_colors_sizes_and_gaps(self):
        draw_3d(self.app.store)
        before = self.app.store.snapshot()
        self.assertEqual(len(before), 3)  # The erased point split the first stroke
        self.assertTrue(self.run_command(CommandKind.SAVE).startswith("Saved drawing_3D_"))
        self.run_command(CommandKind.UNDO)  # Undo the erase, then reload the saved drawing
        self.assertTrue(self.run_command(CommandKind.LOAD).startswith("Loaded "))
        after = self.app.store.snapshot()
        self.assertEqual(len(after), len(before))
        for old, new in zip(before, after):
            for key in ("positions", "colors", "sizes"):
                np.testing.assert_allclose(new[key], old[key])

    def test_load_is_one_undo_action(self):
        draw_3d(self.app.store)
        path = save_drawing(self.folder / "saved.json", "3D", self.app.store.snapshot())
        self.run_command(CommandKind.DELETE_POINTS, tuple(self.app.store.records))
        self.assertFalse(self.app.store.records)
        self.run_command(CommandKind.LOAD, str(path))
        self.assertEqual(len(self.app.store.records), 6)
        self.run_command(CommandKind.UNDO)
        self.assertFalse(self.app.store.records)  # Back to the drawing before Load
        self.run_command(CommandKind.UNDO)
        self.assertEqual(len(self.app.store.records), 6)  # And the history before it still works

    def test_loaded_strokes_can_be_extended_and_erased(self):
        draw_3d(self.app.store)
        path = save_drawing(self.folder / "saved.json", "3D", self.app.store.snapshot())
        self.run_command(CommandKind.LOAD, str(path))
        self.app.store.add([0.0, 0.0, 700], RED)
        self.app.store.finish()
        self.assertEqual(len(self.app.store.records), 7)
        self.app.store.delete([min(self.app.store.records)])
        self.app.store.finish()
        self.assertEqual(len(self.app.store.records), 6)

    def test_load_switches_to_the_drawing_mode(self):
        self.app.stores["2D"].add([5.0, 5.0], RED)
        self.app.stores["2D"].finish()
        path = save_drawing(self.folder / "flat.json", "2D", self.app.stores["2D"].snapshot())
        self.run_command(CommandKind.LOAD, str(path))
        self.assertEqual(self.app.mode, "2D")
        webcam_only = Coordinator(drawings_dir=self.folder)
        draw_3d(self.app.stores["3D"])
        path = save_drawing(self.folder / "deep.json", "3D", self.app.stores["3D"].snapshot())
        webcam_only.submit(AppCommand(CommandKind.LOAD, str(path)))
        webcam_only.commands()
        self.assertIn("Astra", webcam_only.diagnostic)
        self.assertEqual(webcam_only.mode, "2D")

    def test_errors_are_reported_not_raised(self):
        self.assertIn("No saved 3D drawing", self.run_command(CommandKind.LOAD))
        bad = self.folder / "bad.json"
        bad.write_text('{"format": "something else"}', encoding="utf-8")
        self.assertIn("not a gesture drawing", self.run_command(CommandKind.LOAD, str(bad)))
        bad.write_text("not json", encoding="utf-8")
        self.assertIn("Cannot read", self.run_command(CommandKind.LOAD, str(bad)))
        broken = {"format": "gesture-drawing", "version": 1, "mode": "3D", "strokes": [{"points": [[1, 2]]}]}
        bad.write_text(json.dumps(broken), encoding="utf-8")
        self.assertIn("Corrupted", self.run_command(CommandKind.LOAD, str(bad)))
        self.assertIn("empty", self.run_command(CommandKind.EXPORT))

    def test_latest_save_is_loaded(self):
        draw_3d(self.app.store)
        first = save_drawing(self.folder / "drawing_3D_1.json", "3D", self.app.store.snapshot()[:1])
        latest = save_drawing(self.folder / "drawing_3D_2.json", "3D", self.app.store.snapshot())
        older = latest.stat().st_mtime - 10
        os.utime(first, (older, older))
        self.run_command(CommandKind.LOAD)
        self.assertEqual(self.app.diagnostic, f"Loaded {latest.name}")
        mode, strokes = load_drawing(latest)
        self.assertEqual((mode, len(strokes)), ("3D", 3))


class Export(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.app = Coordinator(depth_available=True, drawings_dir=self.folder)
        self.app.submit(AppCommand(CommandKind.SET_MODE, "3D"))
        self.app.commands()
        draw_3d(self.app.store)

    def tearDown(self):
        self.tmp.cleanup()

    def test_export_command_writes_three_formats(self):
        self.app.submit(AppCommand(CommandKind.EXPORT))
        self.app.commands()
        written = sorted(p.suffix for p in self.folder.iterdir())
        self.assertEqual(written, [".glb", ".obj", ".ply"])
        self.assertTrue(self.app.diagnostic.startswith("Exported "))

    def test_frame_matches_the_screen(self):
        # Display is mirrored: a point at +x in the camera is on the left of the screen.
        np.testing.assert_allclose(export_frame([[100.0, 200.0, 1000.0]], "3D"), [[-0.1, -0.2, -1.0]])
        np.testing.assert_allclose(export_frame([[100.0, 200.0]], "2D"), [[-0.1, -0.2, 0.0]])

    def test_ply_and_obj_contain_every_point_and_segment(self):
        ply, obj = (self.folder / "d.ply"), (self.folder / "d.obj")
        export_drawing(self.folder / "d", "3D", self.app.store.snapshot())
        header = ply.read_text().split("end_header\n")[0]
        self.assertIn("element vertex 6", header)  # 7 points drawn, 1 erased
        self.assertIn("element edge 3", header)  # Runs of 2 + 2 + 2 points
        lines = obj.read_text().splitlines()
        self.assertEqual(sum(line.startswith("v ") for line in lines), 6)
        self.assertEqual(sum(line.startswith("l ") for line in lines), 3)
        first = next(line for line in lines if line.startswith("v ")).split()
        np.testing.assert_allclose([float(v) for v in first[4:]], [1, 0, 0])  # Red

    def test_glb_is_valid_and_closed(self):
        path = export_drawing(self.folder / "d", "3D", self.app.store.snapshot())[0]
        magic, version, total, size, json_type, bin_type, bin_length, document = read_glb(path)
        self.assertEqual((magic, version, total, json_type, bin_type), (b"glTF", 2, size, b"JSON", b"BIN\0"))
        self.assertEqual(bin_length, document["buffers"][0]["byteLength"])
        self.assertEqual(bin_length % 4, 0)
        accessors = document["accessors"]
        self.assertEqual(accessors[3]["count"] % 3, 0)
        positions, normals, colors, faces = tube_mesh("3D", self.app.store.snapshot())
        self.assertEqual(accessors[0]["count"], len(positions))
        self.assertTrue(np.isfinite(positions).all() and np.isfinite(normals).all())
        self.assertTrue(((colors >= 0) & (colors <= 1)).all())
        self.assertEqual(faces.max(), len(positions) - 1)
        # No directed edge is used twice: no duplicated or flipped triangles
        edges = {}
        for a, b, c in faces:
            for edge in ((a, b), (b, c), (c, a)):
                edges[edge] = edges.get(edge, 0) + 1
        self.assertTrue(all(count == 1 for count in edges.values()))

    def test_faces_point_outward(self):
        """Triangle winding agrees with the vertex normals (radial, outward by construction)."""
        bent = {
            "positions": np.array([[0.0, 0, 800], [30, 0, 800], [60, 10, 790], [70, 40, 780]]),
            "colors": np.full((4, 3), 255),
            "sizes": np.full(4, 3.0),
        }
        dot = {"positions": np.array([[0.0, 0, 800]]), "colors": [[255, 0, 0]], "sizes": [3.0]}
        for snapshot in ([bent], [dot]):
            positions, normals, _, faces = tube_mesh("3D", snapshot)
            a, b, c = positions[faces[:, 0]], positions[faces[:, 1]], positions[faces[:, 2]]
            winding = np.cross(b - a, c - a)
            area = np.linalg.norm(winding, axis=1) > 1e-12  # Skip degenerate triangles at sphere poles
            agree = np.einsum("ij,ij->i", winding, normals[faces].sum(axis=1)) > 0
            self.assertTrue(agree[area].all())
            np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1, atol=1e-9)

    def test_single_point_strokes_and_2d_export(self):
        snapshot = [{"positions": np.array([[10.0, 20.0, 800]]), "colors": [[0, 255, 0]], "sizes": [3.0]}]
        positions, _, _, faces = tube_mesh("3D", snapshot)
        self.assertGreater(len(faces), 0)
        flat = [{"positions": np.array([[0.0, 0], [50, 0]]), "colors": [[1, 2, 3]] * 2, "sizes": [2.0, 2.0]}]
        paths = export_drawing(self.folder / "flat", "2D", flat)
        self.assertEqual(len(paths), 3)


class Interface(unittest.TestCase):
    def test_keys_and_buttons_send_file_commands(self):
        app = Coordinator()
        sent = []
        app.submit = sent.append
        controls = Controls(app.submit)
        for key in "sle":
            controls.key(ord(key), app.get_ui_state())
        menu = build_menu(app)
        menu.draw(np.zeros((480, 640, 3), np.uint8))
        for name in ("Save", "Load", "Export"):
            next(b for b in menu.buttons if b.name == name).action(name)
        kinds = [command.kind for command in sent]
        self.assertEqual(kinds, [CommandKind.SAVE, CommandKind.LOAD, CommandKind.EXPORT] * 2)

    def test_second_row_fits_under_the_first(self):
        menu = build_menu(Coordinator())
        menu.draw(np.zeros((480, 640, 3), np.uint8))
        top = [b for b in menu.buttons if b.row == 0]
        files = [b for b in menu.buttons if b.row == 1]
        self.assertEqual([b.name for b in files], ["Save", "Load", "Export"])
        for button in files:
            self.assertTrue(0 <= button.min_x < button.max_x <= 640)
            self.assertGreater(button.min_y, max(b.max_y for b in top))
        # On screen (mirrored) Save is left of Export, so in camera pixels it is to the right
        self.assertGreater(files[0].min_x, files[2].min_x)
        for a in files:
            for b in files:
                self.assertTrue(a is b or a.max_x <= b.min_x or b.max_x <= a.min_x)


if __name__ == "__main__":
    unittest.main()


class ExportSaved(unittest.TestCase):
    """Exporting earlier saves from the command line, with no camera."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        points = np.array([[0.0, 0, 800], [30, 10, 820]])
        stroke = {"positions": points, "colors": [RED, RED], "sizes": [3, 3]}
        save_drawing(self.folder / "tree.json", "3D", [stroke])
        flat = {"positions": np.array([[10.0, 10], [50, 40]]), "colors": [BLUE, BLUE], "sizes": [4, 4]}
        save_drawing(self.folder / "sketch.json", "2D", [flat])

    def tearDown(self):
        self.tmp.cleanup()

    def test_folder_exports_every_drawing_next_to_it_including_3d(self):
        written, failures = export_saved([self.folder])
        self.assertEqual(failures, [])
        names = sorted(path.name for path in written)
        self.assertEqual(
            names, ["sketch.glb", "sketch.obj", "sketch.ply", "tree.glb", "tree.obj", "tree.ply"]
        )
        self.assertEqual(read_glb(self.folder / "tree.glb")[0], b"glTF")

    def test_formats_and_output_folder(self):
        output = self.folder / "models"
        written, failures = export_saved([self.folder / "tree.json"], output, [".glb"])
        self.assertEqual((failures, written), ([], [output / "tree.glb"]))
        self.assertFalse((self.folder / "tree.glb").exists())

    def test_bad_file_is_reported_and_others_still_exported(self):
        (self.folder / "broken.json").write_text("{not json", encoding="utf-8")
        written, failures = export_saved([self.folder], formats=[".ply"])
        self.assertEqual(sorted(p.name for p in written), ["sketch.ply", "tree.ply"])
        self.assertEqual([file.name for file, _ in failures], ["broken.json"])

    def test_command_line_runs_without_camera(self):
        from gesture_drawing.app import main

        with self.assertRaises(SystemExit) as stop:
            main(["--export", str(self.folder / "tree.json"), "--formats", "glb,obj"])
        self.assertEqual(stop.exception.code, 0)
        self.assertTrue((self.folder / "tree.glb").is_file())
        self.assertTrue((self.folder / "tree.obj").is_file())
        self.assertFalse((self.folder / "tree.ply").exists())
        with self.assertRaises(SystemExit) as stop:
            main(["--export", str(self.folder / "missing.json")])
        self.assertEqual(stop.exception.code, 1)

    def test_bad_format_is_refused(self):
        from gesture_drawing.integration.launch import parse_options

        with self.assertRaises(SystemExit):
            parse_options(["--export", "a.json", "--formats", "fbx"])
