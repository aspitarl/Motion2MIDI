import atexit
import os
import shutil
import sys
import tempfile
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['M2M_RIG_PORT'] = '0'     # each window's rig control on a free port, never a running Motion2MIDI's


def _isolate_qsettings():
    """Send the app's QSettings to a throw-away folder for the whole run.

    The app writes window geometry and the follow-Live switch with QtCore.QSettings('Motion2MIDI', 'Motion2MIDI').
    That constructor always uses the native format: the registry on Windows, ~/.config on Linux, and
    QSettings.setDefaultFormat / setPath cannot move the registry. So QtCore.QSettings itself is replaced by a
    subclass that opens the same name as an .ini file in a temporary folder. The app must therefore create its
    settings as QtCore.QSettings(...); tests/test_settings_isolation.py checks that.
    Runs when conftest is imported, before any test can create a QSettings.
    """
    try:
        from PyQt5 import QtCore
    except ImportError:
        return None
    root = tempfile.mkdtemp(prefix='m2m-qsettings-')
    real = QtCore.QSettings
    real.setPath(real.IniFormat, real.UserScope, root)

    class TempSettings(real):
        def __init__(self, organization, application='', *args):
            super().__init__(real.IniFormat, real.UserScope, organization, application, *args)

    QtCore.QSettings = TempSettings
    atexit.register(shutil.rmtree, root, ignore_errors=True)
    return root


QSETTINGS_ROOT = _isolate_qsettings()


@pytest.fixture(scope='session')
def qsettings_root():
    return QSETTINGS_ROOT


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
