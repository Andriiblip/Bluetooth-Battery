# Сполучення (pairing) і видалення Bluetooth-пристроїв через Windows.
#
# Використовує ті самі механізми, що й Параметри Windows
# (DeviceInformationPairing з winrt). Усі дії виконуються у фоновому потоці
# PairingThread, щоб вікно не зависало.

import asyncio
import ctypes
import logging
import re
import threading
import time
import uuid
from ctypes import wintypes

from PySide6.QtCore import QThread, Signal

from translation.language import tr
from core.threads import run_interruptible

logger = logging.getLogger(__name__)

# Bluetooth-адреса у вигляді AA:BB:CC:DD:EE:FF
_MAC_RE = re.compile(r"([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})")

# Повідомлення для кожного результату сполучення Windows
PAIR_MESSAGES = {
    "PAIRED": "Пристрій підключено.",
    "ALREADY_PAIRED": "Пристрій уже сполучений з Windows.",
    "NOT_READY_TO_PAIR": "Пристрій не готовий. Увімкніть на ньому режим сполучення й спробуйте ще раз.",
    "NOT_PAIRED": "Не вдалося підключити пристрій.",
    "CONNECTION_REJECTED": "Пристрій відхилив підключення.",
    "TOO_MANY_CONNECTIONS": "Пристрій уже підключений до іншого комп'ютера чи телефону.",
    "HARDWARE_FAILURE": "Помилка Bluetooth-адаптера.",
    "AUTHENTICATION_TIMEOUT": "Час на підтвердження минув. Спробуйте ще раз.",
    "AUTHENTICATION_NOT_ALLOWED": "Цей пристрій потрібно підключати через Параметри Windows.",
    "AUTHENTICATION_FAILURE": "Не вдалося підтвердити підключення (неправильний PIN?).",
    "NO_SUPPORTED_PROFILES": "Windows не підтримує цей пристрій.",
    "PROTECTION_LEVEL_COULD_NOT_BE_MET": "Пристрій не підтримує потрібний рівень захисту.",
    "ACCESS_DENIED": "Windows не дала дозволу на підключення.",
    "INVALID_CEREMONY_DATA": "Пристрій надіслав некоректні дані.",
    "PAIRING_CANCELED": "Підключення скасовано.",
    "OPERATION_ALREADY_IN_PROGRESS": "Підключення вже виконується.",
    "REQUIRED_HANDLER_NOT_REGISTERED": "Цей пристрій вимагає ввести PIN. Підключіть його через Параметри Windows.",
    "REJECTED_BY_HANDLER": "Підключення відхилено.",
    "REMOTE_DEVICE_HAS_ASSOCIATION": "Пристрій уже сполучений з іншим пристроєм. Скиньте його сполучення.",
    "FAILED": "Не вдалося підключити пристрій.",
}

UNPAIR_MESSAGES = {
    "UNPAIRED": "Пристрій видалено з Windows.",
    "ALREADY_UNPAIRED": "Пристрій уже не сполучений з Windows.",
    "OPERATION_ALREADY_IN_PROGRESS": "Видалення вже виконується.",
    "ACCESS_DENIED": "Windows не дала дозволу видалити пристрій.",
    "FAILED": "Не вдалося видалити пристрій.",
}


def address_to_int(address):
    """«AA:BB:CC:DD:EE:FF» → число, яке приймає winrt. ValueError, якщо це не адреса."""

    digits = re.sub(r"[^0-9A-Fa-f]", "", str(address or ""))

    if len(digits) != 12:
        raise ValueError(tr("Некоректна Bluetooth-адреса: {address}", address=address))

    return int(digits, 16)


def is_bluetooth_address(address):

    try:
        address_to_int(address)
        return True
    except ValueError:
        return False


def address_from_id(device_id):
    """Адреса пристрою з ідентифікатора Windows (остання адреса в ньому)."""

    found = _MAC_RE.findall(str(device_id or ""))
    return found[-1].upper() if found else None


def status_name(status):
    return getattr(status, "name", str(status))


