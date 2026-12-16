"""Watch Ableton Live's window title and report the open set (Windows; idle elsewhere).

The window titles are read once a second on a worker thread (EnumWindows, about a millisecond).
`set_changed` fires on the GUI thread when the set name changes; `checked` after every read, with the
set name or '' when no Live window was found, so the window can show that it is looking.
"""
import threading

from PyQt5 import QtCore

from m2m.core import live_set

POLL_MS = 1000


class SetWatcher(QtCore.QObject):
    set_changed = QtCore.pyqtSignal(str)
    checked = QtCore.pyqtSignal(str)
    _found = QtCore.pyqtSignal(str)

    def __init__(self, parent=None, reader=live_set.current_set):
        super().__init__(parent)
        self._reader = reader
        self._last = None
        self._busy = False
        self._found.connect(self._on_found, QtCore.Qt.QueuedConnection)
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._poll)

    def start(self):
        self._timer.start(POLL_MS)
        self._poll()

    def stop(self):
        self._timer.stop()

    def check_now(self):
        """Read the title right away and report the set even if it hasn't changed."""
        self._last = None
        self._poll()

    def _poll(self):
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            name = self._reader()
        except Exception:  # never let the watcher take the app down
            name = None
        self._busy = False
        self._found.emit(name or '')

    def _on_found(self, name):
        self.checked.emit(name)
        if name and name != self._last:
            self._last = name
            self.set_changed.emit(name)
