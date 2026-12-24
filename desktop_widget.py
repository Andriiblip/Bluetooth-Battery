# Віджет заряду поверх усіх вікон: значки пристроїв із дугою заряду й
# відсотками, без фону й рамки.
#
# Шпалери й вікна під віджетом бувають будь-які, тож кожну лінію обведено
# темним контуром, а кольори не залежать від теми програми.

import ctypes

from PySide6.QtCore import QByteArray, QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from app_theme import THEMES, battery_color
from device_icons import DEFAULT_KIND, DEVICE_LABELS, ICON_SHAPES
from window_place import screen_for

COLORS = THEMES["dark"]

# Розміри в логічних пікселях: масштаб Windows Qt врахує сам
MARGIN = 4
CELL = QSize(56, 66)
CELL_GAP = 8
MAX_COLUMNS = 6

ARC_CENTER = 28
ARC_RADIUS = 24
ARC_WIDTH = 4
# Дуга починається внизу ліворуч і йде за годинниковою стрілкою (градуси)
ARC_START = 225
ARC_SPAN = 270

ICON_SIZE = 24
ICON_LINE = 1.7
OUTLINE = 1.5
# Контур товщає, коли віджет під курсором: його можна тягнути
HOVER_OUTLINE = 2.5

FONT_FAMILIES = ["Segoe UI Variable Display", "Segoe UI", "Arial"]
FONT_SIZE = 14
# Середина рядка з числом від верху комірки
TEXT_CENTER = 58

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


def widget_size(count):
    """Розмір віджета для count комірок."""

    columns = min(count, MAX_COLUMNS)
    rows = -(-count // MAX_COLUMNS)

    return QSize(
        2 * MARGIN + columns * CELL.width() + (columns - 1) * CELL_GAP,
        2 * MARGIN + rows * CELL.height() + (rows - 1) * CELL_GAP
    )


def cell_rect(index):

    row, column = divmod(index, MAX_COLUMNS)

    return QRect(
        QPoint(
            MARGIN + column * (CELL.width() + CELL_GAP),
            MARGIN + row * (CELL.height() + CELL_GAP)
        ),
        CELL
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

    def __init__(self, place=None):
        """place: збережене місце віджета (QRect) або None."""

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
        self.setWindowTitle("Bluetooth Battery: віджет")
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self._place = place
        self._devices = []
        self._stale = False
        self._hovered = False

        # Перетягування: де натиснули і зсув курсора від кута віджета
        self._pressed_at = None
        self._grab_offset = QPoint()
        self._dragging = False

        self._top_timer = QTimer(self)
        self._top_timer.setInterval(STAY_ON_TOP_MS)
        self._top_timer.timeout.connect(self.keep_on_top)

        self.resize(widget_size(1))

    # -------------------------
    # Дані
    # -------------------------

    def set_devices(self, devices, stale=False):
        """devices: список {"name", "kind", "battery", "tooltip"}.

        Порядок сталий (за типом і назвою), щоб значки не мінялися місцями.
        """

        self._devices = sorted(
            devices,
            key=lambda item: (KIND_ORDER.index(item["kind"]), item["name"].lower())
        )
        self._stale = stale

        self.resize(widget_size(max(1, len(self._devices))))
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
            return "Немає підключених пристроїв"

        for index, device in enumerate(self._devices):
            if cell_rect(index).contains(position):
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
            self._grab_area(painter, cell_rect(0))
            self._draw_icon(
                painter, cell_rect(0), DEFAULT_KIND, COLORS["secondary"], outline
            )
            return

        for index, device in enumerate(self._devices):
            self._draw_device(painter, cell_rect(index), device, outline)

    def _grab_area(self, painter, cell):
        """Майже невидима заливка: крізь повністю прозорі місця
        Windows пропускає кліки, і влучити в тонкі лінії було б важко."""

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 1))
        painter.drawRoundedRect(cell, 8, 8)

    def _draw_device(self, painter, cell, device, outline):

        battery = device["battery"]

        color = (
            COLORS["secondary"] if self._stale or battery is None
            else battery_color(battery)
        )

        self._grab_area(painter, cell)

        # Дуга: контур, порожня частина, заряд
        self._draw_arc(painter, cell, 100, COLORS["background"], ARC_WIDTH + 2 * outline)
        self._draw_arc(painter, cell, 100, COLORS["bar_bg"], ARC_WIDTH)

        if battery:
            self._draw_arc(painter, cell, min(battery, 100), color, ARC_WIDTH)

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
                cell.x() + ARC_CENTER - ARC_RADIUS,
                cell.y() + ARC_CENTER - ARC_RADIUS,
                2 * ARC_RADIUS, 2 * ARC_RADIUS
            ),
            ARC_START * 16, -round(ARC_SPAN * 16 * percent / 100)
        )

    def _draw_icon(self, painter, cell, kind, color, outline):

        shapes = ICON_SHAPES[kind]

        # Поля навколо сітки 24x24, щоб контур не обрізався
        pad = 3
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="{-pad} {-pad} {24 + 2 * pad} {24 + 2 * pad}" '
            f'fill="none" stroke-linecap="round" stroke-linejoin="round">'
            f'<g stroke="{COLORS["background"]}" '
            f'stroke-width="{ICON_LINE + 2 * outline}">{shapes}</g>'
            f'<g stroke="{color}" stroke-width="{ICON_LINE}">{shapes}</g></svg>'
        )

        size = ICON_SIZE + 2 * pad
        offset = ARC_CENTER - size / 2

        QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(
            painter, QRectF(cell.x() + offset, cell.y() + offset, size, size)
        )

    def _draw_text(self, painter, cell, text, color, outline):

        font = QFont()
        font.setFamilies(FONT_FAMILIES)
        font.setWeight(QFont.Weight.Bold)
        font.setPixelSize(FONT_SIZE)

        path = QPainterPath()
        path.addText(0, 0, font, text)

        bounds = path.boundingRect()
        path.translate(
            cell.x() + cell.width() / 2 - bounds.center().x(),
            cell.y() + TEXT_CENTER - bounds.center().y()
        )

        pen = QPen(QColor(COLORS["background"]), 2 * outline)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.strokePath(path, pen)
        painter.fillPath(path, QColor(color))
