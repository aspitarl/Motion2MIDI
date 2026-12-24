"""Render the main window offscreen with simulated controllers and save PNGs.

Usage: QT_QPA_PLATFORM=offscreen python tools/screenshots.py OUT_DIR
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5 import QtWidgets  # noqa: E402

from m2m.core.sim import DEFAULT_DEVICES, SimSource  # noqa: E402
from m2m.core.tracking import DeviceInfo  # noqa: E402
from m2m.gui import context  # noqa: E402
from m2m.gui.theme import apply_dark_theme  # noqa: E402


def spin(app, s):
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def main(out):
    os.makedirs(out, exist_ok=True)
    app = QtWidgets.QApplication(sys.argv)
    apply_dark_theme(app)
    src = SimSource(devices=(DEFAULT_DEVICES[0], DeviceInfo(2, 'LHR-1AB39A86', 'Left Vive', has_touchpad=False)),
                    script=True)
    context.init(fake_midi=True, source=src)
    from m2m.gui.main_window import MainWindow
    from m2m.gui.osc_handler import OSCPresetLayout
    OSCPresetLayout.start_osc_listener = lambda self: None     # the real app may hold the UDP port
    w = MainWindow()
    sys.excepthook = sys.__excepthook__     # print errors instead of opening the error dialog
    for _ in range(2):
        w.add_controller()
    w.show()
    for r in w.rows:
        r.connect_button.click()
    for d in src.sim.values():
        d.touched = True
    src.script = True
    spin(app, 1.5)

    def shot(name):
        spin(app, 0.4)
        w.grab().save(os.path.join(out, name))
        print(name, w.width(), w.height())

    w.set_compact(True)
    shot('1-compact.png')
    w.set_compact(False)
    w.rows[0].set_expanded(True)
    shot('2-row-expanded.png')
    w.rows[0].adv_button.setChecked(True)
    shot('3-advanced.png')
    w.rows[0].adv_button.setChecked(False)
    w.rows[0].set_expanded(False)
    w.distance_panel.start.setChecked(True)
    w.distance_dock.show()
    w.log_dock.show()
    shot('4-docks.png')
    w.close()
    for r in w.rows:
        r.shutdown()
    context.shutdown()


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'screens')