async def _open_devices(address, classic_first=False):
    """Пари (пристрій, DeviceInformation) для адреси: BLE і/або Classic."""

    from winrt.windows.devices.bluetooth import BluetoothDevice, BluetoothLEDevice

    value = address_to_int(address)
    classes = [BluetoothLEDevice, BluetoothDevice]

    if classic_first:
        classes.reverse()

    found = []

    for device_class in classes:

        try:
            device = await device_class.from_bluetooth_address_async(value)
        except Exception as error:
            logger.info("%s недоступний для %s: %s", device_class.__name__, address, error)
            continue

        if device is not None:
            found.append((device, device.device_information))

    return found


def _close(devices):
    for device, _info in devices:
        if device is None:
            continue
        try:
            device.close()
        except Exception:
            pass


async def _from_device_id(device_id):
    """DeviceInformation за ідентифікатором, який дав пошук Windows."""

    from winrt.windows.devices.enumeration import (
        DeviceInformation,
        DeviceInformationKind,
    )

    try:
        info = await DeviceInformation.create_from_id_async(
            device_id, [], DeviceInformationKind.ASSOCIATION_ENDPOINT
        )
    except Exception as error:
        logger.info("Не вдалося відкрити %s: %s", device_id, error)
        return []

    return [(None, info)] if info is not None else []


async def pair_device(address, on_pin=None, device_id=None, on_ask_pin=None):
    """Сполучає пристрій із Windows. Повертає (успіх, повідомлення).

    device_id — ідентифікатор із пошуку Windows (discover_unpaired). З ним
    сполучення йде так само, як у Параметрах Windows, і працює також для
    Classic-навушників, яких не бачить BLE-пошук.

    on_ask_pin(відповідь): пристрій вимагає PIN, указаний в інструкції.
    Його передають викликом відповідь(pin), а None скасовує сполучення.
    """

    from winrt.windows.devices.enumeration import (
        DevicePairingKinds,
        DevicePairingResultStatus,
    )

    devices = await _from_device_id(device_id) if device_id else []

    if not devices:
        devices = await _open_devices(address)

    # Беремо той запис (BLE чи Classic), який Windows може сполучити
    devices.sort(
        key=lambda item: not (
            item[1].pairing.can_pair or item[1].pairing.is_paired
        )
    )

    try:
        if not devices:
            return False, (
                tr("Пристрій не знайдено. Переконайтеся, що він увімкнений "
                "і в режимі сполучення.")
            )

        _device, info = devices[0]
        pairing = info.pairing

        if pairing.is_paired:
            return True, tr(PAIR_MESSAGES["ALREADY_PAIRED"])

        if not pairing.can_pair:
            return False, (
                tr("Windows не може підключити цей пристрій звідси. "
                "Спробуйте через Параметри Windows.")
            )

        show_pin = (
            DevicePairingKinds.DISPLAY_PIN,
            DevicePairingKinds.CONFIRM_PIN_MATCH,
        )

        loop = asyncio.get_running_loop()
        waiting = []
        cancelled = False

        def ask_pin(args):

            # Windows чекає, доки не викличемо complete()
            deferral = args.get_deferral()

            def finish(pin):
                nonlocal cancelled

                # Відповідь уже була, або сполучення закінчилося без неї
                if finish not in waiting:
                    return

                waiting.remove(finish)

                try:
                    if pin:
                        args.accept_with_pin(pin)
                    else:
                        cancelled = True
                    deferral.complete()
                except Exception:
                    logger.exception("Не вдалося передати PIN-код")

            def reply(pin):
                try:
                    loop.call_soon_threadsafe(finish, pin)
                except RuntimeError:
                    # Сполучення вже закінчилося
                    pass

            waiting.append(finish)
            on_ask_pin(reply)

        def on_request(_sender, args):
            # Користувач уже натиснув «Підключити», тож запит підтверджуємо.
            # PIN показуємо, щоб його можна було ввести чи звірити на пристрої.
            try:
                if args.pairing_kind == DevicePairingKinds.PROVIDE_PIN:
                    ask_pin(args)
                    return

                if args.pairing_kind in show_pin and on_pin is not None:
                    on_pin(args.pin)
                args.accept()
            except Exception:
                logger.exception("Помилка під час підтвердження сполучення")

        kinds = (
            DevicePairingKinds.CONFIRM_ONLY
            | DevicePairingKinds.DISPLAY_PIN
            | DevicePairingKinds.CONFIRM_PIN_MATCH
        )

        if on_ask_pin is not None:
            kinds |= DevicePairingKinds.PROVIDE_PIN

        custom = pairing.custom
        token = custom.add_pairing_requested(on_request)

        try:
            result = await custom.pair_async(kinds)
        finally:
            custom.remove_pairing_requested(token)

            # Час минув або програму закривають: PIN уже не потрібен
            for finish in list(waiting):
                finish(None)
                cancelled = False

        status = result.status
        name = status_name(status)
        logger.info("Сполучення %s: %s", address, name)

        ok = status in (
            DevicePairingResultStatus.PAIRED,
            DevicePairingResultStatus.ALREADY_PAIRED,
        )

        if cancelled and not ok:
            name = "PAIRING_CANCELED"

        return ok, tr(PAIR_MESSAGES.get(name, PAIR_MESSAGES["FAILED"]))

    finally:
        _close(devices)


