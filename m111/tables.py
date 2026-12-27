"""Read-only lists. Keep database identity separate from table position."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QHeaderView, QLabel, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from m111.ui import MODULES, button, row


class Table(QTableWidget):
    def __init__(self, fields, stretch):
        super().__init__(0, len(fields))
        self.fields = fields
        self.rows = []
        self.verticalHeader().hide()
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setMinimumHeight(98)
        header = self.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setMinimumSectionSize(64)
        for i, field in enumerate(fields):
            if field == stretch:
                header.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch)
            else:
                self.setColumnWidth(i, fields[field][2])

    def populate(self, t, rows, selected=None):
        previous = self.current()
        if selected is None and previous is not None:
            selected = previous["id"]
        self.rows = rows
        self.setHorizontalHeaderLabels([t(*pair[:2]) for pair in self.fields.values()])
        self.setRowCount(0)
        self.setRowCount(len(rows))
        for index, record in enumerate(rows):
            for col, field in enumerate(self.fields):
                value = record[field]
                text = str(value) if value is not None and value != "" else "—"
                cell = QTableWidgetItem(" ".join(text.splitlines()))
                self.setItem(index, col, cell)
            if selected == record["id"]:
                self.selectRow(index)

    def current(self):
        i = self.currentRow()
        return self.rows[i] if 0 <= i < len(self.rows) else None


COLUMNS = {
    "sessions": {
        "night": ("Ночь", "Night", 126), "name": ("Сеанс", "Session", 0),
        "site": ("Площадка", "Site", 205), "zone": ("Часовой пояс", "Time zone", 215),
        "total": ("Записей", "Entries", 98),
    },
    "sites": {
        "name": ("Площадка", "Site", 0), "zone": ("Часовой пояс", "Time zone", 223),
        "latitude": ("Широта, °", "Latitude, °", 144),
        "longitude": ("Долгота, °", "Longitude, °", 144),
    },
    "kits": {"name": ("Комплект", "Setup", 310), "details": ("Описание", "Details", 0)},
}


class Directory(QWidget):
    def __init__(self, parent, kind):
        super().__init__()
        t = parent.t
        self.kind = kind
        self.table = Table(COLUMNS[kind], "details" if kind == "kits" else "name")
        title = t.bind(QLabel(), *MODULES[kind])
        title.setObjectName("heading")
        add = t.bind(button("", lambda: parent.add_item(kind), True), "Добавить", "Add")
        label = ("Открыть", "Open") if kind == "sessions" else ("Изменить", "Edit")
        edit = t.bind(button("", self.open), *label)
        edit.setEnabled(False)
        self.table.itemSelectionChanged.connect(lambda: edit.setEnabled(self.table.currentRow() >= 0))
        self.table.itemDoubleClicked.connect(self.open)
        self.host = parent
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.addLayout(row(title, None, edit, add))
        layout.addWidget(self.table)

    def open(self):
        entry = self.table.current()
        if entry is not None:
            self.host.open_item(self.kind, entry)
