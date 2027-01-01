"""Main window: controllers stacked as rows, panels in docks, a compact mode.

Layout rules (docs/rework-spec.md 4.1): no fixed pixel sizes; Qt's layouts
decide sizes. The only code-driven resizes are (a) restoring a saved geometry
and (b) "fit height", which sets the height to Qt's own size hint after rows
expand or collapse (View > Fit height, on by default).
"""
import base64
import json
import logging
import os
import pprint
import sys
import time

from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from m2m.gui import context, paths
from m2m.gui.controller_row import ControllerRow
from m2m.gui.distance_panel import DistancePanel
from m2m.gui.osc_handler import OSCPresetLayout
from m2m.gui.set_follow import SetWatcher
from m2m.core import live_set
from m2m.core.midi_out import DEFAULT_RATE
from m2m.core.rig_control import PORT as RIG_PORT, RigControl
from m2m.gui.rig_bridge import RigBridge, saved_rate
from m2m.gui.widgets.error_dialog import ErrorLogger
from m2m.gui.widgets.midi_listener import MidiListenerWindow
from m2m.utils.about import show_about_dialog

ICON = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'icon', 'icon_multi.png')
SCHEMA_VERSION = 1


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowIcon(QtGui.QIcon(ICON))
        self.setWindowTitle('Motion2MIDI')
        self.setDockOptions(QtWidgets.QMainWindow.AnimatedDocks | QtWidgets.QMainWindow.AllowTabbedDocks)
        self.engine = context.get().engine
        self.rows = []
        self.compact = False
        self._closing = False
        self._docks_before_compact = []

        central = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(central)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(6)
        self.rows_layout = QtWidgets.QVBoxLayout()
        self.rows_layout.setSpacing(4)
        v.addLayout(self.rows_layout)
        self.distance_line = QtWidgets.QLabel('')
        self.distance_line.setStyleSheet('color: #aaa')
        self.distance_line.setVisible(False)
        v.addWidget(self.distance_line)
        v.addStretch(1)
        self.setCentralWidget(central)

        self._build_docks()
        self._build_toolbar()
        self._build_menus()

        self.midi_listener_window = MidiListenerWindow(parent=self)
        self.midi_listener_window.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.midi_listener_window.hide()

        self.error_logger = ErrorLogger(always_on_top=False)
        sys.excepthook = self.error_logger.handle_exception

        self._event_timer = QtCore.QTimer(self)
        self._event_timer.timeout.connect(self.pump_engine_events)
        self._event_timer.start(33)

        # Follow the open Ableton set: load settings/snapshots/<set>.snapshot.json when it changes
        # (Elation Station preset rule, Music-notes docs/preset-following-spec.md).
        self.live_set = None
        self.loaded_snapshot = ''    # the snapshot these settings belong to; the menu may show another one
        self._followed = None
        self._last_check = None      # (time, found name or '') of the last title read
        self.live_label = QtWidgets.QLabel('')
        self.statusBar().addPermanentWidget(self.live_label)
        self.set_watcher = SetWatcher(self)
        self.set_watcher.set_changed.connect(self.on_live_set)
        self.set_watcher.checked.connect(self._on_checked)
        self.snapshot_combo.currentTextChanged.connect(lambda _t: self._update_live_label())
        self.set_watcher.start()
        self._update_live_label()

        # Rig control (docs/rig-control.md): an orchestrator turns directions on and off, on this PC only.
        self.engine.set_rate_limit(saved_rate(DEFAULT_RATE))
        self.rig_bridge = RigBridge(self)
        self.rig_control = RigControl(self.rig_bridge.call, int(os.environ.get('M2M_RIG_PORT', RIG_PORT)))
        if self.rig_control.start():
            self.log_line('Rig', f'control on 127.0.0.1:{self.rig_control.port}; rate limit {self.engine.rate_limit()}/s')
        else:
            self.log_line('Rig', f'control off: port {self.rig_control.port} is taken (a second Motion2MIDI?)')

    # ---------- building ----------
    def _build_docks(self):
        self.distance_panel = DistancePanel(lambda: list(self.rows))
        self.distance_dock = self._dock('Distance', 'distanceDock', self.distance_panel)

        osc_box = QtWidgets.QWidget()
        self.osc_preset_layout = OSCPresetLayout(osc_box)
        self.osc_preset_layout.osc_preset_table.itemSelectionChanged.connect(self._osc_selection_changed)
        self.osc_preset_layout.preset_row_requested.connect(self.apply_osc_row)
        self.osc_dock = self._dock('OSC presets', 'oscDock', osc_box)

        tabs = QtWidgets.QTabWidget()
        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(2000)
        self.log_view.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.debug_view = QtWidgets.QPlainTextEdit()
        self.debug_view.setReadOnly(True)
        tabs.addTab(self.log_view, 'Log')
        tabs.addTab(self.debug_view, 'Debug')
        self.log_tabs = tabs
        self.log_dock = self._dock('Log', 'logDock', tabs)

        self.docks = [self.distance_dock, self.osc_dock, self.log_dock]
        for d in self.docks:
            self.addDockWidget(Qt.BottomDockWidgetArea, d)
            d.hide()
            d.visibilityChanged.connect(lambda _=None: self.request_fit())

    def _dock(self, title, name, widget):
        d = QtWidgets.QDockWidget(title, self)
        d.setObjectName(name)
        d.setWidget(widget)
        d.setFeatures(QtWidgets.QDockWidget.DockWidgetClosable | QtWidgets.QDockWidget.DockWidgetMovable
                      | QtWidgets.QDockWidget.DockWidgetFloatable)
        return d

    def _build_toolbar(self):
        tb = QtWidgets.QToolBar('Main')
        tb.setObjectName('mainToolbar')
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.addToolBar(Qt.TopToolBarArea, tb)
        self.add_action = tb.addAction('+ Controller', self.add_controller)
        self.compact_action = tb.addAction('Compact')
        self.compact_action.setCheckable(True)
        self.compact_action.setShortcut('Ctrl+K')
        self.compact_action.setToolTip('Collapse everything to the smallest window (Ctrl+K)')
        self.compact_action.toggled.connect(self.set_compact)
        self.range_set_action = tb.addAction('Range set')
        self.range_set_action.setCheckable(True)
        self.range_set_action.setShortcut('Ctrl+R')
        self.range_set_action.setToolTip('Range set for all connected controllers (Ctrl+R)')
        self.range_set_action.toggled.connect(self.toggle_range_set_mode)
        tb.addSeparator()
        tb.addWidget(QtWidgets.QLabel(' Snapshot '))
        self.snapshot_combo = QtWidgets.QComboBox()
        self.snapshot_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        self.refresh_snapshot_list()
        tb.addWidget(self.snapshot_combo)
        tb.addAction('Load', self.load_selected_snapshot)
        tb.addAction('Save…', self.save_snapshot_dialog)

    def _build_menus(self):
        mb = self.menuBar()
        f = mb.addMenu('File')
        f.addAction('Load snapshot…', self.load_snapshot_dialog, 'Ctrl+Shift+O')
        f.addAction('Save snapshot…', self.save_snapshot_dialog, 'Ctrl+Shift+S')
        f.addSeparator()
        self.follow_action = f.addAction('Follow Ableton set')
        self.follow_action.setCheckable(True)
        self.follow_action.setShortcut('Ctrl+F')
        follow = QtCore.QSettings('Motion2MIDI', 'Motion2MIDI').value('follow_live', True)
        self.follow_action.setChecked(follow not in (False, 'false', '0', 0))
        self.follow_action.toggled.connect(self.set_follow_live)
        f.addSeparator()
        f.addAction('Quit', self.close, 'Ctrl+Q')

        v = mb.addMenu('View')
        v.addAction(self.compact_action)
        v.addAction('Expand all', lambda: self.set_all_expanded(True))
        v.addAction('Collapse all', lambda: self.set_all_expanded(False))
        self.fit_action = v.addAction('Fit height to contents')
        self.fit_action.setCheckable(True)
        self.fit_action.setChecked(True)
        v.addSeparator()
        for d, key in ((self.distance_dock, 'Ctrl+D'), (self.osc_dock, 'Ctrl+O'), (self.log_dock, 'Ctrl+L')):
            a = d.toggleViewAction()
            a.setShortcut(key)
            v.addAction(a)
        v.addSeparator()
        self.always_on_top_action = v.addAction('Always on top')
        self.always_on_top_action.setCheckable(True)
        self.always_on_top_action.setShortcut('Ctrl+T')
        self.always_on_top_action.toggled.connect(self.toggle_always_on_top)

        u = mb.addMenu('Utility')
        u.addAction(self.range_set_action)
        u.addAction('MIDI listener', self.toggle_midi_listener, 'Ctrl+M')

        h = mb.addMenu('Help')
        h.addAction('About', lambda: show_about_dialog(self))

    # ---------- controller rows ----------
    def add_controller(self):
        row = ControllerRow(f"Controller {len(self.rows) + 1}")
        row.remove_requested.connect(self.remove_controller)
        row.layout_changed.connect(self.request_fit)
        row.log.connect(self.log_line)
        # A new row picks the next device, so two rows start on two controllers.
        if row.device_combo.count() > len(self.rows):
            row.device_combo.setCurrentIndex(len(self.rows))
        self.rows.append(row)
        self.rows_layout.addWidget(row)
        self._rows_changed()
        return row

    def remove_controller(self, row):
        row.shutdown()
        self.rows.remove(row)
        self.rows_layout.removeWidget(row)
        row.deleteLater()
        for i, r in enumerate(self.rows, start=1):
            r.set_name(f"Controller {i}")
        self._rows_changed()

    def _rows_changed(self):
        self.distance_panel.set_controller_names([r.name for r in self.rows])
        self.update_title()
        self.request_fit()

    def set_all_expanded(self, on):
        for r in self.rows:
            r.set_expanded(on)

    # ---------- compact / fit ----------
    def set_compact(self, on):
        if self.compact_action.isChecked() != on:
            self.compact_action.setChecked(on)
            return
        self.compact = on
        if on:
            self._docks_before_compact = [d for d in self.docks if d.isVisible() and not d.isFloating()]
            for d in self._docks_before_compact:
                d.hide()
            self.set_all_expanded(False)
            QtCore.QTimer.singleShot(0, lambda: self.resize(self.minimumSizeHint().width(),
                                                            self.sizeHint().height()))
        else:
            for d in self._docks_before_compact:
                d.show()
            self._docks_before_compact = []
        self.request_fit()

    def request_fit(self):
        if self._closing:
            return
        if self.fit_action.isChecked() and not self.isMaximized():
            QtCore.QTimer.singleShot(0, self._fit_height)

    def _fit_height(self):
        if self._closing:
            return
        self.centralWidget().layout().activate()
        self.layout().activate()
        self.resize(max(self.width(), self.minimumSizeHint().width()), self.sizeHint().height())

    # ---------- engine events ----------
    def pump_engine_events(self):
        by_id = {r.engine_id: r for r in self.rows}
        for ev in self.engine.drain_events():
            if ev.name == 'distance':
                self.distance_panel.handle_engine_event(ev)
                if ev.kind == 'distance':
                    self.distance_line.setText(
                        f"{self.distance_panel.summary()}   {ev.data['distance']:.2f} m → {ev.data['cc']}")
            elif ev.name in by_id:
                by_id[ev.name].handle_engine_event(ev)
            if ev.kind in ('connected', 'error'):
                self.update_title()
        running = self.distance_panel.start.isChecked()
        if self.distance_line.isVisibleTo(self) != running:
            self.distance_line.setVisible(running)
            self.request_fit()
        if self.log_dock.isVisible() and self.log_tabs.currentWidget() is self.debug_view:
            names = {r.engine_id: r.name for r in self.rows}
            state = {names.get(k, k): v for k, v in self.engine.debug_state().items()}
            self.debug_view.setPlainText(pprint.pformat(state, indent=2, sort_dicts=False))

    def log_line(self, name, text):
        self.log_view.appendPlainText(f"{time.strftime('%H:%M:%S')}  {name}: {text}")

    # ---------- menu actions ----------
    def toggle_range_set_mode(self, checked):
        self.engine.set_range_set(checked)
        for r in self.rows:
            r.calibrate_button.blockSignals(True)
            r.calibrate_button.setChecked(checked and r.is_connected())
            r.calibrate_button.blockSignals(False)

    def toggle_always_on_top(self, checked):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, checked)
        self.show()
        self.error_logger.always_on_top = checked

    def toggle_midi_listener(self):
        w = self.midi_listener_window
        if w.isVisible():
            w.close()
            return
        if self.rows:
            w.set_cc_numbers(self.rows[0].settings().cc_map().values())
            port = self.rows[0].port_combo.currentText().split(' ')[0]
            for p in context.get().input_names():
                if port and p.startswith(port):
                    w.midi_port_combobox.setCurrentText(p)
        w.show()
        g = self.geometry()
        w.move(g.right(), g.top())

    def _osc_selection_changed(self):
        rows = self.osc_preset_layout.osc_preset_table.selectionModel().selectedRows()
        if rows:
            self.apply_osc_row(rows[0].row())

    def apply_osc_row(self, table_row):
        """Column 1 is the preset for Controller 1, column 2 for Controller 2, ..."""
        t = self.osc_preset_layout.osc_preset_table
        for i, r in enumerate(self.rows):
            item = t.item(table_row, i + 1)
            name = item.text().strip() if item else ''
            if name and not r.load_preset(name):
                logging.warning("Preset %s not found for %s", name, r.name)

    def update_title(self):
        connected = [r.device_label() for r in self.rows if r.is_connected()]
        self.setWindowTitle('Motion2MIDI' + (' – ' + ', '.join(c.split(' (')[0] for c in connected)
                                             if connected else ''))

    # ---------- snapshots (schema 1; old files load) ----------
    def refresh_snapshot_list(self):
        cur = self.snapshot_combo.currentText()
        self.snapshot_combo.clear()
        self.snapshot_combo.addItems(paths.snapshot_names())
        # Nothing picked: show nothing. A combo box picks its first item by itself.
        self.snapshot_combo.setCurrentIndex(self.snapshot_combo.findText(cur) if cur else -1)

    def build_snapshot(self):
        g = self.geometry()
        return {
            'schema_version': SCHEMA_VERSION,
            'controllers': [r.get_state_dict(slot=i) for i, r in enumerate(self.rows, start=1)],
            'app_state': {
                'geometry': {'x': g.x(), 'y': g.y(), 'width': g.width(), 'height': g.height()},
                'show_distance_layout': self.distance_dock.isVisible(),
                'show_osc_layout': self.osc_dock.isVisible(),
                'always_on_top': self.always_on_top_action.isChecked(),
                'range_set_mode': self.range_set_action.isChecked(),
                # new in the reworked UI (older files simply lack these)
                'ui': {
                    'compact': self.compact,
                    'expanded': [r.is_expanded() for r in self.rows],
                    'dock_state': base64.b64encode(bytes(self.saveState())).decode('ascii'),
                },
            },
            'distance_state': self.distance_panel.get_state_dict(),
            'osc_state': self.osc_preset_layout.get_state_dict(),
        }

    def apply_snapshot(self, snap):
        ctrls = snap.get('controllers', [])
        while len(self.rows) < len(ctrls):
            self.add_controller()
        while len(self.rows) > len(ctrls):
            self.remove_controller(self.rows[-1])
        summary = {'controller_slots': len(ctrls), 'connected_slots': 0, 'disconnected_slots': 0,
                   'missing_devices': [], 'missing_midi_ports': [], 'errors': []}
        for r, st in zip(self.rows, ctrls):
            try:
                res = r.apply_state_dict(st)
            except Exception as exc:
                summary['errors'].append(f"{r.name}: {exc}")
                continue
            summary['connected_slots' if res['connected'] else 'disconnected_slots'] += 1
            if not res['device_matched'] and res['requested_device']:
                summary['missing_devices'].append(res['requested_device'])
            if not res['midi_port_matched'] and res['requested_midi_port']:
                summary['missing_midi_ports'].append(res['requested_midi_port'])
            summary['errors'].extend(res['errors'])

        d = self.distance_panel.apply_state_dict(snap.get('distance_state', {}))
        if not d['midi_port_matched'] and d['requested_midi_port']:
            summary['missing_midi_ports'].append(d['requested_midi_port'])
        self.osc_preset_layout.apply_state_dict(snap.get('osc_state', {}))

        app = snap.get('app_state', {})
        ui = app.get('ui')
        if ui:              # saved by this UI: restore docks, rows and the whole geometry
            if ui.get('dock_state'):
                self.restoreState(QtCore.QByteArray(base64.b64decode(ui['dock_state'])))
            for r, on in zip(self.rows, ui.get('expanded', [])):
                r.set_expanded(bool(on))
            geo = app.get('geometry')
            if geo:
                self.setGeometry(geo['x'], geo['y'], geo['width'], geo['height'])
            self.set_compact(bool(ui.get('compact')))
        else:               # older file: its geometry was for the old layout; keep the position only
            self.distance_dock.setVisible(bool(app.get('show_distance_layout')))
            self.osc_dock.setVisible(bool(app.get('show_osc_layout')))
            geo = app.get('geometry')
            if geo:
                self.move(geo['x'], geo['y'])
            self.request_fit()
        if self.always_on_top_action.isChecked() != bool(app.get('always_on_top')):
            self.always_on_top_action.setChecked(bool(app.get('always_on_top')))
        if self.range_set_action.isChecked() != bool(app.get('range_set_mode')):
            self.range_set_action.setChecked(bool(app.get('range_set_mode')))
        self.update_title()
        return summary

    def load_snapshot_file(self, path):
        with open(path, encoding='utf-8') as fh:
            snap = json.load(fh)
        summary = self.apply_snapshot(snap)
        name = os.path.basename(path)
        if name.endswith(paths.SNAPSHOT_SUFFIX):
            self.loaded_snapshot = name[:-len(paths.SNAPSHOT_SUFFIX)]
            self.snapshot_combo.setCurrentText(self.loaded_snapshot)
        return summary

    def load_selected_snapshot(self):
        name = self.snapshot_combo.currentText()
        if name:
            self._report(self.load_snapshot_file(paths.snapshot_path(name)))

    def load_snapshot_dialog(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, 'Load snapshot', paths.SNAPSHOTS_DIR,
            'Motion2MIDI Snapshots (*.snapshot.json);;JSON Files (*.json)')
        if path:
            self._report(self.load_snapshot_file(path))

    def save_snapshot_dialog(self):
        default = paths.snapshot_path(self.snapshot_combo.currentText() or 'program_state')
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, 'Save snapshot', default, 'Motion2MIDI Snapshots (*.snapshot.json);;JSON Files (*.json)')
        if not path:
            return
        if not path.endswith('.json'):
            path += paths.SNAPSHOT_SUFFIX
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(self.build_snapshot(), fh, indent=4)
        self.refresh_snapshot_list()
        name = os.path.basename(path)
        if name.endswith(paths.SNAPSHOT_SUFFIX):
            self.loaded_snapshot = name[:-len(paths.SNAPSHOT_SUFFIX)]
            self.snapshot_combo.setCurrentText(self.loaded_snapshot)
        self.statusBar().showMessage(f"Saved {name}", 4000)

    def _report(self, s):
        problems = []
        if s['missing_devices']:
            problems.append('Missing devices: ' + ', '.join(s['missing_devices']))
        if s['missing_midi_ports']:
            problems.append('Missing MIDI ports: ' + ', '.join(s['missing_midi_ports']))
        if s['errors']:
            problems.append('Errors: ' + '; '.join(s['errors']))
        msg = f"Loaded: {s['connected_slots']} of {s['controller_slots']} controllers connected"
        if problems:
            QtWidgets.QMessageBox.warning(self, 'Snapshot loaded with problems', msg + '\n\n' + '\n'.join(problems))
        else:
            self.statusBar().showMessage(msg, 4000)

    # ---------- following the Ableton set ----------
    def _on_checked(self, name):
        self._last_check = (time.strftime('%H:%M:%S'), name)
        self._update_live_label()

    def _update_live_label(self):
        follow = 'on' if self.follow_action.isChecked() else 'OFF'
        snap = self.loaded_snapshot or '-'
        if self._last_check is None:
            seen = 'looking...'
        elif self._last_check[1]:
            seen = f"{self._last_check[1]} (checked {self._last_check[0]})"
        else:
            seen = f"no Live window found (checked {self._last_check[0]})"
        if self._last_check is None and self.live_set:
            seen = self.live_set
        self.live_label.setText(f"Live set: {seen}   snapshot: {snap}   follow: {follow}")

    def set_follow_live(self, on):
        QtCore.QSettings('Motion2MIDI', 'Motion2MIDI').setValue('follow_live', bool(on))
        self.statusBar().showMessage('Follow Ableton set: ' + ('on' if on else 'off'), 4000)
        if on:
            self._followed = None   # switch to the set that is open now
            self.set_watcher.check_now()
            self.follow_now()
        self._update_live_label()

    def on_live_set(self, name):
        self.live_set = name
        self.follow_now()
        self._update_live_label()

    def follow_now(self):
        """Load the snapshot named after the open set: save the current snapshot first; a set with no
        snapshot keeps the current one (same rules as harmkit and mididash)."""
        name = self.live_set
        if not self.follow_action.isChecked() or not name or live_set.is_untitled(name):
            return
        if name == self._followed:
            return
        self._followed = name
        names = paths.snapshot_names()
        match = live_set.find_name(name, names)
        current = self.loaded_snapshot
        if match is None:
            self.statusBar().showMessage(
                f"No snapshot for set '{name}' ({name}{paths.SNAPSHOT_SUFFIX}). Keeping '{current or '-'}'.", 10000)
            return
        if current.lower() == match.lower():
            return
        saved = ''
        if current and live_set.find_name(current, names):
            with open(paths.snapshot_path(current), 'w', encoding='utf-8') as fh:
                json.dump(self.build_snapshot(), fh, indent=4)
            saved = f" (saved '{current}')"
        summary = self.load_snapshot_file(paths.snapshot_path(match))
        problems = summary['missing_devices'] + summary['missing_midi_ports'] + summary['errors']
        msg = f"Switched to '{match}' for set '{name}'{saved}"
        if problems:
            msg += '. Problems: ' + '; '.join(problems)
        self.statusBar().showMessage(msg, 10000)
        self._update_live_label()

    # ---------- window state ----------
    def restore_window_settings(self):
        s = QtCore.QSettings('Motion2MIDI', 'Motion2MIDI')
        geo, state = s.value('geometry'), s.value('windowState')
        if geo is not None:
            self.restoreGeometry(geo)
        if state is not None:
            self.restoreState(state)

    def closeEvent(self, event):
        self._closing = True
        self.rig_control.stop()
        s = QtCore.QSettings('Motion2MIDI', 'Motion2MIDI')
        s.setValue('geometry', self.saveGeometry())
        s.setValue('windowState', self.saveState())
        self._event_timer.stop()
        self.set_watcher.stop()
        for r in self.rows:
            r.shutdown()
        self.osc_preset_layout.stop_osc_listener()
        self.midi_listener_window.close()
        super().closeEvent(event)
        QtWidgets.QApplication.quit()
