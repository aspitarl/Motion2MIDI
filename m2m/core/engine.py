"""The engine: one worker thread runs every controller and the distance output.

The UI calls the public methods (any thread). They take the engine lock, so
they never run in the middle of a tick. Settings are immutable objects that are
replaced whole. The engine reports back through events (drain_events()).

Per controller, the states are the same as the old DataThread:
  idle -> range (B held, or the Range Set menu toggle) -> idle
  idle -> active (trackpad touched, or not touched with invert toggle) -> idle
  active: sending, or paused after no motion for the timeout.
A device without a touchpad (a Vive tracker) is always active, so only the pause stops it.
Whatever the settings, nothing is sent after SAFETY_STOP_S without motion: a controller forgotten
overnight goes quiet. Motion starts it again. The distance output pauses when both its devices are still.
New: a CC is only sent when its value changes (all CCs once on activation).
Rate limit: at most so many CC messages a second over all outputs (midi_out.RateLimiter). A value that has to wait is not
queued; the newest one goes at the next tick with room, the CC sent longest ago first.
"""
import copy
import threading
import time
from collections import namedtuple

from m2m.core import mapping
from m2m.core.config import DistanceConfig
from m2m.core.midi_out import DEFAULT_RATE, ChangeFilter, PortPool, RateLimiter

Event = namedtuple('Event', 'kind name data')
# kinds: status (text), state ('idle'|'range'|'active'|'paused'|'lost'), values ({dim: cc value}), calibration ({'range_dict','angle_offsets'}),
#        distance ({'distance','cc'}), error (text), connected (bool)

IDLE, RANGE, ACTIVE = 'idle', 'range', 'active'

# What counts as motion, measured from where the device came to rest.
MOTION_M = 0.01
MOTION_DEG = 3.0
MOTION_TRIGGER = 0.05
SAFETY_STOP_S = 300
LOST_S = 1.0            # no valid pose for this long: report 'lost'


class _Controller:
    def __init__(self, name, device_index, port, sink, channel, settings, has_touchpad=True, now=0.0):
        self.name = name
        self.device_index = device_index
        self.port = port
        self.sink = sink
        self.channel = channel
        self.settings = settings
        self.range_dict = settings.range_rows()
        self.range_dict.setdefault('trigger', {'min': 0, 'max': 1})
        self.angle_offsets = {'yaw': 0, 'pitch': 0, 'roll': 0}
        self.mode = IDLE
        self.pose = None
        self.enable_send = False
        self.last_pose = None          # pose when active mode last ended (mobile box)
        self.next_due = 0.0
        self.haptic_counter = 0
        self.manual_range = False      # Range Set Mode menu toggle
        self.last_values_emit = 0.0
        self.values = {}
        self.has_touchpad = has_touchpad
        self.rest = None               # (matrix, trigger) motion is measured from
        self.last_motion = now
        self.last_seen = now
        self.lost = False
        self.last_sent = float('-inf')
        self._reset_active()

    def _reset_active(self):
        self.sending = True
        self.force = None              # CCs still to send once although unchanged; None = all (on activation)

    @property
    def interval(self):
        return max(1, self.settings.send_interval_ms) / 1000.0

    @property
    def timeout(self):
        """Seconds without motion before sending pauses. 'Never' still has the safety stop."""
        s = self.settings
        if s.timeout_tolerance == 0 or not s.timeout_s:
            return SAFETY_STOP_S
        return min(s.timeout_s, SAFETY_STOP_S)

    def note_motion(self, matrix, trigger, now):
        if (self.rest is None or abs(trigger - self.rest[1]) > MOTION_TRIGGER
                or mapping.moved(matrix, self.rest[0], MOTION_M, MOTION_DEG)):
            self.rest = (matrix, trigger)
            self.last_motion = now

    def is_still(self, now):
        return now - self.last_motion > self.timeout


