import pytest

from m2m.core.config import ControllerSettings, DistanceConfig, MappingRow
from m2m.core.engine import ACTIVE, IDLE, RANGE, SAFETY_STOP_S, Engine
from m2m.core.midi_out import ListSink, PortPool
from m2m.core.sim import DEFAULT_DEVICES, SimSource
from m2m.core.tracking import DeviceInfo


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def settings(**kw):
    rows = (MappingRow('x', 22, min_range=-1, max_range=1),
            MappingRow('y', 23, min_range=0, max_range=2),
            MappingRow('trigger', 28, min_range=0, max_range=1))
    base = dict(rows=rows, send_interval_ms=20, timeout_tolerance=0.02, timeout_s=10)
    base.update(kw)
    return ControllerSettings(**base)


@pytest.fixture
def rig():
    clock = Clock()
    src = SimSource(script=False, clock=clock)
    pool = PortPool(opener=ListSink)
    eng = Engine(src, port_pool=pool, clock=clock)
    return clock, src, pool, eng


def run(eng, clock, seconds, dt=0.02):
    for _ in range(int(round(seconds / dt))):
        clock.t += dt
        eng.tick()


def sent(pool, port='Left Controller 3'):
    return pool._ports[port].sent


def test_no_repeats_while_still_and_full_send_on_activation(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'Left Controller 3', 0, settings())
    d = src.device(1)
    d.set_pose(0.0, 1.0, 0.5)
    run(eng, clock, 0.2)
    assert sent(pool) == []                     # idle: nothing sent
    d.touched = True
    run(eng, clock, 1.0)                        # 50 ticks holding still
    msgs = sent(pool)
    assert sorted(m[1] for m in msgs) == [22, 23, 28]   # each CC exactly once
    assert eng.mode('Controller 1') == ACTIVE
    d.set_pose(0.5, 1.0, 0.5)                   # move x only
    run(eng, clock, 0.1)
    assert [m[1] for m in msgs[3:]] == [22]
    # leave and re-enter active: all CCs sent again
    d.touched = False
    run(eng, clock, 0.1)
    assert eng.mode('Controller 1') == IDLE
    n = len(msgs)
    d.touched = True
    run(eng, clock, 0.1)
    assert sorted(m[1] for m in msgs[n:]) == [22, 23, 28]


def test_timeout_pauses_and_resumes(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'P', 0, settings(timeout_s=1, resend_ms=100))
    d = src.device(1)
    d.set_pose(0.0, 1.0, 0.5)
    d.touched = True
    run(eng, clock, 0.5)
    n_before = len(sent(pool, 'P'))
    assert n_before > 3                       # resend_ms keeps a stream going
    run(eng, clock, 1.5)
    statuses = [e.data for e in eng.drain_events() if e.kind == 'status']
    assert "No data change for timeout period, pausing MIDI sending" in statuses
    n = len(sent(pool, 'P'))
    run(eng, clock, 0.5)
    assert len(sent(pool, 'P')) == n          # paused: silent
    d.set_pose(0.5, 1.0, 0.5)
    run(eng, clock, 0.1)
    assert len(sent(pool, 'P')) > n
    assert "Data changed, resuming MIDI sending" in [e.data for e in eng.drain_events()]


def test_range_set_with_b_button(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'P', 0, settings())
    d = src.device(1)
    d.set_pose(0.0, 1.0, 0.0)
    d.press_b()
    run(eng, clock, 0.1)
    assert eng.mode('Controller 1') == RANGE
    d.set_pose(0.4, 1.5, 0.2)
    run(eng, clock, 0.1)
    d.press_b(False)
    run(eng, clock, 0.1)
    assert eng.mode('Controller 1') == IDLE
    cal = [e for e in eng.drain_events() if e.kind == 'calibration'][-1].data
    assert cal['range_dict']['x'] == pytest.approx({'min': 0.0, 'max': 0.4})
    assert cal['range_dict']['y'] == pytest.approx({'min': 1.0, 'max': 1.5})
    assert eng.get_calibration('Controller 1')['range_dict']['x']['max'] == pytest.approx(0.4)


