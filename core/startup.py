# Автозапуск програми разом із Windows (через реєстр).

import logging
import os
import sys
import winreg

APP_NAME = "BluetoothDeviceMonitor"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def is_startup_enabled():

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY,
            0,
            winreg.KEY_READ
        ) as key:

            winreg.QueryValueEx(key, APP_NAME)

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
                    APP_NAME,
                    0,
                    winreg.REG_SZ,
                    command
                )

            else:

                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass

        return True

    except OSError as error:
        logging.getLogger(__name__).warning("Не вдалося змінити автозапуск: %s", error)
        return False
