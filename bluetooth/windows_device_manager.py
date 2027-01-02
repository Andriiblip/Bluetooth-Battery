import asyncio
import logging
import time
import uuid

from winrt.windows.devices.bluetooth import (
    BluetoothLEDevice,
    BluetoothDevice,
    BluetoothConnectionStatus,
    BluetoothCacheMode,
)

from winrt.windows.devices.enumeration import (
    DeviceInformation,
    DeviceInformationKind,
)

from winrt.windows.devices.bluetooth.genericattributeprofile import (
    GattCommunicationStatus,
)

from winrt.windows.storage.streams import DataReader

from interface.device_icons import kind_from_appearance, kind_from_class
from battery.dongle_battery import get_dongle_devices
from battery.gamepad_battery import is_switch_controller_name, read_switch_batteries
from translation.language import tr

logger = logging.getLogger(__name__)

# Скільки чекати на одне опитування Windows (секунди). Без обмеження завислий
# запит зупинив би всі наступні опитування до перезапуску програми.
POLL_TIMEOUT_S = 60

# Налагоджувальні повідомлення в консоль (True, щоб бачити, що знаходить Windows)
DEBUG = False

# Опитувати лише підключені пристрої: Windows не відкриває кожен спарений
# пристрій щоразу. Якщо якийсь пристрій перестав знаходитися, поставте False.
ONLY_CONNECTED_SELECTOR = True

# Заряд читати зі швидким пошуком сервісу батареї (менше радіообміну
# з пристроєм). Якщо не вдалося, діє повний шлях, як раніше.
BATTERY_FAST_PATH = True

# Мишки, у яких заряд завжди питаємо напряму: так він свіжіший
DIRECT_BATTERY_NAMES = ("PG Superfight", "PG Taipan")

# Решту BLE-пристроїв питаємо, лише коли Windows не знає їхнього заряду,
# і нечасто, щоб не витрачати їхню батарею (секунди)
ASK_AGAIN_S = 5 * 60
# Одразу після підключення пристрій може бути ще не готовий
ASK_AFTER_FAILURE_S = 60
ASK_AFTER_FAILURES_S = 10 * 60
# Пристрій, що мовчить, не має затримувати опитування решти
ASK_TIMEOUT_S = 8


BATTERY_SERVICE_UUID = uuid.UUID(
    "0000180f-0000-1000-8000-00805f9b34fb"
)

BATTERY_LEVEL_UUID = uuid.UUID(
    "00002a19-0000-1000-8000-00805f9b34fb"
)

# Заряд, який показують Параметри Windows (DEVPKEY_Bluetooth_Battery).
# Windows записує його на один із системних вузлів пристрою: у Classic-
# навушників це вузол «Hands-Free AG», у BLE-пристроїв — вузол самого пристрою.
WINDOWS_BATTERY_KEY = "{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2"

# Спільний ідентифікатор усіх вузлів одного фізичного пристрою
CONTAINER_KEY = "System.Devices.Aep.ContainerId"


def log(*args):

    if DEBUG:
        print(*args)


# Кого питали про заряд (див. ask_battery):
# id -> (коли питати знову, остання відповідь, скільки невдач поспіль)
_asked = {}

# Те саме для Classic-пристроїв: їх опитує інша частина
_asked_classic = {}

# Помилки, які вже є в журналі
_logged_errors = set()


def log_error(where, error):
    """Пише помилку в журнал один раз: опитування повторюється щопівхвилини."""

    key = (where, repr(error))

    if key in _logged_errors or len(_logged_errors) >= 200:
        return

    _logged_errors.add(key)
    logger.warning("%s: %r", where, error)


def run_with_timeout(work):
    """Виконує корутину, але не довше за POLL_TIMEOUT_S."""

    async def limited():
        return await asyncio.wait_for(work, POLL_TIMEOUT_S)

    try:
        return asyncio.run(limited())

    except asyncio.TimeoutError:
        raise TimeoutError(tr("Windows не відповіла вчасно")) from None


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


