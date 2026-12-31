"""Offscreen checks of the reworked window with simulated controllers and fake MIDI ports."""
import glob
import json
import os
import sys
import time

import pytest

pytest.importorskip('PyQt5')
from PyQt5 import QtWidgets  # noqa: E402

from m2m.core.sim import SimSource  # noqa: E402
from m2m.core.tracking import DeviceInfo  # noqa: E402
from m2m.gui import context  # noqa: E402

SNAPSHOTS = sorted(glob.glob(os.path.join(os.path.dirname(os.path.dirname(__file__)),
                                          'm2m', 'settings', 'snapshots', '*.json')))


@pytest.fixture(scope='module')
def window():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from m2m.gui.theme import apply_dark_theme
    apply_dark_theme(app)
    hook = sys.excepthook
    src = SimSource(script=False)
    ctx = context.init(fake_midi=True, source=src)
    from m2m.gui.main_window import MainWindow
    from m2m.gui.osc_handler import OSCPresetLayout
    OSCPresetLayout.start_osc_listener = lambda self: None     # no UDP port in tests: the real app may hold it
    w = MainWindow()
    w.add_controller()
    w.add_controller()
    w.show()
    spin(app, 0.1)
    yield app, w, ctx, src
    w._event_timer.stop()
    for r in w.rows:
        r.shutdown()
    context.shutdown()
    sys.excepthook = hook


