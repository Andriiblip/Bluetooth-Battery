# Заряд мишей, клавіатур і навушників, підключених через донгл 2,4 ГГц,
# а не через Bluetooth.
#
# Спільного стандарту немає, тому кожна родина приймачів має свій запит.
# Звертаємося лише до приймачів зі списків нижче: на чужому пристрої
# та сама команда могла б означати щось інше. Усі запити тільки читають
# стан, налаштувань пристрою вони не змінюють.
#
# На справжніх мишах перевірено лише приймачі 249A:5C2F (Proove Superfight)
# і 248A:8373 (Proove Taipan). Решту додано за описами протоколів
# з відкритих проєктів:
#   Ajazz        Rockeyxx/aj179-linux, Wachitugo/cheddar, battery-hub/battery-hub
#   Logitech     pwr-Solaar/Solaar, battery-hub/battery-hub
#   Razer        openrazer/openrazer, battery-hub/battery-hub
#   SteelSeries  flozz/rivalcfg, Wachitugo/cheddar
#   ASUS         seerge/g-helper, battery-hub/battery-hub
#   Compx        qu1ncky/BatteryTray, Konzumik/vxe-ctl, Wachitugo/cheddar
#   Glorious     korkje/mxw, Wachitugo/cheddar
#   HyperX       qu1ncky/BatteryTray, Wachitugo/cheddar
#   Клавіатури   openrazer/openrazer, seerge/g-helper, pwr-Solaar/Solaar,
#                qu1ncky/BatteryTray, battery-hub/battery-hub
#   Навушники    Sapd/HeadsetControl, battery-hub/battery-hub
#
# Потрібна бібліотека hidapi (python -m pip install hidapi).
# Якщо її немає, модуль просто нічого не знаходить.

import logging
import time
from dataclasses import dataclass

try:
    import hid
except ImportError:
    hid = None

from interface.device_icons import kind_from_name
from translation.language import tr

logger = logging.getLogger(__name__)

# Скільки чекати на відповідь (секунди); зазвичай вона миттєва
READ_TIMEOUT = 0.6

# Без руху миша засинає, і приймач каже, що її немає. Так само буває, коли
# її вимкнули. Стільки часу вважаємо, що вона просто спить.
SLEEP_GRACE_S = 10 * 60

# Навушники так не засинають: якщо їх немає, то вимкнено. Чекаємо недовго,
# лише щоб одна пропущена відповідь не прибрала їх зі списку.
HEADPHONES_GRACE_S = 60

# Стільки часу пристрій має мовчати, щоб показати, що він спить: одна пропущена
# відповідь між опитуваннями не повинна блимнути позначкою
ASLEEP_AFTER_S = 45

# Після перемикання на Bluetooth приймач ще якийсь час каже, що миша
# на зв'язку. Впізнаємо її за зарядом: два способи виміряти його
# розходяться не більше ніж на стільки відсотків.
SAME_BATTERY_MARGIN = 3

# Як ці миші звуться на Bluetooth: (приймач, кінець назви з приймача) -> назва.
# Лише перевірені на справжніх мишах: приймач може називати мишу інакше
BLUETOOTH_NAMES = {
    ((0x249A, 0x5C2F), "T300"): "PG Superfight",
    ((0x248A, 0x8373), "PG Taipan"): "PG Taipan",
}

# Приймачі, помилку яких уже записано в журнал: опитуємо часто,
# повтори не потрібні
_logged_errors = set()

# Незнайомі USB-пристрої, номери яких уже записано в журнал
_logged_unknown = set()

# Так позначає USB бібліотека hidapi; Bluetooth-пристрої має під іншим номером
HID_BUS_USB = 1

# Канали миші, клавіатури й мультимедійних кнопок (вони є і в навушників)
INPUT_CHANNELS = {(0x0001, 0x0002), (0x0001, 0x0006), (0x000C, 0x0001)}

# (приймач, місце пристрою на ньому) -> коли він востаннє був на зв'язку
_last_awake = {}

# Те саме -> останній відомий заряд: сонний пристрій його не повідомляє
_last_battery = {}


@dataclass
class DongleState:
    """Відповідь приймача про один пристрій."""

    model: str
    battery: int | None
    charging: bool | None
    awake: bool

    # Місце на приймачі, до якого можна під'єднати кілька пристроїв
    slot: int = 0

    # Тип, якщо на приймачі бувають різні; інакше його каже список приймачів
    kind: str | None = None


def _asleep(model):
    return DongleState(model, None, None, False)


# =====================================
# Обмін звітами
# =====================================

def _ask(device, request, parse, timeout=READ_TIMEOUT):
    """Надсилає запит і чекає на відповідь, яку впізнає parse.

    Приймач надсилає й інші звіти, їх пропускаємо. None — не відповів."""

    if device.write(request) < 0:
        return None

    end = time.monotonic() + timeout

    while time.monotonic() < end:

        answer = parse(device.read(64, 50) or [])

        if answer is not None:
            return answer

    return None


def _ask_feature(device, request, parse, tries=6, wait=0.05):
    """Те саме для приймачів, у яких відповідь треба забирати самому."""

    if device.send_feature_report(request) < 0:
        return None

    for _ in range(tries):
        time.sleep(wait)

        answer = parse(device.get_feature_report(request[0], len(request)) or [])

        if answer is not None:
            return answer

    return None


def _padded(start, size):
    return list(start) + [0x00] * (size - len(start))


def _level(value):
    """Заряд або None. Нуль теж не заряд: розряджена миша вимкнена."""

    return value if 1 <= value <= 100 else None


# =====================================
# Ajazz і споріднені: приймач 249A:5C2F
# =====================================

REPORT_SIZE = 32
STATUS_COMMAND = 0x10


def parse_status(data):
    """DongleState або None, якщо це не відповідь на запит стану."""

    if len(data) < REPORT_SIZE or data[0] != STATUS_COMMAND or data[1] != 0:
        return None

    if sum(data[4:31]) & 0xFF != data[31] or data[13] > 100:
        return None

    model = "".join(
        chr(code) for code in data[4:8] if chr(code).isascii() and chr(code).isalnum()
    )

    return DongleState(
        tr("Миша {model}", model=model).strip(),
        data[13], bool(data[12]), bool(data[14])
    )


def _read_ajazz(device, entry, _name):
    # Перший байт — номер звіту: у приймача він нульовий
    return _ask(
        device, _padded([0x00, STATUS_COMMAND], REPORT_SIZE + 1), parse_status
    )


