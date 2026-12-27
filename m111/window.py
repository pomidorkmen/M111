"""M111 journal. All writes are explicit, even when switching sessions."""

import io
import sqlite3
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PySide6.QtCore import QDate, QDateTime, QIODevice, QSaveFile, QTime, QTimeZone, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QBoxLayout, QComboBox, QDateTimeEdit, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QSplitter,
    QVBoxLayout, QWidget,
)

from m111.dialogs import KitDialog, SessionDialog, SiteDialog, choose, error
from m111.store import Store, local_time, utc_choices, write_csv
from m111.tables import Directory, Table
from m111.ui import MODULES, Shell, button, row

METHODS = {
    "visual": ("Визуально", "Visual"),
    "photo": ("Съёмка", "Imaging"),
    "measure": ("Измерения", "Measurement"),
}

FIELDS = {
    "local": ("Дата и время", "Local time", 166),
    "target": ("Объект", "Object", 146),
    "mode": ("Способ", "Method", 125),
    "kit": ("Оптика", "Setup", 148),
    "notes": ("Заметки", "Notes", 0),
}


def rule():
    line = QFrame()
    line.setObjectName("rule")
    line.setFixedHeight(1)
    return line


def plain():
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class Window(Shell):
    def __init__(self, directory: Path):
        super().__init__(directory)
        self.store = Store(directory / "journal.sqlite3")
        self.session = None
        self.edit_key = None
        self.original = None
        self.directories = {}
        self.add_page("journal", self.journal_page())
        for key in MODULES:
            page = Directory(self, key)
            self.directories[key] = page
            self.add_page(key, page)

        self.tab_row.addStretch()
        self.sessions = QComboBox()
        self.sessions.setFixedWidth(235)
        self.sessions.activated.connect(self.select_session)
        self.tab_row.addWidget(self.sessions)
        self.tab_row.addSpacing(8)
        self.add_session = self.t.bind(button("", self.new_session), "Новый сеанс", "New session")
        self.tab_row.addWidget(self.add_session)
        self.tab_row.addSpacing(10)
        for ru, en, callback, shortcut in [
            ("Новый сеанс", "New session", self.new_session, "Ctrl+Shift+N"),
            ("Новая запись", "New entry", self.reset_record, "Ctrl+N"),
            ("Сохранить", "Save", self.save_record, "Ctrl+Return"),
            ("Экспорт CSV", "Export CSV", self.export, "Ctrl+Shift+E"),
            ("Выход", "Quit", self.close, "Ctrl+Q"),
        ]:
            action = self.t.bind(self.session_menu.addAction(ru), ru, en)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(callback)

        self.apply_view()
        self.switch("journal")
        self.reload(self.settings.value("session", 0, type=int))
        self.clear_editor()
        self.update_labels()

    def journal_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.split = QSplitter(Qt.Orientation.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(1)
        outer.addWidget(self.split)
        self.split.addWidget(self.editor())
        self.split.addWidget(self.history())
        self.split.setSizes([335, 230])
        return page

    def editor(self):
        t = self.t
        body = QWidget()
        self.editor_row = QHBoxLayout(body)
        self.editor_row.setContentsMargins(0, 0, 0, 0)
        self.editor_row.setSpacing(0)
        self.form = QWidget()
        layout = QVBoxLayout(self.form)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        self.title = QLabel()
        self.title.setObjectName("heading")
        self.clock = QDateTimeEdit()
        # The widget is a wall-clock editor. Host DST must not change its fields.
        self.clock.setTimeZone(QTimeZone.utc())
        self.clock.setDisplayFormat("dd.MM.yyyy  HH:mm:ss")
        self.clock.setCalendarPopup(True)
        self.clock.setMinimumWidth(212)
        self.clock.dateTimeChanged.connect(self.time_status)
        now = t.bind(button("", self.now), "Сейчас", "Now")
        layout.addLayout(row(self.title, None, self.clock, now))
        self.target = QLineEdit()
        self.target.setMaxLength(140)
        self.method = QComboBox()
        for code in METHODS:
            self.method.addItem("", code)
        self.kit = QComboBox()
        self.kit.setMinimumWidth(120)
        self.kit.currentIndexChanged.connect(self.kit_info)
        add = t.bind(button("", lambda: self.add_item("kits")), "Новый комплект", "New setup")
        fields = QGridLayout()
        fields.setVerticalSpacing(4)
        fields.setHorizontalSpacing(10)
        for col, field in enumerate(("target", "mode", "kit")):
            fields.addWidget(t.bind(QLabel(), *FIELDS[field][:2]), 0, col)
        fields.addWidget(self.target, 1, 0)
        fields.addWidget(self.method, 1, 1)
        fields.addWidget(self.kit, 1, 2)
        fields.addWidget(add, 1, 3)
        fields.setColumnStretch(0, 3)
        fields.setColumnStretch(2, 2)
        layout.addLayout(fields)
        layout.addWidget(t.bind(QLabel(), "Заметки", "Notes"))
        self.notes = QPlainTextEdit()
        self.notes.setTabChangesFocus(True)
        self.notes.setMinimumHeight(64)
        layout.addWidget(self.notes, 1)
        self.reset = button("", self.reset_record)
        self.save = button("", self.save_record, True)
        self.save.setToolTip("Ctrl+Enter")
        self.feedback = plain()
        layout.addLayout(row(self.feedback, None, self.reset, self.save))
        self.editor_row.addWidget(self.form, 1)

        self.separator = QFrame()
        self.separator.setObjectName("rule")
        self.separator.setFixedWidth(1)
        self.editor_row.addWidget(self.separator)
        self.details = QWidget()
        self.details.setFixedWidth(244)
        info = QVBoxLayout(self.details)
        info.setContentsMargins(15, 13, 15, 13)
        info.setSpacing(6)
        self.session_title = plain()
        self.session_title.setObjectName("heading")
        info.addWidget(self.session_title)
        self.night = plain()
        info.addWidget(self.night)
        info.addWidget(rule())
        info.addWidget(t.bind(QLabel(), "Площадка", "Site"))
        self.site = plain()
        self.zone = plain()
        info.addWidget(self.site)
        info.addWidget(self.zone)
        info.addWidget(rule())
        info.addWidget(t.bind(QLabel(), "Оптика", "Setup"))
        self.kit_label = plain()
        info.addWidget(self.kit_label)
        info.addStretch()
        self.editor_row.addWidget(self.details)
        return body

    def history(self):
        t = self.t
        area = QWidget()
        layout = QVBoxLayout(area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.count = QLabel()
        self.filter = QLineEdit()
        self.filter.setMaximumWidth(360)
        self.filter.setMinimumWidth(160)
        t.bind(self.filter, "Поиск по записям", "Search observations", "setPlaceholderText")
        self.filter.textChanged.connect(self.refresh_table)
        self.edit = t.bind(button("", self.edit_record), "Изменить", "Edit")
        self.csv = t.bind(button("", self.export), "Экспорт CSV", "Export CSV")
        controls = row(self.count, None, self.filter, self.edit, self.csv)
        controls.setContentsMargins(16, 8, 16, 8)
        layout.addLayout(controls)
        self.table = Table(FIELDS, "notes")
        self.table.itemSelectionChanged.connect(
            lambda: self.edit.setEnabled(self.table.currentRow() >= 0))
        self.table.itemDoubleClicked.connect(self.edit_record)
        layout.addWidget(self.table)
        return area

    def apply_view(self):
        super().apply_view()
        if not hasattr(self, "details"):
            return
        side = self.settings.value("panel", "right")
        self.details.setVisible(side != "hidden")
        self.separator.setVisible(side != "hidden")
        direction = QBoxLayout.Direction
        self.editor_row.setDirection(direction.RightToLeft if side == "left" else direction.LeftToRight)
        for table in self.findChildren(Table):
            table.verticalHeader().setDefaultSectionSize(26 if self.flag("compact") else 33)

    def update_labels(self):
        for i, labels in enumerate(METHODS.values()):
            self.method.setItemText(i, self.t(*labels))
        self.kit.setItemText(0, self.t("Без комплекта", "No setup"))
        if not self.session:
            self.sessions.setItemText(0, self.t("Нет сеансов", "No sessions"))
        self.feedback.clear()
        self.editor_labels()
        self.refresh_table()
        self.details_text()
        self.refresh_directories()

    def editor_labels(self):
        if self.edit_key is not None:
            self.title.setText(self.t("Правка записи", "Edit entry"))
            self.reset.setText(self.t("Отмена", "Cancel"))
            self.save.setText(self.t("Сохранить", "Save"))
        else:
            self.title.setText(self.t("Новая запись", "New entry"))
            self.reset.setText(self.t("Очистить", "Clear"))
            self.save.setText(self.t("Записать", "Add entry"))

    def reload(self, session_id, kit_id=None):
        sessions = self.store.sessions()
        self.sessions.clear()
        for item in sessions:
            day = date.fromisoformat(item["night"]).strftime("%d.%m.%Y")
            self.sessions.addItem(f"{day} · {item['name']}", item["id"])
        if not sessions:
            self.sessions.addItem(self.t("Нет сеансов", "No sessions"), None)
        self.sessions.setEnabled(bool(sessions))
        choose(self.sessions, session_id)
        self.session = self.store.session(self.sessions.currentData())
        if self.session:
            self.settings.setValue("session", self.session["id"])
        self.form.setEnabled(bool(self.session))
        self.add_session.setProperty("primary", not self.session)
        self.add_session.style().polish(self.add_session)
        self.kits = self.store.kits()
        previous = self.kit.currentData() if kit_id is None else kit_id
        self.kit.clear()
        self.kit.addItem(self.t("Без комплекта", "No setup"), None)
        for item in self.kits:
            self.kit.addItem(item["name"], item["id"])
        choose(self.kit, previous)
        self.refresh_directories()
        self.refresh_table()
        self.details_text()

    def refresh_directories(self):
        for key, directory in self.directories.items():
            loader = getattr(self.store, key)
            directory.table.populate(self.t, loader())

    def kit_info(self):
        i = self.kit.currentIndex()
        if i <= 0:
            self.kit_label.setText("—")
        else:
            kit = self.kits[i - 1]
            self.kit_label.setText((kit["name"] + "\n" + kit["details"]).strip()[:100])

    def details_text(self):
        if not self.session:
            self.session_title.setText(self.t("Нет сеанса", "No session"))
            self.status.setText(self.t("Создайте первый сеанс", "Create your first session"))
            self.site.setText("—")
            self.zone.setText("—")
        else:
            s = self.session
            self.context.setText(s["site"])
            self.session_title.setText(s["name"])
            self.night.setText(date.fromisoformat(s["night"]).strftime("%d.%m.%Y"))
            self.site.setText(s["site"])
            self.zone.setText(s["zone"])
            self.time_status()
        self.kit_info()

    def refresh_table(self, *_args, selected=None):
        rows = self.store.records(self.session["id"], self.filter.text()) if self.session else []
        self.table.populate(self.t, [
            dict(r, local=local_time(r).strftime("%d.%m.%Y  %H:%M:%S"),
                 mode=self.t(*METHODS[r["method"]])) for r in rows
        ], selected)
        self.count.setText(self.t("Записей", "Entries") + f" · {len(rows)}")
        self.edit.setEnabled(self.table.currentRow() >= 0)
        self.csv.setEnabled(bool(rows))
        self.filter.setEnabled(bool(self.session))

    def open_item(self, kind, entry):
        if kind == "sessions":
            self.open_session(entry["id"])
        else:
            self.add_item(kind, entry)

    def add_item(self, kind, entry=None):
        if kind == "sessions":
            self.new_session()
            return
        dialog = (KitDialog if kind == "kits" else SiteDialog)(self, entry)
        if dialog.exec():
            kit = dialog.key if kind == "kits" and self.stack.currentWidget() == self.pages["journal"] else None
            self.reload(self.sessions.currentData(), kit)
            page = self.directories[kind]
            page.table.populate(self.t, getattr(self.store, kind)(), dialog.key)

    def new_session(self):
        if not self.may_leave():
            return
        dialog = SessionDialog(self)
        if dialog.exec():
            self.open_session(dialog.key, checked=True)
        else:
            self.refresh_directories()

    def select_session(self, index):
        self.open_session(self.sessions.itemData(index))

    def open_session(self, key, checked=False):
        if self.session and self.session["id"] == key:
            self.switch("journal")
            return
        if not checked and not self.may_leave():
            choose(self.sessions, self.session["id"])
            return
        self.reload(key)
        self.filter.clear()
        self.clear_editor()
        self.switch("journal")
        self.target.setFocus()

    def wall(self):
        return datetime.combine(self.clock.date().toPython(), self.clock.time().toPython()).replace(microsecond=0)

    def set_clock(self, value):
        self.clock.setDateTime(QDateTime(QDate(value.year, value.month, value.day),
                                       QTime(value.hour, value.minute, value.second), QTimeZone.utc()))

    def now(self):
        if self.session:
            self.set_clock(datetime.now(ZoneInfo(self.session["zone"])))

    def time_status(self):
        if self.session:
            zone = self.session["zone"]
            possible = utc_choices(self.wall(), zone)
            text = " / ".join(i.strftime("%d.%m.%Y %H:%M:%S UTC") for i in possible)
            self.status.setText(zone + "     |     " + (text or self.t("Время не существует", "Invalid local time")))

    def signature(self):
        return (self.wall(), self.target.text(), self.method.currentData(),
                self.kit.currentData(), self.notes.toPlainText())

    def may_leave(self):
        if self.original is None or self.original == self.signature():
            return True
        box = QMessageBox(self)
        box.setWindowTitle("M111")
        box.setText(self.t("Отменить несохранённые изменения?", "Discard unsaved changes?"))
        discard = box.addButton(self.t("Сбросить", "Discard"), QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton(self.t("Вернуться", "Go back"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is discard

    def reset_record(self):
        if self.may_leave():
            self.clear_editor()
            self.switch("journal")
            self.target.setFocus()

    def clear_editor(self):
        self.edit_key = None
        self.edit_utc = None
        self.target.clear()
        self.notes.clear()
        self.feedback.clear()
        self.method.setCurrentIndex(0)
        self.set_clock(datetime.now())
        if self.session:
            zone = ZoneInfo(self.session["zone"])
            value = datetime.now(zone)
            night = date.fromisoformat(self.session["night"])
            if (value.date() - night).days not in (0, 1):
                value = datetime.combine(night, value.time())
            self.set_clock(value)
        self.original = self.signature()
        self.editor_labels()

    def edit_record(self):
        r = self.table.current()
        if r is None or not self.may_leave():
            return
        self.feedback.clear()
        self.edit_key = r["id"]
        self.edit_utc = datetime.fromisoformat(r["utc"])
        self.target.setText(r["target"])
        self.notes.setPlainText(r["notes"])
        self.set_clock(local_time(r))
        choose(self.method, r["method"])
        choose(self.kit, r["kit_id"])
        self.original = self.signature()
        self.editor_labels()
        self.target.setFocus()

    def instant(self):
        choices = utc_choices(self.wall(), self.session["zone"])
        if not choices:
            error(self, self.t("Из-за перевода часов такого времени нет.",
                               "This time does not exist due to a clock change."))
            return None
        if self.edit_utc in choices:
            return self.edit_utc
        if len(choices) == 1:
            return choices[0]
        box = QMessageBox(self)
        box.setWindowTitle("M111")
        box.setText(self.t("Время повторяется. Выберите момент.", "This time occurs twice. Choose an instant."))
        buttons = {box.addButton(i.strftime("%d.%m %H:%M UTC"), QMessageBox.ButtonRole.ActionRole): i
                   for i in choices}
        box.addButton(self.t("Отмена", "Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return buttons.get(box.clickedButton())

    def save_record(self):
        if not self.session or self.stack.currentWidget() != self.pages["journal"]:
            return
        if not self.target.text().strip():
            self.feedback.setText(self.t("Введите объект", "Enter an object"))
            self.target.setFocus()
            return
        instant = self.instant()
        if instant is None:
            return
        try:
            key = self.store.save_record(
                self.session["id"], instant, self.target.text(), self.method.currentData(),
                self.kit.currentData(), self.notes.toPlainText(), self.edit_key)
        except (sqlite3.Error, LookupError) as exc:
            error(self, str(exc))
            return
        self.filter.clear()
        self.refresh_table(selected=key)
        self.table.scrollToItem(self.table.currentItem())
        self.refresh_directories()
        self.clear_editor()
        self.feedback.setText(self.t("Сохранено", "Saved"))
        self.target.setFocus()

    def export(self):
        if not self.table.rows:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, self.t("Экспорт CSV", "Export CSV"), f"M111-{self.session['night']}.csv", "CSV (*.csv)")
        if not filename:
            return
        if not filename.lower().endswith(".csv"):
            filename += ".csv"
            if Path(filename).exists():
                error(self, self.t("Выберите другое имя файла.", "Choose another file name."))
                return
        buffer = io.StringIO()
        write_csv(buffer, self.table.rows)
        data = buffer.getvalue().encode("utf-8-sig")
        file = QSaveFile(filename)
        if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(data) != len(data) or not file.commit():
            error(self, file.errorString())
            return
        self.feedback.setText(self.t("Экспортировано", "Exported") + f" · {len(self.table.rows)}")

    def closeEvent(self, event):
        if self.original is not None and not self.may_leave():
            event.ignore()
            return
        self.original = None
        self.store.close()
        super().closeEvent(event)