async def unpair_device(address):
    """Видаляє пристрій з Windows («Забути пристрій»). Повертає (успіх, повідомлення)."""

    from winrt.windows.devices.enumeration import DeviceUnpairingResultStatus

    devices = await _open_devices(address, classic_first=True)

    try:
        paired = [info for _device, info in devices if info.pairing.is_paired]

        if not paired:
            return True, tr(UNPAIR_MESSAGES["ALREADY_UNPAIRED"])

        # Пристрій із двома режимами (Classic і BLE) видаляємо в обох
        for info in paired:

            result = await info.pairing.unpair_async()
            name = status_name(result.status)
            logger.info("Видалення %s: %s", address, name)

            if result.status not in (
                DeviceUnpairingResultStatus.UNPAIRED,
                DeviceUnpairingResultStatus.ALREADY_UNPAIRED,
            ):
                return False, tr(
                    UNPAIR_MESSAGES.get(name, UNPAIR_MESSAGES["FAILED"])
                )

        return True, tr(UNPAIR_MESSAGES["UNPAIRED"])

    finally:
        _close(devices)


# Властивості результатів пошуку Windows
AEP_SIGNAL = "System.Devices.Aep.SignalStrength"
AEP_PAIRED = "System.Devices.Aep.IsPaired"
AEP_PRESENT = "System.Devices.Aep.IsPresent"
AEP_CONNECTED = "System.Devices.Aep.IsConnected"
AEP_CLASS_MAJOR = "System.Devices.Aep.Bluetooth.Cod.Major"
AEP_CLASS_MINOR = "System.Devices.Aep.Bluetooth.Cod.Minor"
AEP_APPEARANCE = "System.Devices.Aep.Bluetooth.Le.Appearance"

# Протоколи Bluetooth Classic і Bluetooth LE
CLASSIC_PROTOCOL = "{e0cbf06c-cd8b-4647-bb8a-263b43f0f974}"
LE_PROTOCOL = "{bb7bb05e-5972-42b5-94fc-76eaa7084d49}"


def unbox_bool(value):
    """True/False із «запакованого» значення Windows, None якщо невідомо."""

    if value is None or isinstance(value, bool):
        return value

    try:
        import winrt.system as winrt_system
        return bool(winrt_system.unbox_boolean(value))
    except Exception:
        return None


