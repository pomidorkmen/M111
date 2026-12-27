from PySide6.QtWidgets import QLabel

from m111.ui import Shell


class Window(Shell):
    def __init__(self, directory):
        super().__init__(directory)
        self.add_page("journal", self.t.bind(QLabel(), "Журнал наблюдений", "Observing log"))
        self.tab_row.addStretch()
        self.switch("journal")
        self.update_labels()
