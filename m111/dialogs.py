"""Dialogs use the current language when opened."""

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo, available_timezones

from PySide6.QtCore import QDate, Qt, QTimeZone
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QFormLayout, QLabel, QLineEdit, QMessageBox,
    QVBoxLayout,
)

from m111.ui import button, row


def choose(combo, key):
    index = combo.findData(key)
    combo.setCurrentIndex(index if index >= 0 else 0)


def error(parent, message):
    QMessageBox.warning(parent, "M111", message)


def zones():
    combo = QComboBox()
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    combo.addItems(sorted(available_timezones()))
    combo.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    system = bytes(QTimeZone.systemTimeZoneId()).decode()
    combo.setCurrentText(system if combo.findText(system) >= 0 else "UTC")
    return combo


class Form(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.t, self.store = parent.t, parent.store
        self.key = None
        self.setWindowTitle("M111")
        self.setMinimumWidth(435)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        heading = QLabel(title)
        heading.setObjectName("heading")
        layout.addWidget(heading)
        self.form = QFormLayout()
        self.form.setSpacing(10)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.name = QLineEdit()
        self.name.setMaxLength(80)
        self.form.addRow(self.t("Название", "Name"), self.name)
        layout.addLayout(self.form)
        cancel = button(self.t("Отмена", "Cancel"), self.reject)
        self.save = button(self.t("Сохранить", "Save"), self.submit, True)
        self.save.setDefault(True)
        layout.addSpacing(6)
        layout.addLayout(row(None, cancel, self.save))

    def submit(self):
        if not self.name.text().strip():
            self.name.setFocus()
            error(self, self.t("Введите название.", "Enter a name."))
            return
        try:
            self.key = self.write()
        except ValueError as exc:
            error(self, str(exc))
            return
        except sqlite3.IntegrityError:
            error(self, self.t("Проверьте название и данные. Название может быть занято.",
                               "Check the fields. That name may already exist."))
            return
        except sqlite3.Error as exc:
            error(self, str(exc))
            return
        self.accept()


class SiteDialog(Form):
    def __init__(self, parent, entry=None):
        super().__init__(parent, parent.t("Площадка", "Site"))
        t = self.t
        self.zone = zones()
        self.form.addRow(t("Часовой пояс", "Time zone"), self.zone)
        self.lat, self.lon = QLineEdit(), QLineEdit()
        self.lat.setPlaceholderText("−90 … 90")
        self.lon.setPlaceholderText("−180 … 180")
        self.form.addRow(t("Широта, °", "Latitude, °"), self.lat)
        self.form.addRow(t("Долгота, °", "Longitude, °"), self.lon)
        if entry:
            self.key = entry["id"]
            self.name.setText(entry["name"])
            self.zone.setCurrentText(entry["zone"])
            for edit, col in [(self.lat, "latitude"), (self.lon, "longitude")]:
                if entry[col] is not None:
                    edit.setText(str(entry[col]))

    def write(self):
        zone = self.zone.currentText().strip()
        if self.zone.findText(zone) < 0:
            raise ValueError(self.t("Выберите часовой пояс из списка.", "Select a listed time zone."))
        coords = []
        for field, limit in ((self.lat, 90), (self.lon, 180)):
            text = field.text().strip().replace(",", ".").replace("−", "-")
            if not text:
                coords.append(None)
                continue
            try:
                value = float(text)
            except ValueError:
                value = float("nan")
            if not -limit <= value <= limit:
                field.setFocus()
                raise ValueError(self.t("Проверьте координаты.", "Check the coordinates."))
            coords.append(value)
        return self.store.save_site(self.name.text(), zone, *coords, key=self.key)


class KitDialog(Form):
    def __init__(self, parent, entry=None):
        super().__init__(parent, parent.t("Комплект оптики", "Optical setup"))
        self.details = QLineEdit()
        self.details.setMaxLength(250)
        self.form.addRow(self.t("Описание", "Details"), self.details)
        if entry:
            self.key = entry["id"]
            self.name.setText(entry["name"])
            self.details.setText(entry["details"])

    def write(self):
        return self.store.save_kit(self.name.text(), self.details.text(), self.key)


class SessionDialog(Form):
    def __init__(self, parent):
        super().__init__(parent, parent.t("Новый сеанс", "New session"))
        self.sites = QComboBox()
        self.night = QDateEdit()
        self.night.setDisplayFormat("dd.MM.yyyy")
        self.night.setCalendarPopup(True)
        self.night.setDate(QDate.currentDate())
        self.first = not self.store.sites()
        site_label = self.t("Площадка", "Site")
        if self.first:
            self.new_site = QLineEdit()
            self.new_site.setMaxLength(80)
            self.new_site.setPlaceholderText(self.t("Например, балкон", "e.g. Balcony"))
            self.zone = zones()
            self.form.addRow(site_label, self.new_site)
            self.form.addRow(self.t("Часовой пояс", "Time zone"), self.zone)
            self.zone.currentIndexChanged.connect(self.today)
            self.today()
        else:
            self.add = button(self.t("Добавить", "Add"), self.add_site)
            self.form.addRow(site_label, row(self.sites, self.add))
            self.reload_sites(parent.session["site_id"] if parent.session else None)
            self.sites.currentIndexChanged.connect(self.today)
        self.form.addRow(self.t("Дата начала", "Start date"), self.night)
        self.save.setText(self.t("Создать", "Create"))

    def reload_sites(self, preferred):
        self.locations = self.store.sites()
        self.sites.clear()
        for item in self.locations:
            self.sites.addItem(item["name"], item["id"])
        choose(self.sites, preferred)
        self.sites.setEnabled(bool(self.locations))
        self.save.setEnabled(bool(self.locations))
        self.today()

    def today(self):
        if self.first:
            if self.zone.currentIndex() < 0:
                return
            zone = self.zone.itemText(self.zone.currentIndex())
        else:
            index = self.sites.currentIndex()
            if index < 0:
                return
            zone = self.locations[index]["zone"]
        dt = datetime.now(ZoneInfo(zone))
        self.night.setDate(QDate(dt.year, dt.month, dt.day))

    def add_site(self):
        dialog = SiteDialog(self)
        if dialog.exec():
            self.reload_sites(dialog.key)

    def write(self):
        if self.first:
            zone = self.zone.currentText().strip()
            if self.zone.findText(zone) < 0:
                raise ValueError(self.t("Выберите часовой пояс из списка.", "Select a listed time zone."))
            if not self.new_site.text().strip():
                self.new_site.setFocus()
                raise ValueError(self.t("Введите название площадки.", "Enter a site name."))
            return self.store.first_session(self.name.text(), self.night.date().toPython(),
                                            self.new_site.text(), zone)
        return self.store.new_session(self.name.text(), self.night.date().toPython(),
                                      self.sites.currentData())
