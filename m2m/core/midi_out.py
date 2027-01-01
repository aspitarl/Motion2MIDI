"""MIDI output: port opening, the send-on-change filter and the rate limit."""
import re
import time


def find_port(wanted, names):
    """Index of a saved port in names, or -1. The number Windows adds at the end changes when devices come and go, so
    without an exact match the name before it decides, if only one port has it."""
    if wanted in names:
        return names.index(wanted)

    def base(n):
        return re.sub(r'\s+\d+$', '', n)
    same = [i for i, n in enumerate(names) if base(n) == base(wanted)]
    return same[0] if len(same) == 1 else -1


class MidiSink:
    """One open output port. send() takes a channel (0-15), CC number and value."""

    def send_cc(self, channel, cc, value):
        raise NotImplementedError

    def close(self):
        pass


class MidoSink(MidiSink):
    def __init__(self, port_name):
        import mido
        self._mido = mido
        self.name = port_name
        self.port = mido.open_output(port_name)

    def send_cc(self, channel, cc, value):
        self.port.send(self._mido.Message('control_change', channel=channel, control=cc, value=value))

    def close(self):
        self.port.close()


class ListSink(MidiSink):
    """Records messages; for tests and the simulator without MIDI ports."""

    def __init__(self, port_name='test'):
        self.name = port_name
        self.sent = []
        self.closed = False

    def send_cc(self, channel, cc, value):
        self.sent.append((channel, cc, value))

    def close(self):
        self.closed = True


class PortPool:
    """Opens each named port once and shares it (several controllers may use one port)."""

    def __init__(self, opener=MidoSink):
        self.opener = opener
        self._ports = {}
        self._refs = {}

    def acquire(self, name):
        if name not in self._ports:
            self._ports[name] = self.opener(name)
            self._refs[name] = 0
        self._refs[name] += 1
        return self._ports[name]

    def release(self, name):
        if name not in self._ports:
            return
        self._refs[name] -= 1
        if self._refs[name] <= 0:
            self._ports.pop(name).close()
            del self._refs[name]

    def close_all(self):
        for p in self._ports.values():
            p.close()
        self._ports.clear()
        self._refs.clear()


class ChangeFilter:
    """Sends a CC only when its value differs from the last value sent.

    Keyed by (port, channel, cc). force=True sends regardless (used when a
    controller becomes active). resend_s, if set, resends an unchanged value
    after that many seconds.
    """

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._last = {}

    def wants(self, sink, channel, cc, value, force=False, resend_s=None):
        """True if send() with these arguments would send."""
        prev = self._last.get((sink.name, channel, cc))
        if not force and prev is not None and prev[0] == value:
            if resend_s is None or self.clock() - prev[1] < resend_s:
                return False
        return True

    def last_time(self, sink, channel, cc):
        """When this CC was last sent, or None."""
        prev = self._last.get((sink.name, channel, cc))
        return None if prev is None else prev[1]

    def send(self, sink, channel, cc, value, force=False, resend_s=None):
        key = (sink.name, channel, cc)
        now = self.clock()
        if not self.wants(sink, channel, cc, value, force, resend_s):
            return False
        sink.send_cc(channel, cc, value)
        self._last[key] = (value, now)
        return True

    def forget(self, port_name):
        for k in [k for k in self._last if k[0] == port_name]:
            del self._last[k]


DEFAULT_RATE = 30   # messages a second, all outputs together [proposed; Live froze near 91/s, 21/s was fine]


class RateLimiter:
    """At most `rate` CC messages a second over all outputs, with a burst of a tenth of a second.

    0 or None: no limit. A message that has to wait is not queued: the engine sends the newest value once there is room.
    """

    def __init__(self, rate=DEFAULT_RATE, clock=time.monotonic):
        self.clock = clock
        self.set_rate(rate)

    def set_rate(self, rate):
        self.rate = int(rate) if rate else 0
        self.burst = max(1.0, self.rate / 10)
        self.tokens = self.burst
        self.last = None

    def take(self, now=None):
        """True if one message may go now (and counts it)."""
        if not self.rate:
            return True
        now = self.clock() if now is None else now
        if self.last is not None and now > self.last:
            self.tokens = min(self.burst, self.tokens + (now - self.last) * self.rate)
        self.last = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False