def spin(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def test_rows_pick_different_devices(window):
    app, w, ctx, src = window
    assert [r.selected_device().serial for r in w.rows] == ['LHR-8A2F6CBD', 'LHR-FB867046']
    assert 'Left Controller → Left Controller 3' in w.rows[0].summary.text()


def test_connect_send_and_live_state(window):
    app, w, ctx, src = window
    for r in w.rows:
        r.connect_button.click()
    for d in src.sim.values():
        d.touched = True
        d.set_pose(0.0, 1.3, 0.1)
    spin(app, 0.4)
    r = w.rows[0]
    assert r.is_connected() and r.light.state == 'active' and r.state_label.text() == 'sending'
    assert ctx.engine.ports._ports[r.port_combo.currentText()].sent
    assert r.meters.values                      # header meters got values
    assert 'Controller 1: Active mode enabled' in w.log_view.toPlainText()


def test_settings_edit_reaches_engine(window):
    app, w, ctx, src = window
    r = w.rows[0]
    r.cb_haptic.setChecked(not r.cb_haptic.isChecked())
    assert ctx.engine.controllers[r.engine_id].settings.haptic == r.cb_haptic.isChecked()
    r.model.setData(r.model.index(0, 1), 99)          # CC of first row
    assert 99 in ctx.engine.controllers[r.engine_id].settings.cc_map().values()
    assert not r.dirty_label.isHidden()      # body is collapsed, so check the flag itself


def test_send_line_keeps_the_file_values(window):
    app, w, ctx, src = window
    r = w.rows[0]
    before = r.settings_dict()
    for tolerance, seconds, shown in ((0.05, 30, 30), (0.0, 10, 0)):
        r.apply_settings_dict({**before, 'invert_toggle': True, 'timeout_tolerance': tolerance,
                               'timeout_time': seconds})
        assert r.sp_timeout.value() == shown and r.send_combo.currentIndex() == 1
        d = r.settings_dict()
        assert (d['invert_toggle'], d['timeout_tolerance'], d['timeout_time']) == (True, tolerance, seconds)
    r.apply_settings_dict(before)
    assert r.settings_dict() == before


def test_tracker_shows_no_thumbpad_choice(window):
    app, w, ctx, src = window
    r = w.rows[0]
    assert not r.send_combo.isHidden() and r.send_always.isHidden()
    device = r._connected_device
    r._connected_device = DeviceInfo(9, 'T', 'Left Vive', has_touchpad=False)
    r._update_summary()
    assert r.send_combo.isHidden() and not r.send_always.isHidden()
    r._connected_device = device
    r._update_summary()


def test_calibrate_button_updates_table(window):
    app, w, ctx, src = window
    r = w.rows[0]
    d = src.device(r.selected_device().index)
    d.set_pose(0.1, 1.0, 0.1)
    r.calibrate_button.setChecked(True)
    spin(app, 0.2)
    assert r.light.state == 'range'
    d.set_pose(0.3, 1.4, 0.2)
    spin(app, 0.2)
    r.calibrate_button.setChecked(False)
    spin(app, 0.3)
    rows = {x['dim']: x for x in r.model.rows()}
    assert rows['y']['min_range'] == pytest.approx(1.0) and rows['y']['max_range'] == pytest.approx(1.4)


def test_distance_dock(window):
    app, w, ctx, src = window
    p = w.distance_panel
    p.port.setCurrentText('Contr Distance 4')
    p.channel.setValue(6)
    p.start.setChecked(True)
    spin(app, 0.3)
    sent = ctx.engine.ports._ports['Contr Distance 4'].sent
    assert sent and all(ch == 5 for ch, _, _ in sent)
    assert w.distance_line.isVisible() and 'distance' in w.distance_line.text()
    p.start.setChecked(False)


def test_expand_collapse_does_not_drift(window):
    app, w, ctx, src = window
    w.set_all_expanded(False)
    w.request_fit()
    spin(app, 0.1)
    h0 = w.height()
    for _ in range(4):
        w.rows[0].set_expanded(True)
        spin(app, 0.1)
        assert w.height() > h0
        w.rows[0].set_expanded(False)
        spin(app, 0.1)
        assert w.height() == h0
    for _ in range(3):
        w.log_dock.show()
        spin(app, 0.1)
        w.log_dock.hide()
        spin(app, 0.1)
    assert w.height() == h0


def test_compact_shrinks_and_restores_docks(window):
    app, w, ctx, src = window
    w.distance_dock.show()
    w.set_all_expanded(True)
    spin(app, 0.2)
    big = w.size()
    w.set_compact(True)
    spin(app, 0.2)
    assert w.height() < big.height()
    assert not w.distance_dock.isVisible() and not any(r.is_expanded() for r in w.rows)
    w.set_compact(False)
    spin(app, 0.2)
    assert w.distance_dock.isVisible()
    w.distance_dock.hide()


def test_snapshot_round_trip_with_layout(window):
    app, w, ctx, src = window
    w.rows[1].set_expanded(True)
    spin(app, 0.1)
    snap = json.loads(json.dumps(w.build_snapshot()))
    assert snap['app_state']['ui']['expanded'] == [False, True]
    w.rows[1].set_expanded(False)
    w.apply_snapshot(snap)
    spin(app, 0.1)
    assert w.rows[1].is_expanded()
    w.rows[1].set_expanded(False)


@pytest.mark.parametrize('path', SNAPSHOTS, ids=os.path.basename)
def test_every_snapshot_loads(window, path):
    app, w, ctx, src = window
    summary = w.load_snapshot_file(path)
    spin(app, 0.05)
    assert summary['errors'] == []
    assert len(w.rows) == summary['controller_slots']
    saved = w.build_snapshot()
    with open(path, encoding='utf-8') as fh:
        orig = json.load(fh)
    for a, b in zip(saved['controllers'], orig['controllers']):
        assert a['preset_name'] == b['preset_name']
        assert [r['dim'] for r in a['settings_data']['dataframe']] == \
               [r['dim'] for r in b['settings_data']['dataframe']]


def test_the_window_saves_its_settings_in_the_temporary_folder(window, qsettings_root):
    app, w, ctx, src = window
    w.follow_action.setChecked(False)           # the window writes 'follow_live' when this changes
    w.follow_action.setChecked(True)
    found = [os.path.join(d, f) for d, _, fs in os.walk(qsettings_root) for f in fs]
    assert any('follow_live' in open(f, encoding='utf-8').read() for f in found)


# ---------- following the Ableton set (Elation Station preset rule, 2026-12-15) ----------
import shutil  # noqa: E402

from m2m.gui import paths  # noqa: E402

REAL_SNAPSHOTS = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'm2m', 'settings', 'snapshots')


@pytest.fixture()
def follow(window, tmp_path, monkeypatch):
    """The shared window with two snapshot files copied to a temp folder (the real ones are never written)."""
    _, w, _, _ = window
    for name in ('alias', 'funky bass'):
        shutil.copy(os.path.join(REAL_SNAPSHOTS, name + paths.SNAPSHOT_SUFFIX), tmp_path)
    monkeypatch.setattr(paths, 'SNAPSHOTS_DIR', str(tmp_path))
    w.set_watcher.stop()
    w.follow_action.setChecked(True)
    w.refresh_snapshot_list()
    w.loaded_snapshot = ''
    w.refresh_snapshot_list()
    w.snapshot_combo.setCurrentIndex(-1)
    w.live_set = None
    w._followed = None
    w._last_check = None
    yield w, tmp_path
    w.follow_action.setChecked(True)