def get_property(properties, key):
    """Значення властивості пристрою або None."""

    try:
        if properties.has_key(key):
            return properties.lookup(key)
        return None

    except Exception:
        pass

    try:
        return properties.get(key)

    except Exception:
        return None


def unbox_number(value):
    """Число з «запакованого» значення Windows (зазвичай байт 0–100)."""

    if value is None:
        return None

    try:
        return int(value)

    except (TypeError, ValueError):
        pass

    try:
        import winrt.system as winrt_system

    except ImportError:
        return None

    for name in (
        "unbox_uint8", "unbox_int32", "unbox_uint32",
        "unbox_int16", "unbox_uint16", "unbox_int64",
    ):
        unbox = getattr(winrt_system, name, None)

        if unbox is None:
            continue

        try:
            return int(unbox(value))

        except Exception:
            continue

    return None


def unbox_guid(value):
    """Рядок GUID із «запакованого» значення Windows."""

    if value is None:
        return None

    try:
        import winrt.system as winrt_system

        value = winrt_system.unbox_guid(value)

    except Exception:
        pass

    text = str(value).strip("{}")

    try:
        return str(uuid.UUID(text))

    except ValueError:
        return None


def valid_battery(value):
    """Заряд як ціле число 0–100 або None."""

    try:
        value = int(value)

    except (TypeError, ValueError):
        return None

    return value if 0 <= value <= 100 else None


def reported_kind(device, name):
    """Тип, який повідомив сам пристрій, або None. Радіообміну немає."""

    try:
        if isinstance(device, BluetoothLEDevice):
            return kind_from_appearance(device.appearance.raw_value)

        raw = device.class_of_device.raw_value

        return kind_from_class((raw >> 8) & 0x1F, (raw >> 2) & 0x3F, name)

    except Exception as error:
        log_error(f"Тип пристрою {name}", error)
        return None


def take_gamepad(pads, address):
    """Геймпад для Bluetooth-пристрою з цією адресою (і прибирає його зі списку).

    Спершу шукаємо збіг серійного номера з адресою; якщо такого немає,
    беремо перший геймпад (зазвичай він один)."""

    if not pads:
        return None

    key = normalize_key(address)

    for pad in pads:
        if key and normalize_key(pad.get("serial")) == key:
            pads.remove(pad)
            return pad

    return pads.pop(0)


def device_selector(device_class):
    """Селектор пристроїв: лише підключені або всі спарені."""

    if ONLY_CONNECTED_SELECTOR:

        try:
            return device_class.get_device_selector_from_connection_status(
                BluetoothConnectionStatus.CONNECTED
            )

        except Exception as error:
            log_error("Селектор за станом підключення", error)

    return device_class.get_device_selector()