def test_manual_range_set_exits_active(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'P', 0, settings())
    d = src.device(1)
    d.touched = True
    run(eng, clock, 0.1)
    assert eng.mode('Controller 1') == ACTIVE
    eng.set_range_set(True)
    run(eng, clock, 0.1)
    assert eng.mode('Controller 1') == RANGE
    eng.set_range_set(False)
    run(eng, clock, 0.1)
    assert eng.mode('Controller 1') in (IDLE, ACTIVE)


def test_distance_on_configured_channel_and_changes_only(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'L', 0, settings())
    eng.connect('Controller 2', 2, 'R', 0, settings())
    src.device(1).set_pose(0.0, 1.0, 0.0)
    src.device(2).set_pose(0.75, 1.0, 0.0)
    src.device(1).touched = src.device(2).touched = True
    eng.set_distance(DistanceConfig('Controller 1', 'Controller 2', port='Dist', cc=30,
                                    channel=5, range_m=1.5, invert=False, enabled=True))
    run(eng, clock, 0.5, dt=0.005)
    msgs = sent(pool, 'Dist')
    assert msgs == [(5, 30, 63)]              # 0.75 / 1.5 * 127 -> 63, sent once
    src.device(2).set_pose(1.5, 1.0, 0.0)
    run(eng, clock, 0.1, dt=0.005)
    assert msgs[-1] == (5, 30, 127)


def test_shared_port_opened_once(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'Same', 0, settings())
    eng.connect('Controller 2', 2, 'Same', 1, settings())
    assert len(pool._ports) == 1
    eng.disconnect('Controller 1')
    assert 'Same' in pool._ports
    eng.disconnect('Controller 2')
    assert pool._ports == {}


def test_haptics_follow_y(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'P', 0, settings(haptic=True))
    d = src.device(1)
    d.set_pose(0.0, 1.9, 0.0)                   # y high in range 0..2
    d.touched = True
    run(eng, clock, 0.5)
    assert src.haptics and src.haptics[0][0] == 1


def test_error_disconnects_only_that_controller(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'L', 0, settings())
    eng.connect('Controller 2', 99, 'R', 0, settings())   # no such device
    run(eng, clock, 0.1)
    assert eng.is_connected('Controller 1') and not eng.is_connected('Controller 2')
    assert any(e.kind == 'error' and e.name == 'Controller 2' for e in eng.drain_events())


def test_thread_start_stop(rig):
    import time
    _, src, pool, _ = rig
    src.script = True
    eng = Engine(src, port_pool=pool)
    eng.connect('Controller 1', 1, 'L', 0, settings())
    eng.start()
    time.sleep(0.3)
    eng.stop()
    assert not eng.is_connected('Controller 1')


def states(eng, name='Controller 1'):
    return [e.data for e in eng.drain_events() if e.kind == 'state' and e.name == name]


@pytest.fixture
def tracker_rig():
    clock = Clock()
    src = SimSource(devices=DEFAULT_DEVICES + (DeviceInfo(3, 'T', 'Left Vive', has_touchpad=False),),
                    script=False, clock=clock)
    pool = PortPool(opener=ListSink)
    return clock, src, pool, Engine(src, port_pool=pool, clock=clock)


@pytest.mark.parametrize('invert', [False, True])
def test_tracker_sends_without_a_touchpad(tracker_rig, invert):
    clock, src, pool, eng = tracker_rig
    eng.connect('Controller 1', 3, 'P', 0, settings(timeout_s=1, invert_toggle=invert))
    run(eng, clock, 0.1)
    assert eng.mode('Controller 1') == ACTIVE and len(sent(pool, 'P')) == 3
    run(eng, clock, 1.5)
    assert states(eng)[-1] == 'paused'