# Приймач 248A:5B2F (Ajazz AJ159, AJ179P, Delux M800 Pro)

_ajazz_sequence = 0


def parse_ajazz_telink(data):
    """(заряд, чи заряджається) або None, якщо відповідь ще не готова."""

    if len(data) < 20 or data[0] != 0x0C or data[2] != 0x20 or data[6] == 0:
        return None

    level = _level(data[18])

    return level and (level, data[19] in (1, 2))


def _read_ajazz_telink(device, entry, name):
    global _ajazz_sequence

    # Приймач відповідає, лише коли номер запиту відрізняється від минулого
    _ajazz_sequence = _ajazz_sequence % 255 + 1

    answer = _ask_feature(
        device, _padded([0x0C, 0x01, 0x20, 0x00, _ajazz_sequence], 33),
        parse_ajazz_telink
    )

    return DongleState(name, *answer, True) if answer else _asleep(name)


# Приймач 3151:402D (Ajazz AJ159 Pro, AJ179 Pro, Attack Shark R3)

def parse_ajazz_sonix(data):
    """Заряд або None. Про заряджання цей приймач не повідомляє."""

    if len(data) < 8 or data[1] != 0 or data[2] != 0:
        return None

    return _level(data[3])


def _read_ajazz_sonix(device, entry, name):

    level = _ask_feature(device, _padded([0x00, 0xF7], 65), parse_ajazz_sonix)

    return DongleState(name, level, None, True) if level else _asleep(name)


# =====================================
# Proove Gaming Taipan: приймач 248A:8373
# =====================================

TAIPAN_REPORT = 0x05
TAIPAN_BATTERY = 0x48

# Приймач повідомляє не відсотки, а число: 750 — порожня, 987 — повна.
# Такі самі межі в програмі виробника.
TAIPAN_EMPTY = 750
TAIPAN_FULL = 987


def _taipan_checksum(data):
    return sum(data) & 0xFF ^ 0x66


def taipan_request(command):
    body = [0xFA, command, 0x00, 0x00, 0x00, 0x00]

    return _padded([TAIPAN_REPORT, _taipan_checksum(body)] + body, 33)


def parse_taipan(data):
    """(заряд, чи під'єднано кабель) або None, якщо це не відповідь про заряд.

    Заряд None — приймач є, а миші на зв'язку немає.
    """

    if len(data) < 8 or data[0] != TAIPAN_REPORT or data[2] != 0xFA:
        return None

    if data[3] != TAIPAN_BATTERY or data[1] != _taipan_checksum(data[2:8]):
        return None

    raw = data[4] | data[5] << 8

    if not raw:
        return None, False

    level = round((raw - TAIPAN_EMPTY) * 100 / (TAIPAN_FULL - TAIPAN_EMPTY))

    # Миша відповідає, тож зовсім порожньою бути не може
    return min(max(level, 1), 100), bool(data[6])


def _read_taipan(device, entry, name):

    answer = _ask(device, taipan_request(TAIPAN_BATTERY), parse_taipan)

    if answer is None or answer[0] is None:
        return _asleep(name)

    return DongleState(name, *answer, True)


# =====================================
# Compx: спільні приймачі багатьох марок
# =====================================

COMPX_LINK = 0x03
COMPX_BATTERY = 0x04


def compx_request(command):
    request = _padded([0x08, command], 16)

    # Сума всіх байтів має дорівнювати 0x55
    return request + [(0x55 - sum(request)) & 0xFF]


def parse_compx(data, command):
    """Дані відповіді на цю команду або None."""

    if len(data) < 17 or data[0] != 0x08 or data[1] != command or data[2] != 0:
        return None

    if sum(data[:17]) & 0xFF != 0x55 or data[5] < 1:
        return None

    return data[6:16]


def _read_compx(device, entry, name):

    link = _ask(
        device, compx_request(COMPX_LINK), lambda data: parse_compx(data, COMPX_LINK)
    )

    # Деякі приймачі й без миші повторюють її останній заряд
    if link is not None and not link[0]:
        return _asleep(name)

    answer = _ask(
        device, compx_request(COMPX_BATTERY),
        lambda data: parse_compx(data, COMPX_BATTERY)
    )

    if answer is None or _level(answer[0]) is None:
        return _asleep(name)

    return DongleState(name, answer[0], bool(answer[1]), True)


# =====================================
# Logitech (HID++ 2.0)
# =====================================

HIDPP_LONG = 0x11
HIDPP_SOFTWARE = 0x0B

HIDPP_NAME = 0x0005
HIDPP_KINDS = {0: "keyboard", 3: "mouse", 5: "mouse"}    # 5 — трекбол

# Не мовчить лише зайняте місце, тож порожні перевіряємо рідко
LOGITECH_SLOTS = range(1, 7)
LOGITECH_RECHECK_S = 2 * 60
LOGITECH_TIMEOUT = 0.35

VOLTAGE_CURVE = (
    (4190, 100), (4060, 90), (3980, 80), (3920, 70), (3870, 60), (3830, 50),
    (3790, 40), (3760, 30), (3730, 20), (3690, 10), (3500, 0),
)

# (приймач, місце) -> (номер функції, запит, розбір, назва, тип)
_logitech_devices = {}

# (приймач, місце) -> коли перевірити його знову
_logitech_recheck = {}


def parse_hidpp(data, slot, index, function):
    """Дані відповіді, [] — відмова, None — це відповідь не нам.

    Тим самим каналом користується G HUB, тому звіряємо все."""

    call = [index, function << 4 | HIDPP_SOFTWARE]

    if len(data) < 7 or data[0] != HIDPP_LONG or data[1] != slot:
        return None

    if data[2] in (0xFF, 0x8F) and data[3:5] == call:
        return []

    return data[4:] if data[2:4] == call else None


def level_from_voltage(millivolts, curve=VOLTAGE_CURVE):

    if millivolts >= curve[0][0]:
        return 100

    for (high, more), (low, less) in zip(curve, curve[1:]):
        if millivolts >= low:
            return round(less + (millivolts - low) * (more - less) / (high - low))

    return 0


def parse_logitech_unified(data):

    level = data[0]

    if not level:
        # Деякі пристрої знають лише рівень: повний, добрий, низький, критичний
        level = next(
            (value for bit, value in ((8, 100), (4, 50), (2, 20), (1, 5))
             if data[1] & bit), 0
        )

    return (100 if data[2] == 3 else level), data[2] in (1, 2, 3)


def parse_logitech_status(data):
    return (100 if data[2] == 3 else data[0]), data[2] in (1, 2, 3, 4)