async def discover_devices(seconds=10.0):
    """Bluetooth-пристрої так, як їх бачать Параметри Windows.

    Повертає і сполучені з Windows пристрої (з позначкою, чи підключені
    вони зараз), і несполучені поблизу, зокрема Classic-навушники
    в режимі сполучення. Список словників
    {"name", "address", "rssi", "paired", "connected", "kind", "device_id"}.
    """

    from winrt.windows.devices.bluetooth import BluetoothDevice, BluetoothLEDevice
    from winrt.windows.devices.enumeration import (
        DeviceInformation,
        DeviceInformationKind,
    )

    from interface.device_icons import kind_from_appearance, kind_from_class
    from bluetooth.windows_device_manager import get_property, unbox_number

    found = {}
    lock = threading.Lock()

    def remember(info):
        try:
            properties = info.properties

            paired = unbox_bool(get_property(properties, AEP_PAIRED)) is True
            connected = unbox_bool(get_property(properties, AEP_CONNECTED)) is True

            # Несполучений і відсутній поблизу: лише старий запис у пам'яті Windows
            if not paired and unbox_bool(get_property(properties, AEP_PRESENT)) is False:
                return

            # Адреса — остання в ідентифікаторі (властивість адреси «запакована»)
            address = address_from_id(info.id)
            if not address:
                return

            rssi = unbox_number(get_property(properties, AEP_SIGNAL))
            if rssi is not None and rssi > 0:
                rssi = None

            def number(key):
                return unbox_number(get_property(properties, key)) or 0

            kind = kind_from_class(
                number(AEP_CLASS_MAJOR), number(AEP_CLASS_MINOR), info.name
            ) or kind_from_appearance(number(AEP_APPEARANCE))

            with lock:
                old = found.get(address)
                found[address] = {
                    "name": info.name or (old or {}).get("name", ""),
                    "address": address,
                    "rssi": rssi if rssi is not None else (old or {}).get("rssi"),
                    "paired": paired or bool((old or {}).get("paired")),
                    "connected": connected or bool((old or {}).get("connected")),
                    "kind": kind or (old or {}).get("kind"),
                    "device_id": info.id,
                }

        except Exception:
            logger.exception("Помилка обробки знайденого пристрою")

    # Офіційні селектори (запускають активний пошук Classic-пристроїв)
    # і загальний, яким користуються Параметри Windows
    selectors = [
        BluetoothDevice.get_device_selector_from_pairing_state(False),
        BluetoothLEDevice.get_device_selector_from_pairing_state(False),
        f'System.Devices.Aep.ProtocolId:="{CLASSIC_PROTOCOL}" '
        f'OR System.Devices.Aep.ProtocolId:="{LE_PROTOCOL}"',
    ]

    watchers = []

    for selector in selectors:

        try:
            watcher = DeviceInformation.create_watcher(
                selector,
                [
                    AEP_SIGNAL, AEP_PAIRED, AEP_PRESENT, AEP_CONNECTED,
                    AEP_CLASS_MAJOR, AEP_CLASS_MINOR, AEP_APPEARANCE,
                ],
                DeviceInformationKind.ASSOCIATION_ENDPOINT,
            )

            # Windows надсилає події лише за наявності всіх трьох обробників
            watcher.add_added(lambda _w, info: remember(info))
            watcher.add_updated(lambda _w, _update: None)
            watcher.add_removed(lambda _w, _update: None)

            watcher.start()
            watchers.append(watcher)

        except Exception as error:
            logger.warning("Спостерігач Windows не запустився: %s", error)

    try:
        await asyncio.sleep(seconds)

    finally:
        for watcher in watchers:
            try:
                watcher.stop()
            except Exception:
                pass

    with lock:
        result = list(found.values())

    logger.info(
        "Пошук Windows: пристроїв %d, із них сполучених %d",
        len(result), sum(1 for item in result if item["paired"])
    )
    return result


# ---------------------------------------------------------------------------
# Повторне підключення сполученого пристрою
# ---------------------------------------------------------------------------

# Аудіослужби Classic-навушників і колонок: їх перезапуск змушує Windows
# підключитися до пристрою (так роблять сторонні програми на кшталт ToothTray)
AUDIO_SERVICES = (
    ("Hands-Free", "0000111e-0000-1000-8000-00805f9b34fb"),
    ("Headset", "00001108-0000-1000-8000-00805f9b34fb"),
    ("Audio Sink", "0000110b-0000-1000-8000-00805f9b34fb"),
)

SERVICE_DISABLE = 0
SERVICE_ENABLE = 1


class _SYSTEMTIME(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint16) for name in (
        "wYear", "wMonth", "wDayOfWeek", "wDay",
        "wHour", "wMinute", "wSecond", "wMilliseconds",
    )]


