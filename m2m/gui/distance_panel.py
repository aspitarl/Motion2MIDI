"""Distance between two controllers as a CC (a dock panel)."""
from PyQt5 import QtWidgets

from m2m.core.midi_out import find_port
from m2m.core.config import DistanceConfig
from m2m.gui import context


class DistancePanel(QtWidgets.QWidget):
    def __init__(self, rows_fn, parent=None):
        """rows_fn() returns the current ControllerRow list."""
        super().__init__(parent)
        self.rows_fn = rows_fn
        self.engine = context.get().engine

        self.combo_a = QtWidgets.QComboBox()
        self.combo_b = QtWidgets.QComboBox()
        self.req_a = QtWidgets.QCheckBox('needs its toggle')
        self.req_b = QtWidgets.QCheckBox('needs its toggle')
        self.req_a.setChecked(True)
        self.req_b.setChecked(True)
        self.port = QtWidgets.QComboBox()
        self.port.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        self.cc = QtWidgets.QSpinBox()
        self.cc.setRange(0, 127)
        self.cc.setValue(30)
        self.channel = QtWidgets.QSpinBox()
        self.channel.setRange(1, 16)
        self.channel.setValue(4)
        self.range = QtWidgets.QDoubleSpinBox()
        self.range.setRange(0.1, 5.0)
        self.range.setSingleStep(0.1)
        self.range.setValue(1.5)
        self.range.setSuffix(' m')
        self.delay = QtWidgets.QSpinBox()
        self.delay.setRange(1, 1000)
        self.delay.setValue(5)
        self.delay.setSuffix(' ms')
        self.invert = QtWidgets.QCheckBox('Invert')
        self.invert.setChecked(True)
        self.switch_toggles = QtWidgets.QCheckBox('All controllers send unless touching thumbpad')
        self.start = QtWidgets.QPushButton('Start')
        self.start.setCheckable(True)
        self.readout = QtWidgets.QLabel('distance –')
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 127)
        self.bar.setTextVisible(True)
        self.bar.setFormat('%v')

        form = QtWidgets.QFormLayout(self)
        a = QtWidgets.QHBoxLayout()
        a.addWidget(self.combo_a, 1)
        a.addWidget(self.req_a)
        b = QtWidgets.QHBoxLayout()
        b.addWidget(self.combo_b, 1)
        b.addWidget(self.req_b)
        out = QtWidgets.QHBoxLayout()
        out.addWidget(self.port, 1)
        out.addWidget(QtWidgets.QLabel('CC'))
        out.addWidget(self.cc)
        out.addWidget(QtWidgets.QLabel('Ch'))
        out.addWidget(self.channel)
        sc = QtWidgets.QHBoxLayout()
        sc.addWidget(self.range)
        sc.addWidget(QtWidgets.QLabel('every'))
        sc.addWidget(self.delay)
        sc.addWidget(self.invert)
        sc.addStretch(1)
        run = QtWidgets.QHBoxLayout()
        run.addWidget(self.start)
        run.addWidget(self.readout)
        run.addWidget(self.bar, 1)
        form.addRow('Controller A', a)
        form.addRow('Controller B', b)
        form.addRow('Output', out)
        form.addRow('Full scale', sc)
        form.addRow('', self.switch_toggles)
        form.addRow(run)

        self.refresh_ports()
        for w in (self.req_a, self.req_b, self.invert):
            w.toggled.connect(self.push_config)
        for w in (self.cc, self.channel, self.delay):
            w.valueChanged.connect(self.push_config)
        self.range.valueChanged.connect(self.push_config)
        for w in (self.combo_a, self.combo_b, self.port):
            w.currentIndexChanged.connect(self.push_config)
        self.start.toggled.connect(self._start_toggled)
        self.switch_toggles.toggled.connect(self._switch_toggles)

    def refresh_ports(self):
        cur = self.port.currentText()
        self.port.blockSignals(True)
        self.port.clear()
        names = context.get().output_names()
        self.port.addItems(names)
        pick = cur or next((n for n in names if 'distance' in n.lower()), '')
        if pick:
            self.port.setCurrentText(pick)
        self.port.blockSignals(False)

    def set_controller_names(self, names):
        """Called when controllers are added, removed or renumbered."""
        for combo, default in ((self.combo_a, 0), (self.combo_b, 1)):
            cur = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(names)
            if cur in names and not (combo is self.combo_b and cur == self.combo_a.currentText()
                                     and len(names) > 1):
                combo.setCurrentText(cur)
            elif names:
                combo.setCurrentIndex(min(default, len(names) - 1))
            combo.blockSignals(False)
        self.push_config()

    def _engine_id(self, name):
        for r in self.rows_fn():
            if r.name == name:
                return r.engine_id
        return None

    def build_config(self):
        return DistanceConfig(
            controller_a=self._engine_id(self.combo_a.currentText()),
            controller_b=self._engine_id(self.combo_b.currentText()),
            require_a=self.req_a.isChecked(), require_b=self.req_b.isChecked(),
            port=self.port.currentText() or None, cc=self.cc.value(),
            channel=self.channel.value() - 1, interval_ms=self.delay.value(),
            range_m=self.range.value(), invert=self.invert.isChecked(),
            enabled=self.start.isChecked())

    def push_config(self, *_):
        self.engine.set_distance(self.build_config())

    def _start_toggled(self, on):
        self.start.setText('Stop' if on else 'Start')
        try:
            self.push_config()
        except Exception:
            self.start.blockSignals(True)
            self.start.setChecked(False)
            self.start.setText('Start')
            self.start.blockSignals(False)
            raise

    def _switch_toggles(self, on):
        for r in self.rows_fn():
            r.set_invert_toggle(on)

    def handle_engine_event(self, ev):
        if ev.kind == 'distance':
            self.readout.setText(f"distance {ev.data['distance']:.2f} m")
            self.bar.setValue(ev.data['cc'])

    def summary(self):
        """Short text for the main window when distance is running."""
        if not self.start.isChecked():
            return ''
        return f"distance → {self.port.currentText()} CC{self.cc.value()} ch{self.channel.value()}"

    # snapshot keys as before (window_a/window_b are controller names)
    def get_state_dict(self):
        return {
            'window_a': self.combo_a.currentText(), 'window_b': self.combo_b.currentText(),
            'require_window_a_toggle': self.req_a.isChecked(),
            'require_window_b_toggle': self.req_b.isChecked(),
            'midi_port': self.port.currentText(), 'cc_number': self.cc.value(),
            'midi_channel': self.channel.value(), 'delay_ms': self.delay.value(),
            'range': self.range.value(), 'invert': self.invert.isChecked(),
            'invert_toggles': self.switch_toggles.isChecked(),
            'polling_enabled': self.start.isChecked(),
        }

    def apply_state_dict(self, st):
        st = st or {}
        result = {'midi_port_matched': True, 'requested_midi_port': st.get('midi_port')}
        widgets = [self.combo_a, self.combo_b, self.port, self.req_a, self.req_b, self.cc,
                   self.channel, self.delay, self.range, self.invert]
        for w in widgets:
            w.blockSignals(True)
        try:
            for combo, key in ((self.combo_a, 'window_a'), (self.combo_b, 'window_b')):
                if st.get(key) and combo.findText(st[key]) >= 0:
                    combo.setCurrentText(st[key])
            if st.get('midi_port'):
                i = find_port(st['midi_port'], [self.port.itemText(k) for k in range(self.port.count())])
                result['midi_port_matched'] = i >= 0
                if i >= 0:
                    self.port.setCurrentIndex(i)
            self.req_a.setChecked(st.get('require_window_a_toggle', self.req_a.isChecked()))
            self.req_b.setChecked(st.get('require_window_b_toggle', self.req_b.isChecked()))
            self.cc.setValue(st.get('cc_number', self.cc.value()))
            self.channel.setValue(st.get('midi_channel', 4))
            self.delay.setValue(st.get('delay_ms', self.delay.value()))
            self.range.setValue(st.get('range', self.range.value()))
            self.invert.setChecked(st.get('invert', self.invert.isChecked()))
        finally:
            for w in widgets:
                w.blockSignals(False)
        self.switch_toggles.setChecked(st.get('invert_toggles', self.switch_toggles.isChecked()))
        want = st.get('polling_enabled', self.start.isChecked())
        if self.start.isChecked() != want:
            self.start.setChecked(want)
        else:
            self.push_config()
        return result
