"""Rig control in the window: runs each command on the GUI thread, on the mapping tables themselves.

So a direction turned on from outside is the Send box ticked in its table: the window, the engine and a saved
snapshot all agree. See m2m/core/rig_control.py and docs/rig-control.md.
"""
from PyQt5 import QtCore
from PyQt5.QtCore import Qt

from m2m.core import rig_control
from m2m.core.rig_control import CommandError
from m2m.gui.mapping_model import COL

RATE_KEY = 'rig_rate'


def saved_rate(default):
    v = QtCore.QSettings('Motion2MIDI', 'Motion2MIDI').value(RATE_KEY, default)
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


class RigBridge(QtCore.QObject):
    _job = QtCore.pyqtSignal(object)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._job.connect(self._run, Qt.BlockingQueuedConnection)

    # any thread (the server's)
    def call(self, command, args):
        if QtCore.QThread.currentThread() is self.thread():
            return self.handle(command, args)
        box = {}
        self._job.emit((command, args, box))
        if 'error' in box:
            raise box['error']
        return box.get('text', '')

    def _run(self, job):
        command, args, box = job
        try:
            box['text'] = self.handle(command, args)
        except Exception as e:      # handed to the server thread, which answers with it
            box['error'] = e

    # GUI thread
    def handle(self, command, args):
        engine = self.window.engine
        if command == 'state':
            return rig_control.state_text(engine.rate_limit(), [
                (r.name, r.model.rows(), r.settings().cc_map(), r.is_connected()) for r in self.window.rows])
        if command == 'send':
            cc, on = rig_control.parse_send(args)
            return self.send(cc, on)
        if command == 'rate':
            n = rig_control.parse_rate(args)
            if n is not None:
                engine.set_rate_limit(n)
                QtCore.QSettings('Motion2MIDI', 'Motion2MIDI').setValue(RATE_KEY, n)
                self.window.log_line('Rig', f'rate limit {n or "off"}')
            n = engine.rate_limit()
            return f'rate {n} messages a second' if n else 'rate: no limit'
        raise CommandError(f'unknown command {command}; there is state, send, rate')

    def send(self, cc, on):
        lines = []
        for row in self.window.rows:
            model = row.model
            hits = [i for i, r in enumerate(model.rows()) if r['CC'] == cc]
            for i in hits:
                model.setData(model.index(i, COL['send']), Qt.Checked if on else Qt.Unchecked, Qt.CheckStateRole)
            if not hits:
                continue
            sending = row.settings().cc_map()           # read back
            rows = model.rows()
            for i in hits:
                dim = rows[i]['dim']
                now = sending.get(dim) == cc
                note = ''
                if on and not now and any(r['solo'] for r in rows):
                    note = ' (another direction is soloed: only that one sends)'
                elif not row.is_connected():
                    note = ' (not connected)'
                lines.append(f"{row.name} {dim}: {'on' if now else 'off'}{note}")
        if not lines:
            raise CommandError(f'no direction has CC {cc}; set one in its table first')
        self.window.log_line('Rig', f"CC {cc} {'on' if on else 'off'}: " + '; '.join(lines))
        return '; '.join(lines)
