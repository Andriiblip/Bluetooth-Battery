import sys

from PySide6.QtWidgets import QApplication

import app_log
from single_instance import SingleInstance
from threads import finish_process

if __name__ == "__main__":
    app_log.setup()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    background = "--background" in sys.argv

    # Захист від другого запуску: друга копія виходить, не створюючи
    # другого значка в треї
    guard = SingleInstance()

    if not guard.acquire():

        # Ручний запуск: просимо першу копію показати вікно.
        # Автозапуск (--background): тихо виходимо.
        if not background:
            guard.notify_running()

        sys.exit(0)

    # Важкі модулі завантажуємо лише в першій копії
    from window import BluetoothMonitor

    window = BluetoothMonitor()
    guard.show_requested.connect(window.show_window)

    if not background:
        window.show_window()

    sys.exit(finish_process(app.exec()))
