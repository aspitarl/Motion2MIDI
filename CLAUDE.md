# Motion2MIDI

Streams VR controller movement (OpenVR) as MIDI CC. Python and PyQt5, public repo, branch `main`. Part of Lee's
Elation Station rig: rig notes and the journal are in the private `elation-station` repo; do not copy private notes here.

- Read `docs/handoff.md` first, then `docs/rework-spec.md`.
- Environment: `.venv` with `reqs/requirements_win.txt` (Python 3.12 or 3.11). elation-station's `setup.bat` makes it.
- Run: `.venv\Scripts\python -m m2m.app`. Without VR: add `--sim`; to send no MIDI: add `--fake-midi`.
- Test: `.venv\Scripts\python -m pytest tests -q` with `QT_QPA_PLATFORM=offscreen` (needs `pip install pytest`).
- Build: `build.ps1`, or `build-all.bat -Only Motion2MIDI` in elation-station.
- `m2m/core/` has no Qt; keep it that way.
- Only Lee can test with real controllers. Say so when a change needs it.
