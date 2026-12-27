import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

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
        self.addCleanup(self.window.close)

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
