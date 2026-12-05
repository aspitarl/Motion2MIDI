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
