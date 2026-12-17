# Implementation notes

## 2026-12-17: export saved drawings without a camera

Goal: turn earlier saves into 3D models at any time. Before, a 3D save could only be exported
after reopening it in a live Astra session, since Load refuses 3D without depth.

- `python detector.py --export FILE_OR_FOLDER [...]` loads each `.json` (a folder stands for
  every `.json` directly inside it), writes the models next to it under the same name and
  exits; no camera, OpenNI or MediaPipe model is opened.
- `--formats glb,ply,obj` (default all three) and `--output FOLDER` choose what is written and where.
- `data/model_export.py`: `saved_drawings()` and `export_saved()`; `export_drawing()` takes
  the list of formats. A bad file is reported and skipped, and the exit code is 1 if any file
  failed or nothing was found.

Verification: 102 tests OK (`ExportSaved` in `tests/test_save_export.py`: folder export of a
2D and a 3D drawing, formats and output folder, a corrupt file among good ones, the command
line exit codes, an unknown format). A 200-point 3D spiral saved to JSON was exported from the
command line to GLB.

## 2026-12-17: save, load and 3D model export

Goal: keep drawings between sessions and open them in other 3D tools (project theme: AR/VR).

- `contracts.py`: commands `SAVE`, `LOAD`, `EXPORT` (payload: a path, or None for the default).
  The Coordinator handles them like the other commands; errors appear as diagnostics and in the console.
- `data/drawing_store.py`: `snapshot()` returns the visible strokes (split at erased points,
  as on screen); `replace(strokes)` swaps the whole drawing as one Undo action (`"replace"`
  history entry holding the previous records, strokes and sizes).
- `data/drawing_file.py` (new): JSON format v1 (mode, units, strokes with points, colors,
  sizes), validated on load; `latest_save()` picks the newest file of a mode.
- `data/model_export.py` (new): GLB (tubes along the display's Catmull-Rom spline, 8 sides,
  radius from the brush size: 3.2 mm at size 3, as on screen with the Astra focal length;
  vertex normals; sRGB colors converted to linear), PLY (points + edges), OBJ (points with
  colors + polylines). Export frame: metres, as seen on screen (x and y flipped, z towards -z),
  so triangle order is reversed to keep faces outward. It imports `catmull_rom` from
  `presentation/stroke_geometry.py` so the model has the displayed shape.
- UI: second button row (Save, Load, Export) at the top right; keys S, L, E; `--load FILE`.
  The status line and messages moved to the bottom of the window and the depth gauge starts
  below the buttons: both overlapped the buttons (the status line already did before).
- `paths.DRAWINGS_DIR` = `drawings/` beside the program; ignored by git.

Verification: 97 tests OK (`tests/test_save_export.py`: round trip, Undo of Load, mode switch,
corrupt files, PLY/OBJ counts, GLB structure, face orientation). The Khronos glTF validator
reports 0 errors and 0 warnings on 3D and 2D exports; trimesh reads the GLB (positive volume,
consistent winding), the PLY and the OBJ. Headless runs: `--load` of a 2D drawing works; a 3D
drawing with the webcam is refused with a message. NOT RUN: the Astra was disconnected, so
Save/Load/Export were not tried in a live 3D session; the GLB was not opened in a viewer by eye.

## 2026-12-17: Windows executable

Containers were rejected: on Windows Docker runs in a WSL2 VM, where USB cameras need usbipd
and a UVC-enabled kernel, and the OpenCV window needs WSLg/X. PyInstaller (`--onedir`) is used.

- `gesture_drawing/paths.py` (new): `RESOURCE_DIR` is `sys._MEIPASS` in the build, the repository
  otherwise; `APP_DIR` is the executable's folder. `MODEL_PATH`, `CAMERA_CONFIG`, `BUNDLED_OPENNI`.
  `tracker.py` and `launch.py` use it instead of `Path(__file__).parents[n]`, which breaks once packaged.
- `launch.openni_directory()`: `--openni`, else `openni` from the config resolved relative to the
  config file, else `openni/` beside the executable, else the OPENNI2_REDIST variables.
