"""Rig control (m2m/core/rig_control.py) and the rate limit: directions turned on and off from outside, on this PC only."""
import socket
import sys
import threading
import time

import pytest

from m2m.core import rig_control
from m2m.core.config import ControllerSettings, MappingRow
from m2m.core.engine import Engine
from m2m.core.midi_out import ListSink, PortPool, RateLimiter
from m2m.core.rig_control import CommandError, RigControl, request
from m2m.core.sim import SimSource


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


# ---------- the server ----------

def test_codec_round_trip():
    data = rig_control.encode('/m2m/send', [7, 23, 'on é'])
    assert rig_control.decode(data) == ('/m2m/send', [7, 23, 'on é'])
    with pytest.raises(ValueError):
        rig_control.decode(data[:-4])
    with pytest.raises(TypeError):
        rig_control.encode('/x', [1.5])


def test_server_answers_on_localhost_only_and_survives_bad_input():
    seen = []

    def handler(command, args):
        seen.append((command, args))
        if command == 'boom':
            raise RuntimeError('bug')
        if command == 'no':
            raise CommandError('not like that')
        return f'{command} {args}'
    rc = RigControl(handler, port=0)
    assert rc.start()
    try:
        assert rc.sock.getsockname()[0] == '127.0.0.1'
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(b'not osc', ('127.0.0.1', rc.port))
            s.sendto(rig_control.encode('/other/state', [1]), ('127.0.0.1', rc.port))
        assert request(rc.port, 'send', [23, 1]) == (True, 'send [23, 1]')
        assert request(rc.port, 'no') == (False, 'not like that')
        ok, text = request(rc.port, 'boom')
        assert not ok and 'bug' in text
        assert request(rc.port, 'state') == (True, 'state []')
        assert seen[0] == ('send', [23, 1])
    finally:
        rc.stop()
    assert request(rc.port, 'state', timeout=0.3) is None


def test_a_taken_port_is_reported_not_fatal():
    a = RigControl(lambda c, a: '', port=0)
    assert a.start()
    try:
        b = RigControl(lambda c, a: '', port=a.port)
        if sys.platform != 'win32':     # Linux lets a second UDP socket fail the same way
            assert b.start() is False
    finally:
        a.stop()


def test_parsing_and_state_text():
    assert rig_control.parse_send([23, 1]) == (23, True)
    assert rig_control.parse_send(['111', '0']) == (111, False)
    for bad in ([23], [200, 1], [23, 2], ['x', 1]):
        with pytest.raises(CommandError):
            rig_control.parse_send(bad)
    assert rig_control.parse_rate([]) is None
    assert rig_control.parse_rate([0]) == 0
    with pytest.raises(CommandError):
        rig_control.parse_rate([-1])
    rows = [{'dim': 'x', 'CC': 22}, {'dim': 'y', 'CC': 23}]
    text = rig_control.state_text(30, [('Controller 1', rows, {'y': 23}, True), ('Controller 2', rows[:1], {}, False)])
    assert text.splitlines() == ['rate=30', 'cc=22 off Controller 1 x', 'cc=23 on Controller 1 y',
                                 'cc=22 off Controller 2 x (not connected)']


# ---------- the rate limit ----------

def test_rate_limiter_counts_per_second():
    clock = Clock()
    lim = RateLimiter(10, clock)
    assert sum(lim.take() for _ in range(5)) == 1        # burst: a tenth of a second
    got = 0
    for _ in range(100):
        clock.t += 0.01
        got += lim.take()
    assert 9 <= got <= 11
    lim.set_rate(0)
    assert all(lim.take() for _ in range(1000))


def _moving_rig(rate):
    clock = Clock()
    src = SimSource(script=False, clock=clock)
    pool = PortPool(opener=ListSink)
    eng = Engine(src, port_pool=pool, clock=clock, rate=rate)
    rows = (MappingRow('x', 22, min_range=-1, max_range=1), MappingRow('y', 23, min_range=0, max_range=2))
    eng.connect('Controller 1', 1, 'P', 0, ControllerSettings(rows=rows, send_interval_ms=20, timeout_s=10))
    d = src.device(1)
    d.touched = True
    return clock, d, pool, eng


def _move(clock, d, eng, seconds):
    for i in range(int(seconds / 0.02)):
        clock.t += 0.02
        d.set_pose(-0.9 + (i % 90) * 0.02, 0.1 + (i % 90) * 0.02, 0.5)    # both directions change every tick
        eng.tick()


