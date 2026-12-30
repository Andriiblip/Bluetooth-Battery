
import asyncio
import logging
import time

from PySide6.QtCore import QThread, Signal
from bleak import BleakScanner
from bleak.exc import (
    BleakBluetoothNotAvailableError,
    BleakBluetoothNotAvailableReason,
)
from bluetooth.bt_pairing import (
    NO_ADAPTER,
    discover_devices,
    get_paired_addresses,
    without_old_addresses,
)
from interface.device_icons import kind_from_appearance
from core.threads import run_interruptible
from bluetooth.windows_device_manager import get_classic_bluetooth_devices

logger = logging.getLogger(__name__)

# Поле «вигляд пристрою» в BLE-оголошенні
APPEARANCE_FIELD = 0x19


def advertised_kind(advertisement):
    """Тип із BLE-оголошення або None.

    bleak не віддає це поле окремо, тож беремо його з даних Windows.
    """

    try:
        for received in advertisement.platform_data[1]:

            if received is None:
                continue

            for section in received.advertisement.data_sections:
                if section.data_type == APPEARANCE_FIELD:
                    return kind_from_appearance(
                        int.from_bytes(bytes(section.data)[:2], "little")
                    )

    except Exception as error:
        logger.debug("Тип із BLE-оголошення: %r", error)

    return None


class BluetoothScanner(QThread):

    devices_found = Signal(list)
    scan_error = Signal(str)
    scan_finished = Signal()

    def run(self):
        try:
            devices = asyncio.run(
                run_interruptible(self, self.scan_devices())
            )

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
                        existing["kind"] = (
                            windows_device["kind"] or existing.get("kind")
                        )
                        existing["paired"] = True
                        existing["connected"] = True
                    else:
                        devices.append({
                            "name": windows_device["name"],
                            "address": address,
                            "kind": windows_device["kind"],
                            "rssi": None,
                            "paired": True,
                            "connected": True
                        })

            except Exception as error:
                logger.warning("Не вдалося отримати Classic-пристрої: %s", error)

            # Які з них уже сполучені з Windows: для решти сторінка «Додати пристрій»
            # покаже кнопку «Підключити». None — невідомо (тоді лише «Додати»)
            paired = get_paired_addresses()

            # Список сполучених від Windows — головне джерело: він точніший
            # за позначки пошуку
            for device in devices:
                if paired is not None:
                    device["paired"] = (
                        device.get("paired") is True
                        or str(device["address"]).upper() in paired
                    )
                else:
                    device.setdefault("paired", None)

            devices = without_old_addresses(devices)

            logger.info("Пошук: знайдено %d пристроїв", len(devices))

            self.devices_found.emit(devices)

        except asyncio.CancelledError:
            logger.info("Пошук скасовано")

        except Exception as error:
            if (
                isinstance(error, BleakBluetoothNotAvailableError)
                and error.reason == BleakBluetoothNotAvailableReason.NO_BLUETOOTH
            ):
                logger.warning(NO_ADAPTER)
                self.scan_error.emit(NO_ADAPTER)
            else:
                logger.exception("Помилка пошуку пристроїв")
                self.scan_error.emit(str(error))

        finally:
            self.scan_finished.emit()

    async def scan_devices(self):

        # Одночасно: BLE-пошук і пошук Windows. Windows віддає й сполучені
        # пристрої (підключені чи ні), і Classic-навушники в режимі сполучення
        heard = {}

        def remember_time(device, _advertisement):
            heard[device.address] = time.time()

        discovered, windows_found = await asyncio.gather(
            BleakScanner.discover(
                timeout=8.0, return_adv=True, detection_callback=remember_time
            ),
            discover_devices(10.0),
            return_exceptions=True
        )

        if isinstance(discovered, BaseException):
            raise discovered

        if isinstance(windows_found, BaseException):
            logger.warning("Пошук Windows недоступний: %s", windows_found)
            windows_found = []

        devices = []

        for address, result in discovered.items():

            device, advertisement = result

            # Порожня назва: програма покаже сіре «Без назви»
            name = advertisement.local_name or device.name or ""

            devices.append({
                "name": name,
                "address": address,
                "kind": advertised_kind(advertisement),
                "rssi": advertisement.rssi,
                "seen": heard.get(address)
            })

        # Додаємо те, що знайшла Windows, без дублікатів
        by_address = {str(item["address"]).upper(): item for item in devices}

        for found in windows_found:

            existing = by_address.get(found["address"].upper())

            if existing is None:
                devices.append(found)
                continue

            existing["device_id"] = found["device_id"]
            existing["paired"] = found["paired"]
            existing["connected"] = found["connected"]
            existing["name"] = existing["name"] or found["name"]
            existing["seen"] = max(existing["seen"] or 0, found["seen"] or 0) or None
            existing["kind"] = found["kind"] or existing["kind"]

            if existing["rssi"] is None:
                existing["rssi"] = found["rssi"]

        # Спершу найсильніший сигнал; пристрої без сигналу в кінці
        devices.sort(
            key=lambda item: (
                item["rssi"] is None,
                -(item["rssi"] or 0)
            )
        )

        return devices
