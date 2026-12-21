# Фоновий потік опитування Bluetooth-пристроїв.

import logging

from PySide6.QtCore import QThread, Signal

from windows_device_manager import get_bluetooth_devices

logger = logging.getLogger(__name__)


class WindowsMonitorThread(QThread):

    devices_updated = Signal(list)
    monitor_error = Signal(str)

    def run(self):

        try:
            devices = get_bluetooth_devices()
            self.devices_updated.emit(devices)

        except Exception as error:

            logger.exception("Помилка опитування пристроїв Windows")

            self.monitor_error.emit(str(error))
