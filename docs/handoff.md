# Handoff: Motion2MIDI rework

Read this first, then `docs/rework-spec.md`.

## State (2026-12-30)
Finished and on `main` (the `rework` and `set-follow` branches are merged and gone; tag `state-2026-05-before-claude` is the May 2026 code from before the rework):
- Phase 1 of `docs/rework-spec.md`: the core without Qt, the simulator, sending only on change.
- Phase 2: the row-based window with docks and compact mode.
- Following the Ableton set by its window title (2026-12-15, below).
- Trackers, the motion check and the 5-minute safety stop (2026-12-23, below).
- The 2026-12-23 build was tried with real controllers on the Beast (Lee reported it worked).
- A tidy pass (2026-12-30) added tests for the safety-stop cap, mobile box, distance invert, per-row Calibrate, unknown preset keys, missing MIDI ports, OSC preset switching and case-blind set names, kept the test run away from the real QSettings, removed unused code and pandas from the requirements, and rewrote the README, `CLAUDE.md` and this file; see `git log`.

Open, not started:
1. **Decide whether the OSC `/song` preset table stays.** Title following (below) can do the same job. The OSC dock and its code remain until Lee decides (spec section 5, decision 3).
2. **The built program keeps snapshots and presets in `dist`, and `build.ps1` deletes `dist`.** Copy `dist\Motion2MIDI\_internal\m2m\settings` back into the repository before rebuilding (see README). Lee plans to redesign how snapshots work; do not rely on the current save location. Design (2026-12-30, not built): elation-station `notes/docs/saving-rules-spec.md`. OSC commands for mappings are planned in its `notes/docs/rig-plan.md`, step 4.
3. Smaller known problems: a second copy of the program crashes on the busy OSC port; MIDI ports in a snapshot are matched by their exact name, including the number Windows adds; the window's save paths (`ControllerRow.settings_dict`) drop preset keys the program does not know, although `config.py` keeps them; `about.py` finds the LICENSE file only in the built program; `build.sh` still builds the old `src/main.py` and does not work.
4. Own room calibration is an idea only.

## Running
- Real: `python -m m2m.app` (or `motion2midi`), SteamVR running.
- Without VR: `python -m m2m.app --sim` (fake controllers that move by themselves; real MIDI ports). Add `--fake-midi` to send nothing.
- Tests (no openvr needed): a venv with numpy, mido, python-rtmidi, PyQt5, python-osc and pytest, then
  `QT_QPA_PLATFORM=offscreen python -m pytest tests -q` (about 6 s). `tests/conftest.py` redirects QSettings to a temporary folder.

## Following the Ableton set (2026-12-15)
- Motion2MIDI reads Live's window titles once a second (Windows, EnumWindows on a worker thread; until 2026-12-15 it
  used `tasklist /v`, which took 10-30 s on the Beast and timed out, so it never saw a set)
  and loads `m2m/settings/snapshots/<set>.snapshot.json` when the set changes. Names match ignoring case,
  so `funky bass.snapshot.json` serves the set "Funky Bass".
- Before switching it saves the current snapshot to its own file (only if that file exists).
- A set with no snapshot keeps the current one; the status bar says so. Live's "Untitled" set is ignored.
- File > Follow Ableton set (Ctrl+F) turns it on or off; remembered between runs. Turning it on again
  re-checks Live at once and switches to the set that is open now. The status bar shows the set found and
  when it last checked (or "no Live window found"), the snapshot, and follow on/off.
- Same set-name rule and test cases as harmkit (`m2m/core/live_set.py`, `tests/test_live_set.py`). The
  Elation Station convention: elation-station `notes/docs/preset-following-spec.md`.
- The old OSC `/song` preset table still works alongside it.

## When a device sends (2026-12-23)
- Trackers (`DeviceInfo.has_touchpad` False) are always active. Controllers follow the Send choice, stored as `invert_toggle`.
- Motion is distance or turning from where the device came to rest, or a trigger change (`mapping.moved`, constants at the
  top of `engine.py`). The old check divided by the position, so it never saw motion at negative x, y or z.
- "Never" is still stored as `timeout_tolerance` 0; any other tolerance value is kept in the file but no longer used.
- `SAFETY_STOP_S` always applies. The distance output pauses when both its devices are still.
