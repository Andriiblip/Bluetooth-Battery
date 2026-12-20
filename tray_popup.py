# Маленьке віконце зі станом підключених пристроїв.
# Відкривається кліком по значку в треї, закривається кліком повз нього.

import time

from PySide6.QtCore import Qt, QPoint, QRectF, QSize, Signal
from PySide6.QtGui import QColor, QCursor, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app_theme import battery_color
from device_icons import device_pixmap

POPUP_WIDTH = 300

# Відстань від курсора (значка в треї) і від краю екрана
EDGE_GAP = 12

# Після закриття віконце кілька мілісекунд не відкривається знову:
# клік по значку, коли віконце відкрите, спершу закриває його (клік повз нього),
# і без цієї паузи воно б одразу відкрилося ще раз
REOPEN_PAUSE_S = 0.35


def popup_position(cursor, size, available, gap=EDGE_GAP):
    """Куди поставити віконце: біля курсора, але не за межі екрана."""

    x = cursor.x() - size.width() // 2

    # Панель задач зазвичай унизу: тоді віконце над курсором, інакше під ним
    if cursor.y() > available.center().y():
        y = cursor.y() - size.height() - gap
    else:
        y = cursor.y() + gap

    x = max(
        available.left() + gap,
        min(x, available.right() - size.width() - gap + 1)
    )
    y = max(
        available.top() + gap,
        min(y, available.bottom() - size.height() - gap + 1)
    )

    return QPoint(x, y)


class ElidedLabel(QLabel):
    """Підпис в один рядок: задовгу назву обрізає з трикрапкою,
    а суфікс (наприклад, "— 80%") завжди лишається видимим."""

    def __init__(self, text="", color="#FFFFFF", suffix="", parent=None):
        super().__init__(parent)

        self._text = text
        self._suffix = suffix
        self._color = QColor(color)

        self.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred
        )
        self.setMinimumWidth(0)

    def sizeHint(self):
        metrics = QFontMetrics(self.font())
        return QSize(
            metrics.horizontalAdvance(self._text + self._suffix),
            metrics.height() + 2
        )

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setPen(self._color)
        painter.setFont(self.font())

        metrics = QFontMetrics(self.font())

        suffix_width = metrics.horizontalAdvance(self._suffix)

        name = metrics.elidedText(
            self._text,
            Qt.TextElideMode.ElideRight,
            max(0, self.width() - suffix_width)
        )

        painter.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            name + self._suffix
        )


