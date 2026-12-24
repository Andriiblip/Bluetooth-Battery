# Малювання значка заряду для системного трею: згори значок пристрою, під ним
# цифри заряду, а внизу смужка рівня кольором стану.

import ctypes
import logging
import sys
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
from device_icons import (
    DEFAULT_KIND,
    LARGE_GLYPHS,
    SMALL_GLYPHS,
    device_pixmap,
)

logger = logging.getLogger(__name__)

# Тут Windows 11 зберігає, які значки показувати біля годинника
TRAY_SETTINGS_KEY = r"Control Panel\NotifyIconSettings"

# Перша збірка Windows 11
WINDOWS_11_BUILD = 22000

# Шрифти за пріоритетом: перший знайдений у системі буде використаний
TRAY_FONT_FAMILIES = ["Segoe UI Variable Display", "Segoe UI", "Arial"]

# Товщина шрифту: QFont.Weight.Normal, Medium, DemiBold, Bold, Black
TRAY_FONT_WEIGHT = QFont.Weight.Bold

# Будова значка для кожного розміру (пікселі). Windows візьме потрібний під свій
# DPI. Значок пристрою завжди вгорі, тож для нього досить набору й збільшення.
# розмір: (набір, збільшення, верх цифр, висота цифр, верх смужки,
#          висота смужки, заокруглення)
TRAY_LAYOUTS = {
    16: (SMALL_GLYPHS, 1, 7, 7, 15, 1, 0),
    20: (SMALL_GLYPHS, 1, 7, 10, 18, 2, 1),
    24: (LARGE_GLYPHS, 1, 11, 10, 22, 2, 1),
    32: (SMALL_GLYPHS, 2, 14, 13, 29, 3, 1.5),
    48: (LARGE_GLYPHS, 2, 22, 20, 44, 4, 2),
    64: (SMALL_GLYPHS, 4, 28, 26, 58, 6, 3),
}

# Найкоротша видима заповнена частина смужки (частка розміру)
TRAY_BAR_MIN = 0.125

# Цифри для найменшого значка (16 пікселів): шрифт у ньому нечіткий
PIXEL_DIGITS = {
    "0": (
        ".###.",
        "##.##",
        "##.##",
        "##.##",
        "##.##",
        "##.##",
        ".###.",
    ),
    "1": (
        ".##",
        "###",
        ".##",
        ".##",
        ".##",
        ".##",
        ".##",
    ),
    "2": (
        ".###.",
        "##.##",
        "...##",
        "..##.",
        ".##..",
        "##...",
        "#####",
    ),
    "3": (
        ".###.",
        "##.##",
        "...##",
        "..##.",
        "...##",
        "##.##",
        ".###.",
    ),
    "4": (
        "...##",
        "..###",
        ".####",
        "##.##",
        "#####",
        "...##",
        "...##",
    ),
    "5": (
        "#####",
        "##...",
        "####.",
        "...##",
        "...##",
        "##.##",
        ".###.",
    ),
    "6": (
        ".###.",
        "##...",
        "##...",
        "####.",
        "##.##",
        "##.##",
        ".###.",
    ),
    "7": (
        "#####",
        "...##",
        "..##.",
        "..##.",
        ".##..",
        ".##..",
        ".##..",
    ),
    "8": (
        ".###.",
        "##.##",
        "##.##",
        ".###.",
        "##.##",
        "##.##",
        ".###.",
    ),
    "9": (
        ".###.",
        "##.##",
        "##.##",
        ".####",
        "...##",
        "...##",
        ".###.",
    ),
    "?": (
        ".###.",
        "##.##",
        "...##",
        "..##.",
        "..##.",
        ".....",
        "..##.",
    ),
}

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


def process_path():
    """Шлях до .exe цього процесу, яким його бачить Windows."""

    buffer = ctypes.create_unicode_buffer(32768)
    ctypes.windll.kernel32.GetModuleFileNameW(None, buffer, len(buffer))

    return buffer.value


def is_same_program(saved, path):
    """Чи цей запис Windows про нашу програму.

    Початок шляху Windows може замінити кодом теки: «{…}\\Тека\\Файл.exe».
    """

    saved, path = saved.lower(), path.lower()

    if saved.startswith("{"):
        return path.endswith(saved.partition("}")[2] or saved)

    return saved == path


def keep_icon_near_clock():
    """Просить Windows 11 показувати значки програми біля годинника.

    Інакше нові значки потрапляють у прихований список (стрілка «^»).
    Повертає True, якщо запис програми знайдено: Windows створює його
    трохи пізніше, ніж з'являється значок. У Windows 10 його немає:
    там користувач закріплює значок сам (див. needs_manual_pin).
    """

    path = process_path()
    found = False

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, TRAY_SETTINGS_KEY
        ) as root:

            names = [
                winreg.EnumKey(root, index)
                for index in range(winreg.QueryInfoKey(root)[0])
            ]

            for name in names:
                with winreg.OpenKey(root, name) as key:
                    values = dict(
                        winreg.EnumValue(key, index)[:2]
                        for index in range(winreg.QueryInfoKey(key)[1])
                    )

                if not is_same_program(
                    str(values.get("ExecutablePath", "")), path
                ):
                    continue

                found = True

                if values.get("IsPromoted") != 1:
                    with winreg.OpenKey(
                        root, name, 0, winreg.KEY_SET_VALUE
                    ) as key:
                        winreg.SetValueEx(
                            key, "IsPromoted", 0, winreg.REG_DWORD, 1
                        )

    except FileNotFoundError:
        pass

    except OSError as error:
        logger.warning("Не вдалося закріпити значок біля годинника: %s", error)

    return found