class _BLUETOOTH_DEVICE_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("Address", ctypes.c_uint64),
        ("ulClassofDevice", ctypes.c_uint32),
        ("fConnected", ctypes.c_int32),
        ("fRemembered", ctypes.c_int32),
        ("fAuthenticated", ctypes.c_int32),
        ("stLastSeen", _SYSTEMTIME),
        ("stLastUsed", _SYSTEMTIME),
        ("szName", ctypes.c_uint16 * 248),   # WCHAR[248]
    ]


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _make_guid(text):
    value = uuid.UUID(text)
    guid = _GUID()
    guid.Data1 = value.time_low
    guid.Data2 = value.time_mid
    guid.Data3 = value.time_hi_version
    guid.Data4[:] = list(value.bytes[8:])
    return guid


def _bthprops():
    library = ctypes.WinDLL("bthprops.cpl")
    library.BluetoothGetDeviceInfo.restype = ctypes.c_uint32
    library.BluetoothSetServiceState.restype = ctypes.c_uint32
    return library


def restart_audio_services(address):
    """Вимикає й одразу вмикає аудіослужби навушників, щоб Windows підключилася.

    Повертає (назви перезапущених служб, код помилки або 0).
    """

    library = _bthprops()

    info = _BLUETOOTH_DEVICE_INFO()
    info.dwSize = ctypes.sizeof(_BLUETOOTH_DEVICE_INFO)
    info.Address = address_to_int(address)

    code = library.BluetoothGetDeviceInfo(None, ctypes.byref(info))
    if code != 0:
        return [], code

    restarted = []

    for name, service in AUDIO_SERVICES:

        guid = _make_guid(service)

        # Служби, якої в пристрою немає, вимкнути не вдасться: пропускаємо
        if library.BluetoothSetServiceState(
            None, ctypes.byref(info), ctypes.byref(guid), SERVICE_DISABLE
        ) != 0:
            continue

        # Службу обов'язково вмикаємо знову (кілька спроб)
        code = 1
        for _attempt in range(5):
            code = library.BluetoothSetServiceState(
                None, ctypes.byref(info), ctypes.byref(guid), SERVICE_ENABLE
            )
            if code == 0:
                break
            time.sleep(0.5)

        if code != 0:
            logger.error("Служба %s для %s не ввімкнулася: %s", name, address, code)
            return restarted, code

        restarted.append(name)

    return restarted, 0


async def _wait_connected(device, seconds):
    from winrt.windows.devices.bluetooth import BluetoothConnectionStatus

    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if device.connection_status == BluetoothConnectionStatus.CONNECTED:
            return True
        await asyncio.sleep(0.5)
    return device.connection_status == BluetoothConnectionStatus.CONNECTED


NOT_CONNECTED_MESSAGE = (
    "Windows не змогла підключитися. Увімкніть пристрій, тримайте його поруч "
    "і спробуйте ще раз."
)


SELF_CONNECT_MESSAGE = (
    "Цей пристрій підключається сам: увімкніть його або натисніть "
    "на ньому кнопку."
)