class BatteryIcon(QWidget):
    """Маленька батарейка: контур і заливка кольором за рівнем заряду."""

    def __init__(self, level, fill_color, outline_color, parent=None):
        super().__init__(parent)

        self.level = level
        self.fill_color = QColor(fill_color)
        self.outline_color = QColor(outline_color)

        self.setFixedSize(32, 16)

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        width, height = self.width(), self.height()

        body = QRectF(1, 1.5, width - 5, height - 3)

        # Контур
        painter.setPen(QPen(self.outline_color, 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(body, 3.5, 3.5)

        # Виступ праворуч
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.outline_color)
        painter.drawRoundedRect(
            QRectF(width - 3.2, height / 2 - 2.6, 2.4, 5.2), 1.2, 1.2
        )

        # Заливка за рівнем заряду
        if self.level is not None and self.level > 0:

            inner = body.adjusted(2.4, 2.4, -2.4, -2.4)
            fill_width = max(2.0, inner.width() * self.level / 100)

            painter.setBrush(self.fill_color)
            painter.drawRoundedRect(
                QRectF(inner.left(), inner.top(), fill_width, inner.height()),
                1.6, 1.6
            )


class TrayPopup(QWidget):

    # Натиснули «Відкрити програму»
    open_requested = Signal()

    def __init__(self):

        # Без батьківського вікна: стиль головного вікна на нього не діє
        super().__init__(
            None,
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(POPUP_WIDTH)

        self._closed_at = 0.0

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self.card = QFrame()
        self.card.setObjectName("trayPopupCard")
        root.addWidget(self.card)

        self.card_layout = QVBoxLayout(self.card)
        self.card_layout.setContentsMargins(16, 14, 16, 8)
        self.card_layout.setSpacing(10)

    # -------------------------
    # Повторне відкриття
    # -------------------------

    def hideEvent(self, event):
        self._closed_at = time.monotonic()
        super().hideEvent(event)

    def recently_closed(self):
        return time.monotonic() - self._closed_at < REOPEN_PAUSE_S

    # -------------------------
    # Вміст
    # -------------------------

    def _remove_widget(self, widget):

        widget.setParent(None)
        widget.deleteLater()

    def _clear_layout(self, layout):

        while layout.count():
            item = layout.takeAt(0)

            widget = item.widget()

            if widget is not None:
                self._remove_widget(widget)

            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _clear(self):
        self._clear_layout(self.card_layout)

    def _icon_label(self, pixmap, size):

        label = QLabel()
        label.setFixedSize(size, size)
        label.setPixmap(pixmap)
        label.setStyleSheet("background: transparent;")

        return label

    def show_devices(self, devices, colors, light, app_pixmap=None, cursor=None):
        """Будує вміст і показує віконце біля курсора.

        devices: список {"name", "kind", "battery"} підключених пристроїв.
        colors: словник кольорів теми (THEMES[...]).
        """

        dpr = self.devicePixelRatioF()

        self.card.setStyleSheet(f"""
            QFrame#trayPopupCard {{
                background-color: {colors['card']};
                border: 1px solid {colors['border']};
                border-radius: 12px;
            }}
            QLabel {{ background: transparent; }}
        """)

        self._clear()

        # Заголовок
        header = QHBoxLayout()
        header.setSpacing(10)

        if app_pixmap is None or app_pixmap.isNull():
            app_pixmap = device_pixmap("other", colors["accent"], 24, dpr)

        header.addWidget(self._icon_label(app_pixmap, 24))

        title = QLabel("Bluetooth Battery")
        title.setStyleSheet(
            f"color: {colors['text']}; font-size: 14px; font-weight: 600;"
        )
        header.addWidget(title)
        header.addStretch()

        self.card_layout.addLayout(header)

        # Пристрої
        if devices:

            for device in devices:
                self.card_layout.addWidget(
                    self._device_row(device, colors, light, dpr)
                )

        else:

            empty = QLabel("Немає підключених пристроїв")
            empty.setStyleSheet(
                f"color: {colors['secondary']}; font-size: 13px; padding: 4px 0;"
            )
            self.card_layout.addWidget(empty)

        # Роздільник
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background-color: {colors['border']};")
        self.card_layout.addWidget(line)

        # Відкрити програму
        open_button = QPushButton("Відкрити програму")
        open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        open_button.setFlat(True)
        open_button.setMinimumHeight(30)
        open_button.setStyleSheet(f"""
            QPushButton {{
                color: {colors['secondary']};
                background-color: transparent;
                border: none;
                border-radius: 6px;
                font-size: 13px;
            }}
            QPushButton:hover {{
                color: {colors['text']};
                background-color: {colors['hover']};
            }}
        """)
        open_button.clicked.connect(self._on_open)
        self.card_layout.addWidget(open_button)

        self.adjustSize()

        # Позиція біля курсора
        cursor = cursor if cursor is not None else QCursor.pos()
        screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()

        self.move(popup_position(cursor, self.size(), screen.availableGeometry()))
        self.show()
        self.raise_()

    def _device_row(self, device, colors, light, dpr):

        row = QWidget()
        row.setStyleSheet("background: transparent;")

        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        battery = device.get("battery")

        layout.addWidget(
            self._icon_label(
                device_pixmap(device.get("kind", "other"), colors["secondary"], 22, dpr),
                22
            )
        )

        # Без заряду показуємо лише назву й порожню батарейку
        suffix = f" — {battery}%" if battery is not None else ""

        name = ElidedLabel(device["name"], colors["text"], suffix)
        name.setFixedHeight(22)
        font = name.font()
        font.setPixelSize(13)
        name.setFont(font)
        layout.addWidget(name, 1)

        layout.addWidget(
            BatteryIcon(
                battery,
                battery_color(battery, light),
                colors["text"]
            )
        )

        return row

    def _on_open(self):
        self.hide()
        self.open_requested.emit()
