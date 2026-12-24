"""Small live indicators for the controller rows: a state light and a strip of CC meters."""
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

STATE_COLOURS = {
    None: QtGui.QColor(85, 85, 85),             # not connected
    'idle': QtGui.QColor(46, 100, 50),
    'active': QtGui.QColor(76, 200, 80),
    'paused': QtGui.QColor(201, 162, 39),
    'lost': QtGui.QColor(190, 70, 60),
    'range': QtGui.QColor(42, 130, 218),
}
STATE_TEXT = {None: 'off', 'idle': 'waiting', 'active': 'sending', 'paused': 'paused: not moving',
              'lost': 'no tracking', 'range': 'range set'}


class StateLight(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = None
        d = self.fontMetrics().height() - 2
        self._d = d
        self.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)

    def sizeHint(self):
        return QtCore.QSize(self._d + 2, self._d + 2)

    def set_state(self, state):
        if state != self.state:
            self.state = state
            self.setToolTip(STATE_TEXT.get(state, str(state)))
            self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(STATE_COLOURS.get(self.state, STATE_COLOURS[None]))
        p.drawEllipse(1, 1, self._d, self._d)


class MeterStrip(QtWidgets.QWidget):
    """One labelled bar per sending dimension. Shrinks and grows with the row."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dims = []
        self.values = {}
        self.dimmed = True
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

    def set_dims(self, dims):
        dims = list(dims)
        if dims != self.dims:
            self.dims = dims
            self.updateGeometry()
            self.update()

    def set_values(self, values):
        self.values = dict(values)
        self.update()

    def set_dimmed(self, dimmed):
        if dimmed != self.dimmed:
            self.dimmed = dimmed
            self.update()

    def _cell_min(self):
        return self.fontMetrics().horizontalAdvance('vel') + 28

    def sizeHint(self):
        return QtCore.QSize(max(1, len(self.dims)) * (self._cell_min() + 30), self.fontMetrics().height() + 4)

    def minimumSizeHint(self):
        return QtCore.QSize(max(1, len(self.dims)) * self._cell_min(), self.fontMetrics().height() + 4)

    def paintEvent(self, _):
        if not self.dims:
            return
        p = QtGui.QPainter(self)
        fm = self.fontMetrics()
        n = len(self.dims)
        gap = 6
        cw = (self.width() - gap * (n - 1)) / n
        h = self.height()
        bar_col = QtGui.QColor(42, 130, 218) if not self.dimmed else QtGui.QColor(70, 90, 110)
        for i, dim in enumerate(self.dims):
            x = int(i * (cw + gap))
            label = dim[:3] if len(dim) > 4 else dim
            lw = fm.horizontalAdvance(label) + 4
            p.setPen(QtGui.QColor(170, 170, 170))
            p.drawText(QtCore.QRect(x, 0, lw, h), Qt.AlignLeft | Qt.AlignVCenter, label)
            bar = QtCore.QRect(x + lw, 3, max(4, int(cw) - lw), h - 6)
            p.fillRect(bar, QtGui.QColor(55, 55, 55))
            v = self.values.get(dim)
            if v is not None:
                p.fillRect(QtCore.QRect(bar.left(), bar.top(), int(bar.width() * v / 127), bar.height()), bar_col)
