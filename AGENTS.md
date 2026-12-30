# AGENTS.md

Guide for coding agents: **read `CLAUDE.md`**. It has the layout, the run, test and build commands, and the rules for changes. Then read `docs/handoff.md` for what is finished and what is open.

Test command (no VR or MIDI ports needed, about 6 s; run it before every commit):

```
QT_QPA_PLATFORM=offscreen python -m pytest tests -q -p no:cacheprovider
```

Use a virtual environment with numpy, mido, python-rtmidi, PyQt5, python-osc and pytest. `build.ps1` deletes `dist`, where the built program keeps its snapshots: see the warning in `CLAUDE.md` before running it.