class Engine:
    def __init__(self, source, port_pool=None, clock=time.monotonic, values_hz=30, rate=DEFAULT_RATE):
        self.source = source
        self.ports = port_pool or PortPool()
        self.clock = clock
        self.values_period = 1.0 / values_hz
        self.filter = ChangeFilter(clock)
        self.limiter = RateLimiter(rate, clock)
        self.held_back = 0             # messages that had to wait for the rate limit
        self.controllers = {}
        self.distance = DistanceConfig()
        self._dist_sink = None
        self._dist_port = None
        self._dist_poses = [None, None]
        self._dist_next = 0.0
        self._events = []
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._thread = None
        self._running = False

    # ---------- public API (any thread) ----------

    def devices(self):
        with self._lock:
            return self.source.devices()

    def connect(self, name, device_index, port, channel, settings, calibration=None):
        """Start sending for one controller. Raises if the MIDI port cannot be opened."""
        with self._lock:
            if name in self.controllers:
                self._disconnect(name)
            sink = self.ports.acquire(port)
            info = next((d for d in self.source.devices() if d.index == device_index), None)
            c = _Controller(name, device_index, port, sink, channel, settings,
                            has_touchpad=info is None or info.has_touchpad, now=self.clock())
            if calibration:
                self._apply_calibration(c, calibration)
            c.next_due = self.clock()
            self.controllers[name] = c
            self._emit('connected', name, True)
            self._emit('status', name, "Data thread started")
        self._wake.set()

    def disconnect(self, name):
        with self._lock:
            self._disconnect(name)

    def set_settings(self, name, settings):
        with self._lock:
            c = self.controllers.get(name)
            if c is None:
                return
            c.settings = settings
            if c.mode != RANGE:
                # Table ranges win, as before (dims not in the table are kept).
                c.range_dict.update(settings.range_rows())

    def set_channel(self, name, channel):
        with self._lock:
            if name in self.controllers:
                self.controllers[name].channel = channel

    def set_calibration(self, name, calibration):
        with self._lock:
            c = self.controllers.get(name)
            if c is not None:
                self._apply_calibration(c, calibration)

    def get_calibration(self, name):
        """{'range_dict', 'angle_offsets'} copy, or None if not connected."""
        with self._lock:
            c = self.controllers.get(name)
            if c is None:
                return None
            return {'range_dict': copy.deepcopy(c.range_dict),
                    'angle_offsets': dict(c.angle_offsets)}

    def set_range_set(self, on, names=None):
        """The Range Set Mode menu toggle, for the named controllers (default all)."""
        with self._lock:
            for name, c in self.controllers.items():
                if names is None or name in names:
                    c.manual_range = bool(on)
        self._wake.set()

    def set_distance(self, cfg):
        with self._lock:
            if cfg.port != self._dist_port or not cfg.enabled:
                self._close_distance_port()
            if cfg.enabled and cfg.port and self._dist_sink is None:
                self._dist_sink = self.ports.acquire(cfg.port)
                self._dist_port = cfg.port
            if (cfg.controller_a, cfg.controller_b) != (self.distance.controller_a, self.distance.controller_b):
                self._dist_poses = [None, None]
            self.distance = cfg
        self._wake.set()

    def set_rate_limit(self, per_second):
        """CC messages a second, all controllers and the distance output together. 0: no limit."""
        with self._lock:
            self.limiter.set_rate(per_second)

    def rate_limit(self):
        with self._lock:
            return self.limiter.rate

    def is_connected(self, name):
        with self._lock:
            return name in self.controllers

    def mode(self, name):
        with self._lock:
            c = self.controllers.get(name)
            return c.mode if c else None

    def debug_state(self):
        """Per-controller snapshot for the debug console."""
        with self._lock:
            return {n: {'mode': c.mode, 'enable_send': c.enable_send, 'pose': dict(c.pose or {}),
                        'values': dict(c.values), 'range_dict': copy.deepcopy(c.range_dict),
                        'angle_offsets': dict(c.angle_offsets)}
                    for n, c in self.controllers.items()}

    def drain_events(self):
        with self._lock:
            ev, self._events = self._events, []
        return ev

    def start(self):
        if self._thread is not None:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name='m2m-engine', daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        with self._lock:
            for name in list(self.controllers):
                self._disconnect(name)
            self._close_distance_port()
            self.ports.close_all()
            self.source.close()

    # ---------- worker ----------

    def _loop(self):
        while self._running:
            with self._lock:
                wait = self._time_to_next(self.clock())
            if wait > 0:
                self._wake.wait(wait)
            self._wake.clear()
            if not self._running:
                break
            self.tick()

    def _time_to_next(self, now):
        dues = [c.next_due for c in self.controllers.values()]
        if self.distance.enabled and self._dist_sink is not None:
            dues.append(self._dist_next)
        if not dues:
            return 0.1
        return max(0.0, min(dues) - now)

    def tick(self, now=None):
        """Run whatever is due. Called by the worker thread, or directly by tests."""
        with self._lock:
            now = self.clock() if now is None else now
            due = sorted((c for c in self.controllers.values() if c.next_due <= now), key=lambda c: c.last_sent)
            dist_due = (self.distance.enabled and self._dist_sink is not None
                        and self._dist_next <= now)
            if not due and not dist_due:
                return
            try:
                poses = self.source.poll()
            except Exception as exc:
                for c in due:
                    self._fail(c, exc)
                return
            for c in due:
                try:
                    self._step(c, poses, now)
                except Exception as exc:
                    self._fail(c, exc)
                    continue
                c.next_due += c.interval
                if c.next_due <= now:
                    c.next_due = now + c.interval
            if dist_due:
                try:
                    self._distance_step(now)
                except Exception as exc:
                    self._emit('error', 'distance', f"Distance: {exc}")
                self._dist_next = now + max(1, self.distance.interval_ms) / 1000.0

    # ---------- controller state machine ----------

    def _pose(self, c, raw):
        s = c.settings
        return mapping.pose_from_raw(raw.matrix, raw.velocity, c.angle_offsets,
                                     -1 if s.roll_x_flip else 1, -1 if s.roll_y_flip else 1)

    def _step(self, c, poses, now):
        s = c.settings
        r = self.source.read_input(c.device_index)
        inp = mapping.input_state(r.trigger, r.trackpad_touched, r.buttons_pressed, s.invert_toggle)
        raw = poses.get(c.device_index)
        pose = self._pose(c, raw) if raw is not None else None
        if pose is not None:
            c.pose = pose
            c.note_motion(raw.matrix, r.trigger, now)
        if not c.has_touchpad:
            inp['enable_send'] = True
        c.enable_send = inp['enable_send']
        self._track_lost(c, pose is not None, now)
        want_range = inp['button'] == mapping.RANGE_SET_BUTTON or c.manual_range

        if c.mode == IDLE:
            if want_range and pose is not None:
                c.angle_offsets = {'yaw': 0, 'pitch': 0, 'roll': 0}
                c.angle_offsets = mapping.angle_zero_offsets(self._pose(c, raw))
                pose = c.pose = self._pose(c, raw)
                c.range_dict = mapping.new_range_dict(pose)
                self._set_mode(c, RANGE)
                self._emit('status', c.name, "Entering range set mode")
            elif pose is not None and inp['enable_send']:
                self._set_mode(c, ACTIVE)
                self._emit('status', c.name, "Active mode enabled")
                if s.mobile_box_mode and c.last_pose is not None:
                    mapping.recentre_box(c.range_dict, pose, c.last_pose)
                c._reset_active()
                c.last_motion = now
                self._active_step(c, pose, inp, now)

        elif c.mode == RANGE:
            if pose is not None:
                mapping.grow_range_dict(c.range_dict, pose)
            if not want_range:
                self._set_mode(c, IDLE)
                self._emit('status', c.name, "Exiting range set mode")
                self._emit('calibration', c.name, {'range_dict': copy.deepcopy(c.range_dict),
                                                   'angle_offsets': dict(c.angle_offsets)})

        elif c.mode == ACTIVE:
            if c.manual_range:
                c.last_pose = c.pose
                self._set_mode(c, IDLE)
                self._emit('status', c.name, "Active mode exited with manual bypass")
            elif not inp['enable_send']:
                c.last_pose = c.pose
                self._set_mode(c, IDLE)
                self._emit('status', c.name, "Active mode disabled")
            elif pose is not None:
                self._active_step(c, pose, inp, now)

    def _active_step(self, c, pose, inp, now):
        s = c.settings
        still = c.is_still(now)
        if not still and not c.sending:
            c.sending = True
            self._emit('status', c.name, "Data changed, resuming MIDI sending")
            self._emit('state', c.name, ACTIVE)
        elif still and c.sending:
            c.sending = False
            self._emit('status', c.name, "No data change for timeout period, pausing MIDI sending")
            self._emit('state', c.name, 'paused')
        if not c.sending:
            return

        trigger = inp['trigger']
        inverts = s.invert_map()
        resend_s = s.resend_ms / 1000.0 if s.resend_ms else None
        ccs = s.cc_map()
        if c.force is None:
            c.force = set(ccs.values())
        waiting = []
        for dim, cc in ccs.items():
            if dim != 'trigger' and (dim not in pose or dim not in c.range_dict):
                continue
            value = mapping.scale_value(dim, pose, trigger, c.range_dict,
                                        invert=inverts.get(dim, False), enable_half_y=s.half_y_mode)
            if dim == 'y' and s.haptic:
                c.haptic_counter += 1
                if c.haptic_counter > 10 and value > 40:
                    self.source.haptic(c.device_index, int(value - 40) * 30)
                    c.haptic_counter = 0
            if self.filter.wants(c.sink, c.channel, cc, value, force=cc in c.force, resend_s=resend_s):
                waiting.append((self.filter.last_time(c.sink, c.channel, cc), cc, value))
            c.values[dim] = value
        waiting.sort(key=lambda w: (w[0] is not None, w[0] or 0.0))     # never sent first, then the oldest
        for i, (_, cc, value) in enumerate(waiting):
            if not self.limiter.take(now):
                self.held_back += len(waiting) - i
                break
            self.filter.send(c.sink, c.channel, cc, value, force=True)
            c.force.discard(cc)
            c.last_sent = now
        if now - c.last_values_emit >= self.values_period:
            c.last_values_emit = now
            self._emit('values', c.name, dict(c.values))

    def _track_lost(self, c, seen, now):
        """Report a device that is off or out of sight, so 'sending' is not shown while nothing is sent."""
        if seen:
            c.last_seen = now
            if c.lost:
                c.lost = False
                self._emit('state', c.name, 'paused' if c.mode == ACTIVE and not c.sending else c.mode)
        elif not c.lost and now - c.last_seen > LOST_S:
            c.lost = True
            self._emit('state', c.name, 'lost')

    # ---------- distance ----------

    def _distance_step(self, now):
        d = self.distance
        a, b = self.controllers.get(d.controller_a), self.controllers.get(d.controller_b)
        if a is None or b is None or (a.is_still(now) and b.is_still(now)):
            return
        if a.enable_send or b.enable_send or not (d.require_a and d.require_b):
            if a.enable_send or not d.require_a:
                self._dist_poses[0] = a.pose
            if b.enable_send or not d.require_b:
                self._dist_poses[1] = b.pose
            pa, pb = self._dist_poses
            if pa is None or pb is None:
                return
            dist, cc = mapping.distance_cc(pa, pb, d.range_m, d.invert)
            if self.filter.wants(self._dist_sink, d.channel, d.cc, cc):
                if not self.limiter.take(now):
                    self.held_back += 1
                    return
                self.filter.send(self._dist_sink, d.channel, d.cc, cc)
            self._emit('distance', 'distance', {'distance': dist, 'cc': cc})

    # ---------- helpers ----------

    def _apply_calibration(self, c, cal):
        if cal.get('angle_offsets'):
            c.angle_offsets = dict(cal['angle_offsets'])
        if cal.get('range_dict'):
            c.range_dict = copy.deepcopy(cal['range_dict'])

    def _disconnect(self, name):
        c = self.controllers.pop(name, None)
        if c is None:
            return
        self.filter.forget(c.port)
        self.ports.release(c.port)
        self._emit('connected', name, False)
        self._emit('status', name, "Data thread stopped")

    def _close_distance_port(self):
        if self._dist_sink is not None:
            self.filter.forget(self._dist_port)
            self.ports.release(self._dist_port)
        self._dist_sink = None
        self._dist_port = None

    def _fail(self, c, exc):
        self._emit('error', c.name, f"Error in {c.name}: {exc}")
        self._disconnect(c.name)

    def _set_mode(self, c, mode):
        c.mode = mode
        self._emit('state', c.name, mode)

    def _emit(self, kind, name, data):
        self._events.append(Event(kind, name, data))