def test_set_change_loads_the_snapshot_named_after_it_ignoring_case(follow):
    w, _ = follow
    w.on_live_set('Alias')
    assert w.snapshot_combo.currentText() == 'alias'
    assert 'Live set: Alias' in w.live_label.text() and 'follow: on' in w.live_label.text()


def test_a_snapshot_only_shown_in_the_menu_is_never_overwritten(follow):
    """Until 2026-12-30 the menu showed the first snapshot at startup, and the first set change saved empty settings over it."""
    w, tmp = follow
    w.refresh_snapshot_list()
    assert w.snapshot_combo.currentText() == ''
    w.snapshot_combo.setCurrentText('alias')            # picked, not loaded
    before = (tmp / 'alias.snapshot.json').read_bytes()
    w.on_live_set('Funky Bass')
    assert w.loaded_snapshot == 'funky bass'
    assert (tmp / 'alias.snapshot.json').read_bytes() == before

def test_the_set_open_at_startup_is_loaded_even_when_it_is_first_in_the_menu(follow):
    w, _ = follow
    w.snapshot_combo.setCurrentText('alias')
    w.on_live_set('Alias')
    assert w.loaded_snapshot == 'alias' and w.rows[0].preset_name() == 'controller_default'

def test_mcp_test_gives_each_controller_its_own_ccs_on_one_channel():
    """elation-station notes/docs/rig-plan.md: Live drops MIDI channels, so the CC number must name the controller."""
    with open(os.path.join(REAL_SNAPSHOTS, 'mcp test' + paths.SNAPSHOT_SUFFIX), encoding='utf-8') as fh:
        rows = json.load(fh)['controllers']
    ccs = [[d['CC'] for d in r['settings_data']['dataframe']] for r in rows]
    assert ccs == [list(range(22, 30)), list(range(110, 118))]
    # Height only: with all 16 sending (about 90 messages a second) Live froze on 2026-12-30, cause not proven.
    assert [[d['dim'] for d in r['settings_data']['dataframe'] if d['send']] for r in rows] == [['y'], ['y']]
    assert {r['connection']['midi_channel_index'] for r in rows} == {0}

def test_switching_saves_the_current_snapshot_first(follow):
    w, tmp = follow
    w.on_live_set('Alias')
    before = (tmp / 'alias.snapshot.json').read_text(encoding='utf-8')
    w.compact = not w.compact                      # a change that build_snapshot records
    w.on_live_set('Funky Bass')
    assert w.snapshot_combo.currentText() == 'funky bass'
    after = json.loads((tmp / 'alias.snapshot.json').read_text(encoding='utf-8'))
    assert (tmp / 'alias.snapshot.json').read_text(encoding='utf-8') != before
    assert 'controllers' in after


def test_set_without_snapshot_keeps_the_current_one_and_untitled_is_ignored(follow):
    w, _ = follow
    w.on_live_set('Alias')
    w.on_live_set('Severance')
    assert w.snapshot_combo.currentText() == 'alias'
    assert 'No snapshot' in w.statusBar().currentMessage()
    w.on_live_set('Untitled')
    assert w.snapshot_combo.currentText() == 'alias'


def test_follow_off_ignores_set_changes_and_on_again_catches_up(follow):
    w, _ = follow
    w.on_live_set('Alias')
    w.follow_action.setChecked(False)
    w.on_live_set('Funky Bass')
    assert w.snapshot_combo.currentText() == 'alias'
    assert 'follow: OFF' in w.live_label.text()
    w.follow_action.setChecked(True)
    assert w.snapshot_combo.currentText() == 'funky bass'


def test_label_says_when_no_live_window_is_found(follow):
    w, _ = follow
    w._on_checked('')
    assert 'no Live window found (checked' in w.live_label.text()
    w._on_checked('Alias')
    assert 'Live set: Alias (checked' in w.live_label.text()


def test_set_name_matches_a_mixed_case_file_name(follow):
    w, tmp = follow
    shutil.copy(tmp / ('alias' + paths.SNAPSHOT_SUFFIX), tmp / ('Mixed CASE Set' + paths.SNAPSHOT_SUFFIX))
    w.refresh_snapshot_list()
    w.on_live_set('mixed case SET')                 # Live's title and the file name differ in case
    assert w.snapshot_combo.currentText() == 'Mixed CASE Set'
    assert "Switched to 'Mixed CASE Set'" in w.statusBar().currentMessage()


