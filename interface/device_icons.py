# Тип пристрою та малювання його значка.
#
# Тип пристрій повідомляє сам: Classic — класом (Class of Device), BLE —
# «виглядом» (Appearance). Якщо він цього не робить, тип шукаємо в назві.
# Усе, чого немає в DEVICE_LABELS, позначаємо знаком Bluetooth.

import re

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from translation.language import tr

DEVICE_LABELS = {
    "mouse": "Миша",
    "headphones": "Навушники",
    "keyboard": "Клавіатура",
    "phone": "Телефон",
    "speaker": "Колонка",
    "watch": "Смартгодинник",
    "gamepad": "Геймпад",
}

# Пристрій на донглі не відповідає: спить він чи вимкнений, донгл не каже
ASLEEP_LABELS = {
    "mouse": "Спить або вимкнена",
    "keyboard": "Спить або вимкнена",
    "speaker": "Спить або вимкнена",
    "headphones": "Сплять або вимкнені",
}
DEFAULT_ASLEEP_LABEL = "Спить або вимкнений"

DEFAULT_KIND = "other"
DEFAULT_LABEL = "Bluetooth-пристрій"

# Слова в назві. Перевіряються згори вниз, береться перший збіг: порядок
# важливий («Galaxy Watch» і «Galaxy Buds» — не телефони)
NAME_PATTERNS = [
    ("watch", r"watch|годинник|браслет|fitbit|\bband\b"),
    ("headphones",
     r"headphone|headset|earphone|earbud|airpods|\bbuds|навушник|гарнітура"
     r"|marshall major|\bmajor\b|\bw[hf]-"),
    ("speaker",
     r"speaker|soundbar|soundlink|boombox|partybox|колонка"
     r"|jbl (go|flip|charge|clip|xtreme|pulse)"
     r"|emberton|willen|stanmore|acton|woburn|kilburn|middleton"),
    ("gamepad",
     r"gamepad|controller|xbox|dualshock|dualsense|joy-con|геймпад|джойстик"),
    ("keyboard", r"keyboard|клавіатура"),
    ("mouse", r"mouse|миша|superfight|taipan"),
    ("phone", r"phone|телефон|galaxy (?!tab|book)|\bs24\b|\bpixel\b"),
]


def kind_from_name(name):
    """Тип за словами в назві або None."""

    lower = (name or "").lower()

    for kind, pattern in NAME_PATTERNS:
        if re.search(pattern, lower):
            return kind

    return None


def kind_from_class(major, minor, name=""):
    """Тип за класом Classic-пристрою. None — пристрій його не уточнив."""

    # Телефон
    if major == 2:
        return "phone"

    # Аудіо й відео
    if major == 4:

        # Гарнітура або «вільні руки»: так називають себе навушники, а інколи
        # й колонки. Колонку тоді видає лише назва
        if minor in (1, 2):
            return "speaker" if kind_from_name(name) == "speaker" else "headphones"

        if minor == 6:
            return "headphones"

        # Гучномовець, переносне аудіо, домашня аудіосистема
        if minor in (5, 7, 10):
            return "speaker"

        return DEFAULT_KIND if minor else None

    # Пристрої введення: старші два біти — клавіатура й миша (комплект має
    # обидва), молодші чотири — геймпад, пульт тощо
    if major == 5:

        if minor & 0x10:
            return "keyboard"

        if minor & 0x20:
            return "mouse"

        # Джойстик або геймпад
        if minor in (1, 2):
            return "gamepad"

        return DEFAULT_KIND if minor else None

    # Наручний годинник
    if major == 7 and minor == 1:
        return "watch"

    return None


def kind_from_appearance(value):
    """Тип за «виглядом» BLE-пристрою. None — пристрій його не уточнив."""

    if not value:
        return None

    category, detail = value >> 6, value & 0x3F

    # Пристрої введення
    if category == 0x0F:
        if not detail:
            return None
        return {
            1: "keyboard", 2: "mouse", 3: "gamepad", 4: "gamepad",
        }.get(detail, DEFAULT_KIND)

    return {
        0x01: "phone",
        0x03: "watch",
        0x21: "speaker",
        0x25: "headphones",
    }.get(category)


