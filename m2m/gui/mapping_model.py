"""The mapping table: a real Qt model plus delegates (no widget grid)."""
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from m2m.core.custom_mappings import CUSTOM_EQUATIONS, STANDARD_DIMENSIONS

DIM_OPTIONS = STANDARD_DIMENSIONS + list(CUSTOM_EQUATIONS)
COLUMNS = ['dim', 'CC', 'send', 'solo', 'min_range', 'max_range', 'invert', 'value']
HEADERS = ['Dim', 'CC', 'Send', 'Solo', 'Min', 'Max', 'Inv', 'Value']
BOOL_COLS = {'send', 'solo', 'invert'}
COL = {name: i for i, name in enumerate(COLUMNS)}


class MappingModel(QtCore.QAbstractTableModel):
    """Rows are dicts with the preset keys (dim, CC, send, solo, min_range, max_range, invert)."""

    edited = QtCore.pyqtSignal()        # user or code changed the mapping (not the live values)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = []
        self._values = {}

    # ----- Qt model API -----
    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = COLUMNS[index.column()]
        if col in BOOL_COLS:
            if role == Qt.CheckStateRole:
                return Qt.Checked if row[col] else Qt.Unchecked
            return None
        if col == 'value':
            if role in (Qt.DisplayRole, Qt.UserRole):
                return self._values.get(row['dim'])
            return None
        if role == Qt.DisplayRole:
            v = row[col]
            return f"{v:.3f}" if col in ('min_range', 'max_range') else str(v)
        if role == Qt.EditRole:
            return row[col]
        if role == Qt.TextAlignmentRole and col != 'dim':
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def setData(self, index, value, role=Qt.EditRole):
        if not index.isValid():
            return False
        r, col = index.row(), COLUMNS[index.column()]
        row = self._rows[r]
        if col in BOOL_COLS and role == Qt.CheckStateRole:
            on = value == Qt.Checked or value is True
            row[col] = on
            if col == 'solo' and on:            # only one solo row
                for i, other in enumerate(self._rows):
                    if i != r and other['solo']:
                        other['solo'] = False
                        ix = self.index(i, COL['solo'])
                        self.dataChanged.emit(ix, ix)
        elif role == Qt.EditRole and col in ('dim', 'CC', 'min_range', 'max_range'):
            row[col] = {'dim': str, 'CC': int}.get(col, float)(value)
        else:
            return False
        self.dataChanged.emit(index, index)
        self.edited.emit()
        return True

    def flags(self, index):
        if not index.isValid():
            return Qt.NoItemFlags
        col = COLUMNS[index.column()]
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if col in BOOL_COLS:
            return f | Qt.ItemIsUserCheckable
        if col == 'value':
            return f
        return f | Qt.ItemIsEditable

    # ----- helpers -----
    def rows(self):
        return [dict(r) for r in self._rows]

    def set_rows(self, rows):
        self.beginResetModel()
        self._rows = [{'dim': str(r['dim']), 'CC': int(r['CC']), 'send': bool(r.get('send', True)),
                       'solo': bool(r.get('solo', False)), 'min_range': float(r.get('min_range', 0.0)),
                       'max_range': float(r.get('max_range', 1.0)), 'invert': bool(r.get('invert', False))}
                      for r in rows]
        self.endResetModel()
        self.edited.emit()

    def add_row(self):
        used = {r['dim'] for r in self._rows}
        dim = next((d for d in DIM_OPTIONS if d not in used), DIM_OPTIONS[0])
        cc = max([r['CC'] for r in self._rows] + [21]) + 1
        n = len(self._rows)
        self.beginInsertRows(QtCore.QModelIndex(), n, n)
        self._rows.append({'dim': dim, 'CC': min(cc, 127), 'send': True, 'solo': False,
                           'min_range': 0.0, 'max_range': 1.0, 'invert': False})
        self.endInsertRows()
        self.edited.emit()

    def remove_row(self, r):
        if 0 <= r < len(self._rows):
            self.beginRemoveRows(QtCore.QModelIndex(), r, r)
            del self._rows[r]
            self.endRemoveRows()
            self.edited.emit()

    def update_ranges(self, range_dict):
        changed = False
        for row in self._rows:
            rd = range_dict.get(row['dim'])
            if rd and (row['min_range'], row['max_range']) != (rd['min'], rd['max']):
                row['min_range'], row['max_range'] = float(rd['min']), float(rd['max'])
                changed = True
        if changed:
            self.dataChanged.emit(self.index(0, COL['min_range']),
                                  self.index(len(self._rows) - 1, COL['max_range']))
            self.edited.emit()

    def set_values(self, values):
        """Live CC values from the engine (display only)."""
        self._values = dict(values)
        if self._rows:
            self.dataChanged.emit(self.index(0, COL['value']),
                                  self.index(len(self._rows) - 1, COL['value']))


