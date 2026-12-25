# Bluetooth у Linux: пристрої й заряд через служби BlueZ та UPower (D-Bus).
#
# Пошук, підключення й видалення ще не зроблено: BluetoothScanner
# і PairingThread поки лише повідомляють про це.

import asyncio
import logging

from PySide6.QtCore import QThread, Signal

from bt_address import is_bluetooth_address
from device_icons import kind_from_appearance, kind_from_class

logger = logging.getLogger(__name__)

# Скільки чекати на відповіді служб (секунди)
POLL_TIMEOUT_S = 20

BLUEZ = "org.bluez"
DEVICE = "org.bluez.Device1"
BATTERY = "org.bluez.Battery1"

UPOWER = "org.freedesktop.UPower"
UPOWER_PATH = "/org/freedesktop/UPower"
UPOWER_DEVICE = "org.freedesktop.UPower.Device"

NOT_READY_MESSAGE = (
    "Поки недоступно у версії для Linux. "
    "Підключіть пристрій у налаштуваннях системи."
)


class ServiceError(Exception):
    """Служба D-Bus не запущена або відповіла помилкою."""


# -------------------------
# Розбір відповідей служб
# -------------------------

def valid_battery(value):

    try:
        value = round(float(value))
    except (TypeError, ValueError, OverflowError):
        return None

    return value if 0 <= value <= 100 else None


def upower_batteries(items):
    """Адреса -> заряд. items: властивості пристроїв UPower."""

    batteries = {}

    for item in items:
        # Для Bluetooth-пристроїв серійний номер — це їхня адреса
        address = str(item.get("Serial") or "").upper()
        battery = valid_battery(item.get("Percentage"))

        if (
            is_bluetooth_address(address)
            and item.get("IsPresent", True)
            and battery is not None
        ):
            batteries[address] = battery

    return batteries


def connected_devices(objects, batteries):
    """Підключені пристрої у вигляді, спільному з Windows.

    objects: відповідь BlueZ, шлях -> інтерфейс -> властивості.
    """

    devices = {}

    for path, interfaces in objects.items():
        info = interfaces.get(DEVICE)

        if not info or not info.get("Connected"):
            continue

        address = str(info.get("Address") or "").upper()
        name = str(info.get("Alias") or info.get("Name") or "")

        # Без справжньої назви BlueZ підставляє адресу з дефісами
        if not name or name.upper().replace("-", ":") == address:
            name = "Невідомий пристрій"

        battery = valid_battery(
            interfaces.get(BATTERY, {}).get("Percentage")
        )

        # Клас є лише в Classic-пристроїв, «вигляд» — у BLE
        code = info.get("Class") or 0
        kind = (
            kind_from_class((code >> 8) & 0x1F, (code >> 2) & 0x3F, name)
            if code else kind_from_appearance(info.get("Appearance"))
        )

        device = {
            "name": name,
            "id": path,
            "address": address,
            "status": "Connected",
            "battery": battery if battery is not None else batteries.get(address),
            "kind": kind,
            "connection_type": "Classic Bluetooth" if code else "BLE",
        }

        # Той самий пристрій може бути на двох адаптерах
        known = devices.setdefault(address or path, device)

        if known["battery"] is None:
            known["battery"] = device["battery"]

    return list(devices.values())


# -------------------------
# D-Bus
# -------------------------

def plain(value):
    """Прибирає з відповіді обгортки dbus-fast (Variant)."""

    from dbus_fast import Variant

    if isinstance(value, Variant):
        return plain(value.value)

    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}

    if isinstance(value, list):
        return [plain(item) for item in value]

    return value


async def call(bus, service, path, interface, member, signature="", body=()):

    from dbus_fast import Message, MessageType

    reply = await bus.call(Message(
        destination=service, path=path, interface=interface, member=member,
        signature=signature, body=list(body)
    ))

    if reply is None or reply.message_type == MessageType.ERROR:
        reason = reply.error_name if reply is not None else "немає відповіді"
        raise ServiceError(f"{service}: {reason}")

    return plain(reply.body[0]) if reply.body else None


async def read_upower(bus):

    try:
        paths = await call(bus, UPOWER, UPOWER_PATH, UPOWER, "EnumerateDevices")
    except ServiceError as error:
        logger.info("UPower недоступний: %s", error)
        return {}

    items = []

    for path in paths or []:
        try:
            items.append(await call(
                bus, UPOWER, path, "org.freedesktop.DBus.Properties",
                "GetAll", "s", [UPOWER_DEVICE]
            ))
        except ServiceError:
            # Пристрій щойно від'єднали
            continue

    return upower_batteries(items)


async def read_devices():

    from dbus_fast import BusType
    from dbus_fast.aio import MessageBus

    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()

    try:
        try:
            objects = await call(
                bus, BLUEZ, "/", "org.freedesktop.DBus.ObjectManager",
                "GetManagedObjects"
            )
        except ServiceError as error:
            logger.warning("BlueZ недоступний: %s", error)
            raise ServiceError("Служба Bluetooth не запущена") from error

        return connected_devices(objects or {}, await read_upower(bus))

    finally:
        bus.disconnect()


def get_bluetooth_devices():
    """Підключені пристрої. Викликати з фонового потоку."""
    return asyncio.run(asyncio.wait_for(read_devices(), POLL_TIMEOUT_S))


# -------------------------
# Ще не зроблено
# -------------------------

class BluetoothScanner(QThread):

    devices_found = Signal(list)
    scan_error = Signal(str)
    scan_finished = Signal()

    def run(self):
        self.scan_error.emit(NOT_READY_MESSAGE)
        self.scan_finished.emit()


class PairingThread(QThread):

    pin_shown = Signal(str)
    done = Signal(bool, str)

    def __init__(self, action, address, device_id=None, parent=None):
        super().__init__(parent)

    def run(self):
        self.done.emit(False, NOT_READY_MESSAGE)
