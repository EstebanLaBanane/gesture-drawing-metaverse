# Mixed-reality 3D sketching with bare hands

Draw in the air with your hands in front of an RGB-D camera, and see the strokes in the
room on the live camera image. No headset, controller or marker is needed: an Orbbec Astra
depth camera and a PC are enough.

What makes it a mixed-reality tool rather than a drawing on top of a video:

- **Strokes live in 3D space.** Each point is placed in millimetres in the camera frame from
  the fingertip position and the depth map, so a drawing keeps its place and size in the room.
- **Real objects hide virtual strokes.** A stroke behind your hand, a chair or a person is
  hidden by it, using the measured depth. Closer than the sensor's 46 cm minimum, the hand's
  distance is estimated from its apparent size, so the hand still hides what is behind it.
- **Drawings leave the application.** A drawing can be saved, reopened and exported as a
  glTF 2.0 model (`.glb`), the standard 3D format of web, AR and VR viewers, so it can be
  placed in a virtual scene or viewed from any side in a headset. PLY and OBJ are exported too.
- **The hands are the interface.** The right hand draws; the left hand presses on-screen
  buttons and erases; two open palms move and rotate the drawing in space.

Without the Astra, the same program draws in 2D with an ordinary webcam.

## Quick start

Run `python detector.py` after `python -m pip install -r requirements.txt`.
The MediaPipe model is loaded from `models/hand_landmarker.task` (downloaded there if missing).
A packaged Windows version that needs no Python is described under
[Windows executable](#windows-executable).

## Orbbec Astra (Windows, OpenNI2)

On this PC `camera.local.json` points to the installed OpenNI2 x64 runtime.

```powershell
python detector.py --camera astra
```

Astra starts in **3D**. The default `python detector.py` tries configured Astra,
then reports the reason and falls back to a webcam in 2D if unavailable.
Force the original webcam path with `python detector.py --camera webcam`.

On another PC copy `camera.example.json` to `camera.local.json`, set `openni`
to the folder containing `OpenNI2.dll` and `OpenNI2/Drivers`, and install the
Orbbec Astra device driver. The runtime architecture must match Python.
Alternatively pass `--openni "C:/path/to/sdk/libs"`. SDK loading is optional;
there are no new Python dependencies. For separate UVC RGB use `--color-index N`
to select **Astra's** color device, never an unrelated webcam.

### Before you start in 3D: hold your hands still for 1 second

Each time you launch the app in 3D, show **both hands**, fingers visible, at **50-80 cm**
from the camera and **hold them still for about 1 second**, together or one after the
other. The app measures the real size of each hand. It needs this to estimate distance
when a hand is closer than about 46 cm, where the Astra measures nothing. If you skip
this step, close-range depth is less accurate. The 2D mode does not need it.

### Controls

| Hand | Gesture | Action |
| --- | --- | --- |
| **Right** | Index finger alone | Draw |
| **Left** | Index finger held on a button for 1 second | Press the button |
| **Left** | Index and middle fingers | Erase |
| **Both** | Open palms | Move and rotate the drawing |

**The left hand controls all interactions** (color, Size -/+, Undo, Clear, Save, Load, Export and the eraser);
the right hand only draws and cannot press buttons. Leave a button before pressing it again.

Keys: **1** = 2D, **2** = 3D, **M** = toggle mode, **F** = toggle EMA / One Euro, **Z** or Ctrl+Z = Undo,
**S** = save, **L** = load, **E** = export, **Q** or Escape = quit. Click the window
before using keys (English keyboard layout). Filter changes during rotation
appear as pending and apply when the gesture ends. Both modes retain independent
drawings and histories.

### Save, load and export

The **Save**, **Load** and **Export** buttons (second row, top right) and the S, L, E keys
work on the drawing of the current mode. Files go to `drawings/` (beside the executable in
the packaged version); the file name is shown at the bottom of the window and the full
path in the console.

- **Save** writes `drawing_<mode>_<date>_<time>.json`: every stored point with its color and
  brush size, exactly (3D points in mm in the camera frame, 2D points in pixels).
- **Load** opens the latest save of the current mode, or a given file with
  `python detector.py --load drawings/drawing_3D_....json`. A 3D drawing switches to 3D and
  needs the Astra. Loading replaces the drawing and is one Undo step.
- **Export** writes three 3D models with the same name, as seen on screen, in metres
  (y up, the drawing in front of the viewer):
  - `.glb` (glTF): each stroke as a colored tube along the displayed spline, with the brush
    thickness. Opens in Windows 3D Viewer, Blender, online glTF viewers and VR viewers.
  - `.ply`: the stored points with colors and the stroke segments (MeshLab, CloudCompare).
  - `.obj`: the stored points with colors joined by polylines (Blender, MeshLab).

  A 2D drawing is exported flat, 1 pixel = 1 mm.

Earlier saves can be exported at any time without a camera, 3D ones included:

```
python detector.py --export drawings                       # every .json in the folder
python detector.py --export drawings/drawing_3D_....json --formats glb --output models
```

The models are written next to each `.json` (or in `--output`) under the same name.

### Using the exported models in a 3D or VR scene

The `.glb` file is in metres with y up, and shows the drawing as it was seen on screen, in
front of the viewer. It can be:

- opened directly in Windows 3D Viewer or in an online glTF viewer, and turned around to see
  the strokes from every side;
- imported into Blender (File > Import > glTF 2.0), Unreal Engine, or Unity with the glTFast
  package, to place the drawing in a scene next to other models;
- loaded in a WebXR or three.js page, or a headset's glTF viewer, to walk around the drawing
  at its real size.

Each stroke is a coloured tube that follows the curve shown on screen, with the brush thickness.

The eraser removes visible points within a 20 px brush, and erasing pauses drawing.
Closing or losing one hand ends a move/rotation and keeps the result. In 3D, drawing and
erasing are skipped when the fingertip depth can be neither measured nor estimated. Only visible
3D point footprints are erased; Undo restores the entire erase action.

**Close range:** the Astra measures nothing below about 46 cm. Closer than that, the
distance of a hand is *estimated* from its apparent size, and a hand still hides the
points behind it. This relies on the 1-second calibration described above. Other objects closer than 46 cm cannot hide points.

For a camera/pipeline check without a window:

```powershell
python detector.py --camera astra --headless --frames 30
```

Capture uses 640×480 at 30 Hz, factory RGB intrinsics, hardware depth-to-color
registration and common rectification. Native OpenNI RGB-D uses device timestamps.
On Astra with separate UVC RGB, pairing is bounded to 50 ms by host receipt time;
this does **not** establish exposure synchronization or motion alignment accuracy.
The 60 FPS target is not achievable from the selected 30 Hz capture mode.

Hand tracking (`gesture_drawing/application/tracking/`): One Euro landmark smoothing,
angle-based gestures with hysteresis and four-frame confirmation, wrist-based
identity matching and handedness voting. Only fresh measurements edit geometry.
Brief dropouts retain the skeleton and unfinished stroke; loss ends transforms.
Details: [docs/HAND_TRACKING.md](docs/HAND_TRACKING.md).

Pinch or fist lifts the pen.
2D strokes use a 3 px minimum step and display-only Chaikin smoothing. 3D strokes are
displayed as Catmull-Rom splines through the stored points, which are not modified.
`z` undoes a whole action, `q` exits. Extension UI uses the shared command contract.

## Windows executable

```powershell
pip install -r requirements-dev.txt
python tools/build_exe.py            # optional: --openni "C:/path/to/OpenNI2/libs"
```

This produces `dist/GestureDrawing/` and `dist/GestureDrawing.zip` (~165 MB). Unzip it
anywhere and start `GestureDrawing.exe`: no Python is needed. The build bundles the model,
the OpenNI2 runtime (from `--openni` or `camera.local.json`) and a `camera.local.json` with
this PC's Astra `color_index`. The **Orbbec Astra USB driver must still be installed** on
the target PC; without it the executable uses the webcam in 2D. Docker is not used: a
container on Windows cannot easily reach USB cameras or open the OpenCV window.

## Project layout

```
detector.py                      entry point (calls gesture_drawing.app.main)
gesture_drawing/
  app.py                         per-frame loop: capture, tracking, coordinator, display
  contracts.py                   AppCommand / UiState / Calibration shared by all layers
  paths.py                       file locations, from source and in the executable
  integration/                   cameras: Astra OpenNI2, UVC color, RGB-D adapter, launch options
  application/
    coordinator.py               owns every edit: drawing, erasing, commands, transforms
    tracking/                    MediaPipe tracker, gestures, One Euro filter, hand depth
    transform/                   two-palm pose, rigid transform session, pose filters
  data/                          drawing_store.py (points, strokes, undo history),
                                 drawing_file.py (save/load), model_export.py (GLB/PLY/OBJ)
  presentation/                  renderer, stroke splines, visible-point selection
    ui/                          on-screen buttons (menu.py) and keyboard (controls.py)
models/hand_landmarker.task      MediaPipe model
tests/                           unittest suite (synthetic hands, no camera needed)
tools/                           webcam tracking demo, render benchmark, executable build
docs/                            implementation notes, hand tracking, design specifications
```

## Tests and tools

```powershell
python -m unittest discover -s tests -v
python tools/hand_tracking_demo.py      # webcam: [f] smoothing on/off, [s] raw skeleton
python tools/benchmark_render.py        # synthetic render timing
```

Code style: 4 spaces, double quotes, 110 columns, English comments. `pyproject.toml`
configures black and ruff (`pip install -r requirements-dev.txt`, then `black .` and `ruff check .`).

See [implementation notes](docs/IMPLEMENTATION_NOTES.md) for RGB-D integration and limits.