def forget_absent(asked, connected):
    """Прибирає з asked пристрої, яких немає серед підключених."""

    # Classic опитує ще й пошук зі свого потоку
    for device_id in list(asked):
        if device_id not in connected:
            asked.pop(device_id, None)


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
                    log_error("Швидке читання заряду", error)
                    battery = None

                if battery is not None:
                    return battery

            return await self.read_battery_full(device)

        except Exception as error:
            log_error(f"Читання заряду {device_id}", error)
            return None

        finally:
            if device is not None:
                device.close()

    async def ask_battery(self, device_id, asked=_asked):
        """Заряд від самого пристрою, коли Windows його не знає, або None.

        Між запитами повертає попередню відповідь.
        """

        now = time.monotonic()
        next_time, battery, failures = asked.get(device_id, (now, None, 0))

        if now < next_time:
            return battery

        try:
            battery = valid_battery(await asyncio.wait_for(
                self.get_battery_level(device_id), ASK_TIMEOUT_S
            ))

        except asyncio.TimeoutError:
            battery = None

        if battery is not None:
            failures, wait = 0, ASK_AGAIN_S
        else:
            failures += 1
            wait = ASK_AFTER_FAILURE_S if failures == 1 else ASK_AFTER_FAILURES_S

        asked[device_id] = (time.monotonic() + wait, battery, failures)

        return battery

    # =====================================
    # Заряд, який зберігає Windows
    # =====================================

    async def get_windows_battery(self, info):
        """Заряд, який показують Параметри Windows.

        info — запис пристрою, знайдений із запитаною властивістю
        CONTAINER_KEY. Шукаємо всі системні вузли цього пристрою
        і беремо заряд з того, де він є. Радіообміну з пристроєм немає.
        """

        container = unbox_guid(
            get_property(info.properties, CONTAINER_KEY)
        )

        if container is None:
            return None

        try:
            nodes = await DeviceInformation.find_all_async_with_kind_aqs_filter_and_additional_properties(
                f'System.Devices.ContainerId:="{{{container}}}"',
                [WINDOWS_BATTERY_KEY],
                DeviceInformationKind.DEVICE
            )

        except Exception as error:
            log_error("Заряд від Windows", error)
            return None

        for node in nodes:

            battery = valid_battery(
                unbox_number(
                    get_property(node.properties, WINDOWS_BATTERY_KEY)
                )
            )

            if battery is not None:
                log("WINDOWS BATTERY:", node.name, battery)
                return battery

        return None

    # =====================================
    # BLE: пошук пристроїв
    # =====================================

    async def get_devices(self):

        devices = []

        selector = device_selector(BluetoothLEDevice)

        device_infos = await DeviceInformation.find_all_async_aqs_filter_and_additional_properties(
            selector,
            [CONTAINER_KEY]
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

                # Мишки PG: свіжий заряд напряму з пристрою
                direct = device_name in DIRECT_BATTERY_NAMES

                if direct:
                    battery = await self.get_battery_level(
                        info.id
                    )

                # Інакше — заряд, який зберігає Windows
                if battery is None:
                    battery = await self.get_windows_battery(info)

                # Windows теж не знає: питаємо сам пристрій
                if battery is None and not direct:
                    battery = await self.ask_battery(info.id)

                devices.append({
                    "name": device_name,
                    "id": info.id,
                    "address": device_address,
                    "status": "Connected",
                    "battery": battery,
                    "kind": reported_kind(device, device_name),
                    "connection_type": "Bluetooth LE"
                })

            except Exception as error:
                log_error(f"BLE-пристрій {info.id}", error)

            finally:
                if device is not None:
                    device.close()

        # Відключені забуваємо: після підключення спитаємо їх одразу
        forget_absent(_asked, {found["id"] for found in devices})

        return devices

    # =====================================
    # Classic Bluetooth: пошук пристроїв
    # =====================================

    async def get_classic_devices(self):

        devices = []

        selector = device_selector(BluetoothDevice)

        device_infos = await DeviceInformation.find_all_async_aqs_filter_and_additional_properties(
            selector,
            [CONTAINER_KEY]
        )

        log("CLASSIC DEVICES FOUND:", len(device_infos))

        # Кого питали через BLE-сервіс
        asked = set()

        # Заряд геймпадів Nintendo читаємо лише якщо такий геймпад є
        switch_pads = None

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

                # Заряд, який навушники передають Windows (його ж показують
                # Параметри Windows)
                battery = await self.get_windows_battery(info)

                # Якщо там його немає, пробуємо прочитати через BLE-сервіс,
                # але нечасто: колонка чи телефон мовчатиме щоразу
                if battery is None:

                    log("CLASSIC ID:", info.id)

                    ble_device_id = info.id.replace(
                        "Bluetooth#Bluetooth",
                        "BluetoothLE#BluetoothLE",
                        1
                    )

                    log("CONVERTED BLE ID:", ble_device_id)

                    asked.add(ble_device_id)
                    battery = await self.ask_battery(
                        ble_device_id, _asked_classic
                    )

                # Геймпади Nintendo (і сумісні, як Manba One V2): заряд
                # з їхніх власних звітів, бо Windows його не знає
                if battery is None and is_switch_controller_name(device_name):

                    if switch_pads is None:
                        switch_pads = read_switch_batteries()

                    pad = take_gamepad(switch_pads, device_address)

                    if pad is not None:
                        battery = pad["battery"]
                        log("SWITCH PAD:", device_name, pad)

                battery = valid_battery(battery)

                log("CLASSIC DEVICE:", device_name, device_address, battery)

                devices.append({
                    "name": device_name,
                    "id": info.id,
                    "address": device_address,
                    "status": "Connected",
                    "battery": battery,
                    "kind": reported_kind(device, device_name),
                    "connection_type": "Classic Bluetooth"
                })

            except Exception as error:
                log_error(f"Classic-пристрій {info.id}", error)

            finally:
                if device is not None:
                    device.close()

        forget_absent(_asked_classic, asked)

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
                    "name": info.name or tr("Невідомий пристрій"),
                    "id": info.id,
                    "address": address or info.id,
                    "status": "Connected",
                    "battery": None,
                    "connection_type": "Bluetooth"
                })

        except Exception as error:
            log_error("Додатковий пошук пристроїв", error)

        return devices


