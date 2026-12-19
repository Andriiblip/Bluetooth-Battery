import asyncio
import uuid

from winrt.windows.devices.bluetooth import (
    BluetoothLEDevice,
    BluetoothDevice,
    BluetoothConnectionStatus,
    BluetoothCacheMode,
)

from winrt.windows.devices.enumeration import DeviceInformation

from winrt.windows.devices.bluetooth.genericattributeprofile import (
    GattCommunicationStatus,
)

from winrt.windows.storage.streams import DataReader


# Налагоджувальні повідомлення в консоль (True, щоб бачити, що знаходить Windows)
DEBUG = False

# Опитувати лише підключені пристрої: Windows не відкриває кожен спарений
# пристрій щоразу. Якщо якийсь пристрій перестав знаходитися, поставте False.
ONLY_CONNECTED_SELECTOR = True

# Заряд читати зі швидким пошуком сервісу батареї (менше радіообміну
# з пристроєм). Якщо не вдалося, діє повний шлях, як раніше.
BATTERY_FAST_PATH = True


BATTERY_SERVICE_UUID = uuid.UUID(
    "0000180f-0000-1000-8000-00805f9b34fb"
)

BATTERY_LEVEL_UUID = uuid.UUID(
    "00002a19-0000-1000-8000-00805f9b34fb"
)


def log(*args):

    if DEBUG:
        print(*args)


def format_bluetooth_address(address):

    return ":".join(
        f"{(address >> shift) & 0xFF:02X}"
        for shift in (40, 32, 24, 16, 8, 0)
    )


def normalize_key(value):
    """Ключ для злиття дублікатів: без регістру та роздільників адреси."""

    return (
        str(value or "")
        .lower()
        .replace(":", "")
        .replace("-", "")
    )


def device_selector(device_class):
    """Селектор пристроїв: лише підключені або всі спарені."""

    if ONLY_CONNECTED_SELECTOR:

        try:
            return device_class.get_device_selector_from_connection_status(
                BluetoothConnectionStatus.CONNECTED
            )

        except Exception as error:
            log("Селектор за станом підключення недоступний:", error)

    return device_class.get_device_selector()


