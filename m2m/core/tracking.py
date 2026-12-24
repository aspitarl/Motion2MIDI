"""Tracking sources: where poses and button states come from.

TrackingSource is the interface the engine uses. OpenVRSource wraps SteamVR
(one openvr.init for the whole app, one pose fetch per tick for all devices).
sim.SimSource is a fake for running without SteamVR.
"""
from dataclasses import dataclass

# Friendly names for known serial numbers (from the old Device.get_model).
DEVICE_NAMES = {
    'LHR-8A2F6CBD': 'Left Controller',
    'LHR-1AB39A86': 'Left Vive',
    'LHR-FB867046': 'Right Controller',
    'LHR-4A9CEADD': 'Right Vive',
}


@dataclass(frozen=True)
class DeviceInfo:
    index: int
    serial: str
    model: str          # friendly name if known, else the model number
    has_touchpad: bool = True   # False for trackers: they send whenever they move

    @property
    def label(self):
        """'Left Controller (Dev. 2)'. Old snapshots stored the same text with a trailing ': ',
        and still match (by serial first, then by this text)."""
        return "{} (Dev. {})".format(self.model, self.index)


@dataclass
class RawPose:
    matrix: list        # 3x4 device-to-absolute matrix
    velocity: tuple     # (vx, vy, vz)


@dataclass
class RawInput:
    trigger: float
    trackpad_touched: bool
    buttons_pressed: int


class TrackingSource:
    """Interface. All methods are called from the engine thread only."""

    def devices(self):
        """List of DeviceInfo for connected controllers and trackers."""
        raise NotImplementedError

    def poll(self):
        """Fetch all poses once. Returns {index: RawPose} for valid poses."""
        raise NotImplementedError

    def read_input(self, index):
        """RawInput for one device."""
        raise NotImplementedError

    def haptic(self, index, duration_us):
        pass

    def close(self):
        pass


def friendly_model(serial, model_number):
    return DEVICE_NAMES.get(serial, model_number)


class TrackingError(Exception):
    """SteamVR could not be used. The text is for the user."""


class OpenVRSource(TrackingSource):
    def __init__(self):
        import openvr  # only needed with real hardware
        self._openvr = openvr
        try:
            self.ovr = openvr.init(openvr.VRApplication_Other)
        except openvr.error_code.OpenVRError as e:
            name = type(e).__name__
            if 'HmdNotFound' in name:
                raise TrackingError(
                    'SteamVR found no headset. To use controllers and trackers without one, close SteamVR, run '
                    '"steamvr-mode.bat no_hmd" in the Motion2MIDI repository, and start SteamVR again.'
                    f'\n\n({name})') from e
            raise TrackingError(f'Could not connect to SteamVR. Is it installed and running?\n\n({name}: {e})') from e

    def devices(self):
        ovr, openvr = self.ovr, self._openvr
        poses = ovr.getDeviceToAbsoluteTrackingPose(
            openvr.TrackingUniverseStanding, 0, openvr.k_unMaxTrackedDeviceCount)
        keep = (openvr.TrackedDeviceClass_Controller, openvr.TrackedDeviceClass_GenericTracker)
        found = []
        for i in range(openvr.k_unMaxTrackedDeviceCount):
            if poses[i].bDeviceIsConnected and ovr.getTrackedDeviceClass(i) in keep:
                serial = str(ovr.getStringTrackedDeviceProperty(i, openvr.Prop_SerialNumber_String))
                model = str(ovr.getStringTrackedDeviceProperty(i, openvr.Prop_ModelNumber_String))
                found.append(DeviceInfo(i, serial, friendly_model(serial, model),
                                        ovr.getTrackedDeviceClass(i) == openvr.TrackedDeviceClass_Controller))
        return found

    def poll(self):
        openvr = self._openvr
        poses = self.ovr.getDeviceToAbsoluteTrackingPose(
            openvr.TrackingUniverseStanding, 0, openvr.k_unMaxTrackedDeviceCount)
        out = {}
        for i in range(openvr.k_unMaxTrackedDeviceCount):
            p = poses[i]
            if p.bPoseIsValid:
                m = p.mDeviceToAbsoluteTracking
                out[i] = RawPose([[m[r][c] for c in range(4)] for r in range(3)],
                                 (p.vVelocity.v[0], p.vVelocity.v[1], p.vVelocity.v[2]))
        return out

    def read_input(self, index):
        _, st = self.ovr.getControllerState(index)
        return RawInput(trigger=st.rAxis[1].x,
                        trackpad_touched=bool(st.ulButtonTouched >> 32 & 1),
                        buttons_pressed=st.ulButtonPressed)

    def haptic(self, index, duration_us):
        self.ovr.triggerHapticPulse(index, 0, int(duration_us))

    def close(self):
        try:
            self._openvr.shutdown()
        except Exception:
            pass
