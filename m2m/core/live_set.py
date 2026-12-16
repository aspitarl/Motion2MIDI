"""The open Ableton Live set, from Live's window title. No Qt, no I/O except `read_live_titles`.

Same rule as harmkit (`presets.rs`) and the mididash fork (`set_follow.rs`), so every Elation Station
program agrees on the set name (Music-notes `docs/preset-following-spec.md`):
- Live writes "<set> - Ableton Live 12 Suite"; a modified set has "*" after its name.
- The older "Ableton Live 12 Suite - <set>" order is also accepted. Set names may contain " - ".
- A " [path]" suffix is dropped. Live's unsaved "Untitled" set is not a set to follow.
"""
import csv
import io
import subprocess
import sys

LIVE = 'Ableton Live'


def set_name_from_title(title):
    """Set name from a Live window title, or None when the title has no set part."""
    t = (title or '').strip()
    idx = t.find(' - ' + LIVE)
    if idx >= 0:
        name = t[:idx]
    elif t.startswith(LIVE):
        rest = t[len(LIVE):]
        sep = rest.find(' - ')
        if sep < 0:
            return None
        name = rest[sep + 3:]
    else:
        return None
    name = name.split(' [')[0]
    name = name.strip().rstrip('*').strip()
    return name or None


def ableton_titles_from_tasklist(output):
    """Window titles of Ableton Live processes, from `tasklist /v /fo csv /nh` output.
    The image name is the first CSV field and the window title the ninth; "N/A" titles are skipped."""
    titles = []
    for fields in csv.reader(io.StringIO(output)):
        if len(fields) < 9 or not fields[0].startswith(LIVE):
            continue
        title = fields[8].strip()
        if title and title != 'N/A':
            titles.append(title)
    return titles


def is_untitled(name):
    return (name or '').strip().lower() == 'untitled'


def find_name(set_name, names):
    """The entry of `names` that matches the set name, ignoring case (files like "funky bass"), or None."""
    want = (set_name or '').strip().lower()
    for n in names:
        if n.strip().lower() == want:
            return n
    return None


def read_live_titles():
    """Windows only: Live window titles via tasklist, with no console window. [] elsewhere or on error."""
    if not sys.platform.startswith('win'):
        return []
    try:
        out = subprocess.run(['tasklist', '/v', '/fo', 'csv', '/nh'], capture_output=True, text=True,
                             timeout=10, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return ableton_titles_from_tasklist(out)


def current_set():
    """The open Live set name, or None."""
    for title in read_live_titles():
        name = set_name_from_title(title)
        if name:
            return name
    return None