- `app.main()`: in the executable, an error waits for Enter so a double-clicked console stays readable.
- `tools/build_exe.py`: runs PyInstaller (`--collect-all mediapipe`, model as data), copies the
  OpenNI2 runtime and writes `camera.local.json` (color index only), README.txt and the zip.
  It puts conda's `Library/bin` on PATH: otherwise `ffi.dll` is missing and the .exe fails at
  startup with "DLL load failed while importing _ctypes" (observed with the miniconda-based venv).
- `tests/test_packaging.py`: source and simulated frozen layouts, OpenNI folder precedence.

Verification: 83 tests OK. Executable, started from another folder: `--help`; `--camera astra
--headless --frames 20` in 3D with the bundled OpenNI2; `--camera webcam` in 2D; the zip
unpacked to another folder also runs in 3D. Not verified: a PC without Python or with another
Windows version, and the Astra driver installation on another PC.

## 2026-12-17: code cleanup and single package layout

Goal: one uniform organisation and style. Behaviour is unchanged; the 78 tests pass.
Earlier sections below keep the old paths; use this table to find the files.

| Old path | New path |
|---|---|
| `extensions/` | `gesture_drawing/` |
| `extensions/application/hand_depth.py` | `gesture_drawing/application/tracking/hand_depth.py` |
| `extensions/application/transform/filters.py` | `gesture_drawing/application/transform/pose_filter.py` |
| `extensions/application/visible_selection.py`, `extensions/stroke_geometry.py` | `gesture_drawing/presentation/` |
| `hand_robustness/tracker.py`, `gestures.py` | `gesture_drawing/application/tracking/` |
| `hand_robustness/filters.py` | `gesture_drawing/application/tracking/one_euro.py` |
| `hand_robustness/strokes.py` (`chaikin`) | `gesture_drawing/presentation/stroke_geometry.py` |
| `hand_robustness/demo.py` | `tools/hand_tracking_demo.py` |
| `hand_robustness/synth.py` | `tests/synthetic_hands.py` |
| `hand_robustness/test_synthetic.py`, `test_tracking.py` | `tests/test_hand_tracking.py` (unittest) |
| `hand_robustness/EXPLAINER.md` | `docs/HAND_TRACKING.md` |
| `tests/benchmark_extensions.py` | `tools/benchmark_render.py` |
| `Interactible.py` | `Button` in `gesture_drawing/presentation/ui/menu.py` |
| main loop in `detector.py` | `gesture_drawing/app.py` (`detector.py` only calls `main()`) |
| `hand_landmarker.task` | `models/hand_landmarker.task` |
| `IMPLEMENTATION_NOTES.md`, design folder | `docs/`, `docs/design/` |

Removed as unused: `Hand.py` (replaced by the tracker earlier), `palm_gesture.py` (`GestureState`,
`is_open_palm`; open palms come from the tracker), `StrokeBuilder`, `gesture_recognizer.task`
(only used by the already deleted `recognizer.py`), `tests/benchmark_results.json`, the mouse
callback and the unused `Controls.layout`/pointer code, and the `preconfirmed` argument of
`Coordinator.step`.

Style: 4 spaces, double quotes, one statement per line, module docstrings, named constants
instead of magic numbers, English comments, 110 columns (`pyproject.toml` for black/ruff,
`requirements-dev.txt`). black/ruff could not be installed here (no PyPI access), so the
formatting was done by hand and has not been checked by these tools.

Verification: `python -m unittest discover -s tests` (78 tests OK), `tools/benchmark_render.py`
runs, headless webcam run of the full loop (15 frames OK). Headless Astra run (20 frames, 3D):
OK once the camera was reconnected.

## 2026-12-16: close-range hand depth

Problem reported on the real Astra: 3D points reappeared in front of a close hand and
were hidden with nothing in front. Causes: (1) no depth below ~46 cm (observed minimum
458-462 mm) and the renderer treats missing depth as "nothing there"; (2) fingertip depth
came from one pixel, which could be the background.

- New extensions/application/hand_depth.py: windowed sampling, outlier rejection against
  the hand shape, and an estimate from apparent size (MediaPipe *world* landmarks, focal
  length) when the sensor is blind. Sensor measurements calibrate the real hand size.
  It also fills missing depth pixels under a hand, for occlusion and the 3D eraser.
