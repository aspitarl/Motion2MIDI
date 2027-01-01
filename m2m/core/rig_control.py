"""Rig control: a few commands over UDP on this PC only (127.0.0.1), for a rig's orchestrator. No Qt here.

    /m2m/state id            -> lines `rate=30` and one per direction: `cc=23 on Controller 1 y`
    /m2m/send id CC 1|0      -> turn every direction with that CC on or off; the answer is read back
    /m2m/rate id [N]         -> the rate limit (CC messages a second, all controllers together; 0 = none)

Answers: `/reply id ok|error text`. OSC messages with int and string arguments only (the small codec below).
If nothing talks to it, nothing changes: Motion2MIDI keeps sending what it sends. See docs/rig-control.md.
"""
import logging
import os
import socket
import struct
import threading

HOST = '127.0.0.1'
PORT = 7730
log = logging.getLogger(__name__)


# ---------- OSC, just enough ----------

def _pad(b):
    b += b'\0'
    return b + b'\0' * (-len(b) % 4)


def encode(addr, args):
    tags, body = ',', b''
    for a in args:
        if isinstance(a, bool) or not isinstance(a, (int, str)):
            raise TypeError('only int and str arguments')
        if isinstance(a, int):
            tags += 'i'
            body += struct.pack('>i', a)
        else:
            tags += 's'
            body += _pad(a.replace('\0', '').encode('utf-8'))
    return _pad(addr.encode('utf-8')) + _pad(tags.encode('ascii')) + body


def _read_str(data, pos):
    end = data.index(b'\0', pos)
    return data[pos:end].decode('utf-8'), (end + 4) & ~3


def decode(data):
    """(address, arguments); ValueError for anything else."""
    if len(data) % 4:
        raise ValueError('length is not a multiple of 4')
    addr, pos = _read_str(data, 0)
    tags, pos = _read_str(data, pos)
    if not addr.startswith('/') or not tags.startswith(','):
        raise ValueError('not an OSC message')
    args = []
    for t in tags[1:]:
        if t == 'i':
            if pos + 4 > len(data):
                raise ValueError('int past the end')
            args.append(struct.unpack('>i', data[pos:pos + 4])[0])
            pos += 4
        elif t == 's':
            s, pos = _read_str(data, pos)
            args.append(s)
        else:
            raise ValueError('unsupported type ' + t)
    if pos != len(data):
        raise ValueError('bytes left over')
    return addr, args


# ---------- the commands, on plain data ----------

class CommandError(Exception):
    pass


def state_text(rate, controllers):
    """controllers: [(name, rows, sending {dim: cc}, connected)] with rows as in a preset's dataframe."""
    lines = [f'rate={rate}']
    for name, rows, sending, connected in controllers:
        for r in rows:
            on = sending.get(r['dim']) == r['CC']
            lines.append(f"cc={r['CC']} {'on' if on else 'off'} {name} {r['dim']}{'' if connected else ' (not connected)'}")
    return '\n'.join(lines)


def parse_send(args):
    if len(args) != 2:
        raise CommandError('send takes a CC number and 1 or 0')
    try:
        cc, on = int(args[0]), int(args[1])
    except (TypeError, ValueError):
        raise CommandError('send takes a CC number and 1 or 0') from None
    if not 0 <= cc <= 127 or on not in (0, 1):
        raise CommandError('send takes a CC number (0 to 127) and 1 or 0')
    return cc, bool(on)


def parse_rate(args):
    if not args:
        return None
    try:
        n = int(args[0])
    except (TypeError, ValueError):
        raise CommandError('rate is a whole number of messages a second (0 = no limit)') from None
    if not 0 <= n <= 2000 or len(args) > 1:
        raise CommandError('rate is 0 to 2000 messages a second (0 = no limit)')
    return n


# ---------- the server ----------

class RigControl:
    """Answers commands on its own thread. handler(command, args) -> text, or raises CommandError."""

    def __init__(self, handler, port=PORT):
        self.handler = handler
        self.port = port
        self.sock = None
        self._thread = None

    def start(self):
        """Listen. Returns False (and logs) if the port is taken, e.g. by a second Motion2MIDI."""
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind((HOST, self.port))
        except OSError as e:
            s.close()
            log.warning('rig control: cannot listen on %s:%s (%s)', HOST, self.port, e)
            return False
        self.sock = s
        self.port = s.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, name='m2m-rig-control', daemon=True)
        self._thread.start()
        return True

    def stop(self):
        s, self.sock = self.sock, None
        if s is not None:
            try:
                s.sendto(b'', (HOST, self.port))     # wakes the thread
            except OSError:
                pass
            if self._thread is not None:
                self._thread.join(timeout=2)
            s.close()
        self._thread = None

    def _serve(self):
        s = self.sock
        while self.sock is s:
            try:
                data, sender = s.recvfrom(65536)
            except OSError:        # closed, or Windows reporting a client that left
                if self.sock is not s:
                    return
                continue
            if not data or self.sock is not s:
                continue
            try:
                addr, args = decode(data)
            except ValueError:
                continue
            if not addr.startswith('/m2m/') or not args or not isinstance(args[0], int):
                continue
            req_id, args = args[0], args[1:]
            try:
                ok, text = 'ok', str(self.handler(addr[len('/m2m/'):], args))
            except CommandError as e:
                ok, text = 'error', str(e)
            except Exception as e:     # a bug must not stop the server
                log.exception('rig control %s %s', addr, args)
                ok, text = 'error', f'Motion2MIDI bug: {e!r}'
            try:
                s.sendto(encode('/reply', [req_id, ok, text]), sender)
            except OSError as e:
                log.warning('rig control: could not answer: %s', e)


def request(port, command, args=(), timeout=2.0):
    """For tests and tools: (ok, text), or None without an answer."""
    req_id = int.from_bytes(os.urandom(3), 'big')
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind((HOST, 0))
        s.settimeout(timeout)
        s.sendto(encode('/m2m/' + command, [req_id, *args]), (HOST, port))
        try:
            while True:
                data, _ = s.recvfrom(65536)
                addr, reply = decode(data)
                if addr == '/reply' and reply[0] == req_id:
                    return reply[1] == 'ok', reply[2]
        except (OSError, ValueError):
            return None
