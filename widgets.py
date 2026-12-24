# Спільні частини інтерфейсу: фоновий потік опитування Bluetooth-пристроїв,
# рядок-батарея і підпис, що обрізає довгий текст.

import logging

from PySide6.QtCore import QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

from app_theme import THEMES, battery_color, battery_fill
from windows_device_manager import get_bluetooth_devices

logger = logging.getLogger(__name__)


class WindowsMonitorThread(QThread):

    devices_updated = Signal(list)
    monitor_error = Signal(str)

    def run(self):

        try:
            devices = get_bluetooth_devices()
            self.devices_updated.emit(devices)

        except Exception as error:

            logger.exception("Помилка опитування пристроїв Windows")

            self.monitor_error.emit(str(error))


class ElidedLabel(QLabel):
    """Підпис в один рядок: задовгу назву обрізає з трикрапкою."""

    def __init__(self, text="", color="#FFFFFF", parent=None):
        super().__init__(parent)

        self._color = QColor(color)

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

        painter.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            QFontMetrics(self.font()).elidedText(
                self.text(),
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

    def set_state(self, battery, theme, background="card", stale=False):
        """battery: відсотки або None; background: ключ кольору в THEMES;
        stale: дані застарілі, заливка сіра."""

        colors = THEMES[theme]

        self._battery = battery
        self._background = QColor(colors[background])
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
