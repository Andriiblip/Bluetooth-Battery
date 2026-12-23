# Малювання значка заряду для системного трею:
# цифри заряду, а під ними смужка рівня кольором стану.

import winreg

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPixmap,
    QTransform,
)

from app_theme import CRITICAL_LEVEL, THEMES, battery_color
from device_icons import DEFAULT_KIND, device_pixmap

# Шрифти за пріоритетом: перший знайдений у системі буде використаний
TRAY_FONT_FAMILIES = ["Segoe UI Variable Display", "Segoe UI", "Arial"]

# Товщина шрифту: QFont.Weight.Normal, Medium, DemiBold, Bold, Black
TRAY_FONT_WEIGHT = QFont.Weight.Bold

# Смужка рівня під цифрами: висота й відступ від цифр (частки розміру значка).
# Обидва округлюються до цілих пікселів, щоб краї були чіткими
TRAY_BAR_HEIGHT = 0.125
TRAY_BAR_GAP = 0.08

# Розміри, в яких збирається значок: Windows візьме потрібний під свій DPI
TRAY_ICON_SIZES = (16, 20, 24, 32, 48, 64)

# Фон порожньої частини смужки
TRACK_ON_DARK = QColor(255, 255, 255, 60)
TRACK_ON_LIGHT = QColor(0, 0, 0, 45)


def taskbar_is_light():
    """Чи світла зараз панель задач Windows (налаштування «Режим Windows»)."""

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        ) as key:
            value, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return bool(value)

    except OSError:
        return False


def taskbar_colors(light_taskbar):
    """Палітра під панель задач: її тема не залежить від теми програми."""

    return THEMES["light" if light_taskbar else "dark"]


def build_battery_pixmap(battery, size, light_taskbar, stale=False):
    """Малює значок одного розміру: цифри заряду й смужку рівня під ними.

    battery: заряд 0–100 або None (невідомий, буде «?»).
    stale: дані застарілі, значок сірий.
    """

    colors = taskbar_colors(light_taskbar)

    if battery is None:
        text = "?"
        digits_color = level_color = QColor(colors["secondary"])

    else:
        battery = min(battery, 100)
        text = str(battery)

        # Кольори стану беремо ті самі, що й у вікні програми
        level_color = QColor(
            colors["secondary"] if stale
            else battery_color(battery, light_taskbar)
        )
        digits_color = (
            level_color if stale or battery < CRITICAL_LEVEL
            else QColor(colors["text"])
        )

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    # Смужка внизу значка, на всю ширину
    bar_height = max(2, round(size * TRAY_BAR_HEIGHT))
    bar_gap = max(1, round(size * TRAY_BAR_GAP))
    bar_top = size - bar_height

    # Цифри як контур: межа точно по цифрах, без порожніх полів шрифту
    font = QFont()
    font.setFamilies(TRAY_FONT_FAMILIES)
    font.setWeight(TRAY_FONT_WEIGHT)
    font.setPixelSize(100)

    path = QPainterPath()
    path.addText(0, 0, font, text)
    rect = path.boundingRect()

    # Найбільший розмір, за якого цифри вміщаються і в ширину, і у висоту
    digits_bottom = bar_top - bar_gap
    scale = min(size * 0.98 / rect.width(), digits_bottom / rect.height())

    # Цифри по центру горизонтально й притиснуті до смужки
    transform = QTransform()
    transform.translate(
        (size - rect.width() * scale) / 2,
        digits_bottom - rect.height() * scale
    )
    transform.scale(scale, scale)
    transform.translate(-rect.x(), -rect.y())

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)

    painter.setBrush(digits_color)
    painter.drawPath(transform.map(path))

    # Смужка: трек і заповнена частина
    radius = bar_height / 2

    painter.setBrush(TRACK_ON_LIGHT if light_taskbar else TRACK_ON_DARK)
    painter.drawRoundedRect(QRectF(0, bar_top, size, bar_height), radius, radius)

    if battery:
        filled = max(bar_height, round(size * battery / 100))

        painter.setBrush(level_color)
        painter.drawRoundedRect(
            QRectF(0, bar_top, filled, bar_height), radius, radius
        )

    painter.end()

    return pixmap


def make_tray_icon(battery, light_taskbar=None, stale=False):
    """Збирає значок заряду (0–100 або None) в усіх розмірах для трею."""

    if light_taskbar is None:
        light_taskbar = taskbar_is_light()

    icon = QIcon()

    for size in TRAY_ICON_SIZES:
        icon.addPixmap(
            build_battery_pixmap(battery, size, light_taskbar, stale)
        )

    return icon


def make_no_devices_icon(light_taskbar):
    """Контурний знак Bluetooth: нічого не підключено."""

    color = taskbar_colors(light_taskbar)["secondary"]
    icon = QIcon()

    for size in TRAY_ICON_SIZES:
        icon.addPixmap(device_pixmap(DEFAULT_KIND, color, size))

    return icon