def parse_logitech_voltage(data):
    return level_from_voltage(data[0] << 8 | data[1]), bool(data[2] & 0x80)


# Номер можливості, її запит заряду, розбір відповіді
LOGITECH_BATTERIES = (
    (0x1004, 1, parse_logitech_unified),
    (0x1000, 0, parse_logitech_status),
    (0x1001, 0, parse_logitech_voltage),
)


def _hidpp(device, slot, index, function, *params):
    return _ask(
        device,
        _padded([HIDPP_LONG, slot, index, function << 4 | HIDPP_SOFTWARE, *params], 20),
        lambda data: parse_hidpp(data, slot, index, function),
        LOGITECH_TIMEOUT
    )


def _hidpp_feature(device, slot, feature):
    """Місце можливості в таблиці пристрою, 0 — її немає, None — мовчить."""

    answer = _hidpp(device, slot, 0, 0, feature >> 8, feature & 0xFF)

    return answer if answer is None else (answer or [0])[0]


def _find_logitech_device(device, slot):
    """(номер, запит, розбір, назва, тип) або None, якщо тут порожньо."""

    index = _hidpp_feature(device, slot, HIDPP_NAME)

    if not index:
        return None

    kind = _hidpp(device, slot, index, 2)
    length = _hidpp(device, slot, index, 0)

    # Пульти, цифрові блоки тощо не показуємо
    if not kind or kind[0] not in HIDPP_KINDS or not length:
        return None

    name = ""

    while len(name) < length[0]:
        part = _hidpp(device, slot, index, 1, len(name))

        if not part:
            return None

        name += "".join(map(chr, part[:length[0] - len(name)]))

    name = name.replace("\0", "").strip()

    if not name.startswith("Logitech"):
        name = f"Logitech {name}"

    for feature, function, parse in LOGITECH_BATTERIES:
        index = _hidpp_feature(device, slot, feature)

        if index:
            return index, function, parse, name, HIDPP_KINDS[kind[0]]

    return None


def _read_logitech(device, entry, _name):

    states = []

    for slot in LOGITECH_SLOTS:

        key = (entry["path"], slot)
        now = time.monotonic()

        if key not in _logitech_devices:

            if now < _logitech_recheck.get(key, now):
                continue

            found = _find_logitech_device(device, slot)

            if found is None:
                _logitech_recheck[key] = now + LOGITECH_RECHECK_S
                continue

            _logitech_devices[key] = found

        index, function, parse, name, kind = _logitech_devices[key]
        answer = _hidpp(device, slot, index, function)

        if answer:
            level, charging = parse(answer)
            state = DongleState(name, _level(level), charging, True)
        else:
            state = _asleep(name)

            # Відмова: на цьому місці вже інший пристрій
            if answer is not None:
                del _logitech_devices[key]

        state.slot = slot
        state.kind = kind
        states.append(state)

    return states


# =====================================
# Razer
# =====================================

RAZER_SIZE = 90
RAZER_BATTERY = 0x80
RAZER_CHARGING = 0x84
RAZER_OK = 0x02
RAZER_NO_DEVICE = 0x04

# Решта моделей має номер 0x1F
RAZER_TRANSACTIONS = {
    0x0025: 0xFF, 0x0045: 0xFF, 0x007B: 0xFF, 0x0083: 0xFF,
    0x005A: 0x3F, 0x0072: 0x3F, 0x007D: 0x3F,

    # Клавіатури
    0x025C: 0x9F, 0x0271: 0x9F, 0x0290: 0x9F, 0x0296: 0x9F,
    0x02BA: 0x9F, 0x02D2: 0x9F, 0x02D5: 0x9F,
}


def razer_request(transaction, command):

    report = [0x00] * RAZER_SIZE
    report[1] = transaction
    report[5:8] = 0x02, 0x07, command

    for value in report[2:88]:
        report[88] ^= value

    # Попереду — номер звіту
    return [0x00] + report


def parse_razer(data, command):
    """Значення 0–255, -1 — пристрою немає, None — ще не готово."""

    report = data[1:]

    if len(report) < RAZER_SIZE or report[6] != 0x07 or report[7] != command:
        return None

    if report[0] == RAZER_NO_DEVICE:
        return -1

    return report[9] if report[0] == RAZER_OK else None


def _read_razer(device, entry, name):

    transaction = RAZER_TRANSACTIONS.get(entry["product_id"], 0x1F)

    def ask(command):
        return _ask_feature(
            device, razer_request(transaction, command),
            lambda data: parse_razer(data, command), tries=10, wait=0.04
        )

    level = ask(RAZER_BATTERY)

    if level is None:
        return None

    if level <= 0:
        return _asleep(name)

    charging = ask(RAZER_CHARGING)

    return DongleState(
        name, max(1, round(level * 100 / 255)),
        None if charging in (None, -1) else bool(charging), True
    )


# =====================================
# SteelSeries
# =====================================

STEELSERIES_RIVAL = (0x1830, 0x1872, 0x1726)


def parse_steelseries(data):
    """Aerox, Prime і Apex: заряд кроками по 5%, старший біт — заряджання."""

    if len(data) < 2 or data[0] != 0xD2:
        return None

    level = _level(((data[1] & 0x7F) - 1) * 5)

    return level and (level, bool(data[1] & 0x80))


def parse_steelseries_rival(data):

    # Одні моделі повторюють команду на початку відповіді, інші ні
    if data[:1] == [0xAA]:
        data = data[1:]

    if len(data) < 3 or data[2] > 1:
        return None

    level = _level(data[0])

    return level and (level, bool(data[2]))


def _read_steelseries(device, entry, name):

    if entry["product_id"] in STEELSERIES_RIVAL:
        command, parse = [0x00, 0xAA, 0x01], parse_steelseries_rival
    else:
        command, parse = [0x00, 0xD2], parse_steelseries

    answer = _ask(device, _padded(command, 65), parse)

    return DongleState(name, *answer, True) if answer else _asleep(name)


# =====================================
# ASUS ROG, TUF, ProArt
# =====================================

# Спільні приймачі: миша на них відповідає під номером звіту 3
ASUS_SHARED = (0x1ACE, 0x1AD0)

# Ці моделі повідомляють заряд чвертями
ASUS_QUARTERS = (0x18E5, 0x1949)


def parse_asus(data, report=0):
    """(число заряду, чи заряджається), () — спить, None — інший звіт."""

    if report:
        if data[:1] != [report]:
            return None

        data = data[1:]

    if data[:2] == [0xFF, 0xAA]:
        return ()

    if len(data) < 10 or data[:2] != [0x12, 0x07]:
        return None

    return data[4], bool(data[9])


