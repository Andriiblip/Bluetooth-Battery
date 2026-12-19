# Тип пристрою за назвою та малювання його значка для картки.

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# (ключ значка, підпис, ключові слова в назві).
# Перевіряється зверху вниз, береться перший збіг: порядок важливий
# ("headphone" містить "phone", тому навушники стоять раніше за телефон).
# Для невідомих пристроїв (DEFAULT_KIND) значок не показується.
DEVICE_TYPES = [
    ("combo", "Комплект", (
        "keyboard mouse", "keyboard+mouse",
        "keyboard and mouse", "комплект",
    )),
    ("gamepad", "Геймпад", (
        "gamepad", "controller", "xbox",
        "dualshock", "dualsense", "джойстик", "геймпад",
    )),
    ("health", "Фітнес-пристрій", (
        "fitness", "fitbit", "smartwatch",
        "smart watch", "heart rate", "watch", "band",
        "tracker", "браслет", "годинник",
    )),
    ("headset", "Гарнітура", (
        "headset", "гарнітура",
    )),
    ("headphones", "Навушники", (
        "headphone", "earbuds", "earbud",
        "buds", "airpods", "major", "marshall",
    )),
    ("speaker", "Колонка", (
        "speaker", "jbl", "soundbar", "колонка",
    )),
    ("keyboard", "Клавіатура", (
        "keyboard", "клавіатура",
    )),
    ("phone", "Телефон", (
        "phone", "iphone", "galaxy", "s24", "pixel",
    )),
    ("mouse", "Миша", (
        "mouse", "superfight", "taipan", "миша",
    )),
]

DEFAULT_KIND = "other"
DEFAULT_LABEL = "Bluetooth-пристрій"


def detect_device_type(name):
    """Повертає (ключ значка, підпис типу) за назвою пристрою."""

    lower = (name or "").lower()

    for kind, label, words in DEVICE_TYPES:
        if any(word in lower for word in words):
            return kind, label

    return DEFAULT_KIND, DEFAULT_LABEL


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
    "headset": (
        '<path d="M5.5 11.5V10a6.5 6.5 0 0 1 13 0v1.5"/>'
        '<rect x="3.5" y="11.5" width="4" height="6" rx="1.8"/>'
        '<rect x="16.5" y="11.5" width="4" height="6" rx="1.8"/>'
        '<path d="M18.5 17.5v.5a3 3 0 0 1-3 3H13"/>'
        '<path d="M13 20.5h-1.5"/>'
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
    "gamepad": (
        '<path d="M6.8 7.5h10.4a4.3 4.3 0 0 1 4.2 3.4l.9 4.4'
        'a2.6 2.6 0 0 1-4.5 2.1L15 15.5H9l-2.8 1.9'
        'a2.6 2.6 0 0 1-4.5-2.1l.9-4.4a4.3 4.3 0 0 1 4.2-3.4z"/>'
        '<path d="M7.5 10.5v3M6 12h3"/>'
        '<path d="M15.8 11h.01M18 13h.01"/>'
    ),
    "health": (
        '<path d="M19.5 12.572l-7.5 7.428l-7.5 -7.428'
        'a5 5 0 1 1 7.5 -6.566a5 5 0 1 1 7.5 6.572"/>'
        '<path d="M7.5 12h2l1.5-2.5 2 4.5 1.5-2H17"/>'
    ),
    "combo": (
        '<rect x="1.5" y="5" width="13" height="9" rx="2"/>'
        '<path d="M4.5 8.2h.01M7.5 8.2h.01M10.5 8.2h.01"/>'
        '<path d="M5 11.3h6"/>'
        '<rect x="16" y="9.5" width="6.5" height="11.5" rx="3.25"/>'
        '<path d="M19.25 12.5v2"/>'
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

    svg = _SVG_HEAD.replace("COLOR", color) + shapes + "</svg>"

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