async def reconnect_device(address):
    """Підключає вже сполучений пристрій. Повертає (успіх, повідомлення)."""

    from winrt.windows.devices.bluetooth import (
        BluetoothCacheMode,
        BluetoothConnectionStatus,
        BluetoothDevice,
        BluetoothLEDevice,
    )

    value = address_to_int(address)

    # Classic: навушники, колонки, геймпади
    classic = None
    try:
        classic = await BluetoothDevice.from_bluetooth_address_async(value)
    except Exception as error:
        logger.info("Classic недоступний для %s: %s", address, error)

    if classic is not None and classic.device_information.pairing.is_paired:
        try:
            if classic.connection_status == BluetoothConnectionStatus.CONNECTED:
                return True, tr("Пристрій уже підключено.")

            restarted, code = await asyncio.to_thread(restart_audio_services, address)
            logger.info("Перепідключення %s: служби %s, код %s", address, restarted, code)

            if code != 0:
                return False, (
                    tr("Windows не дала перезапустити аудіослужби (код {code}). Спробуйте через Параметри Windows.", code=code)
                )

            if not restarted:
                return False, tr(SELF_CONNECT_MESSAGE)

            if await _wait_connected(classic, 15):
                return True, tr("Пристрій підключено.")
            return False, tr(NOT_CONNECTED_MESSAGE)

        finally:
            classic.close()

    if classic is not None:
        classic.close()

    # BLE: мишки, клавіатури, браслети. Запит служб змушує Windows підключитися
    le = None
    try:
        le = await BluetoothLEDevice.from_bluetooth_address_async(value)
    except Exception as error:
        logger.info("BLE недоступний для %s: %s", address, error)

    if le is None or not le.device_information.pairing.is_paired:
        if le is not None:
            le.close()
        return False, tr("Пристрій не сполучений з Windows. Натисніть «Підключити», щоб сполучити.")

    try:
        if le.connection_status == BluetoothConnectionStatus.CONNECTED:
            return True, tr("Пристрій уже підключено.")

        try:
            await le.get_gatt_services_async(BluetoothCacheMode.UNCACHED)
        except Exception as error:
            logger.info("Запит служб BLE %s: %s", address, error)

        if await _wait_connected(le, 10):
            return True, tr("Пристрій підключено.")
        return False, tr(NOT_CONNECTED_MESSAGE)

    finally:
        le.close()


# ---------------------------------------------------------------------------
# «Підключити» у списку: повернути зв'язок або сполучити
# ---------------------------------------------------------------------------

# Скільки шукати несполучений пристрій поруч (секунди)
FIND_SECONDS = 12

# Допоміжний BLE-запис навушників: «Buds(BLE)», «Buds_BLE», «LE-Buds»
_BLE_MARK_RE = re.compile(r"^LE[\s_-]+|[\s_(\[-]+BLE[)\]]*$", re.IGNORECASE)


def base_name(name):
    """Назва без позначки BLE: однакова в обох записів навушників."""
    return _BLE_MARK_RE.sub("", str(name or "").strip()).strip().casefold()


def choose_for_pairing(devices, address, name, kind=None):
    """Який зі знайдених пристроїв (discover_devices) сполучати.

    Повертає (пристрій, None) або (None, повідомлення).
    """

    wanted = base_name(name)
    same = [
        device for device in devices
        if device["address"].upper() == str(address).upper()
        or (wanted and base_name(device["name"]) == wanted)
    ]

    # Звук іде через Classic. Сполучений BLE-запис навушників його не дасть
    is_audio = (
        kind in ("headphones", "speaker")
        or wanted != str(name or "").strip().casefold()
    )

    def is_classic(device):
        return device["device_id"].startswith("Bluetooth#")

    new = [
        device for device in same
        if not device["paired"] and (is_classic(device) or not is_audio)
    ]

    exact = [
        device for device in new
        if device["address"].upper() == str(address).upper()
    ]

    # Classic видно лише в режимі сполучення, тож це точно потрібний запис
    for group in (
        exact,
        [device for device in new if is_classic(device)],
        new,
        # Уже сполучений з іншою адресою: лишається підключити
        [device for device in same if device["paired"]],
    ):
        if len(group) == 1:
            return group[0], None

        if group:
            return None, tr(
                "Поруч є кілька пристроїв із такою назвою. Виберіть потрібний "
                "за допомогою кнопки «Додати»."
            )

    if same:
        return None, tr(PAIR_MESSAGES["NOT_READY_TO_PAIR"])

    return None, tr(
        "Пристрій не знайдено. Переконайтеся, що він увімкнений "
        "і в режимі сполучення."
    )


async def _is_paired(address):

    devices = await _open_devices(address)

    try:
        return any(info.pairing.is_paired for _device, info in devices)
    finally:
        _close(devices)