def _read_asus(device, entry, name):

    product = entry["product_id"]
    report = 3 if product in ASUS_SHARED else 0

    answer = _ask(
        device, _padded([report, 0x12, 0x07], 64 if report else 65),
        lambda data: parse_asus(data, report)
    )

    if not answer:
        return _asleep(name)

    level = _level(answer[0] * (25 if product in ASUS_QUARTERS else 1))

    return DongleState(name, level, answer[1], True) if level else _asleep(name)


# Клавіатури ASUS ROG. На спільному приймачі, де є й миша, клавіатура
# відповідає під номером звіту 2.

# У Falchion заряд стоїть в іншому місці відповіді
ASUS_FALCHION = (0x193E, 0x1B04)

# Місце клавіатури на спільному приймачі: миша має нульове
ASUS_KEYBOARD_SLOT = 2


def parse_asus_keyboard(data, report=0, position=5):
    """(заряд, чи заряджається), () — спить, None — інший звіт."""

    if report:
        if data[:1] != [report]:
            return None

        data = data[1:]

    if data[:2] == [0xFF, 0xAA] or data[:1] == [0x12] and data[5:7] == [0xFF, 0xAA]:
        return ()

    if len(data) <= max(position, 8) or data[:2] != [0x12, 0x01]:
        return None

    level = _level(data[position])

    return level and (level, data[8] == 1)


def _read_asus_keyboard(device, entry, name):

    product = entry["product_id"]
    shared = product in ASUS_SHARED
    report = 2 if shared else 0

    answer = _ask(
        device, _padded([report, 0x12, 0x01], 64 if shared else 65),
        lambda data: parse_asus_keyboard(
            data, report, 10 if product in ASUS_FALCHION else 5
        )
    )

    state = DongleState(name, *answer, True) if answer else _asleep(name)
    state.slot = ASUS_KEYBOARD_SLOT if shared else 0

    return state


# =====================================
# Glorious і HyperX
# =====================================

def parse_glorious(data):
    """(заряд, чи заряджається), () — спить, None — ще не готово."""

    if len(data) < 9 or data[6] != 0x83:
        return None

    if data[1] == 0xA4:
        return ()

    level = _level(data[8])

    return (level, bool(data[7])) if data[1] == 0xA1 and level else None


def _read_glorious(device, entry, name):

    answer = _ask_feature(
        device, _padded([0x00, 0x00, 0x00, 0x02, 0x02, 0x00, 0x83], 65),
        parse_glorious, wait=0.08
    )

    return DongleState(name, *answer, True) if answer else _asleep(name)


def parse_hyperx(data):

    if len(data) < 6 or data[0] != 0x51:
        return None

    # 02 EC — так приймач каже, що миша спить
    if data[3:5] == [0x02, 0xEC] or not _level(data[4]):
        return ()

    return data[4], data[5] in (1, 2)


def _read_hyperx(device, entry, name):

    answer = _ask(device, _padded([0x00, 0x51], 65), parse_hyperx)

    return DongleState(name, *answer, True) if answer else _asleep(name)


# =====================================
# Навушники
# =====================================
#
# Функції розбору повертають (заряд, чи заряджається), () — навушники
# вимкнено, None — це інший звіт. Заряд None — на зв'язку, але заряду
# зараз не дізнатися.

def _scaled(value, low, high):
    """Поділки приймача у відсотках. Нижня — ще не нуль: вони працюють."""

    return min(100, max(1, round((value - low) * 100 / (high - low))))


def _headset(request, parse):
    """Читання навушників, яким вистачає одного запиту."""

    def read(device, entry, name):

        answer = _ask(device, request, parse)

        return DongleState(name, *answer, True) if answer else _asleep(name)

    return read


def _percent(level, charging):
    return (level, charging) if _level(level) else ()


# SteelSeries

def parse_arctis_1(data):

    if len(data) < 4 or data[:2] != [0x06, 0x12]:
        return None

    return () if data[2] == 1 else _percent(data[3], None)


def parse_arctis_7(data):

    if len(data) < 3 or data[:2] != [0x06, 0x18]:
        return None

    return _percent(data[2], None)


def _read_arctis_7(device, entry, name):

    # Вимкнені навушники приймач пам'ятає, тому спершу питаємо про зв'язок
    if entry["product_id"] == 0x12AD:

        link = _ask(
            device, [0x06, 0x14],
            lambda data: data[2] if data[:2] == [0x06, 0x14] and len(data) > 2 else None
        )

        if link is not None and link != 3:
            return _asleep(name)

    return _headset([0x06, 0x18], parse_arctis_7)(device, entry, name)


def parse_arctis_7_plus(data):

    if len(data) < 4 or data[0] != 0xB0:
        return None

    return () if data[1] in (1, 2) else (_scaled(data[2], 0, 4), data[3] == 1)


def parse_arctis_9(data):

    if len(data) < 5:
        return None

    if data[0] in (0x55, 0x03) or data[0] == 0xAA and (data[1] != 1 or data[4] == 0xFF):
        return ()

    return (_scaled(data[3], 0x64, 0x9A), data[4] == 1) if data[0] == 0xAA else None


def parse_nova_5(data):

    if len(data) < 5 or data[0] != 0xB0:
        return None

    return _percent(data[3], data[4] == 1) if data[1] == 3 else ()


def parse_nova_7(data, quarters=False):

    if len(data) < 4 or data[0] != 0xB0:
        return None

    if data[1] in (1, 2) or not data[3]:
        return ()

    charging = data[3] in (1, 2)

    return (_scaled(data[2], 0, 4), charging) if quarters else _percent(data[2], charging)


def parse_nova_pro(data):

    if len(data) < 16 or data[:2] != [0x06, 0xB0] or data[6] > 8:
        return None

    if not data[6] and not data[15]:
        return None

    return () if data[15] == 1 else (_scaled(data[6], 0, 8), data[15] == 2)


# HyperX

FLIGHT_CURVE = ((3975, 100), (3900, 80), (3800, 50), (3700, 25), (3648, 8), (3300, 0))
FLIGHT_CHARGING_MV = 0x100B


def parse_cloud_flight(data):

    if len(data) not in (15, 20):
        return None

    millivolts = data[3] << 8 | data[4]

    if millivolts < 3000:
        return None

    # Від кабелю напруга зростає, і заряду за нею не видно
    if millivolts > FLIGHT_CHARGING_MV:
        return None, True

    return max(1, level_from_voltage(millivolts, FLIGHT_CURVE)), False


