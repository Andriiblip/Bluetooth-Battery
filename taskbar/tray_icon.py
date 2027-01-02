# Малювання значка заряду для системного трею: згори значок пристрою кольором
# рівня заряду, під ним цифри. Поки пристрій спить, замість значка місяць.

import ctypes
import logging
import winreg

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPixmap,
    QTransform,
)

from interface.app_theme import CRITICAL_LEVEL, THEMES, battery_color
from interface.device_icons import (
    DEFAULT_KIND,
    MEDIUM_GLYPHS,
    MOON_GLYPHS,
    SMALL_GLYPHS,
    device_pixmap,
)
from core.windows_version import is_windows_11

logger = logging.getLogger(__name__)

# Тут Windows 11 зберігає, які значки показувати біля годинника
TRAY_SETTINGS_KEY = r"Control Panel\NotifyIconSettings"

# Шрифти за пріоритетом: перший знайдений у системі буде використаний
TRAY_FONT_FAMILIES = ["Segoe UI Variable Display", "Segoe UI", "Arial"]

# Товщина шрифту: QFont.Weight.Normal, Medium, DemiBold, Bold, Black
TRAY_FONT_WEIGHT = QFont.Weight.Bold

# Будова значка для кожного розміру (пікселі). Windows візьме потрібний під свій
# DPI. Значок пристрою завжди вгорі, тож для нього досить набору й збільшення.
# розмір: (набір, збільшення, верх цифр, висота цифр)
TRAY_LAYOUTS = {
    16: (MEDIUM_GLYPHS, 1, 9, 7),
    20: (MEDIUM_GLYPHS, 1, 9, 11),
    24: (SMALL_GLYPHS, 2, 13, 11),
    32: (MEDIUM_GLYPHS, 2, 18, 14),
    48: (MEDIUM_GLYPHS, 3, 27, 21),
    64: (MEDIUM_GLYPHS, 4, 36, 28),
}

# Найменший значок (16 пікселів): у ньому кожна цифра займає цілі пікселі,
# інакше згладжені краї розпливаються. Ширина цифр у пікселях
SMALL_FONT_FAMILIES = ["Segoe UI", "Arial"]
SMALL_DIGIT_WIDTH = 6
SMALL_ONE_WIDTH = 4

# «100» вужче, щоб уміститися: одиниця й два нулі з проміжками — 15 пікселів
SMALL_HUNDRED_WIDTHS = (3, 5, 5)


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

    if is_windows_11():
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


def digits_path(text, families):
    """Контур тексту: його межі точно по цифрах, без порожніх полів шрифту."""

    font = QFont()
    font.setFamilies(families)
    font.setWeight(TRAY_FONT_WEIGHT)
    font.setPixelSize(100)

    path = QPainterPath()
    path.addText(0, 0, font, text)

    return path


def draw_path(painter, path, x, y, scale_x, scale_y, color):
    """Малює контур так, щоб його лівий верхній кут був у точці x, y."""

    rect = path.boundingRect()

    transform = QTransform()
    transform.translate(x, y)
    transform.scale(scale_x, scale_y)
    transform.translate(-rect.x(), -rect.y())

    painter.setBrush(color)
    painter.drawPath(transform.map(path))


def draw_small_digits(painter, text, size, top, height, color):

    if text == "100":
        widths = SMALL_HUNDRED_WIDTHS
    else:
        widths = [
            SMALL_ONE_WIDTH if char == "1" else SMALL_DIGIT_WIDTH
            for char in text
        ]

    x = (size - sum(widths) - len(widths) + 1) // 2

    for char, width in zip(text, widths):
        path = digits_path(char, SMALL_FONT_FAMILIES)
        rect = path.boundingRect()

        draw_path(
            painter, path, x, top,
            width / rect.width(), height / rect.height(), color
        )
        x += width + 1


def draw_digits(painter, text, size, top, height, color):

    path = digits_path(text, TRAY_FONT_FAMILIES)
    rect = path.boundingRect()

    # Найбільший розмір, за якого цифри вміщаються і в ширину, і у висоту
    scale = min(size * 0.98 / rect.width(), height / rect.height())

    draw_path(
        painter, path,
        (size - rect.width() * scale) / 2,
        top + (height - rect.height() * scale) / 2,
        scale, scale, color
    )


def build_battery_pixmap(battery, size, light_taskbar, stale=False,
                         kind=DEFAULT_KIND, asleep=False):
    """Малює значок одного розміру (з TRAY_LAYOUTS).

    battery: заряд 0–100 або None (невідомий, буде «?»).
    stale: дані застарілі, значок сірий.
    kind: тип пристрою з device_icons.
    asleep: пристрій спить або вимкнений, замість його значка місяць.
    """

    glyphs, glyph_scale, digits_top, digits_height = TRAY_LAYOUTS[size]

    colors = taskbar_colors(light_taskbar)

    if battery is None:
        text = "?"
        level_color = digits_color = QColor(colors["secondary"])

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

    painter = QPainter(pixmap)
    painter.setPen(Qt.PenStyle.NoPen)

    if asleep and not stale and battery is not None:
        glyph, glyph_scale = MOON_GLYPHS[size]
    else:
        glyph = glyphs.get(kind, glyphs[DEFAULT_KIND])

    draw_bitmap(
        painter, glyph, (size - len(glyph[0]) * glyph_scale) // 2, 0,
        glyph_scale, level_color
    )

    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    draw = draw_small_digits if size == 16 else draw_digits
    draw(painter, text, size, digits_top, digits_height, digits_color)

    painter.end()

    return pixmap


def make_tray_icon(battery, light_taskbar, stale=False, kind=DEFAULT_KIND,
                   asleep=False):
    """Збирає значок заряду (0–100 або None) в усіх розмірах для трею."""

    icon = QIcon()

    for size in TRAY_LAYOUTS:
        icon.addPixmap(
            build_battery_pixmap(
                battery, size, light_taskbar, stale, kind, asleep
            )
        )

    return icon


def make_no_devices_icon(light_taskbar):
    """Контурний знак Bluetooth: нічого не підключено."""

    color = taskbar_colors(light_taskbar)["secondary"]
    icon = QIcon()

    for size in TRAY_LAYOUTS:
        icon.addPixmap(device_pixmap(DEFAULT_KIND, color, size))

    return icon
