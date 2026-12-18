# Малювання значка заряду для системного трею.

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTransform,
)

from app_theme import battery_color

# Шрифти за пріоритетом: перший знайдений у системі буде використаний
TRAY_FONT_FAMILIES = ["Arial Rounded MT Bold", "Segoe UI", "Arial"]

# Товщина шрифту: QFont.Weight.Normal, Medium, DemiBold, Bold, Black
TRAY_FONT_WEIGHT = QFont.Weight.DemiBold

# Округла обводка навколо цифр (частка від розміру іконки).
# 0 = без обводки, більше = товщі й більш заокруглені цифри
TRAY_OUTLINE = 0

# Наскільки цифри можна витягувати вгору відносно ширини
TRAY_MAX_STRETCH = 1

# Розміри, в яких збирається значок: Windows візьме потрібний під свій DPI
TRAY_ICON_SIZES = (16, 20, 24, 32, 48, 64)


def build_battery_pixmap(battery, size):

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    color = QColor(battery_color(battery))

    text = str(min(battery, 100)) if battery is not None else "--"

    font = QFont()
    font.setFamilies(TRAY_FONT_FAMILIES)
    font.setWeight(TRAY_FONT_WEIGHT)
    font.setPixelSize(100)

    # Цифри як контур: межа точно по цифрах, без порожніх полів шрифту
    path = QPainterPath()
    path.addText(0, 0, font, text)
    rect = path.boundingRect()

    outline = size * TRAY_OUTLINE
    margin = size * 0.02 + outline / 2
    target = size - 2 * margin

    sx = target / rect.width()
    sy = min(target / rect.height(), sx * TRAY_MAX_STRETCH)

    # Центруємо по обох осях
    ox = (size - rect.width() * sx) / 2
    oy = (size - rect.height() * sy) / 2

    transform = QTransform()
    transform.translate(ox, oy)
    transform.scale(sx, sy)
    transform.translate(-rect.x(), -rect.y())

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    if outline > 0:
        pen = QPen(
            color,
            outline,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
    else:
        painter.setPen(Qt.PenStyle.NoPen)

    painter.setBrush(color)
    painter.drawPath(transform.map(path))
    painter.end()

    return pixmap


def make_tray_icon(battery):
    icon = QIcon()

    for size in TRAY_ICON_SIZES:
        icon.addPixmap(build_battery_pixmap(battery, size))

    return icon
