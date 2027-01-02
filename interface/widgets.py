# Спільні частини інтерфейсу: фоновий потік опитування Bluetooth-пристроїв,
# рядок-батарея і підпис, що обрізає довгий текст.

import logging
from weakref import WeakKeyDictionary

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import QApplication, QLabel, QSizePolicy, QWidget
from qfluentwidgets import (
    PillPushButton,
    PushButton,
    SwitchButton,
    TogglePushButton,
    isDarkTheme,
    setCustomStyleSheet,
)

from interface.app_theme import LIGHT_THEMES, THEMES, battery_color, battery_fill
from bluetooth.windows_device_manager import get_bluetooth_devices

logger = logging.getLogger(__name__)


class WindowsMonitorThread(QThread):

    # Пристрої й текст помилки, якщо частину з них оновити не вдалося
    devices_updated = Signal(list, str)
    monitor_error = Signal(str)

    def run(self):

        try:
            self.devices_updated.emit(*get_bluetooth_devices())

        except Exception as error:

            logger.exception("Помилка опитування пристроїв Windows")

            self.monitor_error.emit(str(error))


class ElidedLabel(QLabel):
    """Підпис в один рядок: задовгу назву обрізає з трикрапкою."""

    def __init__(self, text="", color="#FFFFFF", parent=None):
        super().__init__(parent)

        self._color = QColor(color)
        self._short = ""

        # Назву пристрою показуємо як є, навіть якщо в ній є теги
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(text)

        # Довгий текст не розтягує вікно: підпис займає лише вільне місце
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred
        )

    def set_color(self, color):
        self._color = QColor(color)
        self.update()

    def set_short(self, text):
        """Що показати, якщо весь текст не вміщується; "" — обрізати його."""

        self._short = text
        self.update()

    def sizeHint(self):
        metrics = QFontMetrics(self.font())
        return QSize(
            metrics.horizontalAdvance(self.text()),
            metrics.height() + 2
        )

    def minimumSizeHint(self):
        return QSize(0, self.sizeHint().height())

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setPen(self._color)
        painter.setFont(self.font())

        metrics = QFontMetrics(self.font())
        text = self.text()

        if self._short and metrics.horizontalAdvance(text) > self.width():
            text = self._short

        painter.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            metrics.elidedText(
                text,
                Qt.TextElideMode.ElideRight,
                self.width()
            )
        )


class NoticeMark(QWidget):
    """Кружок зі знаком оклику: є нова версія програми."""

    def __init__(self, size, ring=False, parent=None):
        """ring: обідок кольору фону, щоб відділити кружок від значка під ним."""

        super().__init__(parent)

        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self._ring = ring
        self._circle = QColor()
        self._background = QColor()

    def set_colors(self, circle, background):
        self._circle = QColor(circle)
        self._background = QColor(background)
        self.update()

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        rect = QRectF(self.rect())

        if self._ring:
            painter.setBrush(self._background)
            painter.drawEllipse(rect)
            rect.adjust(1, 1, -1, -1)

        painter.setBrush(self._circle)
        painter.drawEllipse(rect)

        # Знак малюємо фігурами: шрифт у такому розмірі розмитий
        center = rect.center().x()
        unit = rect.height() / 14

        painter.setBrush(self._background)
        painter.drawRoundedRect(
            QRectF(center - unit, rect.top() + 3 * unit, 2 * unit, 5 * unit),
            unit, unit
        )
        painter.drawEllipse(
            QRectF(center - unit, rect.top() + 9 * unit, 2 * unit, 2 * unit)
        )


class KeyboardFocus:
    """Рамка фокуса — лише коли на елемент перейшли клавішею Tab."""

    _focus_frame = False

    def focusInEvent(self, event):
        self._focus_frame = event.reason() in (
            Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason
        )
        super().focusInEvent(event)

    def shows_focus(self):
        return self.hasFocus() and self._focus_frame


