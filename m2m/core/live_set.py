"""The open Ableton Live set, from Live's window title. No Qt, no I/O except `read_live_titles`.

Same rule as harmkit (`presets.rs`) and the mididash fork (`set_follow.rs`), so every Elation Station
program agrees on the set name (Music-notes `docs/preset-following-spec.md`):
- Live writes "<set> - Ableton Live 12 Suite"; a modified set has "*" after its name.
- The older "Ableton Live 12 Suite - <set>" order is also accepted. Set names may contain " - ".
- A " [path]" suffix is dropped. Live's unsaved "Untitled" set is not a set to follow.
"""
import csv
import io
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


def set_from_window_titles(titles):
    """The set name in a list of window titles: the first that is a Live main window. Nothing may
    follow Live's own name, so a browser tab "Docs - Ableton Live 12 Suite - Firefox" doesn't count.
    Same rule as harmkit's set_from_window_titles."""
    for t in titles:
        idx = t.find(' - ' + LIVE)
        if idx < 0:
            continue
        rest = t[idx + 3:].split(' [')[0]
        if ' - ' in rest:
            continue
        name = set_name_from_title(t)
        if name:
            return name
    return None


def visible_window_titles():
    """Titles of the visible top-level windows (Windows, EnumWindows: about a millisecond).
    `tasklist /v` took 10-30 s on Lee's PCs and ran past the old 10 s timeout, so nothing was found
    (2026-12-15). [] on other systems."""
    if not sys.platform.startswith('win'):
        return []
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    titles = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def collect(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                if user32.GetWindowTextW(hwnd, buf, n + 1) > 0:
                    titles.append(buf.value)
        return True

    user32.EnumWindows(proc(collect), 0)
    return titles


def current_set():
    """The open Live set name, or None."""
    try:
        return set_from_window_titles(visible_window_titles())
    except Exception:
        return None