# ---------- what the user sees when loading snapshots, calibrating and switching presets by OSC ----------
import csv  # noqa: E402


def two_disconnected_rows(w):
    """Earlier tests load snapshots with one controller; these tests want two, both disconnected."""
    while len(w.rows) < 2:
        w.add_controller()
    for r in w.rows:
        if r.is_connected():
            r.connect_button.click()
    return w.rows[:2]


def test_a_snapshot_asking_for_a_missing_midi_port_is_reported_and_not_connected(window, tmp_path, monkeypatch):
    app, w, ctx, src = window
    two_disconnected_rows(w)
    snap = json.loads(json.dumps(w.build_snapshot()))
    for c in snap['controllers']:
        c['connected'] = c['connection']['connected'] = True
    snap['controllers'][0]['connection']['midi_port'] = 'Invented Port 99'
    path = tmp_path / 'missing-port.snapshot.json'
    path.write_text(json.dumps(snap), encoding='utf-8')
    warnings = []
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getOpenFileName', lambda *a, **k: (str(path), ''))
    monkeypatch.setattr(QtWidgets.QMessageBox, 'warning', lambda *a, **k: warnings.append(a[2]))
    w.load_snapshot_dialog()
    spin(app, 0.05)
    assert len(warnings) == 1 and 'Missing MIDI ports: Invented Port 99' in warnings[0]
    assert not w.rows[0].is_connected()             # it could not connect there
    assert w.rows[1].is_connected()                 # the other row's port exists, so it did
    for r in w.rows:
        if r.is_connected():
            r.connect_button.click()


def test_calibrate_on_one_row_leaves_the_other_row_alone(window):
    app, w, ctx, src = window
    first, second = two_disconnected_rows(w)
    for r in (first, second):
        r.connect_button.click()
    for d in src.sim.values():
        d.touched = False
        d.set_pose(0.1, 1.0, 0.1)
    first.calibrate_button.setChecked(True)
    spin(app, 0.3)
    assert first.light.state == 'range'
    assert second.light.state != 'range' and not second.calibrate_button.isChecked()
    first.calibrate_button.setChecked(False)
    spin(app, 0.3)
    assert first.light.state != 'range'
    for r in w.rows:
        r.connect_button.click()


def test_an_osc_message_switches_the_preset_of_each_row(window, tmp_path):
    app, w, ctx, src = window
    two_disconnected_rows(w)
    names = paths.preset_names()
    assert len(names) >= 2
    first, second = names[0], names[1]
    table = tmp_path / 'songs.csv'
    with open(table, 'w', newline='') as fh:
        csv.writer(fh).writerows([['song1', first, second], ['song2', second, first]])
    osc = w.osc_preset_layout
    osc.load_csv(str(table))
    try:
        osc.osc_message_handler('/song', 'song2')       # what the OSC server calls for "/song song2"
        spin(app, 0.1)
        assert [r.preset_name() for r in w.rows[:2]] == [second, first]
        osc.osc_message_handler('/song', 'song1')
        spin(app, 0.1)
        assert [r.preset_name() for r in w.rows[:2]] == [first, second]
        osc.osc_message_handler('/song', 'no such song')
        spin(app, 0.1)
        assert [r.preset_name() for r in w.rows[:2]] == [first, second]
    finally:
        empty = tmp_path / 'empty.csv'
        empty.write_text('', encoding='utf-8')
        osc.load_csv(str(empty))

def test_a_saved_port_is_found_when_windows_renumbers_it():
    from m2m.core.midi_out import find_port
    names = ['Left Controller 5', 'Left Vive 3', 'U6 1', 'U6 2']
    assert find_port('Left Controller 3', names) == 0
    assert find_port('U6 2', names) == 3        # exact wins
    assert find_port('U6 7', names) == -1       # two candidates: do not guess
    assert find_port('Left', names) == -1

def test_a_snapshot_connects_to_renumbered_ports(window, monkeypatch):
    app, w, ctx, src = window
    monkeypatch.setattr(context, 'FAKE_PORTS', ['Contr Distance 8', 'Left Controller 9'])
    w.distance_panel.refresh_ports()
    summary = w.load_snapshot_file(os.path.join(REAL_SNAPSHOTS, 'mcp test' + paths.SNAPSHOT_SUFFIX))
    assert summary['missing_midi_ports'] == [] and summary['connected_slots'] == 2
    assert w.rows[0].port_combo.currentText() == 'Left Controller 9'
    assert w.distance_panel.port.currentText() == 'Contr Distance 8'
