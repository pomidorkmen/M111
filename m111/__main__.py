"""Desktop entry point. The smoke check never touches personal data."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QStandardPaths, QTimer
from PySide6.QtWidgets import QApplication

from m111.window import Window


def run(app: QApplication, directory: Path, smoke: bool) -> int:
    directory.mkdir(parents=True, exist_ok=True)
    window = Window(directory)
    window.show()
    if smoke:
        QTimer.singleShot(100, window.close)
    else:
        window.welcome()
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(prog="m111")
    parser.add_argument("--smoke-test", action="store_true", help="Check startup in a temporary profile")
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("M111")
    app.setStyle("Fusion")
    if args.smoke_test:
        with TemporaryDirectory() as directory:
            return run(app, Path(directory), True)
    path = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return run(app, Path(path), False)


if __name__ == "__main__":
    sys.exit(main())
