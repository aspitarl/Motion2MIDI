"""Offscreen GUI check: the main window runs on the engine with simulated controllers."""
import glob
import json
import os
import sys
import time

import pytest

pytest.importorskip('PyQt5')
from PyQt5 import QtWidgets  # noqa: E402

from m2m.core.sim import SimSource  # noqa: E402
from m2m.gui import context  # noqa: E402

SNAPSHOTS = sorted(glob.glob(os.path.join(os.path.dirname(os.path.dirname(__file__)),
                                          'm2m', 'settings', 'snapshots', '*.json')))


@pytest.fixture(scope='module')
def window():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    hook = sys.excepthook
    src = SimSource(script=True)
    ctx = context.init(fake_midi=True, source=src)
    from m2m.gui.main_window import MainWindow
    w = MainWindow()
    w.show()
    w.window_manager_layout.add_controller_widget()
    w.window_manager_layout.add_controller_widget()
    yield app, w, ctx, src
    w._event_timer.stop()
    context.shutdown()
    sys.excepthook = hook


def spin(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def test_connect_and_send(window):
    app, w, ctx, src = window
    widgets = list(w.window_manager_layout.controller_widgets.values())
    for i, cw in enumerate(widgets):
        cw.connection_layout.combobox_ovr_objects.setCurrentIndex(i)
        cw.connect_object()
    for d in src.sim.values():
        src.script = False
        d.touched = True
    spin(app, 0.5)
    assert all(cw.is_connected() for cw in widgets)
    assert 'Active mode enabled' in widgets[0].status_text_edit.toPlainText() or \
        ctx.engine.mode(widgets[0].engine_id) == 'active'
    port = widgets[0].connection_layout.combobox_midi_ports.currentText()
    assert ctx.engine.ports._ports[port].sent        # CCs went out


def test_settings_edit_reaches_engine(window):
    app, w, ctx, src = window
    cw = list(w.window_manager_layout.controller_widgets.values())[0]
    cw.settings_layout.checkbox_enable_haptic.setChecked(True)
    spin(app, 0.05)
    assert ctx.engine.controllers[cw.engine_id].settings.haptic is True


def test_range_set_menu_updates_table(window):
    app, w, ctx, src = window
    cw = list(w.window_manager_layout.controller_widgets.values())[0]
    d = src.device(cw._connected_device.index)
    d.set_pose(0.1, 1.0, 0.1)
    w.range_set_action.setChecked(True)
    w.toggle_range_set_mode(True)
    spin(app, 0.2)
    d.set_pose(0.3, 1.4, 0.2)
    spin(app, 0.2)
    w.range_set_action.setChecked(False)
    w.toggle_range_set_mode(False)
    spin(app, 0.3)
    df = cw.settings_layout.CC_grid_widget._table_model._data
    y = df[df['dim'] == 'y'].iloc[0]
    assert y['min_range'] == pytest.approx(1.0) and y['max_range'] == pytest.approx(1.4)


def test_distance_panel(window):
    app, w, ctx, src = window
    dl = w.distance_layout
    names = list(w.window_manager_layout.controller_widgets)
    dl.window1_combobox.setCurrentText(names[0])
    dl.window2_combobox.setCurrentText(names[1])
    dl.midi_port_combobox.setCurrentText('Contr Distance 4')
    dl.channel_spin.setValue(6)
    dl.toggle_button.setChecked(True)
    spin(app, 0.3)
    assert dl.distance_label.text().startswith('Distance: ') and dl.distance_label.text() != 'Distance: '
    sent = ctx.engine.ports._ports['Contr Distance 4'].sent
    assert sent and all(ch == 5 for ch, _, _ in sent)
    dl.toggle_button.setChecked(False)


@pytest.mark.parametrize('path', SNAPSHOTS, ids=os.path.basename)
def test_every_snapshot_loads(window, path):
    app, w, ctx, src = window
    summary = w.snapshot_manager.apply_snapshot(json.load(open(path, encoding='utf-8')))
    spin(app, 0.1)
    assert summary['errors'] == []
    saved = w.snapshot_manager.build_snapshot()
    assert len(saved['controllers']) == summary['controller_slots']
