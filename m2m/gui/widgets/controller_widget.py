from PyQt5.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QTextEdit, QLabel,
    QWidget, QFrame, QLayout
)
from PyQt5 import QtCore, QtWidgets
import itertools
import sys

from m2m.core.config import ControllerSettings
from m2m.gui import context
from m2m.gui.layouts.connection_layout import ConnectionLayout
from m2m.gui.layouts.settings_layout import SettingsLayout

_ids = itertools.count(1)


class ControllerWidget(QtWidgets.QWidget):
    # Signal emitted when title should be updated (for parent to handle)
    title_update_requested = QtCore.pyqtSignal()
    
    def __init__(self, name="Controller", parent=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.parent = parent
        self.name = name
        # Stable key for the engine; self.name changes when controllers are renumbered.
        self.engine_id = f"ctrl-{next(_ids)}"
        self.engine = context.get().engine
        self._connected_device = None
        layout = QVBoxLayout()
        layout.setSpacing(3)  # Add spacing between sections
        layout.setContentsMargins(5, 5, 5, 5)  # Add margins around the widget
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        
        # Set minimum and maximum width for better horizontal layout
        self.setMinimumWidth(450)  # Increased from 300
        self.setMaximumWidth(600)  # Increased from 400
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Maximum)

        # Add name label at the top
        name_label = QLabel(f"<b>{self.name}</b>")
        name_label.setAlignment(QtCore.Qt.AlignCenter)
        name_label.setStyleSheet("QLabel { background-color: #2a82da; color: white; padding: 2px; margin-bottom: 2px; }")
        # Keep the title bar at text-height so it never expands with parent layout changes.
        name_label.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
        text_height = name_label.fontMetrics().height()
        name_label.setFixedHeight(text_height + 8)
        layout.addWidget(name_label)

        # Connection layout with border
        self.connection_layout = ConnectionLayout()
        self.connection_layout.pushbutton_connect.clicked.connect(self.connect_object)
        self.connection_layout.pushbutton_disconnect.clicked.connect(self.disconnect_objects)
        connection_frame = QFrame()
        connection_frame.setLayout(self.connection_layout)
        layout.addWidget(connection_frame)
        self.connection_layout.discover_openvr_objects()

        # Settings layout with border
        all_settings_layout = QVBoxLayout()
        self.settings_layout = SettingsLayout(parent=self)
        self.settings_layout.settings_changed.connect(self.update_device_settings)
        self.settings_layout.tolerance_slider.valueChanged.connect(self.update_active_mode_tolerance)
        all_settings_layout.addLayout(self.settings_layout)
        settings_frame = QFrame()
        settings_frame.setLayout(all_settings_layout)
        layout.addWidget(settings_frame)

        self.update_active_mode_tolerance(self.settings_layout.tolerance_slider.value())
        self.settings_layout.load_data()

        # Add status info display
        status_layout = QHBoxLayout()
        status_label = QLabel("Status:")
        status_label.setFixedWidth(50)  # Fixed width to prevent compression
        status_layout.addWidget(status_label)
        self.status_text_edit = QTextEdit()
        self.status_text_edit.setReadOnly(True)
        self.status_text_edit.setFixedHeight(20)  # Compact height
        self.status_text_edit.setMinimumWidth(200)  # Ensure minimum width
        status_layout.addWidget(self.status_text_edit)
        layout.addLayout(status_layout)
        self.status_text_edit.setText("Initialized")


        self.setLayout(layout)
        self.updateGeometry()
    
    def current_settings(self):
        return ControllerSettings.from_dict(self.settings_layout.get_state_dict())

    def update_device_settings(self, *_):
        """Send the panel's settings to the engine (whole object, replaced)."""
        if self.is_connected():
            self.engine.set_settings(self.engine_id, self.current_settings())

    def connect_object(self):
        device = self.connection_layout.selected_device()
        if device is None:
            raise Exception("No devices found, cannot connect. Try refreshing the list.")

        midi_port = self.connection_layout.combobox_midi_ports.currentText()
        channel = self.connection_layout.combobox_midi_channels.currentIndex()
        self.engine.connect(self.engine_id, device.index, midi_port, channel, self.current_settings())
        self._connected_device = device

        self.connection_layout.checkbox_isconnected.setChecked(True)
        self.title_update_requested.emit()

    def disconnect_objects(self):
        self.engine.disconnect(self.engine_id)
        self._connected_device = None
        self.connection_layout.checkbox_isconnected.setChecked(False)

        if self.settings_layout.checkbox_invert_toggle.isChecked():
            self.settings_layout.checkbox_invert_toggle.setChecked(False)

        self.title_update_requested.emit()

    def closeEvent(self, event):
        super().closeEvent(event)

    def cleanup(self):
        """Clean up resources when widget is being removed"""
        self.engine.disconnect(self.engine_id)

    def handle_engine_event(self, event):
        """Called by the main window's event pump (GUI thread)."""
        if event.kind == 'status':
            self.update_status_text_edit(event.data)
        elif event.kind == 'calibration':
            self.settings_layout.update_ranges(event.data['range_dict'])
        elif event.kind == 'connected' and not event.data and self.is_connected():
            self.disconnect_objects()
        elif event.kind == 'error':
            self.update_status_text_edit(event.data)
            if self.is_connected():
                self.disconnect_objects()
            exc = RuntimeError(event.data)
            sys.excepthook(type(exc), exc, None)

    def get_state_dict(self, slot=None):
        calibration = {}
        cal = self.engine.get_calibration(self.engine_id)
        if cal is not None and self._connected_device is not None:
            calibration = {
                'device_model': self._connected_device.model,
                'device_serial': self._connected_device.serial,
                'range_dict': cal['range_dict'],
                'angle_offsets': cal['angle_offsets'],
            }

        return {
            'slot': slot,
            'name': self.name,
            'connected': self.is_connected(),
            'preset_name': self.settings_layout._fileselect_combo.currentText(),
            'connection': self.connection_layout.get_state_dict(),
            'settings_data': self.settings_layout.get_state_dict(),
            'calibration': calibration,
        }

    def apply_state_dict(self, state):
        result = {
            'connected': False,
            'device_matched': True,
            'midi_port_matched': True,
            'requested_device': None,
            'requested_midi_port': None,
            'errors': [],
        }

        if self.is_connected():
            self.disconnect_objects()

        preset_name = state.get('preset_name')
        settings_data = state.get('settings_data', {})

        if settings_data:
            self.settings_layout.apply_state_dict(settings_data)
            if preset_name:
                self.settings_layout.set_selected_preset_name(preset_name)
        elif preset_name:
            self.settings_layout.apply_preset_name(preset_name)

        connection_state = dict(state.get('connection', {}))
        calibration = state.get('calibration', {})
        if not connection_state.get('openvr_device'):
            connection_state['openvr_device'] = calibration.get('device_model')
        if not connection_state.get('openvr_device_model'):
            connection_state['openvr_device_model'] = calibration.get('device_model')
        if not connection_state.get('openvr_device_serial'):
            connection_state['openvr_device_serial'] = calibration.get('device_serial')

        connection_result = self.connection_layout.apply_state_dict(connection_state)
        result.update(connection_result)

        should_connect = state.get('connected', connection_state.get('connected', False))
        if should_connect and result['device_matched'] and result['midi_port_matched']:
            try:
                self.connect_object()
                self._apply_calibration_state(state.get('calibration', {}))
                result['connected'] = True
            except Exception as exc:
                result['errors'].append(f"{self.name}: {exc}")
                self.disconnect_objects()

        self.update_device_settings()
        return result

    def _apply_calibration_state(self, calibration_state):
        if not calibration_state or not self.is_connected():
            return
        cal = {k: calibration_state.get(k) for k in ('range_dict', 'angle_offsets')}
        self.engine.set_calibration(self.engine_id, cal)
        if cal['range_dict']:
            self.settings_layout.update_ranges(cal['range_dict'])

    def update_active_mode_tolerance(self, value):
        tolerance = value / 100.0
        self.settings_layout.tolerance_value_label.setText(f"{tolerance:.2f}")
        self.settings_layout.timeout_spinbox.setEnabled(tolerance != 0.0)

    def update_status_text_edit(self, status):
        self.status_text_edit.setText(status)

    def get_controller_name(self):
        """Get the name of the connected controller for display purposes"""
        if self._connected_device is not None:
            return self._connected_device.label
        return "No Controller"

    def is_connected(self):
        """Check if this widget is currently connected to a controller"""
        return self.connection_layout.checkbox_isconnected.isChecked()