def test_motion_at_negative_positions_keeps_sending(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'P', 0, settings(timeout_s=1))
    d = src.device(1)
    d.touched = True
    for i in range(20):                         # 4 s of slow movement, all below zero
        d.set_pose(-0.5 - 0.02 * i, -0.6, -1.0)
        run(eng, clock, 0.2)
    assert 'paused' not in states(eng)


def test_turning_and_trigger_count_as_motion(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'P', 0, settings(timeout_s=1))
    d = src.device(1)
    d.touched = True
    for i in range(10):
        d.set_pose(0.5, 1.0, 0.5, roll=5 * i)
        run(eng, clock, 0.4)
    for i in range(10):
        d.trigger = 0.1 * i
        run(eng, clock, 0.4)
    assert 'paused' not in states(eng)


def test_jitter_does_not_count_as_motion(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'P', 0, settings(timeout_s=1))
    d = src.device(1)
    d.touched = True
    for i in range(20):
        d.set_pose(0.5 + 0.002 * (i % 2), 1.0, 0.5, roll=0.5 * (i % 2))
        run(eng, clock, 0.1)
    assert states(eng)[-1] == 'paused'


@pytest.mark.parametrize('never', [dict(timeout_tolerance=0.0), dict(timeout_s=0)])
def test_never_pause_still_has_the_safety_stop(rig, never):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'P', 0, settings(**{**never, 'resend_ms': 100}))
    d = src.device(1)
    d.set_pose(0.5, 1.0, 0.5)
    d.touched = True
    run(eng, clock, SAFETY_STOP_S - 5, dt=0.1)
    assert 'paused' not in states(eng)
    run(eng, clock, 10, dt=0.1)
    assert states(eng)[-1] == 'paused'
    n = len(sent(pool, 'P'))
    run(eng, clock, 10, dt=0.1)
    assert len(sent(pool, 'P')) == n
    d.set_pose(0.6, 1.0, 0.5)
    run(eng, clock, 0.2)
    assert states(eng)[-1] == ACTIVE and len(sent(pool, 'P')) > n


def test_distance_pauses_only_when_both_are_still(rig):
    clock, src, pool, eng = rig
    for i, port in ((1, 'L'), (2, 'R')):
        eng.connect(f'Controller {i}', i, port, 0, settings(timeout_s=1))
        src.device(i).touched = True
    src.device(1).set_pose(0.0, 1.0, 0.0)
    src.device(2).set_pose(0.75, 1.0, 0.0)
    eng.set_distance(DistanceConfig('Controller 1', 'Controller 2', port='Dist', enabled=True))

    def distance_events():
        return [e for e in eng.drain_events() if e.kind == 'distance']
    run(eng, clock, 0.5)
    assert distance_events()
    run(eng, clock, 1.0)
    eng.drain_events()
    run(eng, clock, 0.5)
    assert distance_events() == []
    src.device(2).set_pose(0.9, 1.0, 0.0)
    run(eng, clock, 0.1)
    assert distance_events()


def test_device_that_disappears_is_reported(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'P', 0, settings())
    d = src.device(1)
    d.touched = True
    run(eng, clock, 0.1)
    d.valid = False
    run(eng, clock, 1.5)
    assert states(eng)[-1] == 'lost'
    d.valid = True
    run(eng, clock, 0.1)
    assert states(eng)[-1] == ACTIVE


# ---------- behaviours that earlier breakages left unnoticed (tidy pass 1) ----------
# These read what a MIDI receiver would get (a ListSink per port) and the events the window shows.

def new_midi_rig():
    """Like rig, but gives the messages each port received without reaching into the pool."""
    clock = Clock()
    src = SimSource(script=False, clock=clock)
    received = {}

    def open_port(name):
        received[name] = ListSink(name)
        return received[name]
    return clock, src, received, Engine(src, port_pool=PortPool(opener=open_port), clock=clock)


@pytest.fixture
def midi_rig():
    return new_midi_rig()


def cc_values(received, port, cc):
    return [v for _, c, v in received[port].sent if c == cc]


