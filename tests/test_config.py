import glob
import json
import os

import pytest

from m2m.core.config import ControllerSettings, MappingRow, snapshot_settings

SETTINGS = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'm2m', 'settings')
PRESETS = sorted(glob.glob(os.path.join(SETTINGS, 'tracker_presets', '*.json')))
SNAPSHOTS = sorted(glob.glob(os.path.join(SETTINGS, 'snapshots', '*.json')))


def test_files_found():
    assert len(PRESETS) >= 8 and len(SNAPSHOTS) >= 10


@pytest.mark.parametrize('path', PRESETS, ids=os.path.basename)
def test_preset_round_trip(path):
    d = json.load(open(path, encoding='utf-8'))
    assert ControllerSettings.from_dict(d).to_dict() == d


@pytest.mark.parametrize('path', SNAPSHOTS, ids=os.path.basename)
def test_snapshot_controllers_round_trip(path):
    snap = json.load(open(path, encoding='utf-8'))
    for c, s in zip(snap['controllers'], snapshot_settings(snap)):
        assert s.to_dict() == c['settings_data']


def test_new_optional_key_only_written_when_set():
    s = ControllerSettings()
    assert 'resend_ms' not in s.to_dict()
    assert s.with_(resend_ms=500).to_dict()['resend_ms'] == 500


def test_cc_map_send_solo_and_cc0():
    rows = (MappingRow('x', 22), MappingRow('y', 23, send=False), MappingRow('z', 0),
            MappingRow('roll', 25))
    s = ControllerSettings(rows=rows)
    assert s.cc_map() == {'x': 22, 'roll': 25}
    s2 = s.with_(rows=rows[:3] + (MappingRow('roll', 25, solo=True),))
    assert s2.cc_map() == {'roll': 25}


def test_with_ranges():
    s = ControllerSettings(rows=(MappingRow('x', 22, min_range=0, max_range=1),))
    s2 = s.with_ranges({'x': {'min': -1, 'max': 2}, 'y': {'min': 0, 'max': 1}})
    assert (s2.rows[0].min_range, s2.rows[0].max_range) == (-1, 2)
