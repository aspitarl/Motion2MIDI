"""SimSource: fake controllers for running and testing without SteamVR.

With script=True (the default for `motion2midi --sim`) each device moves in a
slow loop, the trigger ramps, and the trackpad is touched 6 s out of every 8 s.
With script=False nothing moves; tests set poses and buttons directly.
"""
import math
import time

from m2m.core.tracking import DeviceInfo, RawInput, RawPose, TrackingSource

# Serials match the real controllers so saved snapshots find them.
DEFAULT_DEVICES = (
    DeviceInfo(1, 'LHR-8A2F6CBD', 'Left Controller'),
    DeviceInfo(2, 'LHR-FB867046', 'Right Controller'),
)


def pose_matrix(x, y, z, yaw_deg=0.0, roll_deg=0.0):
    """3x4 matrix: rotation about y (yaw) then about z (roll), then translation."""
    a, b = math.radians(yaw_deg), math.radians(roll_deg)
    ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    # R = Rz(b) @ Ry(a)
    r = [[cb * ca, -sb, cb * sa],
         [sb * ca, cb, sb * sa],
         [-sa, 0.0, ca]]
    return [r[0] + [x], r[1] + [y], r[2] + [z]]


class SimDevice:
    def __init__(self, info):
        self.info = info
        self.matrix = pose_matrix(0.0, 1.2, 0.0)
        self.velocity = (0.0, 0.0, 0.0)
        self.valid = True
        self.trigger = 0.0
        self.touched = False
        self.buttons = 0

    def set_pose(self, x, y, z, yaw=0.0, roll=0.0, velocity=(0.0, 0.0, 0.0)):
        self.matrix = pose_matrix(x, y, z, yaw, roll)
        self.velocity = tuple(velocity)

    def press_b(self, on=True):
        self.buttons = 2 if on else 0


class SimSource(TrackingSource):
    def __init__(self, devices=DEFAULT_DEVICES, script=True, clock=time.monotonic):
        self.sim = {d.index: SimDevice(d) for d in devices}
        self.script = script
        self.clock = clock
        self.t0 = clock()
        self.haptics = []           # (index, duration_us) log

    def device(self, index):
        return self.sim[index]

    def devices(self):
        return [d.info for d in self.sim.values()]

    def _run_script(self):
        t = self.clock() - self.t0
        for n, d in enumerate(self.sim.values()):
            ph = t * 0.5 + n * 1.7
            x = 0.3 * math.sin(ph) + (0.4 if n else -0.4)
            y = 1.2 + 0.25 * math.sin(ph * 0.7)
            z = 0.2 * math.cos(ph)
            d.set_pose(x, y, z, yaw=40 * math.sin(ph * 0.3), roll=60 * math.sin(ph * 0.5),
                       velocity=(0.15 * math.cos(ph), 0.09 * math.cos(ph * 0.7), -0.1 * math.sin(ph)))
            d.trigger = 1.0 if (t + n) % 5 > 4 else min(1.0, ((t + n) % 5) / 4)
            d.touched = (t + 2 * n) % 8 < 6

    def poll(self):
        if self.script:
            self._run_script()
        return {i: RawPose(d.matrix, d.velocity) for i, d in self.sim.items() if d.valid}

    def read_input(self, index):
        d = self.sim[index]
        return RawInput(trigger=d.trigger, trackpad_touched=d.touched, buttons_pressed=d.buttons)

    def haptic(self, index, duration_us):
        self.haptics.append((index, duration_us))
