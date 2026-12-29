# Усі сполучені з Windows пристрої у списку «Не підключені».
#
# PairedDevicesMixin підмішується в BluetoothMonitor (window.py).
# Щоб прибрати цю можливість, досить видалити файл і виклики його методів:
# init_paired_devices, read_paired_devices, note_connected_devices,
# extra_paired_devices, is_extra_paired, hide_paired_device,
# show_paired_device і forget_paired_device.

import logging

from PySide6.QtCore import QThread, Signal
from winrt.windows.devices.bluetooth import BluetoothDevice, BluetoothLEDevice
from winrt.windows.devices.enumeration import DeviceInformation

from pages.page_devices import address_key, is_same_device
from core.threads import start_thread
from bluetooth.windows_device_manager import (
    log_error,
    reported_kind,
    run_with_timeout,
)

logger = logging.getLogger(__name__)

# Ідентифікатор пристрою -> тип: він не змінюється, а щоб його дізнатися,
# треба відкривати кожен пристрій
_kinds = {}


async def _read_kind(device_class, info):

    if info.id not in _kinds:

        device = await device_class.from_id_async(info.id)

        if device is None:
            return None

        try:
            _kinds[info.id] = reported_kind(device, info.name)
        finally:
            device.close()

    return _kinds[info.id]


async def _collect():

    devices = []

    for device_class in (BluetoothDevice, BluetoothLEDevice):

        infos = await DeviceInformation.find_all_async_aqs_filter(
            device_class.get_device_selector_from_pairing_state(True)
        )
        classic = list(devices)

        for info in infos:

            # Ідентифікатор закінчується на «адреса ПК-адреса пристрою»
            address = info.id.rsplit("-", 1)[-1].upper()
            name = (info.name or "").strip()

            # Телефон Windows записує двічі: як Classic і як LE
            twin = next(
                (item for item in classic if name and item["name"] == name), None
            )

            if twin is not None:
                twin["addresses"].append(address)
                continue

            try:
                kind = await _read_kind(device_class, info)
            except Exception as error:
                # Повторюється з кожним опитуванням, доки пристрій не готовий
                log_error(f"Тип сполученого пристрою {name or address}", error)
                kind = None

            devices.append({
                "name": name,
                "address": address,
                "addresses": [address],
                "kind": kind,
            })

    return devices


def get_paired_devices():
    """Пристрої, які пам'ятає Windows, підключені й ні."""

    return run_with_timeout(_collect())


class PairedDevicesThread(QThread):

    done = Signal(list)

    def run(self):

        try:
            self.done.emit(get_paired_devices())
        except Exception:
            # Лишається попередній список
            logger.exception("Не вдалося прочитати сполучені пристрої")


def _keys(device):
    return {address_key(address) for address in device["addresses"]}


class PairedDevicesMixin:

    def init_paired_devices(self):
        self.paired_devices = []

    def read_paired_devices(self):

        thread = PairedDevicesThread()
        thread.done.connect(self.paired_devices_read)
        start_thread(thread)

    def paired_devices_read(self, devices):

        if devices != self.paired_devices:
            self.paired_devices = devices
            self.redraw_last_devices()

    # -------------------------
    # Приховані: «Прибрати зі списку»
    # -------------------------

    def hidden_paired(self):

        hidden = self.settings.value("hidden_paired", [], type=list)
        return set(hidden if isinstance(hidden, list) else [])

    def _save_hidden_paired(self, hidden):

        if hidden != self.hidden_paired():
            self.settings.setValue("hidden_paired", sorted(hidden))

    def hide_paired_device(self, address):
        self._save_hidden_paired(self.hidden_paired() | {address_key(address)})

    def show_paired_device(self, address):
        self._save_hidden_paired(self.hidden_paired() - {address_key(address)})

    def note_connected_devices(self, connected):
        """Підключений пристрій знову у списку, а його старий запис — ні.

        connected: address_key -> пристрій.
        """

        hidden = self.hidden_paired() - set(connected)

        for paired in self.paired_devices:

            if _keys(paired) & set(connected):
                hidden -= _keys(paired)
            elif any(is_same_device(paired, item) for item in connected.values()):
                hidden |= _keys(paired)

        self._save_hidden_paired(hidden)

    # -------------------------
    # Список
    # -------------------------

    def extra_paired_devices(self, connected):
        """Сполучені пристрої, яких ще немає у списку програми."""

        saved = self.saved_device_list()
        known = (
            set(connected) | self.hidden_paired()
            | {address_key(item["address"]) for item in saved}
        )

        return [
            device for device in self.paired_devices
            if not _keys(device) & known
            and not any(is_same_device(device, item) for item in saved)
        ]

    def is_extra_paired(self, address):

        key = address_key(address)
        return any(key in _keys(device) for device in self.paired_devices)

    def forget_paired_device(self, address):
        """Windows уже видалила пристрій: не чекаємо наступного читання."""

        key = address_key(address)
        self.paired_devices = [
            device for device in self.paired_devices if key not in _keys(device)
        ]