def _read_cloud_alpha(device, entry, name):

    def ask(command):
        return _ask(
            device, [0x21, 0xBB, command],
            lambda data: data[3]
            if data[:3] == [0x21, 0xBB, command] and len(data) > 3 else None
        )

    link = ask(0x03)

    if link is None or link == 1:
        return _asleep(name)

    charging = ask(0x0C) == 1
    level = _level(ask(0x0B) or 0)

    # Під час заряджання заряду може й не бути
    return DongleState(name, level, charging, True) if level or charging else _asleep(name)


def _read_cloud_2(device, entry, name):

    def ask(command, position):
        return _ask(
            device, [0x06, 0xFF, 0xBB, command],
            lambda data: data[position]
            if data[:4] == [0x06, 0xFF, 0xBB, command] and len(data) > 7 else None
        )

    level = _level(ask(0x02, 7) or 0)

    return DongleState(name, level, ask(0x03, 4) == 1, True) if level else _asleep(name)


def _read_cloud_3s(device, entry, name):

    def ask(command):
        return _ask(
            device, [0x0C, 0x02, 0x03, 0x01, 0x00, command],
            lambda data: data[6]
            if data[:1] == [0x0C] and len(data) > 6 and data[5] == command else None
        )

    level = _level(ask(0x06) or 0)

    if not level:
        return _asleep(name)

    # 1 — заряджається, 2 — вже повні, інше — невідомо
    return DongleState(name, level, {1: True, 2: False}.get(ask(0x48)), True)


# Corsair

def parse_corsair_void(data):

    if len(data) < 5 or data[0] != 0x64:
        return None

    # Старший біт — положення мікрофона
    return _percent(data[2] & 0x7F, data[4] in (4, 5)) if data[4] else ()


def parse_corsair_virtuoso(data):
    """Заряд у десятих частках відсотка."""

    if len(data) < 6 or data[0] != 0x01 or data[2] != 0x02:
        return None

    if data[3] == 0x05:
        return ()

    level = data[4] | data[5] << 8

    if data[1] != 1 or data[3] or not 10 <= level <= 1000:
        return None

    return round(level / 10), None


# Logitech: у відповіді напруга, а крива в кожної моделі своя

G533_CURVE = ((4200, 100), (3850, 50), (3790, 30), (3750, 20), (3680, 5), (3330, 0))
G535_CURVE = ((4175, 100), (3817, 50), (3766, 30), (3730, 20), (3664, 5), (3310, 0))
G933_CURVE = (
    (4100, 100), (3950, 80), (3850, 60), (3750, 40), (3650, 20), (3500, 10),
    (3300, 5), (3150, 0),
)
G733_CURVES = {
    0x0AB5: (
        (4175, 100), (4086, 90), (4001, 80), (3944, 70), (3875, 60), (3818, 50),
        (3783, 40), (3759, 30), (3725, 20), (3675, 10), (3630, 5), (3341, 0),
    ),
    0x0AFE: (
        (3871, 100), (3836, 90), (3814, 80), (3797, 70), (3783, 60), (3768, 50),
        (3745, 40), (3725, 30), (3688, 20), (3678, 10), (3626, 5), (3460, 0),
    ),
}
PRO_X_CURVE = (
    (4102, 100), (3993, 90), (3916, 80), (3838, 70), (3789, 60), (3759, 50),
    (3736, 40), (3707, 30), (3661, 20), (3549, 10), (3427, 5), (3293, 0),
)


def parse_logitech_headset(data, command, curve):

    if len(data) < 7 or data[0] != HIDPP_LONG:
        return None

    if data[2] == 0xFF and data[3:5] == command:
        return ()

    if data[2:4] != command:
        return None

    millivolts = data[4] << 8 | data[5]

    # Такої низької напруги не буває: навушники вимкнено
    if millivolts < curve[-1][0]:
        return ()

    return max(1, level_from_voltage(millivolts, curve)), data[6] == 3


def _logitech_headset(command, curve):
    return _headset(
        _padded([HIDPP_LONG, 0xFF, *command], 20),
        lambda data: parse_logitech_headset(data, command, curve)
    )


# =====================================
# Відомі приймачі
# =====================================

LOGITECH_CHANNELS = ((0xFF00, 0x0002), (0xFF43, 0x0202), (0xFF43, 0x0302))


def _on_page(*pages):
    return lambda entry: entry.get("usage_page") in pages


def _asus_channel(interface):
    return lambda entry: (
        entry.get("usage_page") == 0xFF01
        and entry.get("interface_number") == interface
    )


def _compx_channel(entry):
    return (entry.get("usage_page"), entry.get("usage")) == (0xFF02, 0x0002)


def _channel(page, usage, interface=None):
    return lambda entry: (
        (entry.get("usage_page"), entry.get("usage")) == (page, usage)
        and interface in (None, entry.get("interface_number"))
    )


def _on_interface(interface):
    return lambda entry: entry.get("interface_number") == interface


# (VID, PID) -> (як читати, до якої частини приймача звертатися, назва)
MICE = {
    (0x249A, 0x5C2F): (
        _read_ajazz, lambda entry: entry.get("interface_number") == 2, ""
    ),
    (0x248A, 0x5B2F): (
        _read_ajazz_telink,
        lambda entry: entry.get("usage_page", 0) >= 0xFF00, "Ajazz"
    ),
    (0x3151, 0x402D): (
        _read_ajazz_sonix,
        lambda entry: (entry.get("usage_page"), entry.get("usage")) == (0xFFFF, 2),
        "Ajazz"
    ),
    (0x248A, 0x8373): (
        _read_taipan, _channel(0x0001, 0x0000, 0), "PG Taipan"
    ),
    (0x03F0, 0x028E): (
        _read_hyperx, _on_page(0xFF00), "HyperX Pulsefire Haste Wireless"
    ),
}

for _product in (
    0xC52B, 0xC532,                                     # Unifying
    0xC548,                                             # Bolt
    0xC539, 0xC53A, 0xC53D, 0xC53F, 0xC541, 0xC543,     # Lightspeed
    0xC545, 0xC547, 0xC54D, 0xC54F,
):
    MICE[0x046D, _product] = (
        _read_logitech,
        lambda entry: (entry.get("usage_page"), entry.get("usage"))
        in LOGITECH_CHANNELS,
        "Logitech"
    )