async def connect_device(
    address, name="", kind=None, on_pin=None, on_search=None, on_found=None,
    on_ask_pin=None
):
    """Підключає пристрій, а несполучений спершу знаходить і сполучає.

    on_search: почався пошук; on_found(адреса, назва): сполучено запис
    з іншою адресою. Повертає (успіх, повідомлення).
    """

    if await _is_paired(address):
        return await reconnect_device(address)

    if on_search is not None:
        on_search()

    device, message = choose_for_pairing(
        await discover_devices(FIND_SECONDS), address, name, kind
    )

    if device is None:
        logger.info("Для %s немає запису, який можна сполучити", address)
        return False, message

    if device["paired"]:
        ok, message = await reconnect_device(device["address"])
    else:
        ok, message = await pair_device(
            device["address"], on_pin, device["device_id"], on_ask_pin
        )

    if (
        ok and on_found is not None
        and device["address"].upper() != str(address).upper()
    ):
        on_found(device["address"], device["name"])

    return ok, message


async def repair_device(address, *args):
    """Видаляє старе сполучення й сполучає пристрій заново."""

    ok, message = await unpair_device(address)

    if not ok:
        return ok, message

    return await connect_device(address, *args)


# ---------------------------------------------------------------------------
# Відключення без видалення з Windows
# ---------------------------------------------------------------------------

# Команда Bluetooth-адаптеру розірвати зв'язок. Права адміністратора не потрібні
IOCTL_BTH_DISCONNECT_DEVICE = 0x41000C
ERROR_DEVICE_NOT_CONNECTED = 1167

# Скільки чекати на відключення і скільки потім стежити, чи пристрій
# не підключився сам (секунди)
DISCONNECT_WAIT_S = 5
RECONNECT_WATCH_S = 3


def _send_disconnect(address):
    """Просить усі Bluetooth-адаптери відключити пристрій. Повертає код помилки або 0."""

    bthprops = ctypes.WinDLL("bthprops.cpl", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    # Без типів 64-бітні дескриптори обрізалися б
    find_first = bthprops.BluetoothFindFirstRadio
    find_first.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.HANDLE)]
    find_first.restype = wintypes.HANDLE

    find_next = bthprops.BluetoothFindNextRadio
    find_next.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HANDLE)]

    bthprops.BluetoothFindRadioClose.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.DeviceIoControl.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]

    # BLUETOOTH_FIND_RADIO_PARAMS: лише власний розмір
    params = wintypes.DWORD(ctypes.sizeof(wintypes.DWORD))
    target = ctypes.c_uint64(address_to_int(address))
    radio = wintypes.HANDLE()

    search = find_first(ctypes.byref(params), ctypes.byref(radio))

    if not search:
        return ctypes.get_last_error() or ERROR_DEVICE_NOT_CONNECTED

    code = ERROR_DEVICE_NOT_CONNECTED

    try:
        while True:

            returned = wintypes.DWORD()

            try:
                sent = kernel32.DeviceIoControl(
                    radio, IOCTL_BTH_DISCONNECT_DEVICE,
                    ctypes.byref(target), ctypes.sizeof(target),
                    None, 0, ctypes.byref(returned), None
                )
                error = 0 if sent else ctypes.get_last_error()

            finally:
                kernel32.CloseHandle(radio)

            if error == 0:
                return 0

            # Пристрій під'єднано до іншого адаптера — це ще не відмова
            if error != ERROR_DEVICE_NOT_CONNECTED:
                code = error

            if not find_next(search, ctypes.byref(radio)):
                return code

    finally:
        bthprops.BluetoothFindRadioClose(search)


async def _is_connected(address):
    """Чи пристрій зараз на зв'язку: як Classic або як BLE."""

    from winrt.windows.devices.bluetooth import BluetoothConnectionStatus

    devices = await _open_devices(address)

    try:
        return any(
            device.connection_status == BluetoothConnectionStatus.CONNECTED
            for device, _info in devices
        )
    finally:
        _close(devices)


async def _wait_status(address, connected, seconds):
    """Чекає, доки пристрій підключиться чи відключиться. False — не дочекалися."""

    deadline = time.monotonic() + seconds

    while True:
        if await _is_connected(address) == connected:
            return True

        if time.monotonic() >= deadline:
            return False

        await asyncio.sleep(0.5)


