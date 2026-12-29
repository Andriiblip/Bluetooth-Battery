# Віджет заряду поверх усіх вікон: значки пристроїв із дугою заряду й
# відсотками, без фону й рамки.
#
# Шпалери й вікна під віджетом бувають будь-які, тож кожну лінію обведено
# темним контуром, а кольори не залежать від теми програми.

import ctypes
from dataclasses import dataclass

from PySide6.QtCore import QByteArray, QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from interface.app_theme import THEMES, battery_color
from interface.device_icons import DEFAULT_KIND, DEVICE_LABELS, ICON_SHAPES
from translation.language import keep_translated, tr
from interface.window_place import screen_for

COLORS = THEMES["dark"]

# Розміри в логічних пікселях: масштаб Windows Qt врахує сам
MARGIN = 4
# Дуга майже торкається країв комірки, тож між сусідніми досить 2 пікселів
COLUMN_GAP = 2
MAX_COLUMNS = 6

# Дуга починається внизу ліворуч і йде за годинниковою стрілкою (градуси)
ARC_START = 225
ARC_SPAN = 270

# Контур захищає від строкатих шпалер, тож він однаковий для всіх розмірів
OUTLINE = 1.5
# Контур товщає, коли віджет під курсором: його можна тягнути
HOVER_OUTLINE = 2.5

FONT_FAMILIES = ["Segoe UI Variable Display", "Segoe UI", "Arial"]


@dataclass(frozen=True)
class Look:
    """Розміри однієї комірки віджета."""

    cell: QSize
    row_gap: int
    # Середина дуги від лівого й верхнього країв комірки
    arc_center: float
    arc_radius: float
    arc_width: float
    icon_size: float
    icon_line: float
    font_size: int
    # Середина рядка з числом від верху комірки
    text_center: float


# Розмір віджета від 0 до 100. Між цими трьома точками розміри
# змінюються плавно (див. look_for). Цифри й лінії малого зменшено
# не пропорційно: інакше їх важко прочитати
LOOKS = {
    0: Look(QSize(42, 52), 6, 21, 17.5, 3, 18, 1.5, 12, 45),
    40: Look(QSize(56, 66), 8, 28, 24, 4, 24, 1.7, 14, 58),
    100: Look(QSize(76, 88), 10, 38, 33.5, 5, 34, 2.4, 20, 78),
}

# Готові розміри: під цими назвами їх зберігали, поки не було повзунка
SIZE_PRESETS = {"small": 0, "medium": 40, "large": 100}
DEFAULT_SIZE = SIZE_PRESETS["medium"]


def size_value(saved):
    """Збережений розмір: число 0–100 або стара назва."""

    try:
        value = int(SIZE_PRESETS.get(saved, saved))
    except (TypeError, ValueError):
        return DEFAULT_SIZE

    return max(0, min(100, value))


def look_for(size):
    """Розміри комірки для size від 0 до 100."""

    if size in LOOKS:
        return LOOKS[size]

    points = sorted(LOOKS)
    start = max(point for point in points if point < size)
    end = min(point for point in points if point > size)
    low, high = LOOKS[start], LOOKS[end]
    share = (size - start) / (end - start)

    def between(first, second):
        return first + (second - first) * share

    # Парна ширина: тоді середина дуги припадає рівно на межу пікселів
    width = 2 * round(between(low.cell.width(), high.cell.width()) / 2)

    return Look(
        cell=QSize(
            width, round(between(low.cell.height(), high.cell.height()))
        ),
        row_gap=round(between(low.row_gap, high.row_gap)),
        arc_center=width / 2,
        arc_radius=between(low.arc_radius, high.arc_radius),
        arc_width=between(low.arc_width, high.arc_width),
        icon_size=between(low.icon_size, high.icon_size),
        icon_line=between(low.icon_line, high.icon_line),
        font_size=round(between(low.font_size, high.font_size)),
        text_center=between(low.text_center, high.text_center),
    )


# Відступ від кута екрана, поки користувач не перемістив віджет
SCREEN_MARGIN = 24

# Як часто повертати віджет поверх вікон, що відкрилися пізніше (мс)
STAY_ON_TOP_MS = 250

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_NOOWNERZORDER = 0x0200

KIND_ORDER = [*DEVICE_LABELS, DEFAULT_KIND]


