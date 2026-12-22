# Малювання значка заряду для системного трею:
# цифри заряду, а під ними тонка смужка рівня кольором стану.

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

from app_theme import CRITICAL_LEVEL, battery_color

# Шрифти за пріоритетом: перший знайдений у системі буде використаний
TRAY_FONT_FAMILIES = ["Segoe UI Variable Display", "Segoe UI", "Arial"]

# Товщина шрифту: QFont.Weight.Normal, Medium, DemiBold, Bold, Black
TRAY_FONT_WEIGHT = QFont.Weight.Bold

# Наскільки цифри можна витягувати вгору відносно ширини
TRAY_MAX_STRETCH = 1

# Смужка рівня під цифрами: висота й відступ від цифр (частки розміру значка)
TRAY_BAR_HEIGHT = 0.14
TRAY_BAR_GAP = 0.08

# Розміри, в яких збирається значок: Windows візьме потрібний під свій DPI
TRAY_ICON_SIZES = (16, 20, 24, 32, 48, 64)

# Колір цифр на темній і світлій панелі задач
DIGITS_ON_DARK = "#FFFFFF"
DIGITS_ON_LIGHT = "#1A1A1A"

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


def build_battery_pixmap(battery, size, light_taskbar):
    """Малює значок одного розміру: цифри заряду й смужку рівня під ними."""

    battery = min(battery, 100)

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    # Кольори стану беремо ті самі, що й у вікні програми
    level_color = QColor(battery_color(battery, light_taskbar))

    if battery < CRITICAL_LEVEL:
        digits_color = level_color
    else:
        digits_color = QColor(
            DIGITS_ON_LIGHT if light_taskbar else DIGITS_ON_DARK
        )

    font = QFont()
    font.setFamilies(TRAY_FONT_FAMILIES)
    font.setWeight(TRAY_FONT_WEIGHT)
    font.setPixelSize(100)

    # Смужка внизу значка
    bar_height = max(2.0, round(size * TRAY_BAR_HEIGHT))
    bar_gap = max(1.0, round(size * TRAY_BAR_GAP))
    bar_width = size * 0.86
    bar_rect = QRectF(
        (size - bar_width) / 2,
        size - bar_height,
        bar_width,
        bar_height
    )

    # Цифри як контур: межа точно по цифрах, без порожніх полів шрифту
    path = QPainterPath()
    path.addText(0, 0, font, str(battery))
    rect = path.boundingRect()

    digits_height = size - bar_height - bar_gap
    max_sy = digits_height / rect.height()

    # Ширину обмежує й висота: інакше одна цифра (заряд 1–9%)
    # розтягувалася б на весь значок
    sx = min(size * 0.98 / rect.width(), max_sy)
    sy = min(max_sy, sx * TRAY_MAX_STRETCH)

    # Цифри по центру горизонтально й притиснуті до смужки
    ox = (size - rect.width() * sx) / 2
    oy = digits_height - rect.height() * sy

    transform = QTransform()
    transform.translate(ox, oy)
    transform.scale(sx, sy)
    transform.translate(-rect.x(), -rect.y())

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)

    painter.setBrush(digits_color)
    painter.drawPath(transform.map(path))

    # Смужка: трек і заповнена частина
    radius = bar_height / 2

    painter.setBrush(TRACK_ON_LIGHT if light_taskbar else TRACK_ON_DARK)
    painter.drawRoundedRect(bar_rect, radius, radius)

    if battery > 0:
        filled = QRectF(bar_rect)
        filled.setWidth(max(bar_height, bar_width * battery / 100))

        painter.setBrush(level_color)
        painter.drawRoundedRect(filled, radius, radius)

    painter.end()

    return pixmap


def make_tray_icon(battery, light_taskbar=None):
    """Збирає значок заряду (0–100) в усіх розмірах для трею."""

    if light_taskbar is None:
        light_taskbar = taskbar_is_light()

    icon = QIcon()

    for size in TRAY_ICON_SIZES:
        icon.addPixmap(build_battery_pixmap(battery, size, light_taskbar))

    return icon
