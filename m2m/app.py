import argparse
import logging
import sys

from PyQt5 import QtWidgets

from m2m.gui import context
from m2m.gui.theme import apply_dark_theme
from mido.backends import rtmidi  # noqa: F401  (pyinstaller needs this import)

logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog='motion2midi')
    p.add_argument('--sim', action='store_true',
                   help='fake controllers instead of SteamVR (for testing without VR)')
    p.add_argument('--fake-midi', action='store_true',
                   help='fake MIDI ports; nothing is sent (for testing without loopMIDI)')
    return p.parse_known_args(argv)[0]


def main(argv=None):
    args = parse_args(argv)
    app = QtWidgets.QApplication(sys.argv)
    apply_dark_theme(app)
    context.init(sim=args.sim, fake_midi=args.fake_midi)

    from m2m.gui.main_window import MainWindow
    main_window = MainWindow()
    main_window.restore_window_settings()
    main_window.add_controller()
    if args.sim:
        main_window.add_controller()
        main_window.statusBar().showMessage("Simulated controllers (--sim)")
    main_window.show()

    code = app.exec_()
    context.shutdown()
    sys.exit(code)


if __name__ == '__main__':
    main()
