# Motion2MIDI

Motion2MIDI streams the movement of VR controllers and trackers (OpenVR / SteamVR) as MIDI CC messages, so motion can control synths and effects. It is made for a room-scale VR system but does not need a headset on your head, which makes it usable in live performance.

https://github.com/user-attachments/assets/db3eeb01-23dd-4bc3-98fa-e530140c2ca7

It has been tested mainly with Valve Index controllers and Vive trackers on SteamVR, sending to a DAW through a virtual MIDI port such as [loopMIDI](https://www.tobias-erichsen.de/software/loopmidi.html). It is one program with one window: each controller is a row that you can expand.

## Features

* Position (x, y, z), orientation (yaw, pitch, roll), velocity, trigger and a few derived values (for example `xy_speed`) become CC values. Each row of a mapping table sets the dimension, the CC number, and the minimum and maximum that map to 0-127.
* Several controllers at once, each with its own MIDI port and channel (controllers may share a port).
* Only changed values are sent, so a controller held still sends nothing.
* Range set: move the controller through the space you want to use, and that box becomes 0-127 (see Usage).
* Haptic pulse when the y value is above 40; 'Half y mode', which folds y so it rises to 127 at the middle of the range and falls back (applies while the trigger is fully pressed); mobile box mode; roll flips; solo and invert per row.
* The distance between two controllers as one more CC.
* Snapshots: the whole setup (rows, ports, presets, calibration, window layout) saved to a file and loaded again. With Ableton Live open, the snapshot named after the open set is loaded for you (see Following the Ableton set).

## Install

* **Run from source** (Windows, Python 3.12 or 3.11): create a virtual environment named `.venv` and install `reqs/requirements_win.txt` into it. That file is UTF-16 text; `pip install -r` reads it. Then start SteamVR and run `.venv\Scripts\python -m m2m.app`.
* **Built program**: `build.ps1` makes `dist\Motion2MIDI\Motion2MIDI.exe` with PyInstaller (see Settings and the build below before you rebuild).

Command line options: `--sim` uses two simulated controllers instead of SteamVR, and `--fake-midi` uses fake MIDI ports so nothing is sent. Together they run the whole program on a machine with no VR and no MIDI ports.

Without a headset, SteamVR must be switched into no-headset mode (below), otherwise Motion2MIDI shows a message with a Retry button.

### Using SteamVR without a headset

It is possible to use the software with SteamVR running normally, but I normally run it in 'No HMD' (head mounted display) mode. To switch, close SteamVR and run this in the repository (it needs the `.venv`):

```
steamvr-mode.bat no_hmd
```

`steamvr-mode.bat normal` switches back, and `steamvr-mode.bat status` shows the current mode. On Linux use `python -m m2m.utils.steamvr no_hmd`. It changes only the settings it needs in `steamvr.vrsettings` and keeps a backup beside it. The idea comes from [SteamVRNoHeadset](https://github.com/username223/SteamVRNoHeadset).

Without a headset SteamVR may not be able to wake the base stations. If they are asleep, unplug them and plug them in again, or turn off base station power management in SteamVR while in normal mode.

## Usage

<img src="media/GUI_screenshot.png" height="500">

(This screenshot shows the older single-controller window, from before the rework. `python tools/screenshots.py OUT_DIR` renders the current window to PNG files.)

1. Start SteamVR and turn on the controllers or trackers.
2. Click **+ Controller** for each controller you want. Open its row (the arrow on the left), pick the **Device** and the MIDI **Port**, and click **Connect**. The port is normally picked from the device name, and the refresh buttons next to the lists reread devices and ports.
3. A controller sends while you touch its thumbpad (the trackpad on the Valve Index), or, if you choose 'unless touching thumbpad' under **Send**, unless you touch it. A Vive tracker has no thumbpad and sends whenever it moves. The row says 'sending', or why it is not: 'waiting for thumbpad', 'paused: not moving' or 'no tracking'.
    * **Pause when still for** stops sending when the device lies still; moving, turning or pulling the trigger resumes. Even when set to 'never', sending stops after 5 minutes without movement, so a forgotten controller goes quiet.
    * **Utility > MIDI listener** shows incoming MIDI for debugging.
4. To set the 'box' that maps positions to 0-127, use range set: hold **B** on the Index controller, or click **Calibrate range** in the row (only that controller), or use **Range set** in the toolbar or the Utility menu (every connected controller). Move through the space, then let go or click again. The minimums and maximums appear in the table.
5. **Compact** (Ctrl+K) shrinks the window to one line per controller. The View menu has the docks: **Distance** (Ctrl+D), **OSC presets** (Ctrl+O) and **Log** (Ctrl+L).

Other settings, under **Advanced** in each row:
- Obtaining angles can give strange behavior in certain directions depending on the room orientation. Roll X and Roll Y flip multiply a term of the rotation matrix by -1 in the roll calculation to change for the room orientation.
- Mobile box mode moves the box (x, y, z ranges) when the controller starts sending again, so that the controller keeps the place in the box that it had when it stopped.
- Send interval is the minimum time between two rounds of sending for that controller. If it is too low with many dimensions sending, the DAW can become overwhelmed.
- Resend repeats unchanged values at that interval (off by default).

### Presets, snapshots and where they are saved

- A **preset** is one controller's mapping table and options (`m2m/settings/tracker_presets/*.json`). Choose one in a row, or save the current one with **Save...**.
- A **snapshot** is the whole window (`m2m/settings/snapshots/<name>.snapshot.json`). Use **Load** and **Save...** in the toolbar, or File > Load / Save snapshot. A snapshot that names a device or MIDI port that is not there loads anyway, and a message lists what was missing. MIDI ports are matched by name; the number Windows adds at the end may differ.
- **Following the Ableton set** (Windows only): once a second the program reads the title of Ableton Live's window. When the open set changes, it saves the current snapshot to its own file (if that file exists), then loads the snapshot named after the set (the set `Funky Bass` loads `funky bass.snapshot.json`; capital letters do not matter). A set with no snapshot keeps the current one, and Live's 'Untitled' set is ignored. File > Follow Ableton set (Ctrl+F) turns this on or off and the choice is remembered. The status bar shows the set found, the snapshot, and whether following is on.
- **OSC presets**: the program listens for OSC on UDP port 3000 from the start, even while the OSC presets dock is hidden. A message `/song <name>` looks the name up in the first column of the OSC table, and loads the preset in the same row for Controller 1 (column 2), Controller 2 (column 3), and so on. The table is saved in the snapshot, or loaded from and saved to a CSV file. Known problem, not fixed: a second copy of the program on the same computer cannot open the busy port and fails.
- **Rig control**: on 127.0.0.1 port 7730 only, a program on the same PC can turn directions on and off by CC number and set the **rate limit** (CC messages a second, all controllers together; 30 unless set). Turning a direction on or off ticks its Send box, so it shows in the table and is saved with the snapshot. Details: `docs/rig-control.md`.

> **Warning: the built program keeps its snapshots and presets inside `dist`, and `build.ps1` deletes that folder.**
> From source they are in the repository's `m2m/settings`. The build copies them to `dist\Motion2MIDI\_internal\m2m\settings`, which is where the built program looks (the folder is worked out from where `m2m/gui/paths.py` is), so a snapshot saved in the built program (or by following a set) exists only there. `build.ps1` removes `dist` and copies the repository's `m2m/settings` in, which means every snapshot, preset and autosave made in the built program is lost on the next build. **Before you rebuild, copy `dist\Motion2MIDI\_internal\m2m\settings` over the repository's `m2m\settings`** (and commit it if you want to keep it).

Window position and size, and the Follow setting, are stored separately by Qt (on Windows, the registry under `HKEY_CURRENT_USER\Software\Motion2MIDI`), not in these folders.

## Development

Python 3.12 or 3.11. The tests need no VR and no MIDI ports, and run offscreen:

```
.venv\Scripts\python -m pip install pytest
set QT_QPA_PLATFORM=offscreen
.venv\Scripts\python -m pytest tests -q
```

On Linux or WSL install `numpy mido python-rtmidi PyQt5 python-osc pytest` (OpenVR is not needed for the tests) and run `QT_QPA_PLATFORM=offscreen python -m pytest tests -q`. The tests never write the program's real settings.

Layout:
- `m2m/core/` has no Qt: `mapping` (the maths), `config` (presets and snapshots), `engine` (the worker thread and the state machine of each controller), `tracking` (OpenVR) and `sim` (simulated controllers), `midi_out`, `live_set`.
- `m2m/gui/` is the window: `main_window`, `controller_row`, `distance_panel`, `osc_handler`, `set_follow`.
- `m2m/utils/steamvr.py` switches SteamVR into and out of no-headset mode.
- `docs/handoff.md` says where the project stands; `docs/rework-spec.md` is the design of the 2026 rework. `CLAUDE.md` and `AGENTS.md` are the guide for coding agents.
- `tools/screenshots.py` renders the window offscreen to PNG files.

`.gitattributes` keeps the repository on LF line endings (and `.bat` / `.ps1` files on CRLF when checked out), so Windows and WSL git agree.