def test_a_long_timeout_is_still_cut_short_by_the_safety_stop(midi_rig):
    clock, src, received, eng = midi_rig
    eng.connect('Controller 1', 1, 'P', 0, settings(timeout_s=900, resend_ms=100))
    d = src.device(1)
    d.set_pose(0.5, 1.0, 0.5)
    d.touched = True
    run(eng, clock, SAFETY_STOP_S - 5, dt=0.1)
    assert 'paused' not in states(eng)          # a 900 s timeout has not run out, nor has the safety stop
    run(eng, clock, 10, dt=0.1)
    assert states(eng)[-1] == 'paused'          # 5 minutes without motion: stopped, not after 15
    n = len(received['P'].sent)
    run(eng, clock, 30, dt=0.1)
    assert len(received['P'].sent) == n         # silent, whatever resend_ms says
    d.set_pose(0.6, 1.0, 0.5)
    run(eng, clock, 0.2)
    assert states(eng)[-1] == ACTIVE and len(received['P'].sent) > n


def x_after_touching_again(mobile):
    """Value of CC 22 (x) on the first send of each activation: entering at x=0, then again at x=0.5."""
    clock, src, received, eng = new_midi_rig()
    eng.connect('Controller 1', 1, 'P', 0, settings(mobile_box_mode=mobile))
    d = src.device(1)
    d.set_pose(0.0, 1.0, 0.0)
    d.touched = True
    run(eng, clock, 0.1)
    first = cc_values(received, 'P', 22)[0]
    d.touched = False
    run(eng, clock, 0.1)
    d.set_pose(0.5, 1.0, 0.0)                   # carried to a new place while not sending
    run(eng, clock, 0.1)
    n = len(cc_values(received, 'P', 22))
    d.touched = True
    run(eng, clock, 0.1)
    return first, cc_values(received, 'P', 22)[n]


def test_mobile_box_follows_the_hand_to_where_it_is_picked_up_again():
    first, again = x_after_touching_again(mobile=True)
    assert again == first                       # the box moved with the controller: same place in it


def test_without_mobile_box_the_range_stays_where_it_was_calibrated():
    first, again = x_after_touching_again(mobile=False)
    assert again != first


@pytest.mark.parametrize('invert, expected', [(False, 63), (True, 64)])
def test_distance_invert_flips_the_value(midi_rig, invert, expected):
    clock, src, received, eng = midi_rig
    eng.connect('Controller 1', 1, 'L', 0, settings())
    eng.connect('Controller 2', 2, 'R', 0, settings())
    src.device(1).set_pose(0.0, 1.0, 0.0)
    src.device(2).set_pose(0.75, 1.0, 0.0)
    src.device(1).touched = src.device(2).touched = True
    eng.set_distance(DistanceConfig('Controller 1', 'Controller 2', port='Dist', cc=30,
                                    channel=5, range_m=1.5, invert=invert, enabled=True))
    run(eng, clock, 0.5, dt=0.005)
    assert received['Dist'].sent == [(5, 30, expected)]     # half the range: 63, or 127 - 63 inverted


def test_calibrating_one_controller_leaves_the_other_alone(rig):
    clock, src, pool, eng = rig
    eng.connect('Controller 1', 1, 'L', 0, settings())
    eng.connect('Controller 2', 2, 'R', 0, settings())
    run(eng, clock, 0.1)
    eng.set_range_set(True, ['Controller 1'])
    run(eng, clock, 0.1)
    assert eng.mode('Controller 1') == RANGE and eng.mode('Controller 2') == IDLE
    eng.set_range_set(False, ['Controller 1'])
    run(eng, clock, 0.1)
    assert eng.mode('Controller 1') == IDLE
    eng.set_range_set(True)                     # no names: every controller (the toolbar toggle)
    run(eng, clock, 0.1)
    assert eng.mode('Controller 1') == RANGE and eng.mode('Controller 2') == RANGE
