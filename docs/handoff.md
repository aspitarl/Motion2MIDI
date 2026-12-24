# Handoff: Motion2MIDI rework

Read this first, then `docs/rework-spec.md`.

## State (2026-12-04)
- Branch `rework` (on GitHub at `8385d79`; the handoff edit after it is local). `main` and tag `state-2026-05-before-claude` (May 2026, `293eefc`) are on GitHub.
- Phase 1 (core without Qt, simulator, send on change) is built and tested on this PC. Spec section 3.7 lists what changed.
- Phase 2 (UI rework) is built too (spec 4.4), at Lee's request before the Beast test. Lee is reviewing screenshots (`tools/screenshots.py`).

## Next
1. Lee reviews the new UI; adjust.
2. Lee tries it on the Beast with SteamVR (checklist in spec section 3.6): connect two controllers; CCs reach Ableton; range set, half-y, haptics, OSC preset switching and distance work; a snapshot reloads; MIDI Monitor shows far fewer messages while holding still.
3. Later: switch presets by Live's window title instead of OSC; remove pandas from requirements.

## Running
- Real: `python -m m2m.app` (or `motion2midi`), SteamVR running.
- Without VR: `python -m m2m.app --sim` (fake controllers that move by themselves; real MIDI ports). Add `--fake-midi` to send nothing.
- Tests (no openvr needed): a venv with numpy, pandas, mido, python-rtmidi, PyQt5, python-osc and pytest, then
  `QT_QPA_PLATFORM=offscreen python -m pytest tests -q`. On this PC the venv is `/tmp/m2m-venv` (may be gone after a reboot).

## Following the Ableton set (2026-12-15, branch `set-follow`)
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
