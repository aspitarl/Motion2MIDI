# Motion2MIDI rework: spec

Started on branch `rework` from `main` at `293eefc` (tag `state-2026-05-before-claude`, the May 2026 state).
Status (2026-12-30): **Phase 1 and Phase 2 are built, tested and merged into `main`** (the branch is gone). Section 2 describes the May 2026 code, and the progress notes in 3.7 and 4.4 are dated 2026-12-04; both are history. The 2026-12-23 build was tried with real controllers on the Beast.
Still open, so this file stays in `docs/`: (1) section 5, decision 3: whether OSC `/song` switching is replaced by following Live's window title. Title following was built on 2026-12-15 and the OSC dock is kept for now. (2) "Open for Lee" at the end of 4.4: the look of the window and what the header shows.
Where things stand now: `docs/handoff.md`.

## 1. Goals

1. A UI that resizes properly and can collapse to something small, with panels that expand on demand.
2. Less MIDI traffic into Ableton.
3. Keep everything that works today: presets, snapshots, OSC preset switching, distance, range set, haptics, half-y mode, mobile box mode, custom equations, and the build script.

Out of scope: combining notes with VR CCs. That is a routing job for mididash; Motion2MIDI stays a clean CC source. A Rust port is not planned. A Qt-free core would make one a straight translation later.

## 2. Problems found (May 2026 code)

UI:
- Fixed sizes everywhere:
  - The controller panel is limited to 450-600 px wide (`controller_widget.py:30`).
  - Mapping-grid rows are capped at 20 px (`pandas_grid.py`).
  - The controller list is a fixed 100 px box (`window_manager.py:25`).
  - The status line is fixed at 20 px.
- Showing or hiding the Distance and OSC panels resizes the window with hand-written arithmetic (`main_window.py:216-240`), and the size drifts after a few toggles.
- `adjustSize()` is called after every controller add or remove, after every snapshot load, and from the mapping grid.
- An empty `QSplitter()` is added to the main layout (`main_window.py:35`).
- The mapping grid deletes and recreates all its controls on every preset load.
- The controller list at the top makes copies of each panel's dropdowns, and their connections are never removed (a TODO in `window_manager.py`).

Core and threading:
- Settings move between the UI and the data thread by writing thread attributes directly from widget handlers (`update_device_settings`, `update_sleep_time`, ...).
- The mapping table model is read straight from the data thread.
- The distance thread reads widgets (checkboxes, spin boxes) and sets a label's text from a background thread. Qt does not allow this, so it can crash or misbehave at random.
- Each controller panel calls `openvr.init` through its own `DeviceCollection`. Each `get_pose()` call fetches the poses of every device to read one of them, several times per loop.
- `ControllerWidget.handle_datathread_exception` re-raises inside a Qt slot.

MIDI traffic:
- In active mode, every enabled CC is sent on every loop (default 20 ms), changed or not. Seven dimensions make about 350 messages per second per controller. The tolerance/timeout pause only applies after 10 s with no motion.
- The distance CC is sent every 5 ms by default, changed or not, on a hard-coded channel (`channel=3`, that is channel 4).

## 3. Phase 1: a core without Qt, plus a simulator

The goal is no visible change. The existing panels keep their look and talk to the new core.

### 3.1 Package layout
```
m2m/core/
  mapping.py      pure functions: matrix to pose, custom equations, scaling, half-y, invert, curve, range set, mobile box
  tracking.py     TrackingSource protocol; OpenVRSource (one openvr.init, one pose fetch per tick for all devices); device naming (serial table)
  sim.py          SimSource: fake controllers with scripted motion and buttons (circles, sweeps, trigger and trackpad cycles)
  config.py       dataclasses: MappingRow, ControllerConfig, DistanceConfig, AppConfig; read/write tracker presets and snapshots (schema v1)
  midi_out.py     MidiSink protocol; MidoSink (mido/rtmidi); ListSink for tests
  engine.py       Engine: one worker thread, all controllers plus distance; commands in, events out
```
`m2m/core` must not import PyQt5. `openvr` is imported only inside `OpenVRSource`, so the simulator and the tests run without SteamVR.

### 3.2 Engine
- One thread runs all controllers and the distance output.
- Each controller keeps its own send interval (`message_sleep_time`). The engine sleeps until the next controller is due.
- Per controller, the same states as today:
  - idle;
  - range set (B button, or the menu toggle);
  - active (trackpad touched, or the inverse with invert toggle);
  - paused (no motion within the tolerance for the timeout).
- One pose fetch per tick, shared by every controller and by distance.
- **Send only on change:** a CC goes out only when its 0-127 value differs from the last one sent on that port, channel and CC.
  - On entering active mode, all enabled CCs are sent once, so Ableton picks up the current position.
  - An optional resend interval (`resend_ms`, default off) is kept in case some device needs a stream.
