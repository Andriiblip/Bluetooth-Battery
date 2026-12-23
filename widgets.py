# Спільні частини інтерфейсу: фоновий потік опитування Bluetooth-пристроїв
# і підпис, що обрізає довгий текст.

import logging

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QLabel, QSizePolicy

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