class WindowsBluetoothManager:

    # =====================================
    # BLE: отримання заряду акумулятора
    # =====================================

    async def read_battery_fast(self, device):
        """Швидкий шлях: питаємо лише сервіс батареї з системного кешу.

        Перелік сервісів береться з кешу Windows, а саме значення заряду
        завжди читається з пристрою, тож воно свіже.
        """

        services_result = await device.get_gatt_services_for_uuid_async(
            BATTERY_SERVICE_UUID,
            BluetoothCacheMode.CACHED
        )

        if services_result.status != GattCommunicationStatus.SUCCESS:
            return None

        for service in services_result.services:

            characteristics_result = (
                await service.get_characteristics_for_uuid_async(
                    BATTERY_LEVEL_UUID,
                    BluetoothCacheMode.CACHED
                )
            )

            if (
                characteristics_result.status
                != GattCommunicationStatus.SUCCESS
            ):
                return None

            for characteristic in characteristics_result.characteristics:

                value_result = await characteristic.read_value_async(
                    BluetoothCacheMode.UNCACHED
                )

                if value_result.status != GattCommunicationStatus.SUCCESS:
                    return None

                reader = DataReader.from_buffer(value_result.value)

                return reader.read_byte()

        return None

    async def read_battery_full(self, device):
        """Повний шлях: опитуємо пристрій без кешу (як було раніше)."""

        services_result = await device.get_gatt_services_async(
            BluetoothCacheMode.UNCACHED
        )

        log("GATT STATUS:", services_result.status)

        if services_result.status != GattCommunicationStatus.SUCCESS:
            return None

        for service in services_result.services:

            if service.uuid != BATTERY_SERVICE_UUID:
                continue

            characteristics_result = (
                await service.get_characteristics_for_uuid_async(
                    BATTERY_LEVEL_UUID,
                    BluetoothCacheMode.UNCACHED
                )
            )

            if (
                characteristics_result.status
                != GattCommunicationStatus.SUCCESS
            ):
                return None

            for characteristic in characteristics_result.characteristics:

                value_result = await characteristic.read_value_async(
                    BluetoothCacheMode.UNCACHED
                )

                if value_result.status != GattCommunicationStatus.SUCCESS:
                    return None

                reader = DataReader.from_buffer(value_result.value)

                return reader.read_byte()

        return None

    async def get_battery_level(self, device_id):

        device = None

        try:
            log("TRY BATTERY:", device_id)

            device = await BluetoothLEDevice.from_id_async(device_id)

            if device is None:
                log("BLE DEVICE IS NONE:", device_id)
                return None

            if BATTERY_FAST_PATH:

                try:
                    battery = await self.read_battery_fast(device)

                except Exception as error:
                    log("FAST BATTERY PATH ERROR:", repr(error))
                    battery = None

                if battery is not None:
                    return battery

            return await self.read_battery_full(device)

        except Exception as error:
            log("BATTERY ERROR:", device_id, repr(error))
            return None

        finally:
            if device is not None:
                device.close()

    # =====================================
    # BLE: пошук пристроїв
    # =====================================

    async def get_devices(self):

        devices = []

        selector = device_selector(BluetoothLEDevice)

        device_infos = await DeviceInformation.find_all_async_aqs_filter(
            selector
        )

        for info in device_infos:

            device = None

            try:
                device = await BluetoothLEDevice.from_id_async(
                    info.id
                )

                if device is None:
                    continue

                if (
                    device.connection_status
                    != BluetoothConnectionStatus.CONNECTED
                ):
                    continue

                device_name = device.name or info.name

                device_address = format_bluetooth_address(
                    device.bluetooth_address
                )

                log("BLE DEVICE:", device_name, device_address)

                battery = None

                if device_name in (
                    "PG Superfight",
                    "PG Taipan"
                ):
                    battery = await self.get_battery_level(
                        info.id
                    )

                devices.append({
                    "name": device_name,
                    "id": info.id,
                    "address": device_address,
                    "status": "Connected",
                    "battery": battery,
                    "connection_type": "Bluetooth LE",
                    "rssi": None
                })

            except Exception as error:
                log(f"BLE device error: {error}")

            finally:
                if device is not None:
                    device.close()

        return devices

    # =====================================
    # Classic Bluetooth: пошук пристроїв
    # =====================================

    async def get_classic_devices(self):

        devices = []

        selector = device_selector(BluetoothDevice)

        device_infos = await DeviceInformation.find_all_async_aqs_filter(
            selector
        )

        log("CLASSIC DEVICES FOUND:", len(device_infos))

        for info in device_infos:

            device = None

            try:
                device = await BluetoothDevice.from_id_async(
                    info.id
                )

                if device is None:
                    continue

                log("DEVICE NAME:", device.name)
                log("CONNECTION STATUS:", device.connection_status)

                if (
                    device.connection_status
                    != BluetoothConnectionStatus.CONNECTED
                ):
                    continue

                device_name = device.name or info.name

                device_address = format_bluetooth_address(
                    device.bluetooth_address
                )

                # Спочатку беремо заряд зі стандартних властивостей Windows
                battery = info.properties.get(
                    "System.Devices.BatteryLife"
                )

                # Якщо там його немає, пробуємо прочитати через BLE-сервіс
                if battery is None:

                    log("CLASSIC ID:", info.id)

                    ble_device_id = info.id.replace(
                        "Bluetooth#Bluetooth",
                        "BluetoothLE#BluetoothLE",
                        1
                    )

                    log("CONVERTED BLE ID:", ble_device_id)

                    battery = await self.get_battery_level(
                        ble_device_id
                    )

                if battery is not None:

                    try:
                        battery = int(battery)

                        if not 0 <= battery <= 100:
                            battery = None

                    except (ValueError, TypeError):
                        battery = None

                log("CLASSIC DEVICE:", device_name, device_address, battery)

                devices.append({
                    "name": device_name,
                    "id": info.id,
                    "address": device_address,
                    "status": "Connected",
                    "battery": battery,
                    "connection_type": "Classic Bluetooth",
                    "rssi": None
                })

            except Exception as error:
                log("Classic Bluetooth error:", error)

            finally:
                if device is not None:
                    device.close()

        return devices

    # =====================================
    # AEP: додатковий пошук пристроїв
    # =====================================

    async def get_aep_devices(self):

        devices = []

        selector = (
            'System.Devices.Aep.ProtocolId:='
            '"{e0cbf06c-cd8b-4647-bb8a-263b43f0f974}" '
            'AND System.Devices.Aep.IsConnected:='
            'System.StructuredQueryType.Boolean#True'
        )

        try:
            device_infos = (
                await DeviceInformation.find_all_async_aqs_filter(
                    selector
                )
            )

            for info in device_infos:

                address = info.properties.get(
                    "System.Devices.Aep.DeviceAddress"
                )

                log("AEP DEVICE:", info.name, address)

                devices.append({
                    "name": info.name or "Невідомий пристрій",
                    "id": info.id,
                    "address": address or info.id,
                    "status": "Connected",
                    "battery": None,
                    "connection_type": "Bluetooth",
                    "rssi": None
                })

        except Exception as error:
            log("AEP device error:", error)

        return devices


# =====================================
# Загальна функція отримання пристроїв
# =====================================

def get_bluetooth_devices():

    async def collect_devices():

        manager = WindowsBluetoothManager()

        ble_devices = await manager.get_devices()
        classic_devices = await manager.get_classic_devices()
        aep_devices = await manager.get_aep_devices()

        all_devices = {}

        # Порядок важливий: спершу BLE (там є заряд), потім Classic і AEP.
        # Ключ без регістру й роздільників, щоб один і той самий пристрій
        # з адресою в різному записі не потрапляв у список двічі.
        for device in (
            ble_devices
            + classic_devices
            + aep_devices
        ):

            key = normalize_key(
                device.get("address")
                or device.get("id")
                or device.get("name")
            )

            if key and key not in all_devices:
                all_devices[key] = device

        result = list(all_devices.values())

        log("FINAL DEVICES:", result)

        return result

    return asyncio.run(collect_devices())


def get_classic_bluetooth_devices():

    manager = WindowsBluetoothManager()

    return asyncio.run(
        manager.get_classic_devices()
    )