def test_rate_limit_caps_all_messages_and_shares_them():
    clock, d, pool, eng = _moving_rig(rate=30)
    _move(clock, d, eng, 2.0)
    msgs = pool._ports['P'].sent
    assert 55 <= len(msgs) <= 65                          # 2 s at 30 a second (plus the burst)
    per_cc = {cc: sum(1 for m in msgs if m[1] == cc) for cc in (22, 23)}
    assert abs(per_cc[22] - per_cc[23]) <= 2, per_cc      # the one sent longest ago goes first
    assert eng.held_back > 0
    # the newest value goes out once things are still
    d.set_pose(0.0, 1.0, 0.5)
    for _ in range(10):
        clock.t += 0.02
        eng.tick()
    last = {m[1]: m[2] for m in msgs}
    values = eng.debug_state()['Controller 1']['values']
    assert (last[22], last[23]) == (values['x'], values['y'])


def test_no_limit_sends_every_change():
    clock, d, pool, eng = _moving_rig(rate=0)
    _move(clock, d, eng, 1.0)
    assert len(pool._ports['P'].sent) >= 95
    eng.set_rate_limit(20)
    assert eng.rate_limit() == 20


# ---------- in the window ----------

@pytest.fixture(scope='module')
def window():
    from PyQt5 import QtWidgets
    from m2m.gui import context
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    hook = sys.excepthook
    context.init(fake_midi=True, source=SimSource(script=False))
    from m2m.gui.main_window import MainWindow
    from m2m.gui.osc_handler import OSCPresetLayout
    OSCPresetLayout.start_osc_listener = lambda self: None
    w = MainWindow()
    w.add_controller()
    w.add_controller()
    yield app, w
    w.rig_control.stop()
    w._event_timer.stop()
    for r in w.rows:
        r.shutdown()
    context.shutdown()
    sys.excepthook = hook


def ask(app, w, command, args=()):
    """Ask over real UDP from another thread while the GUI thread runs, as the orchestrator would."""
    out = {}
    t = threading.Thread(target=lambda: out.setdefault('r', request(w.rig_control.port, command, list(args))))
    t.start()
    end = time.monotonic() + 5
    while t.is_alive() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    t.join(1)
    return out.get('r')


def test_window_listens_and_reports_the_tables(window):
    app, w = window
    ok, text = ask(app, w, 'state')
    assert ok
    lines = text.splitlines()
    assert lines[0] == f'rate={w.engine.rate_limit()}'
    rows = w.rows[0].model.rows()
    assert f"cc={rows[0]['CC']} {'on' if rows[0]['send'] and not any(r['solo'] for r in rows) else 'off'} " \
           f"{w.rows[0].name} {rows[0]['dim']} (not connected)" in lines


def test_window_turns_a_direction_on_and_off_in_its_table(window):
    app, w = window
    row = w.rows[0]
    r0 = row.model.rows()[0]
    cc, dim = r0['CC'], r0['dim']
    for r in row.model.rows():
        assert not r['solo']
    ok, text = ask(app, w, 'send', [cc, 0])
    assert ok and f'{row.name} {dim}: off' in text
    assert not row.model.rows()[0]['send'] and dim not in row.settings().cc_map()
    ok, text = ask(app, w, 'send', [cc, 1])
    assert ok and f'{row.name} {dim}: on' in text
    assert row.model.rows()[0]['send'] and row.settings().cc_map()[dim] == cc
    assert 'Rig' in w.log_view.toPlainText()


def test_window_refuses_a_cc_no_table_has(window):
    app, w = window
    used = {r['CC'] for row in w.rows for r in row.model.rows()}
    free = next(c for c in range(1, 128) if c not in used)
    assert ask(app, w, 'send', [free, 1]) == (False, f'no direction has CC {free}; set one in its table first')
    assert ask(app, w, 'nope')[0] is False


def test_window_rate_is_set_and_remembered(window):
    app, w = window
    from PyQt5 import QtCore
    assert ask(app, w, 'rate', [25]) == (True, 'rate 25 messages a second')
    assert w.engine.rate_limit() == 25
    assert int(QtCore.QSettings('Motion2MIDI', 'Motion2MIDI').value('rig_rate')) == 25
    assert ask(app, w, 'rate', [0]) == (True, 'rate: no limit')
    assert ask(app, w, 'rate', [30])[0]
