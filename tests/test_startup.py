"""What the app does when SteamVR can't be used."""
import argparse
import types

import pytest

pytest.importorskip('PyQt5')
from PyQt5 import QtWidgets  # noqa: E402

from m2m import app  # noqa: E402
from m2m.core import tracking  # noqa: E402


class OpenVRError(Exception):
    pass


class InitError_Init_HmdNotFound(OpenVRError):
    pass


class InitError_Init_PathRegistryNotFound(OpenVRError):
    pass


def fake_openvr(monkeypatch, error):
    def init(_):
        raise error
    m = types.SimpleNamespace(init=init, VRApplication_Other=3,
                              error_code=types.SimpleNamespace(OpenVRError=OpenVRError))
    monkeypatch.setitem(__import__('sys').modules, 'openvr', m)


def test_no_headset_says_how_to_switch(monkeypatch):
    fake_openvr(monkeypatch, InitError_Init_HmdNotFound())
    with pytest.raises(tracking.TrackingError, match='steamvr-mode.bat no_hmd'):
        tracking.OpenVRSource()


def test_other_errors_name_the_cause(monkeypatch):
    fake_openvr(monkeypatch, InitError_Init_PathRegistryNotFound())
    with pytest.raises(tracking.TrackingError, match='PathRegistryNotFound'):
        tracking.OpenVRSource()


def test_connect_retries_until_the_user_closes(monkeypatch):
    fake_openvr(monkeypatch, InitError_Init_HmdNotFound())
    box = QtWidgets.QMessageBox
    answers = [box.Retry, box.Close]
    monkeypatch.setattr(box, 'critical', lambda *a: answers.pop(0))
    assert app.connect(argparse.Namespace(sim=False, fake_midi=True)) is False
    assert answers == []
