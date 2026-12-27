"""Shared widgets, bilingual labels and user preferences."""

from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QActionGroup, QFont, QFontDatabase, QPalette, QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QMainWindow, QMenuBar,
    QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

MODULES = {
    "sessions": ("Сеансы", "Sessions"),
    "sites": ("Площадки", "Sites"),
    "kits": ("Оптика", "Optics"),
}


class Text:
    def __init__(self, language):
        self.language = language
        self.bindings = []

    def __call__(self, ru, en):
        return en if self.language == "en" else ru

    def bind(self, widget, ru, en, method="setText"):
        setter = getattr(widget, method)
        self.bindings.append((setter, ru, en))
        setter(self(ru, en))
        return widget

    def set_language(self, language):
        self.language = language
        for setter, ru, en in self.bindings:
            setter(self(ru, en))


def row(*items, gap=8):
    layout = QHBoxLayout()
    layout.setSpacing(gap)
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


def button(label, callback, primary=False):
    item = QPushButton(label)
    item.setProperty("primary", primary)
    item.clicked.connect(callback)
    return item


class Setup(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("M111")
        self.setMinimumWidth(345)
        t = Text(parent.t.language)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        title = t.bind(QLabel(), "Модули", "Modules")
        title.setObjectName("heading")
        lang = QComboBox()
        lang.addItems(["Русский", "English"])
        lang.setCurrentIndex(int(t.language == "en"))
        layout.addLayout(row(title, None, lang))
        self.choices = {}
        for key, names in MODULES.items():
            box = t.bind(QCheckBox(), *names)
            box.setChecked(True)
            self.choices[key] = box
            layout.addWidget(box)
        skip = t.bind(button("", self.reject), "Пропустить", "Skip")
        save = t.bind(button("", self.accept, True), "Готово", "Done")
        layout.addSpacing(8)
        layout.addLayout(row(skip, None, save))
        self.language = lang
        lang.currentIndexChanged.connect(lambda i: t.set_language(("ru", "en")[i]))


class Shell(QMainWindow):
    def __init__(self, directory: Path):
        super().__init__()
        self.settings = QSettings(str(directory / "settings.ini"), QSettings.Format.IniFormat)
        self.t = t = Text(self.settings.value("language", "ru"))
        self.setWindowTitle("M111")
        self.resize(1120, 670)
        self.setMinimumSize(880, 560)
        self.pages = {}
        self.tabs = {}
        self.root = QWidget()
        self.setCentralWidget(self.root)
        outer = QVBoxLayout(self.root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        brand = QLabel("M111")
        brand.setObjectName("brand")
        bar = QMenuBar()
        bar.setNativeMenuBar(False)
        self.context = QLabel()
        self.context.setTextFormat(Qt.TextFormat.PlainText)
        self.context.setMaximumWidth(360)
        self.context.setMinimumWidth(0)
        head = row(brand, bar, None, self.context)
        head.setContentsMargins(12, 0, 14, 0)
        outer.addLayout(head)

        def menu(ru, en):
            return t.bind(bar.addMenu(ru), ru, en, "setTitle")

        self.session_menu = menu("Сеанс", "Session")
        view = menu("Вид", "View")
        modules = menu("Модули", "Modules")
        language = menu("Язык", "Language")
        self.side = QActionGroup(view)
        for key, ru, en in [("right", "Свойства справа", "Details on right"),
                            ("left", "Свойства слева", "Details on left"),
                            ("hidden", "Скрыть свойства", "Hide details")]:
            action = t.bind(view.addAction(ru), ru, en)
            self.side.addAction(action)
            action.setCheckable(True)
            action.setData(key)
            action.setChecked(self.settings.value("panel", "right") == key)
        self.side.triggered.connect(lambda a: self.preference("panel", a.data()))
        view.addSeparator()
        for key, ru, en in [("compact", "Компактный вид", "Compact view"),
                            ("dark", "Чёрный фон", "Black background"),
                            ("sans", "Шрифт без засечек", "Sans serif")]:
            action = t.bind(view.addAction(ru), ru, en)
            action.setCheckable(True)
            action.setChecked(self.flag(key))
            action.toggled.connect(lambda checked, k=key: self.preference(k, checked))

        self.module_actions = {}
        for key, names in MODULES.items():
            action = t.bind(modules.addAction(names[0]), *names)
            action.setCheckable(True)
            action.setChecked(self.flag(key, True))
            action.toggled.connect(lambda checked, k=key: self.set_module(k, checked))
            self.module_actions[key] = action
        self.languages = QActionGroup(language)
        for code, name in [("ru", "Русский"), ("en", "English")]:
            action = language.addAction(name)
            action.setCheckable(True)
            action.setData(code)
            self.languages.addAction(action)
            action.setChecked(code == t.language)
        self.languages.triggered.connect(lambda a: self.change_language(a.data()))
        self.tab_row = row(gap=0)
        self.toolbar = QWidget()
        self.toolbar.setObjectName("toolbar")
        self.toolbar.setLayout(self.tab_row)
        self.tab_row.setContentsMargins(0, 1, 0, 1)
        outer.addWidget(self.toolbar)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        self.status = QLabel()
        self.status.setObjectName("status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        outer.addWidget(self.status)
        self.apply_view()

    def add_page(self, key, page):
        self.pages[key] = page
        self.stack.addWidget(page)
        names = MODULES.get(key, ("Журнал", "Journal"))
        tab = self.t.bind(QPushButton(), *names)
        tab.setCheckable(True)
        tab.setVisible(self.flag(key, True))
        tab.clicked.connect(lambda: self.switch(key))
        self.tabs[key] = tab
        self.tab_row.addWidget(tab)

    def switch(self, key):
        self.stack.setCurrentWidget(self.pages[key])
        for name, tab in self.tabs.items():
            tab.setChecked(key == name)

    def set_module(self, key, enabled):
        self.settings.setValue(key, enabled)
        if key in self.tabs:
            if not enabled and self.stack.currentWidget() == self.pages[key]:
                self.switch("journal")
            self.tabs[key].setVisible(enabled)

    def change_language(self, code):
        self.settings.setValue("language", code)
        self.t.set_language(code)
        for action in self.languages.actions():
            action.setChecked(action.data() == code)
        self.update_labels()

    def update_labels(self):
        self.status.setText(self.t("Локальный журнал", "Local journal"))

    def welcome(self):
        if self.flag("configured"):
            return
        dialog = Setup(self)
        if dialog.exec():
            for key, box in dialog.choices.items():
                self.module_actions[key].setChecked(box.isChecked())
        self.change_language(("ru", "en")[dialog.language.currentIndex()])
        self.settings.setValue("configured", True)
        self.settings.sync()

    def flag(self, key, default=False):
        return self.settings.value(key, default, type=bool)

    def preference(self, key, value):
        self.settings.setValue(key, value)
        self.apply_view()

    def apply_view(self):
        bg, ink = ("black", "white") if self.flag("dark") else ("white", "black")
        palette = QPalette()
        for role in ("Window", "Base", "Button", "HighlightedText", "ToolTipBase"):
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(bg))
        for role in ("WindowText", "Text", "ButtonText", "Highlight", "ToolTipText", "PlaceholderText"):
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(ink))
        self.setPalette(palette)
        fonts = QFontDatabase.families()
        options = ("Segoe UI", "Liberation Sans") if self.flag("sans") else ("Times New Roman", "Liberation Serif")
        name = next((f for f in options if f in fonts), "Sans Serif" if self.flag("sans") else "Serif")
        size = 14 if self.flag("compact") else 16
        font = QFont(name)
        font.setPixelSize(size)
        self.setFont(font)
        self.setStyleSheet(f"""
            QWidget {{font-family: "{name}"; font-size: {size}px; color:{ink}; background:{bg};
                     selection-color:{bg}; selection-background-color:{ink};}}
            QLabel#brand {{font-size:24px; font-weight:bold; padding: 5px 16px 5px 0;}}
            QLabel#heading {{font-size:23px; font-weight:bold;}}
            QLabel#status {{border-top:1px solid {ink}; padding:5px 14px; font-size:{size-1}px;}}
            QMenuBar::item {{padding:5px 10px;}}
            QMenu {{border:1px solid {ink};}}
            QMenu::item {{padding:6px 24px;}}
            QPushButton, QLineEdit, QComboBox, QAbstractSpinBox, QPlainTextEdit {{
                border:1px solid {ink}; padding:{3 if size==14 else 5}px 9px; border-radius:0;}}
            QPushButton:disabled {{border-style:dotted;}}
            QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus, QPlainTextEdit:focus {{
                border-bottom:2px solid {ink}; padding-bottom:{2 if size==14 else 4}px;}}
            QMenuBar::item:selected, QMenu::item:selected, QPushButton:checked,
            QPushButton[primary="true"]:enabled, QPushButton:hover:enabled {{
                color:{bg}; background:{ink};}}
            QPushButton:focus {{text-decoration:underline;}}
            QWidget#toolbar {{border-top:1px solid {ink};border-bottom:1px solid {ink};}}
            QWidget#toolbar QPushButton {{border:0; border-right:1px solid {ink}; padding:8px 18px;}}
            QTableWidget {{border:0; border-top:1px solid {ink}; gridline-color:{ink};}}
            QTableWidget::item {{padding-left:6px; border-bottom:1px dotted {ink};}}
            QTableWidget::item:selected {{background:{ink}; color:{bg};}}
            QHeaderView::section {{background:{bg}; color:{ink}; padding:5px 8px; border:0;
                                   border-bottom:1px solid {ink}; font-weight:bold;}}
            QFrame#rule, QSplitter::handle {{background:{ink};}}
            QCheckBox {{spacing:8px; padding:4px 0;}}
        """)

    def closeEvent(self, event):
        self.settings.sync()
        super().closeEvent(event)