class FocusSwitch(SwitchButton):
    """Перемикач без підпису. Рамка показує фокус клавіатури."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self._accent = QColor()

        self.setOnText("")
        self.setOffText("")
        # Лише сам перемикач: порожній підпис теж займав би місце
        self.label.hide()
        self.setSpacing(0)

        # По 2-3 пікселі навколо — місце для рамки
        self.hBox.setContentsMargins(2, 3, 2, 3)
        self.setFixedSize(
            self.indicator.width() + 4, self.indicator.height() + 6
        )
        self.indicator.installEventFilter(self)

    def set_colors(self, colors):
        self._accent = QColor(colors["accent"])
        self.update()

    def eventFilter(self, obj, event):

        if obj is self.indicator and event.type() in (
            QEvent.Type.FocusIn, QEvent.Type.FocusOut
        ):
            self.update()

        return super().eventFilter(obj, event)

    def paintEvent(self, event):

        # Клік мишею фокуса не дає, тож рамка буває лише після Tab
        if not self.indicator.hasFocus():
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self._accent, 1.5))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(1, 1, -1, -1), 13, 13
        )


class BatteryRow(QWidget):
    """Рядок пристрою, що сам виглядає як батарея.

    Заливка займає стільки ширини, скільки лишилося заряду, а смужка
    вздовж низу повторює її яскравим кольором рівня.
    """

    def __init__(self, radius, strip, dashed=False, parent=None):
        """radius: заокруглення; strip: товщина нижньої смужки;
        dashed: порожній рядок з пунктирною рамкою (не підключено)."""

        super().__init__(parent)

        self._radius = radius
        self._strip = strip
        self._dashed = dashed

        self._battery = None
        self._background = QColor()
        self._border = QColor()
        self._fill = QColor()
        self._edge = QColor()

    def set_state(self, battery, theme, stale=False):
        """battery: відсотки або None; stale: дані застарілі, заливка сіра."""

        colors = THEMES[theme]

        self._battery = battery
        self._background = QColor(colors["card"])
        self._border = QColor(colors["border"])

        if battery is not None:
            self._fill = QColor(
                colors["bar_bg"] if stale else battery_fill(battery, theme)
            )
            self._edge = QColor(
                colors["secondary"] if stale else battery_color(battery, theme)
            )

        self.update()

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect())

        if self._dashed:
            painter.setPen(QPen(self._border, 1, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(
                rect.adjusted(0.5, 0.5, -0.5, -0.5), self._radius, self._radius
            )
            return

        shape = QPainterPath()
        shape.addRoundedRect(rect, self._radius, self._radius)
        painter.fillPath(shape, self._background)

        if not self._battery:
            return

        width = rect.width() * min(self._battery, 100) / 100

        for top, color in (
            (0, self._fill),
            (rect.height() - self._strip, self._edge),
        ):
            part = QPainterPath()
            part.addRect(QRectF(0, top, width, rect.height() - top))
            painter.fillPath(shape.intersected(part), color)


class DeviceRow(BatteryRow):
    """Рядок, який можна перетягнути мишею на інше місце в списку."""

    # Рядок узяли; курсор пересунувся (зсув по вертикалі); рядок відпустили
    drag_started = Signal()
    drag_moved = Signal(int)
    drag_finished = Signal()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._movable = False
        self._pressed_at = None
        self._dragging = False
        self._outline = None

    def set_movable(self, movable):
        """Єдиний рядок у групі переставляти нікуди."""

        self._movable = movable

        if movable:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()

    def set_outline(self, color):
        """Рамка рядка, який тягнуть; None — звичайний вигляд."""

        self._outline = QColor(color) if color else None
        self.update()

    def mousePressEvent(self, event):

        if self._movable and event.button() == Qt.MouseButton.LeftButton:
            self._pressed_at = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event):

        if self._pressed_at is None:
            return

        position = event.globalPosition().toPoint()

        if not self._dragging:
            # Випадкове тремтіння руки під час кліку — ще не перетягування
            distance = (position - self._pressed_at).manhattanLength()

            if distance < QApplication.startDragDistance():
                return

            self._dragging = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.drag_started.emit()

        self.drag_moved.emit(position.y() - self._pressed_at.y())

    def mouseReleaseEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:
            self._release()

    def hideEvent(self, event):
        super().hideEvent(event)
        # Віконце сховали посеред перетягування: кнопку вже не почуємо
        self._release()

    def _release(self):

        self._pressed_at = None

        if self._dragging:
            self._dragging = False
            self.set_movable(self._movable)
            self.drag_finished.emit()

    def paintEvent(self, event):

        if self._outline is None:
            super().paintEvent(event)
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Рядок без заливки пропускав би текст тих, над якими його несуть
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._background)
        painter.drawRoundedRect(self.rect(), self._radius, self._radius)
        painter.end()

        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self._outline, 1.5))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(1, 1, -1, -1), self._radius, self._radius
        )


class RowDrag:
    """Рядок DeviceRow, який саме тягнуть списком layout.

    Рядок вийнято зі списку, а його місце тримає порожній віджет.
    Рядки списку мають бути однакові заввишки.
    """

    def __init__(self, card, layout, scroll, outline):

        self.card = card
        self._layout = layout
        self._scroll = scroll

        index = layout.indexOf(card)
        self._step = card.height() + layout.spacing()
        # Де в списку перше місце
        self._top = card.y() - index * self._step
        self._start = card.y() - scroll.verticalScrollBar().value()

        self._gap = QWidget()
        self._gap.setFixedHeight(card.height())

        layout.removeWidget(card)
        layout.insertWidget(index, self._gap)

        card.set_outline(outline)
        card.raise_()

    def move(self, offset):
        """offset: на скільки курсор відійшов від початку."""

        last = self._layout.count() - 1
        y = self._start + offset + self._scroll.verticalScrollBar().value()
        y = max(0, min(y - self._top, last * self._step))

        self.card.move(self.card.x(), self._top + y)

        # Довгий список прокручується за рядком
        self._scroll.ensureWidgetVisible(self.card, 0, 8)

        index = round(y / self._step)

        if self._layout.indexOf(self._gap) != index:
            self._layout.removeWidget(self._gap)
            self._layout.insertWidget(index, self._gap)

    def finish(self):
        """Ставить рядок на вибране місце."""

        index = self._layout.indexOf(self._gap)
        self._layout.removeWidget(self._gap)
        self._gap.deleteLater()
        self._layout.insertWidget(index, self.card)
        self.card.set_outline(None)


# -------------------------
# Віджети бібліотеки в кольорах світлої та кремової тем
# -------------------------
# Бібліотека знає лише один світлий режим, а таких тем у нас дві. Тому віджет
# з власними кольорами оновлюємо, коли світла тема змінюється на кремову чи
# навпаки. Між світлим і темним режимом бібліотека перемикає сама.

_light_theme = "cream"

# Віджет -> функція, що задає йому кольори. Видалені віджети зникають самі
_LIGHT_WIDGETS = WeakKeyDictionary()


def light_colors():
    """Кольори для світлого режиму бібліотеки."""

    return THEMES[_light_theme]


def follow_light_theme(widget, paint):
    """Викликає paint(widget) зараз і після кожної зміни світлої теми."""

    _LIGHT_WIDGETS[widget] = paint
    paint(widget)


def set_light_theme(theme_key):
    """Викликати під час зміни теми. Темні теми нічого тут не змінюють."""

    global _light_theme

    if theme_key not in LIGHT_THEMES or theme_key == _light_theme:
        return

    _light_theme = theme_key

    for widget, paint in list(_LIGHT_WIDGETS.items()):
        try:
            paint(widget)
        except RuntimeError:
            # Віджет уже видалено разом зі сторінкою
            _LIGHT_WIDGETS.pop(widget, None)


def light_button_style():

    c = light_colors()

    return f"""
        PushButton {{
            color: {c['text']};
            background-color: {c['button']};
            border: 1px solid {c['button_border']};
            border-radius: 6px;
        }}
        PushButton:hover {{
            background-color: {c['hover']};
        }}
        PushButton:pressed {{
            background-color: {c['bar_bg']};
        }}
    """


def make_button(text=""):
    """Звичайна кнопка."""

    button = PushButton(text)
    follow_light_theme(button, _paint_button)

    return button


def _paint_button(button):

    # Вигляд неактивної кнопки, якщо його задала style_disabled
    extra = getattr(button, "disabled_style", "")
    setCustomStyleSheet(button, light_button_style() + extra, extra)


def style_line_edit(edit, colors):
    """Поле введення в кольорах теми."""

    border = colors.get("button_border", colors["border"])
    qss = f"""
        LineEdit, LineEdit:hover {{
            color: {colors['text']};
            background-color: {colors['background']};
            border: 1px solid {border};
            border-bottom: 1px solid {colors['secondary']};
            border-radius: 5px;
            padding: 0 10px;
        }}
        LineEdit:focus, LineEdit:focus:hover {{
            background-color: {colors['background']};
            border-bottom: 2px solid {colors['accent']};
        }}
    """
    setCustomStyleSheet(edit, qss, qss)
    edit.setCustomFocusedBorderColor(colors["accent"], colors["accent"])

    palette = edit.palette()
    palette.setColor(
        QPalette.ColorRole.PlaceholderText, QColor(colors["secondary"])
    )
    edit.setPalette(palette)


def style_disabled(button, colors):
    """Неактивна кнопка лишається читабельною (у бібліотеки вона надто бліда)."""

    qss = f"""
        PushButton:disabled {{
            color: {colors['secondary']};
            background-color: {colors['card']};
            border: 1px solid {colors['border']};
        }}
    """
    # Акцентна кнопка (підклас) має власні кольори
    if type(button) is PushButton:
        button.disabled_style = qss
        follow_light_theme(button, _paint_button)
    else:
        setCustomStyleSheet(button, qss, qss)


def plain(label):
    """Підпис бібліотеки з основним кольором тексту."""

    follow_light_theme(label, lambda label: label.setTextColor(
        QColor(light_colors()["text"]), QColor("#FFFFFF")
    ))

    return label


class PillButton(PillPushButton):
    """Заокруглена кнопка вибору: невибрана в бібліотеки холодно-сіра."""

    def paintEvent(self, event):

        if self.isChecked() or isDarkTheme():
            super().paintEvent(event)
            return

        c = light_colors()

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(c["button_border"]))
        painter.setBrush(QColor(c["hover" if self.isHover else "button"]))

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        painter.end()

        # Лише напис: без фону з PillPushButton
        TogglePushButton.paintEvent(self, event)
