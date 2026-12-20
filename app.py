"""Точка входа в приложение 3D-редактора.

Запуск:
    python app.py
    или двойной клик по run.bat / ярлыку на рабочем столе.

Ошибки автоматически пишутся в error.log (рядом с приложением).
"""

import sys
import datetime
import traceback

from PySide6.QtWidgets import QApplication

from ui.window import MainWindow


def _log_exception(exc_type, exc, tb):
    """Записывает непойманное исключение в error.log."""
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        with open("error.log", "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}]\n{text}\n")
    except Exception:
        pass


def main():
    sys.excepthook = _log_exception
    app = QApplication(sys.argv)
    app.setApplicationName("3D-редактор")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
