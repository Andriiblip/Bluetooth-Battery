
import asyncio

from PySide6.QtCore import QThread, Signal
from bleak import BleakScanner
from windows_device_manager import get_classic_bluetooth_devices


class BluetoothScanner(QThread):

    devices_found = Signal(list)
    scan_error = Signal(str)
    scan_finished = Signal()

    def run(self):
        try:
            devices = asyncio.run(self.scan_devices())

            # Отримуємо Classic Bluetooth-пристрої Windows
            try:
                windows_devices = get_classic_bluetooth_devices()

                for windows_device in windows_devices:

                    address = windows_device["address"]

                    # Перевіряємо, чи пристрій уже є у BLE-списку
                    existing = next(
                        (
                            device for device in devices
                            if device["address"].upper() == address.upper()
                        ),
                        None
                    )

                    if existing:
                        existing["name"] = windows_device["name"]
                    else:
                        devices.append({
                            "name": windows_device["name"],
                            "address": address,
                            "rssi": None
                        })

            except Exception as error:
                print(f"Windows Bluetooth error: {error}")

            print("SCAN RESULT:", devices)

            self.devices_found.emit(devices)

        except Exception as error:
            self.scan_error.emit(str(error))

        finally:
            self.scan_finished.emit()

    async def scan_devices(self):

        print("Scanning Bluetooth devices...")

        discovered = await BleakScanner.discover(
            timeout=8.0,
            return_adv=True
        )

        devices = []

        for address, result in discovered.items():

            device, advertisement = result

            name = (
                advertisement.local_name
                or device.name
                or "Unnamed Bluetooth device"
            )

            rssi = advertisement.rssi

            devices.append({
                "name": name,
                "address": address,
                "rssi": rssi if rssi is not None else -999
            })

        devices.sort(
            key=lambda item: item["rssi"],
            reverse=True
        )

        # ПОВЕРТАЄМО СПИСОК ПРИСТРОЇВ
        return devices
