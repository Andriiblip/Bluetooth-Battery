# Маленьке віконце зі станом підключених пристроїв у стилі Windows 11.
# Відкривається кліком по значку в треї, закривається кліком повз нього.

import time

from PySide6.QtCore import Qt, QPoint, QRectF, QSize, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from qfluentwidgets import FluentIcon, SmoothScrollArea

from app_theme import battery_color
from device_icons import device_pixmap
from widgets import BatteryRow, ElidedLabel, NoticeMark

POPUP_WIDTH = 340
POPUP_RADIUS = 12

# Рядок пристрою; якщо пристроїв більше за MAX_ROWS, список прокручується
ROW_HEIGHT = 48
ROW_GAP = 6
MAX_ROWS = 6

# Відстань від курсора (значка в треї) і від краю екрана
EDGE_GAP = 10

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


class PopupSurface(QFrame):
    """Фон віконця: заокруглена картка з рамкою."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.background = QColor()
        self.border = QColor()

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.setPen(QPen(self.border, 1))
        painter.setBrush(self.background)
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
            POPUP_RADIUS, POPUP_RADIUS
        )


class TrayPopup(QWidget):

    # Натиснули «Відкрити»
    open_requested = Signal()

    # Натиснули значок налаштувань у заголовку
    settings_requested = Signal()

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

        self.card = PopupSurface()
        root.addWidget(self.card)

        self.card_layout = QVBoxLayout(self.card)
        self.card_layout.setContentsMargins(8, 8, 8, 8)
        self.card_layout.setSpacing(8)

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

    def _clear_layout(self, layout):

        while layout.count():
            item = layout.takeAt(0)

            widget = item.widget()

            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _icon_label(self, pixmap, size):

        label = QLabel()
        label.setFixedSize(size, size)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setPixmap(pixmap)
        label.setStyleSheet("background: transparent;")

        return label

    def show_devices(
        self,
        devices,
        colors,
        theme,
        cursor=None,
        updated_text="",
        update_failed=False,
        settings_tip="Налаштування",
        new_version=False,
    ):
        """Будує вміст і показує віконце біля курсора.

        devices: список {"name", "kind", "battery"} підключених пристроїв.
        colors: словник кольорів теми (THEMES[...]).
        theme: ключ теми ("dark", "light", "copper") — для кольорів заряду.
        updated_text: напис угорі, наприклад «Оновлено о 12:31».
        update_failed: останнє оновлення не вдалося: напис виділяємо, заряд сірий.
        settings_tip: підказка шестерні.
        new_version: вийшла нова версія, на шестерні стоїть знак оклику.
        """

        dpr = self.devicePixelRatioF()

        self.card.background = QColor(colors["popup"])
        self.card.border = QColor(colors["border"])

        self.card.setStyleSheet(f"""
            QLabel {{ background: transparent; color: {colors['text']}; }}
        """)

        self._clear_layout(self.card_layout)

        # Заголовок: час оновлення й кнопка налаштувань
        header = QHBoxLayout()
        header.setContentsMargins(4, 0, 0, 0)
        header.setSpacing(8)

        updated = QLabel(updated_text or "")
        updated.setWordWrap(True)
        updated_color = (
            battery_color(0, theme) if update_failed else colors["secondary"]
        )
        updated.setStyleSheet(f"color: {updated_color}; font-size: 12px;")
        header.addWidget(updated, 1)

        settings_button = QToolButton()
        settings_button.setToolTip(settings_tip)
        settings_button.setAccessibleName(settings_tip)
        settings_button.setFixedSize(32, 32)
        # Той самий значок, що й у кнопки «Налаштування» у вікні програми
        settings_button.setIcon(
            FluentIcon.SETTING.icon(color=QColor(colors["text"]))
        )
        settings_button.setIconSize(QSize(16, 16))
        settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_button.setStyleSheet(f"""
            QToolButton {{
                background: transparent;
                border: none;
                border-radius: 6px;
            }}
            QToolButton:hover {{ background-color: {colors['hover']}; }}
        """)
        settings_button.clicked.connect(self._on_settings)
        header.addWidget(settings_button)

        if new_version:
            mark = NoticeMark(16, True, settings_button)
            mark.set_colors(colors["notice"], colors["popup"])
            mark.move(16, 0)

        self.card_layout.addLayout(header)

        # Пристрої
        if devices:
            self.card_layout.addWidget(
                self._device_list(devices, colors, theme, dpr, update_failed)
            )

        else:

            empty = QLabel("Немає підключених пристроїв")
            empty.setFixedHeight(ROW_HEIGHT)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(
                f"color: {colors['secondary']}; font-size: 13px;"
            )
            self.card_layout.addWidget(empty)

        open_button = QPushButton("Відкрити")
        open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        open_button.setMinimumHeight(32)
        open_button.setStyleSheet(f"""
            QPushButton {{
                color: {colors['text']};
                background-color: {colors['background']};
                border: 1px solid {colors['border']};
                border-radius: 6px;
                padding: 0 14px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {colors['hover']};
            }}
        """)
        open_button.clicked.connect(self._on_open)
        self.card_layout.addWidget(open_button)

        # Попередній вміст міг бути вищим: спершу перераховуємо розміри
        self.card_layout.activate()
        self.adjustSize()

        # Позиція біля курсора
        cursor = cursor if cursor is not None else QCursor.pos()
        screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()

        self.move(popup_position(cursor, self.size(), screen.availableGeometry()))
        self.show()
        self.raise_()

    def _device_list(self, devices, colors, theme, dpr, stale):

        content = QWidget()
        content.setObjectName("popupList")
        content.setStyleSheet("#popupList { background: transparent; }")

        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(ROW_GAP)

        for device in devices:
            layout.addWidget(self._device_row(device, colors, theme, dpr, stale))

        if len(devices) <= MAX_ROWS:
            return content

        # Праворуч місце для смуги прокрутки, щоб вона не закривала відсотки
        layout.setContentsMargins(0, 0, 10, 0)

        scroll = SmoothScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        scroll.setStyleSheet("background: transparent; border: none;")
        scroll.setWidget(content)
        scroll.setFixedHeight(MAX_ROWS * (ROW_HEIGHT + ROW_GAP) - ROW_GAP)

        return scroll

    def _device_row(self, device, colors, theme, dpr, stale):

        battery = device.get("battery")

        row = BatteryRow(radius=8, strip=3)
        row.setFixedHeight(ROW_HEIGHT)
        row.set_state(battery, theme, background="background", stale=stale)

        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(10)

        layout.addWidget(self._icon_label(
            device_pixmap(device.get("kind", "other"), colors["text"], 20, dpr),
            20
        ))

        name = ElidedLabel(device["name"], colors["text"])
        font = name.font()
        font.setPixelSize(14)
        name.setFont(font)
        layout.addWidget(name, 1)

        if battery is None:
            level = QLabel("Немає даних")
            level.setStyleSheet(f"color: {colors['secondary']}; font-size: 13px;")
        else:
            level = QLabel(f"{battery}%")
            level.setStyleSheet(
                f"color: {colors['text']}; font-size: 20px; font-weight: 600;"
            )

        layout.addWidget(level)

        return row

    def _on_open(self):
        self.hide()
        self.open_requested.emit()

    def _on_settings(self):
        self.hide()
        self.settings_requested.emit()