for _product, _name in {
    0x0025: "Mamba 2012",
    0x0045: "Mamba",
    0x005A: "Lancehead",
    0x0062: "Atheris",
    0x006F: "Lancehead Wireless",
    0x0072: "Mamba Wireless",
    0x0077: "Pro Click",
    0x007B: "Viper Ultimate",
    0x007D: "DeathAdder V2 Pro",
    0x0083: "Basilisk X HyperSpeed",
    0x0088: "Basilisk Ultimate",
    0x0090: "Naga Pro",
    0x0094: "Orochi V2",
    0x009A: "Pro Click Mini",
    0x009C: "DeathAdder V2 X HyperSpeed",
    0x009F: "Viper Mini SE",
    0x00A6: "Viper V2 Pro",
    0x00A8: "Naga V2 Pro",
    0x00AB: "Basilisk V3 Pro",
    0x00B0: "Cobra Pro",
    0x00B3: "HyperPolling",
    0x00B4: "Naga V2 HyperSpeed",
    0x00B7: "DeathAdder V3 Pro",
    0x00B8: "Viper V3 HyperSpeed",
    0x00B9: "Basilisk V3 X HyperSpeed",
    0x00BF: "DeathAdder V4 Pro",
    0x00C1: "Viper V3 Pro",
    0x00C3: "DeathAdder V3 Pro",
    0x00C5: "DeathAdder V3 HyperSpeed",
    0x00C8: "Pro Click V2 Vertical",
    0x00CD: "Basilisk V3 Pro 35K",
    0x00D1: "Pro Click V2",
    0x00D4: "Basilisk Mobile",
    0x00D7: "Basilisk V3 Pro 35K",
    0x00DB: "Cobra HyperSpeed",
    0x00DF: "Viper V3 Pro SE",
    0x00E0: "Orochi V2",
    0x00E6: "Viper V4 Pro",
}.items():
    # Яка саме частина відповідає, залежить від моделі; зазвичай це миша
    MICE[0x1532, _product] = (
        _read_razer,
        lambda entry: (entry.get("usage_page"), entry.get("usage")) == (0x01, 0x02),
        f"Razer {_name}"
    )

for _product, _name in {
    0x1838: "Aerox 3",
    0x1878: "Aerox 3",
    0x1852: "Aerox 5",
    0x185C: "Aerox 5",
    0x1860: "Aerox 5",
    0x1858: "Aerox 9",
    0x1874: "Aerox 9",
    0x1840: "Prime",
    0x1848: "Prime Mini",
    0x1830: "Rival 3",
    0x1872: "Rival 3 Gen 2",
    0x1726: "Rival 650",
}.items():
    MICE[0x1038, _product] = (
        _read_steelseries, _on_page(0xFFC0), f"SteelSeries {_name}"
    )

for _product, (_name, _interface) in {
    0x1ACE: ("ROG", 2),
    0x1AD0: ("ROG Harpe II Ace", 2),
    0x18E5: ("ROG Chakram", 0),
    0x1A1A: ("ROG Chakram X", 0),
    0x197F: ("ROG Gladius III", 0),
    0x1A72: ("ROG Gladius III AimPoint", 0),
    0x1B0C: ("ROG Gladius III AimPoint", 0),
    0x1A94: ("ROG Harpe Ace", 0),
    0x1A68: ("ROG Keris AimPoint", 0),
    0x1979: ("ROG Spatha X", 0),
    0x1949: ("ROG Strix Impact II", 0),
    0x19F4: ("TUF Gaming M4", 0),
    0x1A24: ("MD200", 2),
    0x1CD3: ("ProArt MD301", 3),
}.items():
    MICE[0x0B05, _product] = (
        _read_asus, _asus_channel(_interface), f"ASUS {_name}"
    )

for _product, _name in {
    0x2022: "Model O",
    0x2023: "Model D",
    0x2024: "Model O-",
    0x2025: "Model D-",
}.items():
    MICE[0x258A, _product] = (
        _read_glorious, _on_page(0xFFFF, 0xFFA0), f"Glorious {_name}"
    )

for _ids, _name in {
    (0x3554, 0xF58A): "VXE R1 Pro",
    (0x3554, 0xF58E): "VXE R1 SE",
    (0x373B, 0x1085): "VXE R1 SE",
    (0x373B, 0x1040): "VXE MAD R",
    (0x373B, 0x104D): "VXE MAD R",
    (0x373B, 0x101A): "ATK",
    (0x373B, 0x101B): "ATK",
    (0x373B, 0x10C9): "ATK",
    (0x373B, 0x11D9): "ATK",
    (0x373B, 0x11FE): "ATK A9 Ultra Max 2.0",
    (0x373B, 0x1278): "ATK",
    (0x3554, 0xF505): "VGN Dragonfly",
    (0x3554, 0xFB49): "VGN Dragonfly F2 Ultra+",
    (0x3554, 0xFB56): "VGN Dragonfly F2",
    (0x3554, 0xF50D): "LAMZU Atlantis",
    (0x3554, 0xF510): "LAMZU Atlantis",
    (0x3554, 0xF508): "Pulsar X2 V2",
    (0x3554, 0xF509): "Pulsar X2 V2",
    (0x3710, 0x5406): "Pulsar",
    (0x3554, 0xF517): "Scyrox V8S",
    (0x3554, 0xF5F7): "Scyrox V8",
    (0x3554, 0xF57C): "Kysona M600",
    (0x3554, 0xF55D): "Redragon",
    (0x3554, 0xF527): "Zaopin Z2",
    (0x3554, 0xF5DC): "Cougar Revenger Pro",
    (0x3554, 0xF5DF): "Cougar Revenger Pro",
    (0x33E4, 0x3854): "G-Wolves",
    (0x260D, 0x1114): "Dareu",
    (0x260D, 0x1154): "Dareu A950 Wing",
    (0x3770, 0x0200): "Hitscan Hyperlight",
    (0x3770, 0x0300): "Hitscan Hyperlight",
    (0x1B1C, 0x2B2A): "Corsair Sabre v2 Pro",
    (0x1B1C, 0x2B34): "Corsair Sabre v2 Pro",
    (0x1B1C, 0x2B35): "Corsair Sabre v2 Pro",
}.items():
    MICE[_ids] = (_read_compx, _compx_channel, _name)


# Клавіатури Logitech — на тих самих приймачах, що й миші
KEYBOARDS = {}

