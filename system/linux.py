# Усе, що залежить від Linux, крім Bluetooth (він у linux_bluetooth.py).
#
# Такі самі назви є в system/windows.py.

import html
import logging
import os
import shutil
import sys

from PySide6.QtCore import QProcess, Qt
from PySide6.QtGui import QGuiApplication

logger = logging.getLogger(__name__)

# Тексти інтерфейсу
SYSTEM_NAME = "Linux"
SETTINGS_PLACE = "в налаштуваннях системи"
BLUETOOTH_SETTINGS_TITLE = "Налаштування Bluetooth у системі"
NO_TRANSPARENCY_HINT = "Доступна лише у Windows 11"

APP_NAME = "Bluetooth Battery"

# Файл автозапуску й назва програми для робочого столу
DESKTOP_ID = "bluetooth-battery"

# Налаштування Bluetooth у різних робочих столах: береться перша знайдена
BLUETOOTH_SETTINGS_COMMANDS = (
    ("gnome-control-center", "bluetooth"),
    ("systemsettings", "kcm_bluetooth"),
    ("systemsettings5", "kcm_bluetooth"),
    ("cinnamon-settings", "blueberry"),
    ("blueman-manager",),
)


def prepare_process():
    """Назва програми для робочого столу: за нею він групує вікна."""
    QGuiApplication.setDesktopFileName(DESKTOP_ID)


def allow_foreground():
    """У Linux окремого дозволу не потрібно."""


def start_program(program, *arguments):
    """Запускає іншу програму окремо від нашої. True, якщо вдалося."""

    result = QProcess.startDetached(program, list(arguments))

    # Залежно від виклику PySide6 повертає bool або (bool, pid)
    return result[0] if isinstance(result, tuple) else result


def open_bluetooth_settings():

    for program, *arguments in BLUETOOTH_SETTINGS_COMMANDS:
        if shutil.which(program) and start_program(program, *arguments):
            return

    logger.warning("Не знайдено програми з налаштуваннями Bluetooth")


def open_taskbar_settings():
    """Потрібно лише у Windows 10 (див. needs_manual_pin)."""


# -------------------------
# Сповіщення
# -------------------------

def show_toast(title, message):

    # Аргументи йдуть без оболонки, тож назва пристрою не стане командою.
    # Текст сповіщення може містити теги, тому спецсимволи екрануємо
    if not start_program(
        "notify-send", "-a", APP_NAME, "--",
        str(title), html.escape(str(message), quote=False)
    ):
        logger.warning("Не вдалося показати сповіщення: немає notify-send")


# -------------------------
# Автозапуск
# -------------------------

def autostart_path():

    config = (
        os.environ.get("XDG_CONFIG_HOME")
        or os.path.join(os.path.expanduser("~"), ".config")
    )
    return os.path.join(config, "autostart", f"{DESKTOP_ID}.desktop")


def quote_exec(argument):
    """Аргумент для рядка Exec у файлі .desktop."""

    for char in '\\"`$':
        argument = argument.replace(char, "\\" + char)

    # Зворотну риску файл .desktop розбирає двічі, а % має бути подвоєним
    argument = argument.replace("\\", "\\\\").replace("%", "%%")

    return f'"{argument}"'


def startup_command():

    # Програма з AppImage щоразу працює з іншої тимчасової теки
    appimage = os.environ.get("APPIMAGE")

    if appimage:
        command = [appimage]
    elif getattr(sys, "frozen", False):
        command = [sys.executable]
    else:
        command = [sys.executable, os.path.abspath(sys.argv[0])]

    return " ".join(quote_exec(part) for part in command) + " --background"


def is_startup_enabled():
    return os.path.isfile(autostart_path())


def set_startup(enabled):
    """Вмикає або вимикає автозапуск. Повертає True, якщо вдалося."""

    path = autostart_path()

    try:
        if enabled:
            os.makedirs(os.path.dirname(path), exist_ok=True)

            with open(path, "w", encoding="utf-8", newline="\n") as file:
                file.write(
                    "[Desktop Entry]\n"
                    "Type=Application\n"
                    f"Name={APP_NAME}\n"
                    f"Exec={startup_command()}\n"
                    "Terminal=false\n"
                )

        elif os.path.exists(path):
            os.remove(path)

        return True

    except OSError as error:
        logger.warning("Не вдалося змінити автозапуск: %s", error)
        return False


# -------------------------
# Панель задач
# -------------------------

def taskbar_is_light():
    """Чи світла панель, на якій стоїть значок.

    У GNOME верхня панель темна за будь-якої теми, у решті робочих столів
    вона зазвичай така, як тема системи.
    """

    if "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
        return False

    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light


def keep_icon_near_clock():
    """У Linux значки не ховаються під стрілку, закріплювати нічого."""


def needs_manual_pin():
    return False


# -------------------------
# Вікна
# -------------------------

def transparency_supported():
    """Розмитого фону під вікном у Linux немає спільного для всіх способу."""
    return False


def apply_glass(window, tint, transparency):
    """Не викликається: transparency_supported() повертає False."""


def keep_on_top(widget):
    """Поверх вікон віджет тримає сам Qt. У Wayland це вирішує система."""
    widget.raise_()