- tracker.py: HandState.world exposes the hand shape in metres. detector.py: one shared
  geometry per frame; the raw sensor frame still feeds the depth gauge. 2D is unchanged.
- **Deviation from the specification:** invalid hand depth used to skip drawing; it is now
  estimated when a hand shape is available. MediaPipe's relative image Z is still not used.
- `Coordinator.sizes`, lost in merge 8c4cf91, is restored (its absence crashed every frame).

Verified: synthetic tests (tests/test_hand_depth.py) and a headless run on the real Astra.
NOT RUN: accuracy with a real hand. Cost: about 9 ms per frame with two blind hands.

Same day, two more fixes:
- The left hand was drawing with the Astra. The tracker's Left/Right convention is correct
  for an unmirrored image, so the Astra image is mirrored: labels are no longer swapped
  for this source. The image is not flipped, so the display is as before. Set "mirrored": false in camera.local.json for a unit that is not.
- Size +/- had no effect in 3D since the same merge. `disk_radii` in contracts.py now gives
  the displayed radius to both the renderer and the 3D eraser (which used another range).

Hand roles, at the user's request: the right hand only draws; the left hand presses the
buttons and erases, in 2D and 3D. Erasing has priority over drawing. The right hand still
cannot draw over the buttons. Tests: tests/test_hand_roles.py.

User procedure in 3D: at every launch, hold each hand still for about 1 second at
50-80 cm. HandDepth then learns its real size (one value per Left/Right, not saved to
disk). Without it, the size of MediaPipe's model hand is assumed.

All remaining Russian code comments were translated into English at the user's request
(AST comparison: executable code unchanged). Outdated statements were corrected.
The specification documents now require English comments instead of Russian ones.

3D strokes are now displayed as curves instead of separate disks. New file
extensions/stroke_geometry.py computes a centripetal Catmull-Rom spline per stroke, in mm,
then projects it with interpolated depth for occlusion. Points closer than 4 px on screen
are merged for display only. Storage, Undo and transforms are unchanged. The 3D eraser uses
the same drawing, so it also works between two points; it removes the stored points nearest
to the touched part, then the curve stops at the neighbouring points. 2D is unchanged
(already a smoothed curve). Tests: tests/test_stroke_splines.py.

## 2026-12-14: Orbbec Astra launch and usable controls

This section supersedes the earlier statements that the physical camera adapter,
mode/filter controls and visible 3D eraser are pending. The user identified the
camera as **Orbbec Astra**, replacing the older specification's Gemini assumption.
The existing hand_robustness integration and its gesture thresholds are retained.

### Existing-file changes and compatibility

| File / function | Previous behavior → change and reason | IDs / verification |
| --- | --- | --- |
| detector.py / imports, main_loop, __main__ | Webcam-only CLI and inaccessible command queue → optional SDK source selected by CLI; same main loop, additive initial mode and bounded/headless checks. Webcam injection/API defaults retained. | OM-01/03/05, RG-07; real Astra + webcam headless PASS; synthetic mode-switch test PASS |
| detector.py / frame update | No working UI → command-only display panel, mouse/dwell/keys; consume commands before edits to prevent old-mode coordinates reaching new store. Existing rectangles/callbacks and one mirror retained. | UI-01, FIL-01/02, RG-05/06; synthetic command/dwell/mode tests PASS; interactive GUI NOT RUN |
| detector.py / 3D erase hook | 3D erase unavailable → read-only visible ID selection using current depth, then coordinator deletion; skip command/commit frames and invalid fingertip depth. | AH-04, SV-05, RG-06; selection/occlusion/grouped Undo PASS |
| coordinator.py / erase_visible, step | Erase branch only diagnosed missing implementation → additive core deletion method; no deletion without supplied visible IDs; existing stores/history unchanged. | AH-04, UI-01; synthetic PASS |
| README.md | Webcam-only launch guide → Astra setup, controls, fallback, headless check and pairing limitations. | ARC-01; reviewed |
| .gitignore | No machine configuration exclusion → ignore camera.local.json so local SDK paths stay local. | ARC-01; reviewed |
| IMPLEMENTATION_NOTES.md | Earlier incomplete status → current change/evidence/limitations record. | ARC-01 |