for _product, (_name, _interface) in {
    0x025C: ("BlackWidow V3 Pro", 2),
    0x0271: ("BlackWidow V3 Mini HyperSpeed", 3),
    0x0290: ("DeathStalker V2 Pro", 2),
    0x0296: ("DeathStalker V2 Pro TKL", 2),
    0x02BA: ("BlackWidow V4 Mini HyperSpeed", 3),
    0x02D2: ("BlackWidow V4 Low Profile TKL", 2),
    0x02D5: ("BlackWidow V4 TKL HyperSpeed", 2),
}.items():
    KEYBOARDS[0x1532, _product] = (
        _read_razer, _on_interface(_interface), f"Razer {_name}"
    )

for _product, _name in {
    0x196B: "ROG Claymore II",
    0x1A85: "ROG Azoth",
    0x1C25: "ROG Azoth X",
    0x193E: "ROG Falchion",
    0x1B04: "ROG Falchion RX",
    0x1AAE: "ROG Strix Scope II 96",
    0x1B78: "ROG Strix Scope II 96 RX",
    0x1A07: "ROG Strix Scope RX TKL",
}.items():
    KEYBOARDS[0x0B05, _product] = (
        _read_asus_keyboard, _channel(0xFF00, 0x0001, 1), f"ASUS {_name}"
    )

for _product in ASUS_SHARED:
    KEYBOARDS[0x0B05, _product] = (
        _read_asus_keyboard, _channel(0xFF00, 0x0001, 2), "ASUS ROG"
    )

KEYBOARDS[0x1038, 0x1644] = (
    _read_steelseries, _on_page(0xFFC0), "SteelSeries Apex Pro TKL"
)


HEADPHONES = {}

_nova_channel = _channel(0xFFC0, 0x0001, 3)
_nova_request = [0x00, 0xB0]

for _products, _read, _is_channel, _name in (
    ((0x12B3, 0x12B6), _headset([0x06, 0x12], parse_arctis_1),
     _channel(0xFF43, 0x0202, 3), "Arctis 1"),
    ((0x12D7,), _headset([0x06, 0x12], parse_arctis_1),
     _channel(0xFF43, 0x0202, 3), "Arctis 7X"),
    ((0x12D5,), _headset([0x06, 0x12], parse_arctis_1),
     _channel(0xFF43, 0x0202, 3), "Arctis 7P"),
    ((0x1260, 0x12AD), _read_arctis_7, _channel(0xFF43, 0x0202, 5), "Arctis 7"),
    ((0x1252, 0x1280), _read_arctis_7, _channel(0xFF43, 0x0202, 5), "Arctis Pro"),
    ((0x220E, 0x2212, 0x2216, 0x2236),
     _headset(_nova_request, parse_arctis_7_plus), _nova_channel, "Arctis 7+"),
    ((0x12C2, 0x12C4), _headset([0x00, 0x20], parse_arctis_9),
     _on_interface(0), "Arctis 9"),
    ((0x2269, 0x226D), _headset(_nova_request, parse_nova_5),
     _nova_channel, "Arctis Nova 3 Wireless"),
    ((0x2232, 0x2253), _headset(_nova_request, parse_nova_5),
     _nova_channel, "Arctis Nova 5"),

    # Після оновлення прошивки Nova 7 показує відсотки замість чвертей
    ((0x2202, 0x2206, 0x220A, 0x223A, 0x227A, 0x22A4),
     _headset(_nova_request, lambda data: parse_nova_7(data, quarters=True)),
     _nova_channel, "Arctis Nova 7"),
    ((0x22A1, 0x227E, 0x2258, 0x229E, 0x22AD, 0x22A9, 0x22A5, 0x22A7, 0x2298),
     _headset(_nova_request, parse_nova_7), _nova_channel, "Arctis Nova 7"),

    ((0x12E0, 0x12E5), _headset([0x06, 0xB0], parse_nova_pro),
     _channel(0xFFC0, 0x0001, 4), "Arctis Nova Pro Wireless"),
):
    for _product in _products:
        HEADPHONES[0x1038, _product] = (_read, _is_channel, f"SteelSeries {_name}")

for _ids, _read, _is_channel, _name in (
    # Яка частина цих двох приймачів відповідає, в описах не сказано
    ((0x03F0, 0x098D), _read_cloud_alpha, lambda entry: True, "Cloud Alpha Wireless"),
    ((0x0951, 0x16C4), _headset([0x21, 0xFF, 0x05], parse_cloud_flight),
     lambda entry: True, "Cloud Flight"),
    ((0x0951, 0x1723), _headset([0x21, 0xFF, 0x05], parse_cloud_flight),
     lambda entry: True, "Cloud Flight"),
    ((0x03F0, 0x0696), _read_cloud_2, _channel(0xFF90, 0x0303), "Cloud II Wireless"),
    ((0x03F0, 0x018B), _read_cloud_2, _channel(0xFF90, 0x0303), "Cloud II Wireless"),
    ((0x03F0, 0x02CC), _read_cloud_3s, _channel(0x01C0, 0x0001), "Cloud III S"),
):
    HEADPHONES[_ids] = (_read, _is_channel, f"HyperX {_name}")

for _product in (
    0x1B1C, 0x1B27, 0x0A14, 0x0A16, 0x0A17, 0x0A1D, 0x0A1A, 0x1B2A, 0x1B23,
    0x1B29, 0x0A55, 0x0A51, 0x0A52, 0x0A38, 0x0A4F, 0x0A2B, 0x0A75, 0x0A56,
):
    # Void, HS70 та інші моделі зі спільним протоколом
    HEADPHONES[0x1B1C, _product] = (
        _headset([0xC9, 0x64], parse_corsair_void), _channel(0xFFC5, 0x0001, 3),
        {0x0A38: "Corsair HS70", 0x0A4F: "Corsair HS70 Pro"}.get(
            _product, "Corsair Wireless"
        )
    )

for _product, _name in {0x0A64: "Virtuoso XT", 0x0A3E: "Virtuoso SE"}.items():
    HEADPHONES[0x1B1C, _product] = (
        _headset([0x02, 0x09, 0x02, 0x0F], parse_corsair_virtuoso),
        _channel(0xFF42, 0x0001), f"Corsair {_name}"
    )

for _product, (_name, _command, _curve) in {
    0x0A5B: ("G933", [0x08, 0x0A], G933_CURVE),
    0x0A87: ("G935", [0x08, 0x0A], G933_CURVE),
    0x0AB5: ("G733", [0x08, 0x0A], G733_CURVES[0x0AB5]),
    0x0AFE: ("G733", [0x08, 0x0A], G733_CURVES[0x0AFE]),
    0x0A66: ("G533", [0x07, 0x01], G533_CURVE),
    0x0AC4: ("G535", [0x05, 0x0D], G535_CURVE),
    0x0ABA: ("PRO X Wireless", [0x06, 0x0D], PRO_X_CURVE),
}.items():
    HEADPHONES[0x046D, _product] = (
        _logitech_headset(_command, _curve), _channel(0xFF43, 0x0202),
        f"Logitech {_name}"
    )

