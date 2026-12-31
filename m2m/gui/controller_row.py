"""One controller as a row: a one-line header that expands into its settings.

Header (always shown): expand arrow, slot, state light, device -> port, live
meters, Connect. Body (expanded): device/port/channel, preset, mapping table,
calibrate, and an Advanced section with the less used options.
Sizes come from the layouts; nothing here sets a fixed pixel size.
"""
import itertools
import json
import os
import re
import sys

from PyQt5 import QtCore, QtWidgets
from PyQt5.QtCore import Qt

from m2m.core.midi_out import find_port
from m2m.core.config import ControllerSettings
from m2m.core.engine import SAFETY_STOP_S
from m2m.gui import context, paths
from m2m.gui.mapping_model import MappingModel, make_table
from m2m.gui.widgets.meters import MeterStrip, StateLight

_ids = itertools.count(1)


def _signature(d):
    """Comparable form of a settings dict (ints and floats normalised), for the 'modified' mark."""
    s = ControllerSettings.from_dict(d).to_dict()
    for r in s['dataframe']:
        r['min_range'], r['max_range'] = float(r['min_range']), float(r['max_range'])
    s['message_sleep_time'] = int(s['message_sleep_time'])
    s['timeout_tolerance'] = round(float(s['timeout_tolerance']), 2)
    s['timeout_time'] = int(s['timeout_time'])
    s.pop('resend_ms', None) if not s.get('resend_ms') else None
    return json.dumps(s, sort_keys=True)


def _norm(text):
    return re.sub(r'\s+', ' ', str(text or '').strip().lower())


