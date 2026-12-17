"""Point storage with stable IDs and an unlimited Undo history, one store per mode."""
import numpy as np

from gesture_drawing.contracts import DEFAULT_BRUSH_SIZE


class DrawingStore:
    """Points as id -> (position, color); strokes keep the order in which they were drawn.

    An action (a stroke, an erase gesture or a transform) becomes one history entry
    when it is finished, so Undo always removes a whole action.
    """

    def __init__(self, dimensions, min_step=0):
        self.dimensions = dimensions
        self.min_step = min_step  # Minimum distance between consecutive stroke points
        self.strokes = []  # Lists of point IDs
        self.records = {}
        self.sizes = {}  # Point id -> brush size; kept apart so records stay (position, color)
        self.next_id = 0
        self.history = []
        self.pending = None  # ("add", [ids]) or ("delete", {id: record}) being built
        self.stroke_samples = set()

    def arrays(self):
        """(ids, positions (N, dimensions), colors (N, 3) uint8)."""
        ids = tuple(self.records)
        positions = np.array([self.records[i][0] for i in ids], dtype=float).reshape(-1, self.dimensions)
        colors = np.array([self.records[i][1] for i in ids], dtype=np.uint8).reshape(-1, 3)
        return ids, positions, colors

    def sizes_for(self, ids):
        return np.array([self.sizes.get(i, DEFAULT_BRUSH_SIZE) for i in ids], dtype=float)

    def finish(self):
        """Close the pending action and add it to the history if it changed anything."""
        if self.pending and self.pending[1]:
            self.history.append(self.pending)
        self.pending = None
        self.stroke_samples.clear()

    def add(self, position, color, size=DEFAULT_BRUSH_SIZE):
        if self.pending is None or self.pending[0] != "add":
            self.finish()
            self.pending = ("add", [])
            self.strokes.append(self.pending[1])
        stroke = self.pending[1]
        if stroke and np.linalg.norm(self.records[stroke[-1]][0] - position) < self.min_step:
            return  # Ignore jitter smaller than the minimum step
        key = tuple(position)  # Constant-time duplicate rejection within a stroke
        if key in self.stroke_samples:
            return
        self.stroke_samples.add(key)
        point_id = self.next_id
        self.next_id += 1
        self.records[point_id] = (np.array(position, dtype=float), tuple(color))
        self.sizes[point_id] = size
        stroke.append(point_id)

    def stroke_paths(self, ids):
        """Strokes as indices into `ids`, split at deleted points so erased gaps stay open."""
        index = {point_id: i for i, point_id in enumerate(ids)}
        paths = []
        for stroke in self.strokes:
            run = []
            for point_id in stroke:
                if point_id in index:
                    run.append(index[point_id])
                    continue
                if run:
                    paths.append(run)
                run = []
            if run:
                paths.append(run)
        return paths

    def snapshot(self):
        """Visible strokes as dicts of positions (N, dimensions), colors (N, 3) and sizes (N,).

        Erased points split a stroke, exactly as on screen.
        """
        ids, positions, colors = self.arrays()
        sizes = self.sizes_for(ids)
        return [
            {"positions": positions[run], "colors": colors[run], "sizes": sizes[run]}
            for run in self.stroke_paths(ids)
        ]

    def replace(self, strokes):
        """Replace the whole drawing by `strokes` (snapshot format), as one Undo action."""
        self.finish()
        previous = (self.records, self.strokes, self.sizes)
        self.records, self.strokes, self.sizes = {}, [], {}
        for stroke in strokes:
            ids = []
            for position, color, size in zip(stroke["positions"], stroke["colors"], stroke["sizes"]):
                point_id = self.next_id
                self.next_id += 1
                self.records[point_id] = (np.array(position, dtype=float), tuple(int(c) for c in color))
                self.sizes[point_id] = float(size)
                ids.append(point_id)
            if ids:
                self.strokes.append(ids)
        self.history.append(("replace", previous))

    def delete(self, ids):
        if self.pending is None or self.pending[0] != "delete":
            self.finish()
            self.pending = ("delete", {})
        for point_id in ids:
            if point_id in self.records:
                self.pending[1][point_id] = self.records.pop(point_id)

    def transform(self, ids, positions, matrix):
        """Commit transformed positions; `matrix` is the homogeneous rigid transform."""
        self.finish()
        for point_id, position in zip(ids, positions):
            self.records[point_id] = (position.copy(), self.records[point_id][1])
        if not np.allclose(matrix, np.eye(self.dimensions + 1), atol=1e-10):
            self.history.append(("transform", (ids, matrix.copy())))

    def undo(self):
        self.finish()
        if not self.history:
            return
        kind, payload = self.history.pop()
        if kind == "add":
            for point_id in payload:
                self.records.pop(point_id, None)
            self.strokes = [stroke for stroke in self.strokes if stroke is not payload]
        elif kind == "replace":
            self.records, self.strokes, self.sizes = payload
        elif kind == "delete":
            self.records.update(payload)
            self.records = dict(sorted(self.records.items()))
        else:  # Apply the inverse rigid transform: p = R^T (p' - b)
            ids, matrix = payload
            rotation, offset = matrix[:-1, :-1], matrix[:-1, -1]
            for point_id in ids:
                position, color = self.records[point_id]
                self.records[point_id] = ((position - offset) @ rotation, color)
