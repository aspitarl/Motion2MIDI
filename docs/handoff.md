# Handoff: Motion2MIDI rework

Read this first, then `docs/rework-spec.md`.

## State (2026-12-04)
- Branch `rework` (local, not pushed). `main` and tag `state-2026-05-before-claude` (May 2026, `293eefc`) are on GitHub.
- Phase 1 (core without Qt, simulator, send on change) is built and tested on this PC. Spec section 3.7 lists what changed.
- Phase 2 (UI rework: rows that expand, dock panels, no fixed sizes) has not started. Lee's decisions are in spec section 5.

## Next
1. Lee tries Phase 1 on the Beast with SteamVR (checklist in spec section 3.6): connect two controllers; CCs reach Ableton; range set, half-y, haptics, OSC preset switching and distance work; a snapshot reloads; MIDI Monitor shows far fewer messages while holding still.
2. Then Phase 2.

## Running
- Real: `python -m m2m.app` (or `motion2midi`), SteamVR running.
- Without VR: `python -m m2m.app --sim` (fake controllers that move by themselves; real MIDI ports). Add `--fake-midi` to send nothing.
- Tests (no openvr needed): a venv with numpy, pandas, mido, python-rtmidi, PyQt5, python-osc and pytest, then
  `QT_QPA_PLATFORM=offscreen python -m pytest tests -q`. On this PC the venv is `/tmp/m2m-venv` (may be gone after a reboot).