def detect_device_type(name, kind=None):
    """Повертає (ключ значка, підпис типу).

    kind: тип, який повідомив сам пристрій; без нього шукаємо в назві.
    """

    kind = kind or kind_from_name(name) or DEFAULT_KIND

    return kind, tr(DEVICE_LABELS.get(kind, DEFAULT_LABEL))


def asleep_label(device, kind):
    """«Спить або вимкнена» або порожній рядок.

    Застарілі дані мають власний вигляд: чи спить пристрій, тоді невідомо.
    """

    if not device.get("asleep") or device.get("stale"):
        return ""

    return tr(ASLEEP_LABELS.get(kind, DEFAULT_ASLEEP_LABEL))


# Контурні значки в сітці 24x24 (лінія, округлі кінці)
ICON_SHAPES = {
    "mouse": (
        '<rect x="6.5" y="2.5" width="11" height="19" rx="5.5"/>'
        '<path d="M12 6.5v3.2"/>'
    ),
    "headphones": (
        '<path d="M5.5 14v-2.5a6.5 6.5 0 0 1 13 0V14"/>'
        '<rect x="3.5" y="14" width="4" height="6.5" rx="1.8"/>'
        '<rect x="16.5" y="14" width="4" height="6.5" rx="1.8"/>'
    ),
    "speaker": (
        '<rect x="6" y="2.5" width="12" height="19" rx="3"/>'
        '<circle cx="12" cy="14.5" r="3.6"/>'
        '<circle cx="12" cy="7" r="1"/>'
    ),
    "keyboard": (
        '<rect x="2.5" y="5.5" width="19" height="13" rx="2.5"/>'
        '<path d="M6.5 9.5h.01M10 9.5h.01M14 9.5h.01M17.5 9.5h.01"/>'
        '<path d="M8 14h8"/>'
    ),
    "phone": (
        '<rect x="7" y="2.5" width="10" height="19" rx="2.6"/>'
        '<path d="M11 18.3h2"/>'
    ),
    "watch": (
        '<circle cx="12" cy="12" r="6.5"/>'
        '<path d="M8.6 6.4l.7-3.9h5.4l.7 3.9M8.6 17.6l.7 3.9h5.4l.7-3.9"/>'
        '<path d="M12 9v3l2 1.4"/>'
    ),
    "gamepad": (
        '<path d="M6.8 7.5h10.4a4.3 4.3 0 0 1 4.2 3.4l.9 4.4'
        'a2.6 2.6 0 0 1-4.5 2.1L15 15.5H9l-2.8 1.9'
        'a2.6 2.6 0 0 1-4.5-2.1l.9-4.4a4.3 4.3 0 0 1 4.2-3.4z"/>'
        '<path d="M7.5 10.5v3M6 12h3"/>'
        '<path d="M15.8 11h.01M18 13h.01"/>'
    ),
    "other": (
        '<path d="M7 8l10 8l-5 4v-16l5 4l-10 8"/>'
    ),
}

_SVG_HEAD = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
    'fill="none" stroke="COLOR" stroke-width="1.7" '
    'stroke-linecap="round" stroke-linejoin="round">'
)


def device_pixmap(kind, color, size=18, dpr=1.0):
    """Малює значок пристрою заданим кольором (рядок на кшталт "#84968E").

    dpr: масштаб екрана, щоб значок був чітким на екранах із високою щільністю.
    """

    shapes = ICON_SHAPES.get(kind, ICON_SHAPES[DEFAULT_KIND])

    return _svg_pixmap(
        _SVG_HEAD.replace("COLOR", color) + shapes + "</svg>", size, dpr
    )


def moon_svg(color):
    """Місяць: пристрій спить або вимкнений."""

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<path d="M20.6 14.6A9 9 0 1 1 9.4 3.4 7.2 7.2 0 0 0 20.6 14.6Z" '
        f'fill="{color}" stroke="{color}" stroke-width="1" '
        'stroke-linejoin="round"/></svg>'
    )


def moon_pixmap(color, size, dpr=1.0):
    return _svg_pixmap(moon_svg(color), size, dpr)