- Distance:
  - Computed in the same thread from the shared poses.
  - The channel is set in `DistanceConfig.channel`, default 3 (channel 4, as today). The Distance panel has a channel box; snapshots store it as `distance_state.midi_channel` (1-16).
  - It also sends only on change.
- Haptics: same rule as today (y CC above 40, at most every 11th y update).
- **Commands in:** public methods (`connect`, `disconnect`, `set_settings`, `set_calibration`, `set_range_set(on, names)`, `set_distance`, `stop`) that take the engine lock, so they never run in the middle of a tick. (Built this way instead of a command queue: `connect` can then raise at once if the MIDI port will not open, as before.) A config is replaced as a whole object, never edited in place from the UI thread.
- **Events out:** a queue the UI drains, for example:
  - `status(controller, text)`;
  - `values(controller, {dim: cc_value})`, rate-limited to about 30 per second for meters;
  - `ranges(controller, range_dict)` after a range set;
  - `distance(value, cc)`;
  - `error(controller, message)`.
- An error in one controller disconnects that controller and reports it. The engine keeps running.

### 3.3 Behaviour that must not change
Unit tests in `tests/` pin each of these against the current formulas:
- The Euler conversion and the roll X/Y flips.
- Angle offsets with modulo 360, and `set_angle_zeros`.
- Range set: minimum and maximum grow from the start pose, and trigger is fixed at 0..1.
- Mobile box mode re-centres x, y and z on activation.
- Scaling to 0-127 in this order:
  1. half-y (when trigger == 1 and half-y is on);
  2. invert;
  3. clamp;
  4. `curve_quad(·, 1)`;
  5. `int`.
- Trigger CC is `int(trigger) * 127`, so only a full press gives 127.
- Solo: only the soloed row sends.
- Custom equations: `xy_speed`, `vx_magnitude`, `vy_magnitude`, `vz_magnitude`. An error gives 0.0.

### 3.4 Files must keep loading
- Every file in `m2m/settings/tracker_presets/` and `m2m/settings/snapshots/` loads into the new config objects.
- Saving and loading again gives the same data. A test checks every file in the repo.
- New fields are optional keys with defaults: `distance_state.midi_channel`, `settings_data.resend_ms`, and the UI layout state in Phase 2. `schema_version` stays 1.

### 3.5 GUI changes in Phase 1 (minimal)
- `ControllerWidget`, `DistanceLayout` and `MainWindow` stop touching threads.
  - On a change they build a config and send it to the engine.
  - A `QTimer` (about 30 Hz) drains engine events and updates labels.
- The OSC handler keeps running on its server thread. It forwards preset names to the UI thread with a queued signal instead of touching the table directly.
- `DataThread` and `PollingThread` are removed.
- Command-line switch: `motion2midi --sim` uses `SimSource`, so the full app runs without SteamVR, on this PC or on the Beast.

### 3.6 Phase 1 done when
- `pytest` passes in a plain venv without openvr: mapping, config round-trip, engine with `SimSource` and `ListSink`.
- The engine test shows:
  - no repeated CC values while holding still;
  - a full send on activation;
  - distance on its configured channel.
- `motion2midi --sim` starts in an offscreen Qt test and loads every snapshot without errors.
- **On the Beast with SteamVR (Lee):**
  - connect two controllers;
  - the CCs reach Ableton;
  - range set, half-y, haptics, OSC preset switching and distance all work;
  - a saved snapshot reloads.
  - MIDI Monitor should show far fewer messages while holding still.

### 3.7 Progress (2026-12-04)
Built on `rework`; 54 tests pass (`tests/`), and the app starts with `--sim --fake-midi` offscreen. Not yet tried on the Beast.
- `m2m/core`: `mapping`, `config`, `tracking`, `sim`, `midi_out`, `engine` (no Qt). `custom_mappings` unchanged.
- Removed: `core/data_thread.py`, `core/openvr_utils.py` (a frozen copy is in `tests/legacy/` for the comparison tests), `gui/controller_window.py` and the `motion2midi-single` / `motion2midi-main` entry points, `test_embedded_controllers.py`.
- Moved to `m2m/gui` because they drive widgets: `osc_handler.py`, `snapshot_manager.py`. OSC messages now reach the GUI thread through a queued signal.
- New: `m2m/gui/context.py` (the engine and the port lists for all widgets); `motion2midi --sim` and `--fake-midi`.
- Behaviour kept on purpose, flagged for later:
  - Range set's angle zeroing gives 180 only for angles above 180 (`180 + 2a` otherwise). Copied as is from `set_angle_zeros`.
  - A mapping row with CC 0 never sends (the old code treated 0 as off).
  - Only a full trigger press gives 127 on the trigger CC.
- Small differences: a zero-width range sends 0 instead of crashing the thread; with several controllers on one MIDI port, the port is opened once and shared.

## 4. Phase 2: the UI rework

Built on the Phase 1 core. Same PyQt5 and the same dark theme.