async def disconnect_device(address):
    """Відключає пристрій, лишаючи його сполученим. Повертає (успіх, повідомлення)."""

    if not await _is_connected(address):
        return True, tr("Пристрій уже відключено.")

    code = await asyncio.to_thread(_send_disconnect, address)
    logger.info("Відключення %s: код %s", address, code)

    if not await _wait_status(address, False, DISCONNECT_WAIT_S if code == 0 else 0):
        return False, tr(
            "Windows не дала відключити цей пристрій. Вимкніть його кнопкою на корпусі."
        )

    # Мишка від руху, а деякі навушники й самі одразу підключаються знову
    if await _wait_status(address, True, RECONNECT_WATCH_S):
        logger.info("%s одразу підключився знову", address)
        return False, tr(
            "Пристрій одразу підключився знову. "
            "Щоб він лишався відключеним, вимкніть його."
        )

    return True, tr("Пристрій відключено.")


# Скільки чекати на список сполучених пристроїв (секунди)
PAIRED_TIMEOUT_S = 20


async def _paired_addresses():

    from winrt.windows.devices.bluetooth import BluetoothDevice, BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation

    addresses = set()

    for device_class in (BluetoothLEDevice, BluetoothDevice):

        selector = device_class.get_device_selector_from_pairing_state(True)
        infos = await DeviceInformation.find_all_async_aqs_filter(selector)

        for info in infos:
            address = address_from_id(info.id)
            if address:
                addresses.add(address)

    return addresses


def get_paired_addresses():
    """Адреси всіх сполучених з Windows пристроїв (AA:BB:...), або None при помилці."""

    try:
        return asyncio.run(
            asyncio.wait_for(_paired_addresses(), PAIRED_TIMEOUT_S)
        )
    except Exception as error:
        logger.warning("Не вдалося отримати сполучені пристрої: %r", error)
        return None


class PairingThread(QThread):
    """Фонова дія з пристроєм.

    «pair» — сполучення, «reconnect» — підключення, «disconnect» — відключення,
    «unpair» — видалення з Windows, «connect» — підключення, а якщо пристрій
    не сполучений, то й сполучення, «repair» — нове сполучення.
    """

    pin_shown = Signal(str)
    # Треба ввести PIN: функція, якій його передати (див. pair_device)
    pin_requested = Signal(object)
    # Для «connect» і «repair»: див. connect_device
    search_started = Signal()
    found = Signal(str, str)
    done = Signal(bool, str)

    def __init__(
        self, action, address, device_id=None, parent=None, name="", kind=None
    ):
        super().__init__(parent)
        self.action = action
        self.address = address
        self.device_id = device_id
        self.name = name
        self.kind = kind

    def run(self):

        try:
            # Сполучення й підключення під час виходу з програми скасовуємо.
            # Аудіослужби при цьому однаково вмикаються назад: перезапуск
            # іде в окремому потоці, і asyncio.run чекає на його завершення
            if self.action == "pair":
                work = pair_device(
                    self.address, self.pin_shown.emit, self.device_id,
                    self.pin_requested.emit
                )
                ok, message = asyncio.run(run_interruptible(self, work))
            elif self.action == "reconnect":
                work = reconnect_device(self.address)
                ok, message = asyncio.run(run_interruptible(self, work))
            elif self.action in ("connect", "repair"):
                action = (
                    connect_device if self.action == "connect" else repair_device
                )
                work = action(
                    self.address, self.name, self.kind, self.pin_shown.emit,
                    self.search_started.emit, self.found.emit,
                    self.pin_requested.emit
                )
                ok, message = asyncio.run(run_interruptible(self, work))
            elif self.action == "disconnect":
                work = disconnect_device(self.address)
                ok, message = asyncio.run(run_interruptible(self, work))
            else:
                ok, message = asyncio.run(unpair_device(self.address))

        except asyncio.CancelledError:
            logger.info("Дію %s для %s скасовано", self.action, self.address)
            return

        except Exception as error:
            logger.exception("Помилка дії %s для %s", self.action, self.address)
            ok, message = False, tr("Помилка Windows: {error}", error=error)

        self.done.emit(ok, message)
