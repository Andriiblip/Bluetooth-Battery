# Усе, що залежить від Windows, крім Bluetooth (він у system/bluetooth.py).
#
# Такі самі назви є в system/linux.py: решта програми бере їх із пакета system
# і не знає, у якій системі працює.

import ctypes
import logging
import os
import sys
import winreg

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices

from windows_version import is_windows_11

logger = logging.getLogger(__name__)

# Тексти інтерфейсу
SYSTEM_NAME = "Windows"
SETTINGS_PLACE = "в Параметрах Windows"
BLUETOOTH_SETTINGS_TITLE = "Параметри Bluetooth у Windows"
NO_TRANSPARENCY_HINT = "Доступна лише у Windows 11"

BLUETOOTH_SETTINGS_URL = "ms-settings:bluetooth"
TASKBAR_SETTINGS_URL = "ms-settings:taskbar"

# Автозапуск програми
STARTUP_NAME = "BluetoothDeviceMonitor"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

# Тут Windows 11 зберігає, які значки показувати біля годинника
TRAY_SETTINGS_KEY = r"Control Panel\NotifyIconSettings"

# Атрибут Windows 11, що задає системний фон вікна (1 — без фону)
DWMWA_SYSTEMBACKDROP_TYPE = 38

# Стан фону вікна Windows: прозорий без розмиття
ACCENT_ENABLE_TRANSPARENTGRADIENT = 2

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_NOOWNERZORDER = 0x0200


def prepare_process():
    """Назва програми для Windows: за нею групуються вікна й сповіщення."""

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
        "BluetoothDeviceMonitor.BluetoothBattery"
    )


def allow_foreground():
    """Дозволяє першій копії програми вийти на передній план."""

    try:
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    except Exception:
        pass


def open_bluetooth_settings():
    """Відкриває Параметри Windows → Bluetooth і пристрої."""
    QDesktopServices.openUrl(QUrl(BLUETOOTH_SETTINGS_URL))


def open_taskbar_settings():
    QDesktopServices.openUrl(QUrl(TASKBAR_SETTINGS_URL))


# -------------------------
# Сповіщення
# -------------------------

def show_toast(title, message):

    # Лише тут: бібліотека є тільки для Windows
    from winotify import Notification, audio

    toast = Notification(
        app_id="Bluetooth Battery",
        title=toast_text(title),
        msg=toast_text(message)
    )

    toast.set_audio(audio.Default, loop=False)
    toast.show()


def toast_text(text):
    """Текст, безпечний для сповіщення.

    winotify вставляє його в скрипт PowerShell, тож назва пристрою на кшталт
    «$(команда)» без цього виконалася б як команда.
    """

    # Прибираємо переноси рядків і невидимі керівні символи
    text = "".join(
        char if char.isprintable() else " " for char in str(text)
    )

    # Кінець блоку CDATA, у якому стоїть текст
    text = text.replace("]]>", "]] >")

    # Спецсимволи PowerShell
    return text.replace("`", "``").replace("$", "`$")


# -------------------------
# Автозапуск
# -------------------------

def is_startup_enabled():

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY,
            0,
            winreg.KEY_READ
        ) as key:

            winreg.QueryValueEx(key, STARTUP_NAME)

            return True

    except OSError:
        return False


def set_startup(enabled):
    """Вмикає або вимикає автозапуск. Повертає True, якщо вдалося."""

    try:
        with winreg.CreateKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY
        ) as key:

            if enabled:

                if getattr(sys, "frozen", False):
                    command = f'"{sys.executable}" --background'
                else:
                    script_path = os.path.abspath(sys.argv[0])
                    pythonw = os.path.join(
                        os.path.dirname(sys.executable),
                        "pythonw.exe"
                    )
                    command = f'"{pythonw}" "{script_path}" --background'

                winreg.SetValueEx(
                    key,
                    STARTUP_NAME,
                    0,
                    winreg.REG_SZ,
                    command
                )

            else:

                try:
                    winreg.DeleteValue(key, STARTUP_NAME)
                except FileNotFoundError:
                    pass

        return True

    except OSError as error:
        logger.warning("Не вдалося змінити автозапуск: %s", error)
        return False


# -------------------------
# Панель задач
# -------------------------

def taskbar_is_light():
    """Чи світла зараз панель задач Windows (налаштування «Режим Windows»)."""

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        ) as key:
            value, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return bool(value)

    except OSError:
        return False


def process_path():
    """Шлях до .exe цього процесу, яким його бачить Windows."""

    buffer = ctypes.create_unicode_buffer(32768)
    ctypes.windll.kernel32.GetModuleFileNameW(None, buffer, len(buffer))

    return buffer.value


