# Заряд геймпадів, що працюють за протоколом Nintendo Switch
# (Switch Pro Controller і сумісні, як-от Manba One V2 «Pro Controller»).
#
# Windows такий заряд не показує: геймпад передає його не стандартним
# способом, а в кожному своєму звіті стану (байт 2, старші 4 біти).
# Тут ми лише читаємо звіти, які геймпад надсилає сам. Якщо він працює
# у простому режимі й таких звітів немає, один раз надсилаємо «порожню»
# команду 0x00: вона нічого не змінює, а геймпад відповідає своїм станом.
#
# Потрібна бібліотека hidapi (python -m pip install hidapi).
# Якщо її немає, модуль просто нічого не знаходить.

import time

try:
    import hid
except ImportError:
    hid = None

NINTENDO_VID = 0x057E

# Pro Controller і Joy-Con: той самий протокол
SWITCH_PIDS = {0x2009, 0x2006, 0x2007}

# Звіти стандартного формату, у яких є заряд
STATE_REPORTS = {0x21, 0x30, 0x31, 0x32, 0x33}

# Рівень заряду (старші 4 біти байта 2, без біта заряджання) -> відсоток
LEVEL_PERCENT = {8: 100, 6: 75, 4: 50, 2: 25, 0: 0}

# Нейтральні дані вібрації: геймпад не вібрує
NEUTRAL_RUMBLE = [0x00, 0x01, 0x40, 0x40, 0x00, 0x01, 0x40, 0x40]

# Скільки чекати на звіт від одного геймпада (секунди)
READ_TIMEOUT = 0.4


def decode_battery(byte2):
    """(відсоток, заряджається) з байта 2 звіту стану."""

    raw = byte2 >> 4
    charging = bool(raw & 0x1)
    percent = LEVEL_PERCENT.get(raw & 0xE)

    return percent, charging


def is_switch_controller_name(name):
    """Чи схожа назва Bluetooth-пристрою на геймпад Nintendo."""

    name = (name or "").lower()

    return "pro controller" in name or "joy-con" in name


def _read_state(device, timeout):
    """Перший звіт стану за відведений час або None."""

    end = time.monotonic() + timeout

    while time.monotonic() < end:
        data = device.read(64, 50)

        if data and data[0] in STATE_REPORTS and len(data) > 2:
            return bytes(data)

    return None


def _request_state(device):
    """«Порожня» команда 0x00: геймпад відповідає звітом стану 0x21."""

    packet = [0x01, 0x00] + NEUTRAL_RUMBLE + [0x00]
    packet += [0x00] * (49 - len(packet))

    try:
        device.write(packet)
    except Exception:
        pass


def read_switch_batteries():
    """Заряд усіх підключених геймпадів Nintendo.

    Повертає список {"product": назва HID, "serial": серійний номер,
    "battery": відсоток, "charging": bool}.
    """

    if hid is None:
        return []

    try:
        entries = hid.enumerate(NINTENDO_VID, 0)
    except Exception:
        return []

    results = []
    seen = set()

    for entry in entries:

        if entry.get("product_id") not in SWITCH_PIDS:
            continue

        path = entry.get("path")

        if not path or path in seen:
            continue

        seen.add(path)

        device = hid.device()

        try:
            device.open_path(path)

            report = _read_state(device, READ_TIMEOUT)

            if report is None:
                _request_state(device)
                report = _read_state(device, READ_TIMEOUT)

            if report is None:
                continue

            percent, charging = decode_battery(report[2])

            if percent is None:
                continue

            results.append({
                "product": entry.get("product_string") or "",
                "serial": entry.get("serial_number") or "",
                "battery": percent,
                "charging": charging,
            })

        except Exception:
            continue

        finally:
            try:
                device.close()
            except Exception:
                pass

    return results