New files: integration/astra_openni.py (ctypes bindings and capture),
integration/uvc_color.py (continuously drained UVC RGB), integration/launch.py
(CLI/source construction), presentation/ui/controls.py (read-only state and
commands), application/visible_selection.py (brush selection), all under extensions;
tests/test_astra_launch.py, camera.example.json, start_3d.cmd.
No added pip dependency, model changes, second application loop, framework change,
store rewrite, or changes to Hand.py / Interactible.py / recognizer.py.

### Camera evidence and limits

- Windows reports depth USB VID_2BC5/PID_060F and UVC RGB VID_2BC5/PID_050F.
- OpenNI2 x64 runtime found in the Lab2 OpenNI SDK; camera.local.json on this PC
  points to its sdk/libs directory. Use the example config or --openni elsewhere.
- Bindings use the **installed** OniCAPI.h, OniCTypes.h, OniCEnums.h,
  OniCProperties.h and OniVersion.h. API version 2003; sensor depth=3/color=2;
  factory OBCameraParams property 14, size 120 bytes.
- Depth-to-color registration enabled successfully. This device exposes depth
  through OpenNI2 and RGB through UVC. The installed AstraProD2C.cpp example uses
  that same hardware registration + separate UVC scheme.
- RGB intrinsics read from device at 640x480: fx=fy=546.1758423,
  cx=327.1224976, cy=238.1629791. Both images use the same RGB undistortion maps;
  nearest-neighbor sampling for depth preserves invalid samples.
- Observed real frame: RGB (480,640,3), depth (480,640) float32 mm,
  valid-depth fraction 0.6713, range 458..4247 mm. These are scene observations,
  not guaranteed sensor accuracy/range.
- Native OpenNI RGB-D pairing requires timestamps within 16667 microseconds.
  Separate UVC pairing requires fresh frames and host receipt skew <=50 ms.
  UVC exposure synchronization and dynamic registration accuracy **NOT VERIFIED**;
  host timestamps cannot establish either. Physical alignment must still be checked
  with asymmetric targets and moving hands. No relative MediaPipe Z used as mm.
- Selected streams are 640x480@30, so the requested >=60 FPS capture target is
  **NOT MET**. No firmware upgrades or device configuration files were modified.