# =====================================
# Загальна функція отримання пристроїв
# =====================================

# Останні вдалі результати кожної частини опитування
_last_found = {}

# Частини, що зараз не вдаються: про збій пишемо в журнал раз, а не щопівхвилини
_failed_parts = set()


def read_part(name, work):
    """Одна частина опитування: (пристрої, помилка або None).

    Якщо вона не вдалася, повертає копії попередніх пристроїв із позначкою
    "stale": інакше вони хибно стали б «не підключеними».
    """

    try:
        devices = run_with_timeout(work)

    except Exception as error:

        if name not in _failed_parts:
            _failed_parts.add(name)
            logger.exception("Помилка опитування пристроїв: %s", name)

        return [
            {**device, "stale": True} for device in _last_found.get(name, [])
        ], error

    _failed_parts.discard(name)
    _last_found[name] = [dict(device) for device in devices]

    return devices, None


def merge_devices(devices):
    """Прибирає повтори: один пристрій можуть знайти кілька частин."""

    all_devices = {}

    # Ключ без регістру й роздільників, щоб один і той самий пристрій
    # з адресою в різному записі не потрапляв у список двічі.
    for device in devices:

        key = normalize_key(
            device.get("address")
            or device.get("id")
            or device.get("name")
        )

        if not key:
            continue

        known = all_devices.setdefault(key, device)

        # Свіжий заряд кращий за старий з частини, що не вдалася
        if (
            known.get("stale") and not device.get("stale")
            and device.get("battery") is not None
        ):
            device["kind"] = device.get("kind") or known.get("kind")
            all_devices[key] = device
            continue

        # Телефон, наприклад, повідомляє тип лише через Classic
        known["kind"] = known.get("kind") or device.get("kind")

    return list(all_devices.values())


def get_bluetooth_devices():
    """(пристрої, текст помилки або "").

    Частини опитуємо окремо: збій в одній не заважає решті. Виняток — лише
    коли не вдалося нічого й показати немає чого.
    """

    manager = WindowsBluetoothManager()

    found = []
    problem = None

    # Порядок важливий: спершу BLE (там є заряд), потім Classic і AEP
    for name, read in (
        ("BLE", manager.get_devices),
        ("Classic", manager.get_classic_devices),
        ("AEP", manager.get_aep_devices),
    ):
        devices, error = read_part(name, read())
        found += devices
        problem = problem or error

    devices = merge_devices(found)

    # Миша через донгл 2,4 ГГц: Windows не вважає її Bluetooth-пристроєм
    devices += get_dongle_devices(devices)

    log("FINAL DEVICES:", devices)

    if problem is not None and not devices:
        raise problem

    return devices, (str(problem) or repr(problem)) if problem else ""


def get_classic_bluetooth_devices():

    manager = WindowsBluetoothManager()

    return run_with_timeout(
        manager.get_classic_devices()
    )
