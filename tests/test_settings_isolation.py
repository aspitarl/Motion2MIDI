"""The test run must not write the app's real settings (the registry on Windows, ~/.config on Linux)."""
import os
import re

import pytest

pytest.importorskip('PyQt5')
from PyQt5 import QtCore  # noqa: E402

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'm2m')


def inside(path, root):
    path, root = os.path.abspath(path), os.path.abspath(root)
    return os.path.commonpath([path, root]) == root


def test_the_apps_settings_go_to_a_temporary_folder(qsettings_root):
    s = QtCore.QSettings('Motion2MIDI', 'Motion2MIDI')      # the call the main window makes
    s.setValue('follow_live', False)
    s.sync()
    assert s.format() == QtCore.QSettings.IniFormat         # not the registry
    assert inside(s.fileName(), qsettings_root) and os.path.exists(s.fileName())


def test_the_app_creates_its_settings_in_the_way_the_test_run_redirects():
    """conftest swaps QtCore.QSettings; a QSettings imported another way would escape it."""
    for folder, _, files in os.walk(APP):
        for name in files:
            if name.endswith('.py'):
                text = open(os.path.join(folder, name), encoding='utf-8').read()
                assert not re.search(r'(?<!QtCore\.)\bQSettings\(', text), f'{name}: use QtCore.QSettings(...)'
                assert not re.search(r'import[^\n]*\bQSettings\b', text), f'{name}: use QtCore.QSettings(...)'
