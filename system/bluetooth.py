# Вибирає роботу з Bluetooth для системи, у якій запущено програму:
#   get_bluetooth_devices() — підключені пристрої із зарядом;
#   BluetoothScanner — пошук пристроїв поруч;
#   PairingThread — сполучення, підключення й видалення.

import sys

if sys.platform == "win32":
    from bt_pairing import PairingThread
    from device_manager import BluetoothScanner
    from windows_device_manager import get_bluetooth_devices
else:
    from system.linux_bluetooth import (
        BluetoothScanner,
        PairingThread,
        get_bluetooth_devices,
    )

__all__ = ["BluetoothScanner", "PairingThread", "get_bluetooth_devices"]
