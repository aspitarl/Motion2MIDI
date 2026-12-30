# Motion2MIDI

Streams VR controller movement (OpenVR) as MIDI CC. Python and PyQt5, public repo, branch `main`. Part of Lee's
Elation Station rig: rig notes and the journal are in the private `elation-station` repo; do not copy private notes here.

- Read `docs/handoff.md` first (what is finished, what is open), then `docs/rework-spec.md` (the design of the 2026 rework). `README.md` describes the program for users.
- Environment: `.venv` with `reqs/requirements_win.txt` (Python 3.12 or 3.11). elation-station's `setup.bat` makes it.
- Run: `.venv\Scripts\python -m m2m.app`. Without VR: add `--sim`; to send no MIDI: add `--fake-midi`.
- Test: `.venv\Scripts\python -m pytest tests -q` with `QT_QPA_PLATFORM=offscreen` (needs `pip install pytest`; about 6 s, no VR or MIDI ports needed). On Linux or WSL: `QT_QPA_PLATFORM=offscreen python -m pytest tests -q -p no:cacheprovider` in a venv with numpy, mido, python-rtmidi, PyQt5, python-osc and pytest (openvr is faked in `tests/conftest.py`).
- Build: `build.ps1` (Windows), or `build-all.bat -Only Motion2MIDI` in elation-station. `build.sh` is obsolete: it builds `src/main.py`, which no longer exists. **`build.ps1` deletes `dist`, and the built program keeps its snapshots and presets inside it (`dist\Motion2MIDI\_internal\m2m\settings`). Copy that folder over `m2m\settings` before every rebuild, or they are lost.**
- Only Lee can test with real controllers. Say so when a change needs it.

## Layout

- `m2m/core/` has no Qt; keep it that way. `mapping` (maths), `config` (presets and snapshots as JSON), `engine` (one worker thread; the state machine for each controller), `tracking` (OpenVR) and `sim` (fake controllers), `midi_out` (ports and the send-on-change filter), `live_set` (Ableton set name from the window title).
- `m2m/gui/`: `main_window` (toolbar, docks, snapshots, set following), `controller_row` (one row per controller), `distance_panel`, `osc_handler`, `set_follow`, `paths`, `context` (the engine for all widgets).
- `m2m/settings/`: presets (`tracker_presets/`) and snapshots (`snapshots/`) as JSON, tracked in git.
- `tests/legacy/` is a frozen copy of the May 2026 maths, kept to compare against. Do not edit it.

## Rules for changes

- Tests use fake clocks, `SimSource` and `ListSink`, never real waiting, devices or ports. Test what a MIDI receiver or the window shows rather than private attributes.
- The test run must not write the real app settings: `tests/conftest.py` redirects `QtCore.QSettings`, so create settings only as `QtCore.QSettings('Motion2MIDI', 'Motion2MIDI')`.
- Lee plans to redesign how snapshots work. Do not change the preset or snapshot file format, where they are saved, their names or how MIDI ports are matched without asking, and do not write tests that fix the save location or file layout. Tests of what a user gets back after saving and loading are fine.
- `.gitattributes` keeps the repository on LF; `reqs/requirements_win.txt` is UTF-16 on purpose (pip reads it): edit it with a tool that keeps the encoding.
- Stage files by name (no `git add -A`), commit in small steps, and run the tests before each commit.