def widget_size(count, look=LOOKS[DEFAULT_SIZE]):
    """Розмір віджета для count комірок."""

    columns = min(count, MAX_COLUMNS)
    rows = -(-count // MAX_COLUMNS)

    return QSize(
        2 * MARGIN + columns * look.cell.width() + (columns - 1) * COLUMN_GAP,
        2 * MARGIN + rows * look.cell.height() + (rows - 1) * look.row_gap
    )


def cell_rect(index, look=LOOKS[DEFAULT_SIZE]):

    row, column = divmod(index, MAX_COLUMNS)

    return QRect(
        QPoint(
            MARGIN + column * (look.cell.width() + COLUMN_GAP),
            MARGIN + row * (look.cell.height() + look.row_gap)
        ),
        look.cell
    )


def clamp(rect, area):
    """Лівий верхній кут, з яким віджет цілком видно в area."""

    return QPoint(
        max(area.left(), min(rect.x(), area.right() + 1 - rect.width())),
        max(area.top(), min(rect.y(), area.bottom() + 1 - rect.height()))
    )


def widget_position(saved, size, screens):
    """Де поставити віджет.

    saved: прямокутник, де його лишив користувач, або None.
    screens: повні області екранів, перший — основний.

    Кількість пристроїв змінюється, тож віджет росте від найближчого краю
    екрана: у правій половині правий край лишається на місці.
    """

    index = None

    if isinstance(saved, QRect) and saved.isValid():
        index = screen_for(saved, screens)

    if index is None:
        # Перше ввімкнення, або монітор із віджетом відключили
        area = screens[0]
        saved = QRect(QPoint(0, 0), size)
        saved.moveTopRight(
            area.topRight() + QPoint(-SCREEN_MARGIN, SCREEN_MARGIN)
        )
    else:
        area = screens[index]

    rect = QRect(saved.topLeft(), size)

    if saved.center().x() > area.center().x():
        rect.moveRight(saved.right())

    if saved.center().y() > area.center().y():
        rect.moveBottom(saved.bottom())

    return clamp(rect, area)


class DesktopWidget(QWidget):

    # Подвійний клік
    open_requested = Signal()

    # ПКМ: точка на екрані
    menu_requested = Signal(QPoint)

    # Користувач перетягнув віджет: нове місце
    moved = Signal(QRect)

    def __init__(self, place=None, size=DEFAULT_SIZE):
        """place: збережене місце віджета (QRect) або None;
        size: від 0 до 100."""

        # Tool: без кнопки на панелі задач. Фокус віджет не забирає,
        # тож гра чи інша програма лишається активною
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
        keep_translated(lambda: self.setWindowTitle(tr("Bluetooth Battery: віджет")))
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self._place = place
        self._look = look_for(size)
        self._devices = []
        self._stale = False
        self._hidden = False
        self._hovered = False

        # Перетягування: де натиснули і зсув курсора від кута віджета
        self._pressed_at = None
        self._grab_offset = QPoint()
        self._dragging = False

        self._top_timer = QTimer(self)
        self._top_timer.setInterval(STAY_ON_TOP_MS)
        self._top_timer.timeout.connect(self.keep_on_top)

        self.resize(widget_size(1, self._look))

    # -------------------------
    # Дані
    # -------------------------

    def set_devices(self, devices, stale=False, hidden=False, ordered=False):
        """devices: список {"name", "kind", "battery", "tooltip"}.
        hidden: чи є підключені пристрої, які користувач сховав із віджета.

        ordered: порядок задав користувач, лишаємо його. Інакше він сталий
        (за типом і назвою), щоб значки не мінялися місцями від заряду.
        """

        self._devices = list(devices) if ordered else sorted(
            devices,
            key=lambda item: (KIND_ORDER.index(item["kind"]), item["name"].lower())
        )
        self._stale = stale
        self._hidden = hidden
        self.update_size()

    def set_size(self, size):
        """size: від 0 до 100. Збережене місце не змінюється, тож попередній
        розмір поверне віджет точно туди, де він був."""

        self._look = look_for(size)
        self.update_size()

    def update_size(self):
        self.resize(widget_size(max(1, len(self._devices)), self._look))
        self.update_place()
        self.update()

    # -------------------------
    # Місце на екрані
    # -------------------------

    def update_place(self):
        """Ставить віджет на його місце, навіть якщо екрани змінилися."""

        if self._pressed_at is not None:
            return

        primary = QGuiApplication.primaryScreen()

        if primary is None:
            return

        screens = [primary] + [
            screen for screen in QGuiApplication.screens() if screen != primary
        ]
        position = widget_position(
            self._place, self.size(), [screen.geometry() for screen in screens]
        )

        if position != self.pos():
            self.move(position)

    def keep_on_top(self):
        """Повертає віджет наперед, не забираючи фокус в активного вікна."""

        self.update_place()

        # Не перекриваємо власне меню чи підказку
        if QApplication.activePopupWidget() is not None or QToolTip.isVisible():
            return

        if self.isMinimized():
            self.showNormal()

        ctypes.windll.user32.SetWindowPos(
            ctypes.c_void_p(int(self.winId())), ctypes.c_void_p(HWND_TOPMOST),
            0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER
        )

    def showEvent(self, event):
        super().showEvent(event)
        self.update_place()
        self._top_timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._top_timer.stop()
        self._pressed_at = None
        self._dragging = False

    # -------------------------
    # Миша
    # -------------------------

    def mousePressEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_at = event.globalPosition().toPoint()
            self._grab_offset = self._pressed_at - self.pos()

    def mouseMoveEvent(self, event):

        if self._pressed_at is None:
            return

        cursor = event.globalPosition().toPoint()

        if not self._dragging:
            distance = (cursor - self._pressed_at).manhattanLength()

            if distance < QApplication.startDragDistance():
                return

            self._dragging = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

        screen = QGuiApplication.screenAt(cursor) or self.screen()

        self.move(clamp(
            QRect(cursor - self._grab_offset, self.size()), screen.geometry()
        ))

    def mouseReleaseEvent(self, event):

        if event.button() != Qt.MouseButton.LeftButton:
            return

        self._pressed_at = None

        if self._dragging:
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self._place = QRect(self.pos(), self.size())
            self.moved.emit(self._place)

    def mouseDoubleClickEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:
            self.open_requested.emit()

    def contextMenuEvent(self, event):
        self.menu_requested.emit(event.globalPos())

    def enterEvent(self, event):
        super().enterEvent(event)
        self._hovered = True
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._hovered = False
        self.update()

    def event(self, event):

        # Підказка своя для кожного пристрою
        if event.type() == QEvent.Type.ToolTip:
            QToolTip.showText(event.globalPos(), self.tooltip_at(event.pos()), self)
            return True

        return super().event(event)

    def tooltip_at(self, position):

        if not self._devices:
            return (
                tr("Усі пристрої приховано") if self._hidden
                else tr("Немає підключених пристроїв")
            )

        for index, device in enumerate(self._devices):
            if cell_rect(index, self._look).contains(position):
                return device["tooltip"]

        return ""

    # -------------------------
    # Малювання
    # -------------------------

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        outline = HOVER_OUTLINE if self._hovered else OUTLINE

        if not self._devices:
            self._grab_area(painter, cell_rect(0, self._look))
            self._draw_icon(
                painter, cell_rect(0, self._look), DEFAULT_KIND, COLORS["secondary"], outline
            )
            return

        for index, device in enumerate(self._devices):
            self._draw_device(painter, cell_rect(index, self._look), device, outline)

    def _grab_area(self, painter, cell):
        """Майже невидима заливка: крізь повністю прозорі місця
        Windows пропускає кліки, і влучити в тонкі лінії було б важко."""

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 1))

        # Разом із половиною проміжку, щоб між сусідніми не було щілини
        side = COLUMN_GAP // 2
        painter.drawRect(cell.adjusted(-side, 0, side, 0))

    def _draw_device(self, painter, cell, device, outline):

        battery = device["battery"]

        color = (
            COLORS["secondary"] if self._stale or battery is None
            else battery_color(battery)
        )

        self._grab_area(painter, cell)

        # Дуга: контур, порожня частина, заряд
        self._draw_arc(painter, cell, 100, COLORS["background"], self._look.arc_width + 2 * outline)
        self._draw_arc(painter, cell, 100, COLORS["bar_bg"], self._look.arc_width)

        if battery:
            self._draw_arc(painter, cell, min(battery, 100), color, self._look.arc_width)

        self._draw_icon(painter, cell, device["kind"], color, outline)
        self._draw_text(
            painter, cell, "?" if battery is None else f"{battery}%", color, outline
        )

    def _draw_arc(self, painter, cell, percent, color, width):

        pen = QPen(QColor(color), width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # Кути Qt рахує в 1/16 градуса, проти годинникової стрілки
        painter.drawArc(
            QRectF(
                cell.x() + self._look.arc_center - self._look.arc_radius,
                cell.y() + self._look.arc_center - self._look.arc_radius,
                2 * self._look.arc_radius, 2 * self._look.arc_radius
            ),
            ARC_START * 16, -round(ARC_SPAN * 16 * percent / 100)
        )

    def _draw_icon(self, painter, cell, kind, color, outline):

        shapes = ICON_SHAPES[kind]

        # Поля навколо сітки 24x24, щоб контур не обрізався
        pad = 3
        # Скільки пікселів екрана в одиниці сітки
        scale = self._look.icon_size / 24
        line = self._look.icon_line
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="{-pad} {-pad} {24 + 2 * pad} {24 + 2 * pad}" '
            f'fill="none" stroke-linecap="round" stroke-linejoin="round">'
            f'<g stroke="{COLORS["background"]}" '
            f'stroke-width="{(line + 2 * outline) / scale}">{shapes}</g>'
            f'<g stroke="{color}" stroke-width="{line / scale}">{shapes}</g></svg>'
        )

        size = (24 + 2 * pad) * scale
        offset = self._look.arc_center - size / 2

        QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(
            painter, QRectF(cell.x() + offset, cell.y() + offset, size, size)
        )

    def _draw_text(self, painter, cell, text, color, outline):

        font = QFont()
        font.setFamilies(FONT_FAMILIES)
        font.setWeight(QFont.Weight.Bold)
        font.setPixelSize(self._look.font_size)

        path = QPainterPath()
        path.addText(0, 0, font, text)

        bounds = path.boundingRect()
        path.translate(
            cell.x() + cell.width() / 2 - bounds.center().x(),
            cell.y() + self._look.text_center - bounds.center().y()
        )

        pen = QPen(QColor(COLORS["background"]), 2 * outline)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.strokePath(path, pen)
        painter.fillPath(path, QColor(color))