def _svg_pixmap(svg, size, dpr):

    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))

    pixels = max(1, int(round(size * dpr)))

    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()

    pixmap.setDevicePixelRatio(dpr)

    return pixmap


# Значки для трею з цілих пікселів: контурні в такому розмірі розпливаються.
# Малі мають 6 рядків, середні — 8
SMALL_GLYPHS = {
    "mouse": (
        ".#.#.",
        "##.##",
        "##.##",
        "#####",
        "#####",
        ".###.",
    ),
    "speaker": (
        "#######",
        "##...##",
        "##.#.##",
        "##.#.##",
        "##...##",
        "#######",
    ),
    "phone": (
        "#####",
        "#...#",
        "#...#",
        "#...#",
        "#####",
        "##.##",
    ),
    "headphones": (
        "..#####..",
        ".#.....#.",
        "#.......#",
        "###...###",
        "###...###",
        "###...###",
    ),
    "keyboard": (
        "###########",
        "#.#.#.#.#.#",
        "###########",
        "#.#.#.#.#.#",
        "##.......##",
        "###########",
    ),
    "watch": (
        ".###..",
        "#####.",
        "#...##",
        "#...##",
        "#####.",
        ".###..",
    ),
    "gamepad": (
        ".###...###.",
        "###########",
        "##.#####.##",
        "###########",
        "###.....###",
        "##.......##",
    ),
    "other": (
        "..##.",
        "#.#.#",
        ".###.",
        ".###.",
        "#.#.#",
        "..##.",
    ),
}

MEDIUM_GLYPHS = {
    "mouse": (
        ".#.#.",
        "##.##",
        "##.##",
        "##.##",
        "#####",
        "#####",
        "#####",
        ".###.",
    ),
    "speaker": (
        "#######",
        "###.###",
        "#######",
        "##...##",
        "##.#.##",
        "##.#.##",
        "##...##",
        "#######",
    ),
    "phone": (
        "#####",
        "#...#",
        "#...#",
        "#...#",
        "#...#",
        "#####",
        "##.##",
        "#####",
    ),
    "headphones": (
        "...#####...",
        ".##.....##.",
        ".#.......#.",
        "#.........#",
        "###.....###",
        "###.....###",
        "###.....###",
        ".##.....##.",
    ),
    "keyboard": (
        ".###########.",
        "#############",
        "#.#.#.#.#.#.#",
        "#############",
        "#.#.#.#.#.#.#",
        "#############",
        "###.......###",
        "#############",
    ),
    "watch": (
        "..###..",
        ".#####.",
        "##...##",
        "#..#..#",
        "#..##.#",
        "##...##",
        ".#####.",
        "..###..",
    ),
    "gamepad": (
        "..###...###..",
        ".###########.",
        "###.#####.###",
        "##...###.#.##",
        "###.#####.###",
        "#############",
        "####.....####",
        ".##.......##.",
    ),
    "other": (
        "..#..",
        "..##.",
        "#.#.#",
        ".###.",
        ".###.",
        "#.#.#",
        "..##.",
        "..#..",
    ),
}


# Місяць для трею замість значка пристрою, який спить. Для кожного розміру
# значка: (рядки, збільшення)
_MOON_8 = (
    "..###...",
    ".###....",
    "####....",
    "####....",
    "####...#",
    "#####.##",
    ".######.",
    "..####..",
)
_MOON_12 = (
    "....##......",
    "..###.......",
    ".###........",
    ".###........",
    "####........",
    "####........",
    "####.......#",
    "#####.....##",
    ".##########.",
    ".##########.",
    "..########..",
    "....####....",
)
_MOON_16 = (
    ".....###........",
    "...####.........",
    "..####..........",
    ".#####..........",
    ".####...........",
    "#####...........",
    "#####...........",
    "#####...........",
    "######..........",
    "######.........#",
    "########.....###",
    ".##############.",
    ".##############.",
    "..############..",
    "...##########...",
    ".....######.....",
)
MOON_GLYPHS = {
    16: (_MOON_8, 1),
    20: (_MOON_8, 1),
    24: (_MOON_12, 1),
    32: (_MOON_16, 1),
    48: (_MOON_12, 2),
    64: (_MOON_16, 2),
}
