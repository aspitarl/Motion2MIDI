from PyQt5 import QtWidgets, QtCore
from PyQt5.QtWidgets import QFrame

from m2m.core.config import DistanceConfig
from m2m.gui import context


class DistanceLayout(QtWidgets.QVBoxLayout):
    def __init__(self, parent):
        super(DistanceLayout, self).__init__(parent)

        self.parent = parent


        connection_vlayout = QtWidgets.QVBoxLayout()

        hlayout = QtWidgets.QHBoxLayout()
        # Create dropdown menus for selecting the windows
        self.window1_label = QtWidgets.QLabel("Window A:")
        self.window1_label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        hlayout.addWidget(self.window1_label)

        self.window1_combobox = QtWidgets.QComboBox()
        self.window1_combobox.currentTextChanged.connect(self.change_windows)
        hlayout.addWidget(self.window1_combobox)

        self.require_device1_checkbox = QtWidgets.QCheckBox("Require Window A Toggle")
        self.require_device1_checkbox.setChecked(True)
        hlayout.addWidget(self.require_device1_checkbox)

        connection_vlayout.addLayout(hlayout)

        hlayout = QtWidgets.QHBoxLayout()
        self.window2_label = QtWidgets.QLabel("Window B:")
        self.window2_label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        hlayout.addWidget(self.window2_label)

        self.window2_combobox = QtWidgets.QComboBox()
        self.window2_combobox.currentTextChanged.connect(self.change_windows)
        hlayout.addWidget(self.window2_combobox)

        self.require_device2_checkbox = QtWidgets.QCheckBox("Require Window B Toggle")
        self.require_device2_checkbox.setChecked(True)
        hlayout.addWidget(self.require_device2_checkbox)

        connection_vlayout.addLayout(hlayout)




        hlayout = QtWidgets.QHBoxLayout()
        # Create a dropdown menu for selecting the MIDI port
        self.midi_port_label = QtWidgets.QLabel("MIDI Port:")
        self.midi_port_label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        hlayout.addWidget(self.midi_port_label)

        self.midi_port_combobox = QtWidgets.QComboBox()
        midi_port_names = context.get().output_names()
        self.midi_port_combobox.addItems(midi_port_names)
        # if any port contain 'distance' in the name, select it
        for i, port_name in enumerate(midi_port_names):
            if 'distance' in port_name.lower():
                self.midi_port_combobox.setCurrentIndex(i)
            
        hlayout.addWidget(self.midi_port_combobox)


        self.cc_number_label = QtWidgets.QLabel("CC Number:")
        self.cc_number_label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        hlayout.addWidget(self.cc_number_label)
        
        self.cc_number = QtWidgets.QSpinBox()
        self.cc_number.setRange(0, 127)
        self.cc_number.setValue(30)
        hlayout.addWidget(self.cc_number)

        self.channel_label = QtWidgets.QLabel("Ch:")
        self.channel_label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        hlayout.addWidget(self.channel_label)
        self.channel_spin = QtWidgets.QSpinBox()
        self.channel_spin.setRange(1, 16)
        self.channel_spin.setValue(4)          # channel 4: the old fixed value
        hlayout.addWidget(self.channel_spin)

        connection_vlayout.addLayout(hlayout)



        connection_frame = QFrame()
        connection_frame.setLayout(connection_vlayout)
        self.addWidget(connection_frame)

        settings_layout = QtWidgets.QVBoxLayout()   

        hbox = QtWidgets.QHBoxLayout()  
        # Create a toggle button to start and stop the polling thread
        self.toggle_button = QtWidgets.QPushButton("Start Polling")
        self.toggle_button.setCheckable(True)
        self.toggle_button.toggled.connect(self.toggle_thread)
        hbox.addWidget(self.toggle_button)


        self.delay_label = QtWidgets.QLabel("Delay (ms):")
        self.delay_label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        hbox.addWidget(self.delay_label)
        
        self.delay_spin_box = QtWidgets.QSpinBox()
        self.delay_spin_box.setRange(1, 1000)
        self.delay_spin_box.setValue(5)
        hbox.addWidget(self.delay_spin_box)

        settings_layout.addLayout(hbox)

        hbox = QtWidgets.QHBoxLayout()

        # Create a label to show the distance
        self.distance_label = QtWidgets.QLabel("Distance: ")
        hbox.addWidget(self.distance_label)

        # Create a slider to set the range from 0.0 to 5.0 with a display of 0.1
        self.range_label = QtWidgets.QLabel("Range:")
        self.range_label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        hbox.addWidget(self.range_label)
        
        self.range_spin_box = QtWidgets.QDoubleSpinBox()
        self.range_spin_box.setRange(0.1, 5.0)
        self.range_spin_box.setSingleStep(0.1)
        self.range_spin_box.setValue(1.5)
        hbox.addWidget(self.range_spin_box)

        self.invert_checkbox = QtWidgets.QCheckBox("Invert")
        self.invert_checkbox.setChecked(True)
        hbox.addWidget(self.invert_checkbox)

        settings_layout.addLayout(hbox)

        hlayout = QtWidgets.QHBoxLayout()
        self.invert_toggles_checkbox = QtWidgets.QCheckBox("Switch Window Invert Toggles")
        self.invert_toggles_checkbox.stateChanged.connect(self.toggle_invert_toggles)
        hlayout.addWidget(self.invert_toggles_checkbox)
        settings_layout.addLayout(hlayout)

        settings_frame = QFrame()
        settings_frame.setLayout(settings_layout)
        self.addWidget(settings_frame)

        # Any change sends a new DistanceConfig to the engine.
        for w in (self.require_device1_checkbox, self.require_device2_checkbox, self.invert_checkbox):
            w.stateChanged.connect(self.push_config)
        for w in (self.cc_number, self.delay_spin_box, self.channel_spin):
            w.valueChanged.connect(self.push_config)
        self.range_spin_box.valueChanged.connect(self.push_config)
        self.midi_port_combobox.currentTextChanged.connect(self.push_config)

    def get_state_dict(self):
        return {
            'window_a': self.window1_combobox.currentText(),
            'window_b': self.window2_combobox.currentText(),
            'require_window_a_toggle': self.require_device1_checkbox.isChecked(),
            'require_window_b_toggle': self.require_device2_checkbox.isChecked(),
            'midi_port': self.midi_port_combobox.currentText(),
            'cc_number': self.cc_number.value(),
            'midi_channel': self.channel_spin.value(),
            'delay_ms': self.delay_spin_box.value(),
            'range': self.range_spin_box.value(),
            'invert': self.invert_checkbox.isChecked(),
            'invert_toggles': self.invert_toggles_checkbox.isChecked(),
            'polling_enabled': self.toggle_button.isChecked(),
        }

    def apply_state_dict(self, state):
        state = state or {}
        self.update_window_comboboxes()

        result = {
            'midi_port_matched': True,
            'requested_midi_port': state.get('midi_port'),
        }

        self._set_combobox_text(self.window1_combobox, state.get('window_a'))
        self._set_combobox_text(self.window2_combobox, state.get('window_b'))
        self.require_device1_checkbox.setChecked(state.get('require_window_a_toggle', self.require_device1_checkbox.isChecked()))
        self.require_device2_checkbox.setChecked(state.get('require_window_b_toggle', self.require_device2_checkbox.isChecked()))

        midi_port = state.get('midi_port')
        if midi_port:
            result['midi_port_matched'] = self._set_combobox_text(self.midi_port_combobox, midi_port)

        self.cc_number.setValue(state.get('cc_number', self.cc_number.value()))
        self.channel_spin.setValue(state.get('midi_channel', 4))
        self.delay_spin_box.setValue(state.get('delay_ms', self.delay_spin_box.value()))
        self.range_spin_box.setValue(state.get('range', self.range_spin_box.value()))
        self.invert_checkbox.setChecked(state.get('invert', self.invert_checkbox.isChecked()))
        self.invert_toggles_checkbox.setChecked(state.get('invert_toggles', self.invert_toggles_checkbox.isChecked()))
        self.change_windows()

        polling_enabled = state.get('polling_enabled', self.toggle_button.isChecked())
        if self.toggle_button.isChecked() != polling_enabled:
            self.toggle_button.setChecked(polling_enabled)

        return result

    def _set_combobox_text(self, combobox, text):
        if not text:
            return False
        index = combobox.findText(text)
        if index < 0:
            return False
        combobox.setCurrentIndex(index)
        return True

    def toggle_thread(self, checked):
        self.toggle_button.setText("Stop Polling" if checked else "Start Polling")
        try:
            self.push_config()
        except Exception:
            self.toggle_button.blockSignals(True)
            self.toggle_button.setChecked(False)
            self.toggle_button.setText("Start Polling")
            self.toggle_button.blockSignals(False)
            raise

    def change_windows(self):
        self.push_config()

    def _engine_id(self, name):
        widget = self.parent.window_manager_layout.controller_widgets.get(name)
        return widget.engine_id if widget is not None else None

    def build_config(self):
        return DistanceConfig(
            controller_a=self._engine_id(self.window1_combobox.currentText()),
            controller_b=self._engine_id(self.window2_combobox.currentText()),
            require_a=self.require_device1_checkbox.isChecked(),
            require_b=self.require_device2_checkbox.isChecked(),
            port=self.midi_port_combobox.currentText() or None,
            cc=self.cc_number.value(),
            channel=self.channel_spin.value() - 1,
            interval_ms=self.delay_spin_box.value(),
            range_m=self.range_spin_box.value(),
            invert=self.invert_checkbox.isChecked(),
            enabled=self.toggle_button.isChecked(),
        )

    def push_config(self, *_):
        if not hasattr(self, 'toggle_button'):
            return              # still building the widgets
        context.get().engine.set_distance(self.build_config())

    def handle_engine_event(self, event):
        if event.kind == 'distance':
            self.distance_label.setText(f"Distance: {event.data['distance']:.2f}")

    def update_window_comboboxes(self):
        self.window1_combobox.clear()
        self.window2_combobox.clear()
        widget_names = list(self.parent.window_manager_layout.controller_widgets.keys())
        for widget_name in widget_names:
            self.window1_combobox.addItem(widget_name)
            self.window2_combobox.addItem(widget_name)
        
        # If there are more than 1 controller windows, set controller 2 as default for window2
        if len(widget_names) > 1:
            for i, widget_name in enumerate(widget_names):
                if "Controller 2" in widget_name:
                    self.window2_combobox.setCurrentIndex(i)
                    break

    def toggle_invert_toggles(self, state):
        window_manager_layout = self.parent.window_manager_layout
        for widget in window_manager_layout.controller_widgets.values():
            widget.settings_layout.checkbox_invert_toggle.setChecked(state == QtCore.Qt.Checked)