def needs_manual_pin():
    """Чи має користувач сам закріпити значок біля годинника (Windows 10)."""

    if sys.getwindowsversion().build >= WINDOWS_11_BUILD:
        return False

    # Користувач міг увімкнути показ усіх значків: тоді закріплювати нічого
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer"
        ) as key:
            return winreg.QueryValueEx(key, "EnableAutoTray")[0] != 0

    except OSError:
        return True


def taskbar_colors(light_taskbar):
    """Палітра під панель задач: її тема не залежить від теми програми."""

    return THEMES["light" if light_taskbar else "dark"]


def draw_bitmap(painter, rows, x, y, scale, color):
    """Малює рядки з «#» і «.» цілими пікселями."""

    for row_index, row in enumerate(rows):
        for column, pixel in enumerate(row):
            if pixel == "#":
                painter.fillRect(
                    x + column * scale, y + row_index * scale,
                    scale, scale, color
                )


def draw_pixel_digits(painter, text, size, top, color):

    width = sum(len(PIXEL_DIGITS[char][0]) for char in text) + len(text) - 1
    x = (size - width) // 2

    for char in text:
        rows = PIXEL_DIGITS[char]
        draw_bitmap(painter, rows, x, top, 1, color)
        x += len(rows[0]) + 1


def draw_font_digits(painter, text, size, top, height, color):

    # Цифри як контур: межа точно по цифрах, без порожніх полів шрифту
    font = QFont()
    font.setFamilies(TRAY_FONT_FAMILIES)
    font.setWeight(TRAY_FONT_WEIGHT)
    font.setPixelSize(100)

    path = QPainterPath()
    path.addText(0, 0, font, text)
    rect = path.boundingRect()

    # Найбільший розмір, за якого цифри вміщаються і в ширину, і у висоту
    scale = min(size * 0.98 / rect.width(), height / rect.height())

    transform = QTransform()
    transform.translate(
        (size - rect.width() * scale) / 2,
        top + (height - rect.height() * scale) / 2
    )
    transform.scale(scale, scale)
    transform.translate(-rect.x(), -rect.y())

    painter.setBrush(color)
    painter.drawPath(transform.map(path))


def build_battery_pixmap(battery, size, light_taskbar, stale=False,
                         kind=DEFAULT_KIND):
    """Малює значок одного розміру (з TRAY_LAYOUTS).

    battery: заряд 0–100 або None (невідомий, буде «?»).
    stale: дані застарілі, значок сірий.
    kind: тип пристрою з device_icons.
    """

    (glyphs, glyph_scale, digits_top, digits_height,
     bar_top, bar_height, radius) = TRAY_LAYOUTS[size]

    colors = taskbar_colors(light_taskbar)

    if battery is None:
        text = "?"
        main_color = level_color = QColor(colors["secondary"])

    else:
        battery = min(battery, 100)
        text = str(battery)

        # Кольори стану беремо ті самі, що й у вікні програми
        level_color = QColor(
            colors["secondary"] if stale
            else battery_color(battery, light_taskbar)
        )
        main_color = (
            level_color if stale or battery < CRITICAL_LEVEL
            else QColor(colors["text"])
        )

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setPen(Qt.PenStyle.NoPen)

    glyph = glyphs.get(kind, glyphs[DEFAULT_KIND])
    draw_bitmap(
        painter, glyph, (size - len(glyph[0]) * glyph_scale) // 2, 0,
        glyph_scale, main_color
    )

    if size == 16:
        draw_pixel_digits(painter, text, size, digits_top, main_color)
    else:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_font_digits(
            painter, text, size, digits_top, digits_height, main_color
        )

    # Смужка: трек і заповнена частина
    painter.setBrush(TRACK_ON_LIGHT if light_taskbar else TRACK_ON_DARK)
    painter.drawRoundedRect(QRectF(0, bar_top, size, bar_height), radius, radius)

    if battery:
        filled = max(round(size * TRAY_BAR_MIN), round(size * battery / 100))

        painter.setBrush(level_color)
        painter.drawRoundedRect(
            QRectF(0, bar_top, filled, bar_height), radius, radius
        )

    painter.end()

    return pixmap


def make_tray_icon(battery, light_taskbar, stale=False, kind=DEFAULT_KIND):
    """Збирає значок заряду (0–100 або None) в усіх розмірах для трею."""

    icon = QIcon()

    for size in TRAY_LAYOUTS:
        icon.addPixmap(
            build_battery_pixmap(battery, size, light_taskbar, stale, kind)
        )

    return icon


def make_no_devices_icon(light_taskbar):
    """Контурний знак Bluetooth: нічого не підключено."""

    color = taskbar_colors(light_taskbar)["secondary"]
    icon = QIcon()

    for size in TRAY_LAYOUTS:
        icon.addPixmap(device_pixmap(DEFAULT_KIND, color, size))

    return icon