def is_same_program(saved, path):
    """Чи цей запис Windows про нашу програму.

    Початок шляху Windows може замінити кодом теки: «{…}\\Тека\\Файл.exe».
    """

    saved, path = saved.lower(), path.lower()

    if saved.startswith("{"):
        return path.endswith(saved.partition("}")[2] or saved)

    return saved == path


def keep_icon_near_clock():
    """Просить Windows 11 показувати значки програми біля годинника.

    Інакше нові значки потрапляють у прихований список (стрілка «^»).
    Повертає True, якщо запис програми знайдено: Windows створює його
    трохи пізніше, ніж з'являється значок. У Windows 10 його немає:
    там користувач закріплює значок сам (див. needs_manual_pin).
    """

    path = process_path()
    found = False

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, TRAY_SETTINGS_KEY
        ) as root:

            names = [
                winreg.EnumKey(root, index)
                for index in range(winreg.QueryInfoKey(root)[0])
            ]

            for name in names:
                with winreg.OpenKey(root, name) as key:
                    values = dict(
                        winreg.EnumValue(key, index)[:2]
                        for index in range(winreg.QueryInfoKey(key)[1])
                    )

                if not is_same_program(
                    str(values.get("ExecutablePath", "")), path
                ):
                    continue

                found = True

                if values.get("IsPromoted") != 1:
                    with winreg.OpenKey(
                        root, name, 0, winreg.KEY_SET_VALUE
                    ) as key:
                        winreg.SetValueEx(
                            key, "IsPromoted", 0, winreg.REG_DWORD, 1
                        )

    except FileNotFoundError:
        pass

    except OSError as error:
        logger.warning("Не вдалося закріпити значок біля годинника: %s", error)

    return found


def needs_manual_pin():
    """Чи має користувач сам закріпити значок біля годинника (Windows 10)."""

    if is_windows_11():
        return False

    # Користувач міг увімкнути показ усіх значків: тоді закріплювати нічого
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer"
        ) as key:
            return winreg.QueryValueEx(key, "EnableAutoTray")[0] != 0

    except OSError:
        return True


# -------------------------
# Вікна
# -------------------------

def transparency_supported():
    """У Windows 10 прозорість вікна вимкнена, фон завжди суцільний."""
    return is_windows_11()


def keep_on_top(widget):
    """Повертає віджет поверх усіх вікон, не забираючи в них фокус."""

    ctypes.windll.user32.SetWindowPos(
        ctypes.c_void_p(int(widget.winId())), ctypes.c_void_p(HWND_TOPMOST),
        0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER
    )


def apply_glass(window, tint, transparency):
    """Розмиті шпалери під вікном. transparency: 0 — суцільний фон, 100 — прозорий."""

    hwnd = int(window.winId())
    effect = window.windowEffect

    try:
        # Прибираємо системний фон Windows 11 (Mica), щоб він не накладався
        effect.DwmSetWindowAttribute(
            hwnd, DWMWA_SYSTEMBACKDROP_TYPE,
            ctypes.byref(ctypes.c_int(1)), 4
        )
    except Exception:
        pass

    alpha = max(0, min(255, round(255 * (100 - transparency) / 100)))
    color = "{:02X}{:02X}{:02X}{:02X}".format(
        tint.red(), tint.green(), tint.blue(), alpha
    )

    effect.enableBlurBehindWindow(hwnd)
    effect.setAcrylicEffect(hwnd, color)

    # На 100% прибираємо й розмиття: крізь вікно чітко видно все під ним
    if transparency == 100:
        effect.accentPolicy.AccentState = ACCENT_ENABLE_TRANSPARENTGRADIENT
        effect.SetWindowCompositionAttribute(
            hwnd, ctypes.byref(effect.winCompAttrData)
        )

    # Тінь вікна. Рамку розширюємо лише вбік, не вгору: якщо розширити
    # і вгору, Windows домальовує свої кнопки «згорнути/розгорнути/закрити»
    # поверх наших, і вони двоїться
    try:
        from qframelesswindow.windows.c_structures import MARGINS

        effect.DwmExtendFrameIntoClientArea(
            hwnd, ctypes.byref(MARGINS(16777215, 16777215, 0, 0))
        )
    except Exception:
        pass

    # Власний фон вікна прозорий: колір дає саме скло.
    # На 0% навпаки: суцільний тон теми закриває скло повністю
    background = tint if transparency == 0 else QColor(0, 0, 0, 0)
    window.setCustomBackgroundColor(background, background)
