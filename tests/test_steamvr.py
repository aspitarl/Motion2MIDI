import json

import pytest

from m2m.utils import steamvr

USER = {'DesktopUI': {'pairing': '1,2'}, 'steamvr': {'installID': '5', 'requireHmd': True}}


@pytest.fixture
def settings(tmp_path, monkeypatch):
    path = tmp_path / 'steamvr.vrsettings'
    path.write_text(json.dumps(USER), encoding='utf-8')
    paths = tmp_path / 'openvrpaths.vrpath'
    paths.write_text(json.dumps({'config': [str(tmp_path)]}), encoding='utf-8')
    monkeypatch.setattr(steamvr, 'openvr_paths_file', lambda: str(paths))
    monkeypatch.setattr(steamvr, 'steamvr_running', lambda: False)
    return path


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def test_no_hmd_changes_only_its_keys_and_keeps_a_backup(settings, tmp_path):
    assert steamvr.main(['no_hmd']) == 0
    new = read(settings)
    assert steamvr.is_no_hmd(new)
    assert new['DesktopUI'] == USER['DesktopUI'] and new['steamvr']['installID'] == '5'
    assert read(tmp_path / 'steamvr.vrsettings.m2m-backup') == USER


def test_normal_removes_the_no_hmd_values_only(settings):
    steamvr.main(['no_hmd'])
    assert steamvr.main(['normal']) == 0
    assert read(settings) == {'DesktopUI': {'pairing': '1,2'}, 'steamvr': {'installID': '5'}}


def test_normal_leaves_other_values_alone(settings):
    before = settings.read_bytes()
    assert steamvr.main(['normal']) == 0
    assert settings.read_bytes() == before


def test_refuses_while_steamvr_runs(settings, monkeypatch, capsys):
    monkeypatch.setattr(steamvr, 'steamvr_running', lambda: True)
    before = settings.read_bytes()
    assert steamvr.main(['no_hmd']) == 1
    assert settings.read_bytes() == before
    assert 'Close it' in capsys.readouterr().err


def test_broken_settings_are_not_overwritten(settings, capsys):
    settings.write_text('{oops', encoding='utf-8')
    assert steamvr.main(['no_hmd']) == 1
    assert settings.read_text(encoding='utf-8') == '{oops'
    assert 'not valid JSON' in capsys.readouterr().err
