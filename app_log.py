# Журнал помилок у файл.
#
# Зібрана програма працює без консолі (--noconsole), тож print і traceback
# нікуди не потрапляють. Тут усе пишеться у файл:
#   %LOCALAPPDATA%\Bluetooth Battery\app.log
# а в Linux:
#   ~/.local/state/Bluetooth Battery/app.log
# Файл обмежений (до 3 частин по 512 КБ), тож не розростається.

import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler

APP_FOLDER = "Bluetooth Battery"
LOG_NAME = "app.log"


def log_dir():
    if sys.platform == "win32":
        base = (
            os.environ.get("LOCALAPPDATA")
            or os.environ.get("APPDATA")
            or os.path.expanduser("~")
        )
    else:
        base = (
            os.environ.get("XDG_STATE_HOME")
            or os.path.join(os.path.expanduser("~"), ".local", "state")
        )

    return os.path.join(base, APP_FOLDER)


def log_path():
    return os.path.join(log_dir(), LOG_NAME)


def log_qt_messages():
    """Пише в журнал попередження й аварійні повідомлення Qt.

    Перед аварійним закриттям Qt повідомляє причину: інакше вона б загубилася.
    Однакові повідомлення пишемо один раз.
    """

    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    levels = {
        QtMsgType.QtWarningMsg: logging.WARNING,
        QtMsgType.QtCriticalMsg: logging.ERROR,
        QtMsgType.QtFatalMsg: logging.CRITICAL,
    }
    seen = set()

    def handler(kind, _context, message):
        level = levels.get(kind)

        if level is None or message in seen:
            return

        if len(seen) < 200:
            seen.add(message)

        logging.getLogger("qt").log(level, message)

    qInstallMessageHandler(handler)


def setup():
    """Вмикає запис у файл і перехоплення неперехоплених помилок."""

    root = logging.getLogger()

    if getattr(root, "_bt_battery_ready", False):
        return

    root.setLevel(logging.INFO)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        "%Y-%m-%d %H:%M:%S"
    )

    try:
        os.makedirs(log_dir(), exist_ok=True)
        handler = RotatingFileHandler(
            log_path(),
            maxBytes=512 * 1024,
            backupCount=2,
            encoding="utf-8"
        )
        handler.setFormatter(formatter)
        root.addHandler(handler)
    except OSError:
        # Не вдалося відкрити файл: програма працює й без журналу
        pass

    # Під час запуску з терміналу дублюємо в консоль
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        root.addHandler(console)

    def excepthook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logging.getLogger("crash").error(
            "Неперехоплена помилка", exc_info=(exc_type, exc, tb)
        )

    def thread_excepthook(args):
        excepthook(args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = excepthook
    threading.excepthook = thread_excepthook

    log_qt_messages()

    root._bt_battery_ready = True
