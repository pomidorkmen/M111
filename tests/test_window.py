import os
import unittest
import csv
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from m111.window import Window


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        profile = TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        self.profile = Path(profile.name)
        self.window = Window(self.profile)
        self.addCleanup(self.cleanup_window, self.window)

    @staticmethod
    def cleanup_window(window):
        window.original = None
        window.close()

    def test_preferences(self):
        self.window.change_language("en")
        self.assertEqual(self.window.tabs["journal"].text(), "Journal")
        self.window.preference("dark", True)
        self.window.module_actions["kits"].setChecked(False)
        self.window.close()
        reopened = Window(self.profile)
        self.addCleanup(reopened.close)
        self.assertTrue(reopened.flag("dark"))
        self.assertFalse(reopened.module_actions["kits"].isChecked())
        self.assertEqual(reopened.tabs["journal"].text(), "Journal")
        reopened.change_language("ru")
        self.assertEqual(reopened.tabs["journal"].text(), "Журнал")

    def create_session(self):
        def fill_dialog():
            dialog = self.app.activeModalWidget()
            dialog.name.setText("Зимнее небо")
            dialog.new_site.setText("Балкон")
            dialog.zone.setCurrentText("Europe/Moscow")
            dialog.night.setDate(QDate(2026, 12, 27))
            dialog.save.click()

        QTimer.singleShot(0, fill_dialog)
        self.window.add_session.click()
        self.assertEqual(self.window.session["site"], "Балкон")

    def test_journal_without_network(self):
        with patch("socket.socket.connect", side_effect=AssertionError("Network request")):
            w = self.window
            w.resize(1366, 768)
            w.show()
            self.app.processEvents()
            self.create_session()

            def setup():
                dialog = self.app.activeModalWidget()
                dialog.name.setText("Ньютон")
                dialog.details.setText("150/750")
                dialog.save.click()

            QTimer.singleShot(0, setup)
            w.add_item("kits")
            self.assertEqual(w.kit.currentText(), "Ньютон")
            for name, when in [("M 42", datetime(2026, 12, 27, 23, 58)),
                               ("M 45", datetime(2026, 12, 28, 0, 3))]:
                w.target.setText(name)
                w.notes.setPlainText("Ясно")
                w.set_clock(when)
                w.save.click()
            self.assertEqual(w.table.rowCount(), 2)
            w.close()
            resumed = Window(self.profile)
            self.addCleanup(self.cleanup_window, resumed)
            self.assertEqual(resumed.session["id"], w.session["id"])
            self.assertEqual(resumed.table.rows[1]["local"], "28.12.2026  00:03:00")
            self.assertEqual(resumed.table.rows[1]["kit"], "Ньютон")
            resumed.table.selectRow(1)
            resumed.edit.click()
            resumed.notes.setPlainText("Плеяды")
            resumed.change_language("en")
            self.assertEqual(resumed.notes.toPlainText(), "Плеяды")
            resumed.save.click()
            resumed.filter.setText("плеяды")
            self.assertEqual(resumed.table.rowCount(), 1)
            path = self.profile / "наблюдения.csv"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                resumed.csv.click()
            with path.open(encoding="utf-8-sig", newline="") as stream:
                entries = list(csv.DictReader(stream, delimiter=";"))
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["target"], "M 45")
            self.assertEqual(entries[0]["time_utc"], "2026-12-27T21:03:00+00:00")

    def test_onboarding_once(self):
        def configure():
            dialog = self.app.activeModalWidget()
            dialog.language.setCurrentIndex(1)
            dialog.choices["kits"].setChecked(False)
            dialog.accept()
        QTimer.singleShot(0, configure)
        self.window.welcome()
        self.assertTrue(self.window.tabs["kits"].isHidden())
        self.assertEqual(self.window.tabs["journal"].text(), "Journal")
        with patch("m111.ui.Setup", side_effect=AssertionError("Repeated setup")):
            self.window.welcome()

    def test_skip_setup_and_cancel_session_switch(self):
        QTimer.singleShot(0, lambda: self.app.activeModalWidget().reject())
        self.window.welcome()
        self.assertTrue(self.window.flag("configured"))
        self.create_session()
        w = self.window
        first = w.session["id"]
        second = w.store.new_session("Другой сеанс", datetime.now().date(), w.session["site_id"])
        w.reload(first)
        w.target.setText("M 31")
        QTimer.singleShot(0, lambda: self.app.activeModalWidget().reject())
        w.open_session(second)
        self.assertEqual(w.session["id"], first)
        self.assertEqual(w.target.text(), "M 31")
        w.save_record()
        w.open_session(second)
        self.assertEqual(w.table.rowCount(), 0)
        self.assertEqual(len(w.store.records(first)), 1)
