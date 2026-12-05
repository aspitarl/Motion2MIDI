import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')


def _fake_openvr():
    """Just enough of pyopenvr for importing the legacy code in tests (no SteamVR here)."""
    m = types.ModuleType('openvr')
    m.VRApplication_Other = 3
    m.TrackingUniverseStanding = 1
    m.k_unMaxTrackedDeviceCount = 64
    m.TrackedDeviceClass_Controller = 2
    m.TrackedDeviceClass_GenericTracker = 3
    m.Prop_SerialNumber_String = 1002
    m.Prop_ModelNumber_String = 1001
    m.init = lambda *a, **k: None
    return m


try:
    import openvr  # noqa: F401
except ImportError:
    sys.modules['openvr'] = _fake_openvr()