# На одному приймачі можуть бути і миша, і клавіатура
RECEIVERS = {"mouse": MICE, "keyboard": KEYBOARDS, "headphones": HEADPHONES}


# =====================================
# Опитування
# =====================================

def _log_once(key, text):

    if key not in _logged_errors:
        logger.exception(text)
        _logged_errors.add(key)


def _read_receiver(entry, read, name):
    """[DongleState, ...] з одного приймача."""

    device = hid.device()

    try:
        device.open_path(entry["path"])
        answer = read(device, entry, name)

    finally:
        device.close()

    if answer is None:
        return []

    return answer if isinstance(answer, list) else [answer]


def _log_unknown(entries):
    """Записує в журнал USB-пристрої, яких немає у списках приймачів.

    За цим рядком видно, який приймач додати, якщо користувач пише, що його
    миші немає у програмі. Дротовий пристрій від донгла тут не відрізнити.
    Самим пристроям нічого не надсилаємо, серійний номер не записуємо.
    """

    unknown = {}

    for entry in entries:
        ids = (entry["vendor_id"], entry["product_id"])

        if (
            ids not in _logged_unknown
            and entry.get("bus_type", HID_BUS_USB) == HID_BUS_USB
            and not any(ids in receivers for receivers in RECEIVERS.values())
        ):
            unknown.setdefault(ids, []).append(entry)

    for ids, channels in unknown.items():
        _logged_unknown.add(ids)

        if not any(
            (entry.get("usage_page"), entry.get("usage")) in INPUT_CHANNELS
            for entry in channels
        ):
            continue

        name = " ".join(
            f"{channels[0].get('manufacturer_string') or ''} "
            f"{channels[0].get('product_string') or ''}".split()
        )

        logger.info(
            "Незнайомий USB-пристрій (донгл або дротовий) %04X:%04X «%s», канали: %s",
            *ids, name, ", ".join(sorted({
                "%s/%04X:%04X" % (
                    entry.get("interface_number"),
                    entry.get("usage_page") or 0, entry.get("usage") or 0
                )
                for entry in channels
            }))
        )


def _read_dongles():
    """[(приймач, його номери, DongleState), ...] для відомих приймачів."""

    if hid is None:
        return []

    try:
        entries = hid.enumerate()

    except Exception:
        _log_once("", "Не вдалося знайти донгли")
        return []

    # Запис у журнал не має завадити читати заряд
    try:
        _log_unknown(entries)

    except Exception:
        _log_once("unknown", "Не вдалося записати незнайомі USB-пристрої")

    states = []

    for entry in entries:

        ids = (entry["vendor_id"], entry["product_id"])
        path = entry["path"]

        for kind, receivers in RECEIVERS.items():

            read, is_channel, name = receivers.get(ids, (None, None, None))

            if read is None or not is_channel(entry):
                continue

            # Один приймач не відповів — решту однаково читаємо
            try:
                for state in _read_receiver(entry, read, name):
                    state.kind = state.kind or kind
                    states.append((path, ids, state))

                _logged_errors.discard(path)

            except Exception:
                _log_once(
                    path, "Не вдалося прочитати заряд через донгл %04X:%04X" % ids
                )

    return states


def _is_connected(device, kind):

    # Одразу після підключення Windows ще може не знати типу пристрою
    device_kind = device.get("kind") or kind_from_name(device.get("name") or "")

    return device.get("status") == "Connected" and device_kind == kind


def _can_be_same(ids, state, device):
    """Чи може Bluetooth-пристрій бути тим самим, що й на донглі.

    False, лише коли знаємо, як ця миша зветься на Bluetooth, і назва інша.
    """

    name = str(device.get("name") or "").strip().casefold()

    return not name or not any(
        ids == receiver and state.model.endswith(model)
        and name != known.casefold()
        for (receiver, model), known in BLUETOOTH_NAMES.items()
    )


def _is_on_bluetooth(ids, state, bluetooth_devices):
    """Чи пристрій з донгла — це один із Bluetooth-пристроїв.

    Миша працює або там, або там. Якщо на донглі мовчить, то перемкнута
    на Bluetooth; якщо ні, порівнюємо заряд: це може бути й інша миша.
    З клавіатурами й навушниками так само.
    """

    same_kind = [
        device for device in bluetooth_devices
        if _is_connected(device, state.kind) and _can_be_same(ids, state, device)
    ]

    if not state.awake:
        return bool(same_kind)

    return any(
        # Багато Bluetooth-навушників заряду не передають, тож це не ознака
        state.kind != "headphones" if device.get("battery") is None
        else state.battery is not None
        and abs(device["battery"] - state.battery) <= SAME_BATTERY_MARGIN
        for device in same_kind
    )


def get_dongle_devices(bluetooth_devices):
    """Пристрої на донглах у тому самому вигляді, що й Bluetooth-пристрої.

    bluetooth_devices — уже знайдені пристрої: те, що серед них є,
    вдруге не додаємо.
    """

    now = time.monotonic()
    devices = []
    addresses = set()

    for path, ids, state in _read_dongles():

        key = (path, state.slot)

        if state.battery is None:
            state.battery = _last_battery.get(key)
        else:
            _last_battery[key] = state.battery

        if _is_on_bluetooth(ids, state, bluetooth_devices):
            _last_awake.pop(key, None)
            continue

        if state.awake:
            _last_awake[key] = now

        grace = HEADPHONES_GRACE_S if state.kind == "headphones" else SLEEP_GRACE_S

        # Не бачили його на зв'язку або мовчить надто довго
        if now - _last_awake.get(key, -grace) >= grace:
            continue

        # Це не адреса Bluetooth, але так само розрізняє пристрої
        address = "%04X:%04X" % ids

        if state.slot:
            address += f"/{state.slot}"

        first, number = address, 1

        while address in addresses:
            number += 1
            address = f"{first}#{number}"

        addresses.add(address)

        devices.append({
            "name": state.model,
            "id": address,
            "address": address,
            "status": "Connected",
            "battery": state.battery,
            "charging": state.charging,
            # Спить чи вимкнений, приймач не розрізняє
            "asleep": now - _last_awake[key] >= ASLEEP_AFTER_S,
            "kind": state.kind,
            "connection_type": tr("Донгл 2,4 ГГц"),
        })

    return devices
