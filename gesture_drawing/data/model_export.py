"""Export a drawing as a 3D model: PLY and OBJ (exact points) or glTF binary (smooth tubes).

All formats use the same frame, chosen so that a viewer shows the drawing as it was seen on
screen: metres, x to the right, y up, the drawing in front of the viewer along -z. The
on-screen image is a mirror (the frame is flipped for display), so x is flipped too.
2D drawings are flat (z = 0) with 1 pixel = 1 mm.

  * PLY: the stored points with their colors, and stroke segments as edges (MeshLab,
    CloudCompare, Blender).
  * OBJ: the stored points (with vertex colors) joined by polylines (Blender, MeshLab).
  * GLB: each stroke as a colored tube along the same Catmull-Rom spline as the 3D display,
    with the brush thickness; opens in any glTF viewer (Windows 3D Viewer, Blender,
    three.js, VR viewers).
"""
import json
import struct
from pathlib import Path

import numpy as np

from gesture_drawing.contracts import DEFAULT_BRUSH_SIZE
# Same curve as the on-screen 3D strokes, so the model matches what was drawn.
from gesture_drawing.presentation.stroke_geometry import catmull_rom

# On screen a 3D disk has radius 1800 / z px (size 3); with the Astra focal length
# (~570 px) that is about 1800 / 570 = 3.2 mm whatever the depth.
TUBE_RADIUS_MM = 1800 / 570 / DEFAULT_BRUSH_SIZE  # Per unit of brush size
TUBE_SIDES = 8
CURVE_STEP_MM = 3  # Approximate length of the straight pieces of a tube
MAX_PIECES = 24


def export_frame(positions, mode):
    """Stored positions (mm or px) -> export frame (m), as seen on screen."""
    positions = np.asarray(positions, float)
    if mode == "2D":
        positions = np.column_stack([positions, np.zeros(len(positions))])
    return positions * np.array([-1.0, -1.0, -1.0]) / 1000


def _checked(strokes):
    strokes = [stroke for stroke in strokes if len(stroke["positions"])]
    if not strokes:
        raise ValueError("Nothing to export: the drawing is empty")
    return strokes


# ----- PLY and OBJ: exact stored points -----
def export_ply(path, mode, strokes):
    strokes = _checked(strokes)
    vertices, colors, edges, offset = [], [], [], 0
    for stroke in strokes:
        count = len(stroke["positions"])
        vertices.append(export_frame(stroke["positions"], mode))
        colors.append(np.asarray(stroke["colors"], int))
        edges += [(offset + i, offset + i + 1) for i in range(count - 1)]
        offset += count
    vertices, colors = np.vstack(vertices), np.vstack(colors)
    lines = [
        "ply",
        "format ascii 1.0",
        f"comment gesture drawing ({mode}), metres, y up",
        f"element vertex {len(vertices)}",
        "property float x",
        "property float y",
        "property float z",
        "property uchar red",
        "property uchar green",
        "property uchar blue",
        f"element edge {len(edges)}",
        "property int vertex1",
        "property int vertex2",
        "end_header",
    ]
    lines += [f"{x:.6f} {y:.6f} {z:.6f} {r} {g} {b}" for (x, y, z), (r, g, b) in zip(vertices, colors)]
    lines += [f"{a} {b}" for a, b in edges]
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


def export_obj(path, mode, strokes):
    strokes = _checked(strokes)
    lines = [f"# gesture drawing ({mode}), metres, y up; vertex colors after x y z"]
    elements, offset = [], 1  # OBJ indices start at 1
    for stroke in strokes:
        count = len(stroke["positions"])
        rgb = np.asarray(stroke["colors"], float) / 255
        for (x, y, z), (r, g, b) in zip(export_frame(stroke["positions"], mode), rgb):
            lines.append(f"v {x:.6f} {y:.6f} {z:.6f} {r:.4f} {g:.4f} {b:.4f}")
        indices = " ".join(str(offset + i) for i in range(count))
        elements.append(f"l {indices}" if count > 1 else f"p {indices}")
        offset += count
    path.write_text("\n".join(lines + elements) + "\n", encoding="ascii")
    return path


# ----- glTF binary: tubes -----
def _smooth(positions, mode):
    """Dense curve (mm) through the stored points, and for each sample its source index."""
    if len(positions) < 2:
        return positions, np.zeros(len(positions))
    if mode == "2D":  # Straight segments, densified so tube radii interpolate smoothly
        pieces = np.ones(len(positions) - 1, int)
        curve = positions
    else:
        lengths = np.linalg.norm(np.diff(positions, axis=0), axis=1)
        pieces = np.clip(np.ceil(lengths / CURVE_STEP_MM), 1, MAX_PIECES).astype(int)
        curve = catmull_rom(positions, pieces)
    # Fractional index of each sample along the stored points (for colors and sizes)
    param = np.concatenate([i + np.arange(n) / n for i, n in enumerate(pieces)] + [[len(positions) - 1]])
    return curve, param