class ControllerRow(QtWidgets.QFrame):
    remove_requested = QtCore.pyqtSignal(object)
    layout_changed = QtCore.pyqtSignal()        # expanded/collapsed: the window may refit
    log = QtCore.pyqtSignal(str, str)           # (row name, text) for the Log dock

    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.setObjectName('controllerRow')
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.name = name
        self.engine_id = f"ctrl-{next(_ids)}"
        self.engine = context.get().engine
        self.devices = []
        self._connected_device = None
        self._state = None
        self._loading = False
        self._preset_signature = None

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(6, 4, 6, 4)
        outer.setSpacing(4)
        outer.addLayout(self._build_header())
        self.body = self._build_body()
        self.body.setVisible(False)
        outer.addWidget(self.body)

        self.refresh_devices()
        self.refresh_ports()
        names = paths.preset_names()
        if names:
            self.load_preset(names[0])
        self._update_summary()

    # ---------- construction ----------
    def _build_header(self):
        h = QtWidgets.QHBoxLayout()
        h.setSpacing(6)
        self.expand_button = QtWidgets.QToolButton()
        self.expand_button.setArrowType(Qt.RightArrow)
        self.expand_button.setCheckable(True)
        self.expand_button.setAutoRaise(True)
        self.expand_button.setToolTip("Show or hide this controller's settings")
        self.expand_button.toggled.connect(self.set_expanded)
        self.slot_label = QtWidgets.QLabel()
        self.light = StateLight()
        self.summary = QtWidgets.QLabel()
        self.summary.setTextInteractionFlags(Qt.NoTextInteraction)
        self.state_label = QtWidgets.QLabel('off')
        self.state_label.setStyleSheet('color: #aaa')
        self.meters = MeterStrip()
        self.connect_button = QtWidgets.QPushButton('Connect')
        self.connect_button.setCheckable(True)
        self.connect_button.clicked.connect(self._on_connect_clicked)
        self.remove_button = QtWidgets.QToolButton()
        self.remove_button.setText('×')
        self.remove_button.setAutoRaise(True)
        self.remove_button.setToolTip('Remove this controller')
        self.remove_button.clicked.connect(lambda: self.remove_requested.emit(self))
        for w in (self.expand_button, self.slot_label, self.light, self.summary, self.state_label):
            h.addWidget(w)
        h.addWidget(self.meters, 1)
        h.addWidget(self.connect_button)
        h.addWidget(self.remove_button)
        return h

    def _build_body(self):
        body = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(body)
        v.setContentsMargins(18, 0, 0, 2)
        v.setSpacing(4)

        conn = QtWidgets.QHBoxLayout()
        self.device_combo = QtWidgets.QComboBox()
        self.device_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        self.device_combo.currentIndexChanged.connect(self._device_selected)
        refresh_dev = QtWidgets.QToolButton()
        refresh_dev.setText('⟳')
        refresh_dev.setToolTip('Refresh OpenVR devices')
        refresh_dev.clicked.connect(self.refresh_devices)
        self.port_combo = QtWidgets.QComboBox()
        self.port_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        self.port_combo.currentIndexChanged.connect(self._update_summary)
        refresh_ports = QtWidgets.QToolButton()
        refresh_ports.setText('⟳')
        refresh_ports.setToolTip('Refresh MIDI ports')
        refresh_ports.clicked.connect(self.refresh_ports)
        self.channel_combo = QtWidgets.QComboBox()
        self.channel_combo.addItems([str(i) for i in range(1, 17)])
        self.channel_combo.currentIndexChanged.connect(self._channel_changed)
        for w in (QtWidgets.QLabel('Device'), self.device_combo, refresh_dev,
                  QtWidgets.QLabel('Port'), self.port_combo, refresh_ports,
                  QtWidgets.QLabel('Ch'), self.channel_combo):
            conn.addWidget(w)
        conn.addStretch(1)
        v.addLayout(conn)

        pre = QtWidgets.QHBoxLayout()
        self.preset_combo = QtWidgets.QComboBox()
        self.preset_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        self.preset_combo.addItems(paths.preset_names())
        self.preset_combo.activated.connect(lambda _: self.load_preset(self.preset_combo.currentText()))
        save = QtWidgets.QPushButton('Save…')
        save.clicked.connect(self.save_preset_dialog)
        self.dirty_label = QtWidgets.QLabel('modified')
        self.dirty_label.setStyleSheet('color: #c9a227')
        self.dirty_label.setVisible(False)
        for w in (QtWidgets.QLabel('Preset'), self.preset_combo, save, self.dirty_label):
            pre.addWidget(w)
        pre.addStretch(1)
        v.addLayout(pre)

        v.addLayout(self._build_send_line())

        self.model = MappingModel(self)
        self.model.edited.connect(self._on_edited)
        self.table = make_table(self.model)
        v.addWidget(self.table)

        tools = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton('+ Row')
        add.clicked.connect(self.model.add_row)
        rem = QtWidgets.QPushButton('− Row')
        rem.setToolTip('Remove the selected row')
        rem.clicked.connect(self._remove_selected_row)
        self.calibrate_button = QtWidgets.QPushButton('Calibrate range')
        self.calibrate_button.setCheckable(True)
        self.calibrate_button.setToolTip('Range set for this controller: move it through the space, then click again '
                                         '(same as holding B)')
        self.calibrate_button.toggled.connect(self._calibrate)
        self.adv_button = QtWidgets.QToolButton()
        self.adv_button.setText('Advanced')
        self.adv_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.adv_button.setArrowType(Qt.RightArrow)
        self.adv_button.setCheckable(True)
        self.adv_button.setAutoRaise(True)
        for w in (add, rem, self.calibrate_button):
            tools.addWidget(w)
        tools.addStretch(1)
        tools.addWidget(self.adv_button)
        v.addLayout(tools)

        self.advanced = self._build_advanced()
        self.advanced.setVisible(False)
        self.adv_button.toggled.connect(self._toggle_advanced)
        v.addWidget(self.advanced)

        self.status_label = QtWidgets.QLabel('')
        self.status_label.setStyleSheet('color: #999')
        v.addWidget(self.status_label)
        return body

    def _build_send_line(self):
        h = QtWidgets.QHBoxLayout()
        self.send_combo = QtWidgets.QComboBox()
        self.send_combo.addItems(['while touching thumbpad', 'unless touching thumbpad'])
        self.send_combo.setToolTip('When this controller sends')
        self.send_combo.currentIndexChanged.connect(self._send_rule_changed)
        self.send_always = QtWidgets.QLabel('whenever it moves')
        self.send_always.setToolTip('A tracker has no thumbpad, so it sends whenever it moves')
        self.sp_timeout = QtWidgets.QSpinBox()
        self.sp_timeout.setRange(0, 120)
        self.sp_timeout.setSuffix(' s')
        self.sp_timeout.setSpecialValueText('never')
        self.sp_timeout.setToolTip('Pause when the device has not moved for this long. Any movement resumes.\n'
                                   f'Even with "never", sending stops after {SAFETY_STOP_S // 60} minutes without '
                                   'movement.')
        self.sp_timeout.valueChanged.connect(self._on_edited)
        for x in (QtWidgets.QLabel('Send'), self.send_combo, self.send_always,
                  QtWidgets.QLabel('Pause when still for'), self.sp_timeout):
            h.addWidget(x)
        h.addStretch(1)
        # What the file had, so that switching to 'never' and back, or only loading and saving, keeps it.
        self._pause_s, self._tolerance = 10, 0.02
        return h

    def _build_advanced(self):
        w = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        self.cb_half_y = QtWidgets.QCheckBox('Half Y mode')
        self.cb_mobile = QtWidgets.QCheckBox('Mobile box')
        self.cb_roll_x = QtWidgets.QCheckBox('Roll X flip')
        self.cb_roll_y = QtWidgets.QCheckBox('Roll Y flip')
        self.cb_haptic = QtWidgets.QCheckBox('Haptic')
        for i, cb in enumerate((self.cb_half_y, self.cb_mobile, self.cb_roll_x,
                                self.cb_roll_y, self.cb_haptic)):
            g.addWidget(cb, i // 3, i % 3)
            cb.toggled.connect(self._on_edited)
        self.sp_interval = QtWidgets.QSpinBox()
        self.sp_interval.setRange(1, 1000)
        self.sp_interval.setSuffix(' ms')
        self.sp_resend = QtWidgets.QSpinBox()
        self.sp_resend.setRange(0, 5000)
        self.sp_resend.setSuffix(' ms')
        self.sp_resend.setSpecialValueText('off')
        self.sp_resend.setToolTip('Resend unchanged CC values this often (off = only on change)')
        form = QtWidgets.QFormLayout()
        form.addRow('Send interval', self.sp_interval)
        form.addRow('Resend', self.sp_resend)
        g.addLayout(form, 2, 0, 1, 3)
        for sp in (self.sp_interval, self.sp_resend):
            sp.valueChanged.connect(self._on_edited)
        return w

    # ---------- expand / collapse ----------
    def set_expanded(self, on):
        if self.expand_button.isChecked() != on:
            self.expand_button.setChecked(on)      # re-enters via toggled
            return
        self.expand_button.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.body.setVisible(on)
        self.layout_changed.emit()

    def is_expanded(self):
        return self.expand_button.isChecked()

    def _toggle_advanced(self, on):
        self.adv_button.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.advanced.setVisible(on)
        self.layout_changed.emit()

    # ---------- devices and ports ----------
    def refresh_devices(self):
        current = self.selected_device()
        self.devices = self.engine.devices()
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        self.device_combo.addItems([d.label for d in self.devices])
        if current is not None:
            for i, d in enumerate(self.devices):
                if d.serial == current.serial:
                    self.device_combo.setCurrentIndex(i)
        self.device_combo.blockSignals(False)
        self._update_summary()

    def refresh_ports(self):
        cur = self.port_combo.currentText()
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        self.port_combo.addItems(context.get().output_names())
        if cur:
            self.port_combo.setCurrentText(cur)
        self.port_combo.blockSignals(False)
        self._update_summary()

    def selected_device(self):
        i = self.device_combo.currentIndex()
        return self.devices[i] if 0 <= i < len(self.devices) else None

    def _device_selected(self, *_):
        """Pick the matching port by name ('Left Controller' -> 'Left Controller 3'), as before."""
        d = self.selected_device()
        if d is not None:
            for p in context.get().output_names():
                if _norm(d.model) in _norm(p):
                    self.port_combo.setCurrentText(p)
                    break
        self._update_summary()

    def _channel_changed(self, idx):
        if self.is_connected():
            self.engine.set_channel(self.engine_id, idx)
        self._update_summary()

    def _update_summary(self, *_):
        d = self._connected_device or self.selected_device()
        touchpad = d is None or d.has_touchpad
        self.send_combo.setVisible(touchpad)
        self.send_always.setVisible(not touchpad)
        dev = d.model if d else 'no device'
        port = self.port_combo.currentText() or 'no port'
        self.slot_label.setText(f"<b>{self.slot_number()}</b>")
        self.summary.setText(f"{dev} → {port}  ch{self.channel_combo.currentIndex() + 1}")

    def slot_number(self):
        m = re.search(r'(\d+)$', self.name)
        return m.group(1) if m else self.name

    def set_name(self, name):
        self.name = name
        self._update_summary()

    # ---------- connection ----------
    def _on_connect_clicked(self, checked):
        if checked:
            try:
                self.connect_controller()
            except Exception:
                self._set_connected_ui(False)
                raise
        else:
            self.disconnect_controller()

    def connect_controller(self):
        device = self.selected_device()
        if device is None:
            raise Exception("No devices found, cannot connect. Try refreshing the list.")
        port = self.port_combo.currentText()
        if not port:
            raise Exception("No MIDI port selected.")
        self.engine.connect(self.engine_id, device.index, port, self.channel_combo.currentIndex(),
                            self.settings())
        self._connected_device = device
        self._set_connected_ui(True)

    def disconnect_controller(self):
        self.engine.disconnect(self.engine_id)
        self._connected_device = None
        self._set_connected_ui(False)
        if self.calibrate_button.isChecked():
            self.calibrate_button.setChecked(False)

    def _set_connected_ui(self, on):
        self.connect_button.blockSignals(True)
        self.connect_button.setChecked(on)
        self.connect_button.setText('Disconnect' if on else 'Connect')
        self.connect_button.blockSignals(False)
        for w in (self.device_combo, self.port_combo):
            w.setEnabled(not on)
        self._set_state('idle' if on else None)
        if not on:
            self.meters.set_values({})
            self.model.set_values({})
        self._update_summary()

    def is_connected(self):
        return self.connect_button.isChecked()

    def device_label(self):
        return self._connected_device.label if self._connected_device else None

    def _calibrate(self, on):
        if on and not self.is_connected():
            self.calibrate_button.setChecked(False)
            return
        self.engine.set_range_set(on, [self.engine_id])

    def _set_state(self, state):
        self._state = state
        self.light.set_state(state)
        d = self._connected_device
        if d is not None and not d.has_touchpad:
            idle = 'waiting'
        elif self.invert_toggle():
            idle = 'off while thumbpad touched'
        else:
            idle = 'waiting for thumbpad'
        self.state_label.setText({None: 'off', 'idle': idle, 'active': 'sending', 'paused': 'paused: not moving',
                                  'lost': 'no tracking', 'range': 'range set'}.get(state, state))
        self.meters.set_dimmed(state != 'active')

    def invert_toggle(self):
        return self.send_combo.currentIndex() == 1

    def set_invert_toggle(self, on):
        self.send_combo.setCurrentIndex(1 if on else 0)

    def _send_rule_changed(self, *_):
        self._set_state(self._state)
        self._on_edited()

    # ---------- settings ----------
    def settings(self):
        return ControllerSettings.from_dict(self.settings_dict())

    def settings_dict(self):
        """Same keys as a tracker preset file."""
        return {
            'dataframe': self.model.rows(),
            'half_y_mode': self.cb_half_y.isChecked(),
            'roll_x_factor': self.cb_roll_x.isChecked(),
            'roll_y_factor': self.cb_roll_y.isChecked(),
            'haptic': self.cb_haptic.isChecked(),
            'invert_toggle': self.invert_toggle(),
            'mobile_box_mode': self.cb_mobile.isChecked(),
            'message_sleep_time': self.sp_interval.value(),
            # Tolerance 0 means never pause; its size no longer matters (see engine.MOTION_M).
            'timeout_tolerance': self._tolerance if self.sp_timeout.value() else 0.0,
            'timeout_time': self.sp_timeout.value() or self._pause_s,
            **({'resend_ms': self.sp_resend.value()} if self.sp_resend.value() else {}),
        }

    def apply_settings_dict(self, d):
        s = ControllerSettings.from_dict(d)
        self._loading = True
        try:
            self.model.set_rows([r.to_dict() for r in s.rows])
            self.cb_half_y.setChecked(s.half_y_mode)
            self.cb_roll_x.setChecked(s.roll_x_flip)
            self.cb_roll_y.setChecked(s.roll_y_flip)
            self.cb_haptic.setChecked(s.haptic)
            self.set_invert_toggle(s.invert_toggle)
            self.cb_mobile.setChecked(s.mobile_box_mode)
            self.sp_interval.setValue(int(s.send_interval_ms))
            self._tolerance = round(float(s.timeout_tolerance), 2) or 0.02
            self._pause_s = int(s.timeout_s) or 10
            self.sp_timeout.setValue(self._pause_s if s.timeout_tolerance and s.timeout_s else 0)
            self.sp_resend.setValue(int(s.resend_ms or 0))
        finally:
            self._loading = False
        self._on_edited()

    def _on_edited(self, *_):
        if self._loading:
            return
        s = self.settings()
        self.meters.set_dims(list(s.cc_map()))
        if self.is_connected():
            self.engine.set_settings(self.engine_id, s)
        if self._preset_signature is not None:
            self.dirty_label.setVisible(_signature(self.settings_dict()) != self._preset_signature)

    def _remove_selected_row(self):
        rows = self.table.selectionModel().selectedRows()
        self.model.remove_row(rows[0].row() if rows else self.model.rowCount() - 1)

    # ---------- presets ----------
    def preset_name(self):
        return self.preset_combo.currentText()

    def load_preset(self, name):
        path = paths.preset_path(name)
        if not name or not os.path.exists(path):
            return False
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
        self._select_preset_name(name)
        self.apply_settings_dict(data)
        self._mark_clean()
        return True

    def _select_preset_name(self, name):
        if self.preset_combo.findText(name) < 0:
            self.preset_combo.addItem(name)
        self.preset_combo.setCurrentText(name)

    def _mark_clean(self):
        self._preset_signature = _signature(self.settings_dict())
        self.dirty_label.setVisible(False)

    def save_preset_dialog(self):
        default = paths.preset_path(self.preset_name() or 'new_preset')
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, 'Save preset', default, 'JSON Files (*.json)')
        if not path:
            return
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(self.settings_dict(), fh, indent=4)
        name = os.path.splitext(os.path.basename(path))[0]
        self.preset_combo.clear()
        self.preset_combo.addItems(paths.preset_names())
        self._select_preset_name(name)
        self._mark_clean()

    # ---------- engine events ----------
    def handle_engine_event(self, ev):
        if ev.kind == 'status':
            self.status_label.setText(ev.data)
            self.log.emit(self.name, ev.data)
        elif ev.kind == 'state':
            self._set_state(ev.data)
        elif ev.kind == 'values':
            self.meters.set_values(ev.data)
            self.model.set_values(ev.data)
        elif ev.kind == 'calibration':
            self.model.update_ranges(ev.data['range_dict'])
            if self.calibrate_button.isChecked():
                self.calibrate_button.blockSignals(True)
                self.calibrate_button.setChecked(False)
                self.calibrate_button.blockSignals(False)
        elif ev.kind == 'connected' and not ev.data and self.is_connected():
            self._connected_device = None
            self._set_connected_ui(False)
        elif ev.kind == 'error':
            self.status_label.setText(ev.data)
            self.log.emit(self.name, ev.data)
            if self.is_connected():
                self.disconnect_controller()
            exc = RuntimeError(ev.data)
            sys.excepthook(type(exc), exc, None)

    # ---------- snapshots (schema 1, same keys as before) ----------
    def get_state_dict(self, slot=None):
        calibration = {}
        cal = self.engine.get_calibration(self.engine_id)
        if cal is not None and self._connected_device is not None:
            calibration = {'device_model': self._connected_device.model,
                           'device_serial': self._connected_device.serial,
                           'range_dict': cal['range_dict'], 'angle_offsets': cal['angle_offsets']}
        d = self.selected_device()
        return {
            'slot': slot,
            'name': self.name,
            'connected': self.is_connected(),
            'preset_name': self.preset_name(),
            'connection': {
                'openvr_device': self.device_combo.currentText(),
                'openvr_device_model': d.model if d else None,
                'openvr_device_serial': d.serial if d else None,
                'midi_port': self.port_combo.currentText(),
                'midi_channel': self.channel_combo.currentText(),
                'midi_channel_index': self.channel_combo.currentIndex(),
                'connected': self.is_connected(),
            },
            'settings_data': self.settings_dict(),
            'calibration': calibration,
        }

    def apply_state_dict(self, state):
        result = {'connected': False, 'device_matched': True, 'midi_port_matched': True,
                  'requested_device': None, 'requested_midi_port': None, 'errors': []}
        if self.is_connected():
            self.disconnect_controller()
        preset = state.get('preset_name')
        settings = state.get('settings_data') or {}
        if settings:
            self.apply_settings_dict(settings)
            if preset:
                self._select_preset_name(preset)
                self._preset_signature = None
                p = paths.preset_path(preset)
                if os.path.exists(p):
                    with open(p, encoding='utf-8') as fh:
                        self._preset_signature = _signature(json.load(fh))
                self._on_edited()
        elif preset:
            self.load_preset(preset)

        conn = dict(state.get('connection') or {})
        cal = state.get('calibration') or {}
        self.refresh_devices()
        self.refresh_ports()
        req_dev = conn.get('openvr_device') or cal.get('device_model')
        req_model = conn.get('openvr_device_model') or cal.get('device_model')
        req_serial = conn.get('openvr_device_serial') or cal.get('device_serial')
        req_port = conn.get('midi_port')
        result['requested_device'] = req_dev
        result['requested_midi_port'] = req_port
        result['device_matched'] = self._select_device(req_dev, req_model, req_serial)
        if req_port:
            i = find_port(req_port, [self.port_combo.itemText(k) for k in range(self.port_combo.count())])
            result['midi_port_matched'] = i >= 0
            if i >= 0:
                self.port_combo.setCurrentIndex(i)
        ch = conn.get('midi_channel_index')
        if ch is not None and 0 <= ch < 16:
            self.channel_combo.setCurrentIndex(ch)

        if state.get('connected', conn.get('connected', False)) and result['device_matched'] \
                and result['midi_port_matched']:
            try:
                self.connect_controller()
                if cal.get('range_dict') or cal.get('angle_offsets'):
                    self.engine.set_calibration(self.engine_id, {k: cal.get(k) for k in ('range_dict', 'angle_offsets')})
                    if cal.get('range_dict'):
                        self.model.update_ranges(cal['range_dict'])
                result['connected'] = True
            except Exception as exc:
                result['errors'].append(f"{self.name}: {exc}")
                self.disconnect_controller()
        self._update_summary()
        return result

    def _select_device(self, label, model=None, serial=None):
        """Find the saved device: by serial, then label, then model name (as the old code did)."""
        if not self.devices:
            return False
        for i, d in enumerate(self.devices):
            if serial and d.serial == serial:
                self.device_combo.setCurrentIndex(i)
                return True
        for i, d in enumerate(self.devices):
            if label and (_norm(label) in _norm(d.label) or _norm(d.label) in _norm(label)):
                self.device_combo.setCurrentIndex(i)
                return True
        for i, d in enumerate(self.devices):
            if model and _norm(model) in (_norm(d.label), _norm(d.model)):
                self.device_combo.setCurrentIndex(i)
                return True
        return False

    def shutdown(self):
        self.engine.disconnect(self.engine_id)