### 4.1 Principles
- No fixed widths or heights except icons and small buttons. Layouts and size policies decide sizes.
- The window is never resized by hand-written arithmetic. Code only restores a saved geometry, or (View > Fit height, on by default) sets the height to Qt's own size hint after rows expand or collapse, docks show or hide, or Compact is toggled.
- Panels are shown and hidden with `setVisible`, collapsible sections, or dock widgets. Qt does the sizing.
- One source of truth per setting: the config object. Widgets display it.
- The mapping table is a `QTableView` with a real model and delegates (spin boxes, check boxes), not a grid of separate widgets rebuilt on load.

### 4.2 Proposed layout (sketch, for Lee to react to)
Compact view, one row per controller:
```
┌ Motion2MIDI ─ snapshot: alias ▾ [Load][Save]   [+ Controller] [Range set] [▤ compact] ┐
│ ▸ 1  Left Controller → Left Controller 3 ch1   ● conn ● active   y ▮▮▮▯  roll ▮▯  trig ▯ │
│ ▸ 2  Right Controller → Right Controller 4 ch1 ● conn ○ idle     y ▯     vel ▮▮▯        │
│ distance 0.82 m → CC30 ch4 ▮▮▮▯                                                         │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```
Expanded controller (click ▸):
```
│ ▾ 1  Left Controller → Left Controller 3 ch1   ● conn ● active          preset: alias* ▾ │
│    Dim    CC  Send Solo  Min     Max     Inv  Value                                       │
│    y      23   ☑    ☐   0.81    0.92    ☐   ▮▮▮▯ 87                                      │
│    roll   25   ☑    ☐   0.38    359.8   ☐   ▮▯   31                                      │
│    trig   28   ☑    ☐   0       1       ☐   ▯    0                                       │
│    [+ row] [Calibrate range]  ▸ Advanced (half-y, roll flips, haptic, invert toggle,      │
│                                   mobile box, send interval, tolerance/timeout)           │
```
- Docks (show, hide, float, or dock left/right/bottom): Distance, OSC presets, MIDI monitor, Log (status history plus the debug console).
- View menu:
  - compact (collapses every row and hides the docks);
  - expand all;
  - always on top.
- The layout is remembered between runs. The window geometry and dock layout (`saveState`) go into QSettings, and the snapshot's `app_state` stores the same.
- Live value bars come from the engine's `values` events.

### 4.3 Phase 2 done when
- The window shrinks to the compact strip and grows back with no leftover gaps.
- Adding or removing controllers and toggling docks never leaves the window the wrong size.
- Every snapshot in the repo loads, including its layout.
- An offscreen screenshot of the compact and expanded views goes to Lee for review.
- Lee checks it on the Beast during a jam.

### 4.4 Progress (2026-12-04)
Built on `rework` before the Beast test of Phase 1 (Lee's call). 58 tests pass. Screenshots: `python tools/screenshots.py OUT_DIR` (offscreen, simulated controllers).
- New: `gui/controller_row.py` (row header + expandable body + Advanced), `gui/mapping_model.py` (QTableView model and delegates, live value bars), `gui/widgets/meters.py` (state light, header meters), `gui/distance_panel.py`, `gui/paths.py`; `gui/main_window.py` rewritten (toolbar, rows, Distance/OSC/Log docks, Compact Ctrl+K, Fit height, QSettings).
- Removed: `gui/layouts/` (connection, settings, distance, window manager), `widgets/controller_widget.py`, `widgets/pandas_grid.py`, `widgets/debug_console.py` (now the Log dock's Debug tab), `gui/snapshot_manager.py` (now in the main window). pandas is no longer used by the app.
- Per-row Calibrate button = range set for that controller only; the toolbar Range set covers all.
- Engine emits `state` events (idle, active, paused, range) for the light.
- Snapshots: same schema 1; new UI state under `app_state.ui` (compact, expanded rows, dock layout). Older files load; their window size was for the old layout, so only the position is used.
- Device names drop the trailing ': ' (old snapshots still match by serial or name).
- Open for Lee: the look in general; whether the header should show more (preset name, a 'modified' mark); OSC to window-title switching (later item).

## 5. Decisions (Lee, 2026-12-04)
1. Controllers are stacked as rows, as in the sketch.
2. Compact view contents: start from the sketch and iterate.
3. OSC is used to switch presets when Ableton switches sets. It may be replaced by watching Live's window title, as mididash does (or the other way round). Phase 2 keeps OSC in a dock that starts hidden; title watching is a later item.
4. The single-controller window (`controller_window.py`, `motion2midi-single`) is to go. The multi-controller window has proven fine. It is left untouched in Phase 1 and removed in Phase 2.
5. Stay on PyQt5.

## 6. Working notes
- Tests: a plain venv with numpy, mido, python-rtmidi, PyQt5, python-osc and pytest, and no openvr. Run them with `QT_QPA_PLATFORM=offscreen`.
- Real-hardware checks happen on the Beast. This PC has no SteamVR setup.
- (Done: the work was committed in small steps on `rework`, which has since been merged into `main`.)