def _ring_frames(points):
    """Unit tangent and two normals per point, rotated along the curve (parallel transport)."""
    tangents = np.gradient(points, axis=0)
    tangents /= np.maximum(np.linalg.norm(tangents, axis=1, keepdims=True), 1e-12)
    helper = np.array([0.0, 0.0, 1.0]) if abs(tangents[0, 2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    normal = np.cross(tangents[0], helper)
    normal /= np.linalg.norm(normal)
    normals = []
    for tangent in tangents:
        normal = normal - tangent * normal.dot(tangent)  # Remove the part along the new tangent
        if np.linalg.norm(normal) < 1e-9:  # Tangent turned onto the previous normal: restart
            axis = helper if abs(tangent.dot(helper)) < 0.9 else np.array([0.0, 1.0, 0.0])
            normal = np.cross(tangent, axis)
        normal /= np.linalg.norm(normal)
        normals.append(normal)
    normals = np.array(normals)
    return tangents, normals, np.cross(tangents, normals)


def _sphere(center, radius, color):
    """Small UV sphere for a stroke made of a single point."""
    rings, sides = 6, TUBE_SIDES
    theta = np.linspace(0, np.pi, rings + 1)[:, None]
    phi = np.linspace(0, 2 * np.pi, sides, endpoint=False)[None, :]
    normals = np.stack(
        [np.sin(theta) * np.cos(phi), np.cos(theta) * np.ones_like(phi), np.sin(theta) * np.sin(phi)], -1
    ).reshape(-1, 3)
    faces = []
    for r in range(rings):
        for s in range(sides):
            a, b = r * sides + s, r * sides + (s + 1) % sides
            faces += [(a, b, a + sides), (b, b + sides, a + sides)]  # Counter-clockwise from outside
    return center + radius * normals, normals, np.tile(color, (len(normals), 1)), np.array(faces)


def _tube(points, radii, colors):
    """Closed tube (with flat end caps) through `points`."""
    tangents, normals, binormals = _ring_frames(points)
    angles = np.linspace(0, 2 * np.pi, TUBE_SIDES, endpoint=False)
    cos, sin = np.cos(angles)[None, :, None], np.sin(angles)[None, :, None]
    directions = cos * normals[:, None] + sin * binormals[:, None]
    ring_vertices = (points[:, None] + radii[:, None, None] * directions).reshape(-1, 3)
    ring_normals = directions.reshape(-1, 3)
    ring_colors = np.repeat(colors, TUBE_SIDES, axis=0)
    faces = []
    for k in range(len(points) - 1):
        for s in range(TUBE_SIDES):
            a, b = k * TUBE_SIDES + s, k * TUBE_SIDES + (s + 1) % TUBE_SIDES
            faces += [(a, b, a + TUBE_SIDES), (b, b + TUBE_SIDES, a + TUBE_SIDES)]
    vertices, vertex_normals, vertex_colors = [ring_vertices], [ring_normals], [ring_colors]
    count = len(ring_vertices)
    for end, sign in ((0, -1.0), (len(points) - 1, 1.0)):  # Caps: a fan around the end point
        ring = end * TUBE_SIDES + np.arange(TUBE_SIDES)
        cap = count + np.arange(TUBE_SIDES + 1)
        vertices.append(np.vstack([points[end], ring_vertices[ring]]))
        vertex_normals.append(np.tile(sign * tangents[end], (TUBE_SIDES + 1, 1)))
        vertex_colors.append(np.tile(colors[end], (TUBE_SIDES + 1, 1)))
        for s in range(TUBE_SIDES):
            a, b = cap[1 + s], cap[1 + (s + 1) % TUBE_SIDES]
            faces.append((cap[0], b, a) if sign < 0 else (cap[0], a, b))
        count += TUBE_SIDES + 1
    return np.vstack(vertices), np.vstack(vertex_normals), np.vstack(vertex_colors), np.array(faces)


def _linear(srgb):
    """sRGB 0-255 -> linear 0-1, as glTF vertex colors require."""
    c = np.asarray(srgb, float) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def tube_mesh(mode, strokes):
    """(positions, normals, linear colors, triangles) of the whole drawing, in the export frame."""
    flip = np.array([-1.0, -1.0, -1.0])  # Export frame, see export_frame (mm kept until the end)
    parts, offset = [], 0
    for stroke in _checked(strokes):
        stored = np.asarray(stroke["positions"], float)
        if mode == "2D":
            stored = np.column_stack([stored, np.zeros(len(stored))])
        curve, param = _smooth(stored, mode)
        index = np.arange(len(stored))
        sizes = np.interp(param, index, np.asarray(stroke["sizes"], float))
        colors = np.column_stack([np.interp(param, index, c) for c in _linear(stroke["colors"]).T])
        radii = sizes * (TUBE_RADIUS_MM if mode == "3D" else 1.0)
        if len(curve) < 2:
            vertices, normals, vertex_colors, faces = _sphere(curve[0], radii[0], colors[0])
        else:
            vertices, normals, vertex_colors, faces = _tube(curve, radii, colors)
        parts.append((vertices * flip / 1000, normals * flip, vertex_colors, faces + offset))
        offset += len(vertices)
    positions, normals, colors, faces = (np.vstack([part[i] for part in parts]) for i in range(4))
    # Flipping x, y and z is a mirror: reverse the triangle order so faces still point outward
    return positions, normals, colors, faces[:, ::-1]


def export_glb(path, mode, strokes):
    positions, normals, colors, faces = tube_mesh(mode, strokes)
    arrays = [
        positions.astype(np.float32),
        normals.astype(np.float32),
        colors.astype(np.float32),
        faces.astype(np.uint32).reshape(-1),
    ]
    binary, views = b"", []
    for array in arrays:
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": array.nbytes})
        binary += array.tobytes()  # Every array is 4-byte aligned (float32 / uint32)
    vec3 = {"componentType": 5126, "type": "VEC3", "count": len(positions)}
    document = {
        "asset": {"version": "2.0", "generator": "gesture_drawing"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": f"drawing {mode}"}],
        "meshes": [
            {
                "primitives": [
                    {"attributes": {"POSITION": 0, "NORMAL": 1, "COLOR_0": 2}, "indices": 3, "material": 0}
                ]
            }
        ],
        "materials": [
            {
                "pbrMetallicRoughness": {
                    "baseColorFactor": [1, 1, 1, 1],
                    "metallicFactor": 0,
                    "roughnessFactor": 0.7,
                }
            }
        ],
        "accessors": [
            dict(vec3, bufferView=0, min=positions.min(0).tolist(), max=positions.max(0).tolist()),
            dict(vec3, bufferView=1),
            dict(vec3, bufferView=2),
            {"bufferView": 3, "componentType": 5125, "type": "SCALAR", "count": faces.size},
        ],
        "bufferViews": [dict(view, target=34962) for view in views[:3]] + [dict(views[3], target=34963)],
        "buffers": [{"byteLength": len(binary)}],
    }
    header = json.dumps(document, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)  # Chunks are 4-byte aligned; JSON is padded with spaces
    binary += b"\0" * (-len(binary) % 4)
    total = 12 + 8 + len(header) + 8 + len(binary)
    with open(path, "wb") as file:
        file.write(struct.pack("<4sII", b"glTF", 2, total))
        file.write(struct.pack("<I4s", len(header), b"JSON") + header)
        file.write(struct.pack("<I4s", len(binary), b"BIN\0") + binary)
    return path


EXPORTERS = {".glb": export_glb, ".ply": export_ply, ".obj": export_obj}


def export_drawing(base_path, mode, strokes, formats=EXPORTERS):
    """Write base_path.glb, .ply and .obj (or only `formats`); returns the written paths."""
    base_path = Path(base_path)
    return [EXPORTERS[suffix](base_path.with_suffix(suffix), mode, strokes) for suffix in formats]


def saved_drawings(sources):
    """The .json files named in `sources`; a folder stands for every .json directly inside it."""
    files = []
    for source in map(Path, sources):
        files.extend(sorted(source.glob("*.json")) if source.is_dir() else [source])
    return files


def export_saved(sources, output=None, formats=EXPORTERS):
    """Export previously saved drawings without a camera.

    Each drawing is written next to its .json (or into `output`) under the same name.
    Returns (written paths, [(file, error message)]); a bad file does not stop the others.
    """
    from .drawing_file import load_drawing

    unknown = [suffix for suffix in formats if suffix not in EXPORTERS]
    if unknown:
        raise ValueError(f"Unknown export format: {', '.join(unknown)}")
    written, failures = [], []
    for file in saved_drawings(sources):
        try:
            mode, strokes = load_drawing(file)
            folder = Path(output) if output is not None else file.parent
            folder.mkdir(parents=True, exist_ok=True)
            written += export_drawing(folder / file.stem, mode, strokes, formats)
        except (ValueError, OSError) as error:
            failures.append((file, str(error)))
    return written, failures
