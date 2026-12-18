# Допоміжні віджети та потік опитування Bluetooth-пристроїв.

from PySide6.QtCore import (
    Qt,
    QThread,
    Signal,
    QPropertyAnimation,
    Property,
    QEasingCurve,
)
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import QCheckBox

from windows_device_manager import get_bluetooth_devices


class WindowsMonitorThread(QThread):

    devices_updated = Signal(list)
    monitor_error = Signal(str)

    def run(self):

        import traceback

        try:
            devices = get_bluetooth_devices()
            self.devices_updated.emit(devices)

        except Exception as error:

            print("\n========== WINDOWS ERROR ==========")
            traceback.print_exc()
            print("===================================\n")

            self.monitor_error.emit(str(error))


class ToggleSwitch(QCheckBox):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)

        self.setFixedSize(52, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.setMouseTracking(True)
        self._hovered = False

        self._knob_position = 4

        self.animation = QPropertyAnimation(
            self,
            b"knobPosition"
        )

        self.animation.setDuration(180)
        self.animation.setEasingCurve(
            QEasingCurve.Type.OutCubic
        )

        self.toggled.connect(self.animate_switch)

    def get_knob_position(self):
        return self._knob_position

    def set_knob_position(self, position):
        self._knob_position = position
        self.update()

    knobPosition = Property(
        float,
        get_knob_position,
        set_knob_position
    )

    def animate_switch(self, checked):

        self.animation.stop()

        self.animation.setStartValue(
            self._knob_position
        )

        self.animation.setEndValue(
            30 if checked else 4
        )

        self.animation.start()

    def mousePressEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self.isChecked())
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):

        painter = QPainter(self)

        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )

        if self.isChecked():
            track_color = QColor(
        "#52D995" if self._hovered else "#43C982"
    )
        else:
            track_color = QColor(
        "#606060" if self._hovered else "#454545"
    )


        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)

        painter.drawRoundedRect(
            0, 1, 52, 26, 13, 13
        )

        painter.setBrush(QColor("#FFFFFF"))

        painter.drawEllipse(
            int(self._knob_position),
            5,
            18,
            18
        )