References: [Orbbec OpenNI SDK](https://github.com/orbbec/OpenNI_SDK),
[OpenCV Astra/OpenNI guide](https://opencv.org/working-with-orbbec-astra-3d-cameras-using-opencv/).

### Verification actually run

- `python -m unittest discover -s tests -v`: **PASS**, 22 tests. Initial sandbox
  run hit Windows permission errors cleaning two temporary directories; rerun
  outside sandbox passed. Added buffer stride/ownership/units/BGR, missing SDK,
  explicit failure/auto fallback, dwell re-arm, actual-loop independent modes,
  camera release, visible eraser and full 3-axis wheel rotation/Undo checks.
- Both hand_robustness synthetic scripts: **PASS**. Filter noise check 1.99px
  raw → 0.70px filtered; synthetic moving mean tracking error 7.1px; these are
  tracking diagnostics, not physical angular jitter or end-to-end latency.
- Real `--camera astra --headless --frames 12`: **PASS**, 3D, 12 frames, 2.360s.
- Real `--camera astra --headless --frames 120`: **PASS**, 3D, 120 frames, 9.392s.
- Real `--camera webcam --headless --frames 12`: **PASS**, 2D, 12 frames, 5.452s.
  These elapsed times include initialization and omit display; no 10k-point load
  or hands-on acceptance sequence was supplied. They are smoke checks, not the
  specified warmed-up 30-second FPS/p95 benchmark.
- Interactive mouse/keyboard/window tests and live draw/rotate/erase sequence:
  **NOT RUN**. Camera was released after each headless check.

Acceptance status below refers to the available automated evidence only; PASS
does not claim physical/UI end-to-end verification. NOT RUN includes partial
coverage when the full condition has not been exercised.

| IDs | Result | Scope / outstanding work |
| --- | --- | --- |
| TR-01, TR-02, TR-03, TR-04, TR-06, TR-07, TR-10 | PASS | Synthetic activation/rotation/translation/commit/loss/rigid matrix checks; live gestures pending |
| TR-05, TR-08, TR-09 | NOT RUN | Full separation/reactivation scenarios and physical stationary angular jitter pending |
| SV-04, SV-05, SV-06, SV-10 | PASS | Synthetic overlap, real occlusion, visibility and nonpositive Z |
| SV-01, SV-02, SV-03, SV-07, SV-08, SV-09 | NOT RUN | Radius/color/gauge/hand-absent acceptance sequences pending |
| AH-01, AH-02, AH-03, AH-04, AH-05, AH-06 | PASS | Synthetic whole actions and inverse transforms; physical Ctrl+Z pending |
| OM-01, OM-03, OM-04, OM-05 | PASS | Actual headless webcam/Astra capture; synthetic reconstruction, roll and independent mode stores |
| OM-02, OM-06 | NOT RUN | Full 2D gesture/render/gauge acceptance pending |
| RG-02, RG-03, RG-06, RG-07 | PASS | Synthetic tracking, invalid data, command priority, missing SDK and release |
| RG-01, RG-04, RG-05 | NOT RUN | Some math/mirror tests pass; complete live baseline, repeated transforms and asymmetric UI alignment pending |
| RG-08, ARC-01 | PASS | Diff reviewed; localized original-file hooks with Russian explanations, new functionality in extension clusters |
| PAL-01, PAL-03, PAL-04 | NOT RUN | Wheel math/hand loss covered; complete real palm and edge-on discrimination acceptance pending |
| PAL-02 | PASS | Synthetic rejection of insufficient palm input |
| FIL-01, FIL-02 | PASS | Idle selection and deferred active selection via shared commands |
| FIL-03 | NOT RUN | Both filters preserve proper rotations synthetically; physical latency/jitter pending |
| UI-01, UI-02 | NOT RUN | Dwell/re-arm and command-only contract tested; full interactive/theme checks pending |

Launch: `start_3d.cmd` or `python detector.py --camera astra` for Astra/3D;
`python detector.py --camera webcam` for webcam/2D. The local SDK path is configured.

## Current update: hand_robustness integration

The user explicitly authorized changes throughout the codebase to integrate the
new hand_robustness proposal. This section supersedes earlier baseline-preservation,
10-frame classification and pixel-set sampling descriptions below.

- detector.py now uses HandTracker with the existing local model and Tasks VIDEO
  backend. Removed the old outlier deque and ratio-classifier dispatch from the main
  path. Imports no longer initialize a camera/model; initialization is protected by
  cleanup. Hand.py and the independent recognizer prototype remain available.
- Landmark filtering uses the proposal defaults (.7 Hz min cutoff, .02 beta).
  Stateful angle hysteresis and four-frame confirmation run once per tracked hand;
  Coordinator consumes already-confirmed observations without a second debounce.
  The existing EMA/One Euro selection for drawing transformations remains separate.
- The input remains unmirrored camera-space; mirrored_input=False corrects the
  MediaPipe handedness convention. The final image is mirrored once as before.
  Right means the user's anatomical right hand and needs live validation.
- Held tracks (up to six missed frames) are drawn but never hit-test UI, add points,
  erase, or update transformations. An unfinished drawing stroke survives a short
  right-hand dropout; expiry ends it. Loss of either transform hand commits the last
  valid preview immediately, even while the skeleton is held for display.
- POINT maps to drawing; PEACE maps to the existing two-finger eraser; OPEN starts
  two-hand transforms; FIST/PINCH/UNKNOWN are non-editing. Thumb does not affect
  POINT. The legacy Thumb Up/L labels are no longer used for dispatch.
- Unlike the proposal's unlimited UNKNOWN hold, eight consecutive UNKNOWN frames
  now clear the confirmed gesture, preventing indefinite edits on uncertain poses.
- DrawingStore retains stable IDs and original stroke membership. 2D samples use a
  minimum 3 px step; Chaikin smoothing affects rendering only. Deleted IDs split
  paths, so erase gaps and separate strokes are not joined. Undo restores exact
  stored samples; full 3D projection/depth rendering remains point-based.
- Package-safe tracker imports support both the application and original standalone
  scripts. Reject nonfinite detections/timestamps and degenerate classifier input.
  A frame-size change clears pixel-space tracking through reset_tracking().
- No new UI controls or text added. Original menu, pointer capture, transform border,
  depth gauge and z/q shortcuts retained. Shared command/state contract retained.

Validation: 14 unittest cases PASS, including six new integration regressions;
all supplied synthetic and tracking checks PASS. Synthetic static jitter 1.99 to
0.70 px; frame-to-frame skeleton wobble 2.78 to 0.42 px; synthetic motion mean error
7.1 px (max 19.6). These measure the supplied fixtures, not a physical camera.
Importing detector succeeds without opening capture; compileall and diff checks
run separately. Webcam/physical Gemini tests NOT RUN. No new dependency required.
Earlier benchmark figures below are historical and do not measure this integration.

Remaining limits: identity matching is nearest-wrist without motion prediction and
can swap on crossing hands; handedness votes take time to settle. Real pose thresholds,
backend camera behavior and full pipeline performance require live validation.
Hardware-specific Gemini adapter and visible 3D eraser remain pending as documented.

## Historical implementation record

## Scope and compatibility
Revision 2 implemented as additive packages; detector.py remains the single capture/detect/display loop. Hand.py, Interactible.py, recognizer.py and model assets are unchanged. Existing untracked specification folder retained. No baseline tests existed as source files; camera-opening modules were not imported during tests.

## Existing-file changes (detector.py)
- Imports and optional main_loop(rgbd_source=None): previously webcam-only; inject aligned RGB-D source without SDK coupling (OM-01/03, ARC-01).
- Shared counter / tuple set replaced by Coordinator: independent per-hand confirmation, stable point IDs, independent stores and action histories (RG-02, AH-01). Existing classifier and 10-frame threshold unchanged.
- Per-hand dispatch replaced by observations followed by one coordinator step: enables two-palm transforms and immediate commit on hand loss (PAL-01, TR-07).
- Menu interaction called once per frame, even without hands; legacy timer/callback/selected semantics retained, captured pointer prevents additions under controls (UI-01).
- Points rendered after updates, then one existing mirror; active transformations retain a green border (SV-09, RG-05, TR-01).
- q retained, z and backend-dependent Ctrl+Z code 26 enqueue Undo (AH-01). Ctrl+Z requires live backend verification.
- try/finally finalizes actions and releases cameras, detector and windows (RG-07). Indentation of the existing loop changes only to guarantee cleanup; original capture/detection/tracking logic preserved.
Each changed block has an English explanation with requirement IDs (translated from Russian at the user's request). Existing XY-distance bug and outlier logic intentionally unchanged; live rotation/tracking regression remains necessary.

## Added modules
contracts.py: immutable command/state/calibration contracts. data/drawing_store.py: stable records, unlimited history, whole strokes, inverse rigid Undo. application/coordinator.py: ordering, separate modes, suppression after Undo, pending filters. application/palm_gesture.py: independent extension detector and debounce. application/transform: wheel basis, session snapshot, EMA and One Euro. integration/rgbd_adapter.py: validated injectable aligned provider and depth reconstruction. presentation/spatial_renderer.py: RGBA, virtual z-buffer, real occlusion, gauge and composition. UI implementation is reserved for teammates; no extension button module is installed. Tests and benchmark are independent of camera modules.

## Run
From repository root:

    python -m pip install -r requirements.txt
    python detector.py
    python -m unittest discover -s tests -v
    python tests/benchmark_extensions.py

New buttons and status text have been removed at the user's request; UI work is reserved for teammates. Mode/filter/color commands remain available through the shared contract for future integration. q exits; z is portable Undo fallback. Legacy yellow/green rectangles still print their names. Pointing draws white; Erase locally removes points in 2D. Two independently confirmed open palms rotate/translate without scale. Loss/release commits once. Active session has green border.

RGB-D integration: implement provider.read() -> (BGR uint8 image, aligned HxW float32 depth_mm, Calibration) or None, and release(). Pass AlignedRgbdSource(provider) to detector.main_loop. The physical Gemini adapter cannot be completed without actual model, SDK, alignment and calibration details; no guessed SDK calls or fabricated depth. Ordinary webcam rejects 3D selection with a visible diagnostic. Synthetic tests exercise metric processing without hardware.

## Defaults and limits
SciPy is a new dependency for proper quaternion SLERP (existing dependencies: NumPy, OpenCV, MediaPipe). EMA tau .04 seconds; One Euro min cutoff and derivative cutoff 1 Hz, translation beta .01 per px/mm, rotation beta .2 per radian. Invalid/nonpositive dt rejected. Open palm requires four fingers with consecutive joint cosine <= -.75 and fingertip/wrist distance >1.15 MCP/wrist distance; no thumb/spread requirement. These thresholds need real-pose calibration. Centers use landmarks 0,5,9,13,17; right-hand normal is anatomically reversed. Degenerate bases rejected; implausible pose-jump threshold is not yet implemented.

Depth uses nearest valid pixel, no stale/zero fallback; no metric MediaPipe Z. Radius k=1800 px mm, clamp 1..40 px; real occlusion tolerance 10 mm; invalid real depth leaves pixels visible. 2D radius/thickness 3 matches baseline. Eraser 20 px, grouped continuous action. 3D gesture erasing is conservatively disabled until visible-point selection is implemented; explicit ID deletion is supported. UI geometry is fixed at webcam resolution; narrow canvases need responsive layout. No disk persistence or redo required.

## Validation and acceptance traceability
PASS below means synthetic automated assertions only, never hardware approval. unittest: 8 tests pass; compileall passes. Tests contain stable requirement IDs. Some IDs have partial synthetic coverage and are deliberately NOT RUN as full acceptance below.

Synthetic PASS: TR-01, TR-04, TR-06, TR-07, TR-10; AH-01, AH-02, AH-03, AH-04, AH-05, AH-06; OM-03 (synthetic only), OM-05; FIL-01, FIL-02; SV-04, SV-05, SV-06, SV-10.
NOT RUN/full coverage pending: TR-02, TR-03, TR-05, TR-08, TR-09; SV-01, SV-02, SV-03, SV-07, SV-08, SV-09; OM-01, OM-02, OM-04, OM-06; RG-01, RG-02, RG-03, RG-04, RG-05, RG-06, RG-07, RG-08; PAL-01, PAL-02, PAL-03, PAL-04; FIL-03; UI-01, UI-02; ARC-01. Partial coverage includes missing hand, mode/undo, invalid depths, mirror, SO(3), filter selection; this does not establish full live behavior.

Benchmark actual results are in tests/benchmark_results.json. Scope is 10,000 points, 840x480, transform+render, 5 warmup and 30 measured frames. This is a short synthetic diagnostic, not the specified 30-second full pipeline acceptance protocol. No measured capture FPS, true motion/display latency, dropped frames or live jitter. All hardware performance targets NOT RUN. The Python per-point renderer is a likely performance bottleneck; optimize before claiming 60 FPS.

Manual checklist (NOT RUN): webcam launch/no camera/q; baseline labels/menus; both open palms at rotated/edge-on poses; one-palm/fists rejection; translation/rotation/no scale; loss/reacquisition/commit; whole stroke and transform Undo including held gesture suppression; repeated mode/filter dwell and pending mode; asymmetric depth/mirror/partial occlusion; physical Gemini alignment/mm calibration; both filters on 10k points with 30s full-pipeline FPS/p95 and external latency; stationary orientation 10s max/RMS jitter. Complete these before production/hardware acceptance.
Synthetic benchmark after batching 3D disk rasterization: 2D EMA 16.67 FPS / One Euro 16.94 FPS; 3D EMA 39.20 FPS / One Euro 39.89 FPS (transform+render only). The 60 FPS target is NOT MET in this diagnostic. 3D footprint generation and nearest-depth selection are vectorized; 2D still uses per-point OpenCV calls. Full pipeline targets remain NOT RUN.

Comment translation: all Russian Python comments translated into English at the user's request; requirement markers retained. Python AST comparison confirms executable code is unchanged.

UI removal: removed extensions/presentation/ui/controls.py and its import, initialization, dwell hit tests and rendering calls in detector.py. The new button area no longer captures pointing samples. Preserved the original menu, core transformation border, depth gauge, command contract and keyboard Undo/quit. Updated README; no replacement UI added.
