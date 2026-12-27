from pathlib import Path

from PySide6.QtWidgets import QMainWindow


class Window(QMainWindow):
    def __init__(self, directory: Path):
        super().__init__()
        self.directory = directory
        self.setWindowTitle("M111")
        self.resize(1100, 660)

    def welcome(self):
        self.activateWindow()
