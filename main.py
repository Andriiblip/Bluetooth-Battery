import sys
import threading

from PySide6.QtWidgets import QApplication

from core import app_log
from updates import update_install
from core.single_instance import SingleInstance
from core.threads import finish_process

if __name__ == "__main__":
    app_log.setup()

    # Цю копію запустила стара версія, щоб встановити оновлення
    if update_install.APPLY_FLAG in sys.argv[1:2]:
        sys.exit(update_install.apply_update(sys.argv[2], int(sys.argv[3])))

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
    from interface.window import BluetoothMonitor

    window = BluetoothMonitor()
    guard.show_requested.connect(window.show_window)

    if update_install.FAILED_FLAG in sys.argv:
        window.show_update_failed()
    elif not background:
        window.show_window()

    # Залишки минулого оновлення прибираємо, не затримуючи запуск
    threading.Thread(target=update_install.clean_downloads, daemon=True).start()

    sys.exit(finish_process(app.exec()))