class MappingDelegate(QtWidgets.QStyledItemDelegate):
    """Editors per column, and a small bar for the live value."""

    def createEditor(self, parent, option, index):
        col = COLUMNS[index.column()]
        if col == 'dim':
            w = QtWidgets.QComboBox(parent)
            w.addItems(DIM_OPTIONS)
            return w
        if col == 'CC':
            w = QtWidgets.QSpinBox(parent)
            w.setRange(0, 127)
            return w
        if col in ('min_range', 'max_range'):
            w = QtWidgets.QDoubleSpinBox(parent)
            w.setDecimals(4)
            w.setRange(-9999, 9999)
            w.setSingleStep(0.01)
            return w
        return super().createEditor(parent, option, index)

    def setEditorData(self, editor, index):
        v = index.data(Qt.EditRole)
        if isinstance(editor, QtWidgets.QComboBox):
            i = editor.findText(str(v))
            if i < 0:
                editor.addItem(str(v))
                i = editor.count() - 1
            editor.setCurrentIndex(i)
        elif isinstance(editor, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
            editor.setValue(v)
        else:
            super().setEditorData(editor, index)

    def setModelData(self, editor, model, index):
        if isinstance(editor, QtWidgets.QComboBox):
            model.setData(index, editor.currentText())
        elif isinstance(editor, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
            editor.interpretText()
            model.setData(index, editor.value())
        else:
            super().setModelData(editor, model, index)

    def paint(self, painter, option, index):
        if COLUMNS[index.column()] != 'value':
            return super().paint(painter, option, index)
        v = index.data(Qt.UserRole)
        r = option.rect.adjusted(3, 4, -3, -4)
        painter.save()
        painter.fillRect(r, QtGui.QColor(60, 60, 60))
        if v is not None:
            w = int(r.width() * v / 127)
            painter.fillRect(QtCore.QRect(r.left(), r.top(), w, r.height()), QtGui.QColor(42, 130, 218))
            painter.setPen(QtGui.QColor(230, 230, 230))
            painter.drawText(r, Qt.AlignCenter, str(v))
        painter.restore()


def make_table(model, parent=None):
    """A QTableView whose height follows its rows (no inner scrolling)."""
    view = QtWidgets.QTableView(parent)
    view.setModel(model)
    view.setItemDelegate(MappingDelegate(view))
    view.verticalHeader().setVisible(False)
    view.verticalHeader().setDefaultSectionSize(view.fontMetrics().height() + 8)
    hh = view.horizontalHeader()
    hh.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
    hh.setSectionResizeMode(COL['value'], QtWidgets.QHeaderView.Stretch)
    hh.setMinimumSectionSize(view.fontMetrics().horizontalAdvance('Send') + 12)
    view.setSizeAdjustPolicy(QtWidgets.QAbstractScrollArea.AdjustToContents)
    view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    view.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
    view.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    view.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
    view.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked
                         | QtWidgets.QAbstractItemView.SelectedClicked
                         | QtWidgets.QAbstractItemView.EditKeyPressed)

    def refit(*_):
        view.updateGeometry()
    model.modelReset.connect(refit)
    model.rowsInserted.connect(refit)
    model.rowsRemoved.connect(refit)
    return view
