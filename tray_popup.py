# Маленьке віконце зі станом підключених пристроїв у стилі Windows 11.
# Відкривається кліком по значку в треї, закривається кліком повз нього.

import time

from PySide6.QtCore import QByteArray, Qt, QPoint, QRectF, QSize, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app_theme import battery_color
from device_icons import device_pixmap

POPUP_WIDTH = 340
POPUP_RADIUS = 8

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
    """Підпис в один рядок: задовгу назву обрізає з трикрапкою."""

    def __init__(self, text="", color="#FFFFFF", parent=None):
        super().__init__(parent)

        self._text = text
        self._color = QColor(color)

        self.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred
        )
        self.setMinimumWidth(0)

    def sizeHint(self):
        metrics = QFontMetrics(self.font())
        return QSize(
            metrics.horizontalAdvance(self._text),
            metrics.height() + 2
        )

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setPen(self._color)
        painter.setFont(self.font())

        metrics = QFontMetrics(self.font())

        painter.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            metrics.elidedText(
                self._text,
                Qt.TextElideMode.ElideRight,
                self.width()
            )
        )


class LevelBar(QWidget):
    """Тонка смужка заряду: трек і заповнена частина кольором рівня."""

    def __init__(self, level, color, track, parent=None):
        super().__init__(parent)

        self.level = level
        self.color = QColor(color)
        self.track = QColor(*track)

        self.setFixedHeight(4)

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        rect = QRectF(self.rect())

        painter.setBrush(self.track)
        painter.drawRoundedRect(rect, 2, 2)

        if self.level:
            filled = QRectF(rect)
            filled.setWidth(max(4.0, rect.width() * min(self.level, 100) / 100))

            painter.setBrush(self.color)
            painter.drawRoundedRect(filled, 2, 2)


class PopupSurface(QFrame):
    """Фон віконця: заокруглена картка з рамкою і нижньою смугою."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.background = QColor("#2C2C2C")
        self.footer = QColor("#202020")
        self.border = QColor("#3D3D3D")
        self.footer_top = 0

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        shape = QPainterPath()
        shape.addRoundedRect(rect, POPUP_RADIUS, POPUP_RADIUS)

        painter.fillPath(shape, self.background)

        # Нижня смуга з кнопкою — трохи темніша, як у Windows 11
        if self.footer_top > 0:
            painter.save()
            painter.setClipPath(shape)
            painter.fillRect(
                QRectF(0, self.footer_top, self.width(), self.height()),
                self.footer
            )
            painter.setPen(QPen(self.border, 1))
            painter.drawLine(0, self.footer_top, self.width(), self.footer_top)
            painter.restore()

        painter.setPen(QPen(self.border, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(shape)


class TrayPopup(QWidget):

    # Натиснули «Відкрити програму»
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
        self.card.setObjectName("trayPopupCard")
        root.addWidget(self.card)

        self.card_layout = QVBoxLayout(self.card)
        self.card_layout.setContentsMargins(0, 0, 0, 0)
        self.card_layout.setSpacing(0)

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

    def _icon_label(self, pixmap, size, style=""):

        label = QLabel()
        label.setFixedSize(size, size)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setPixmap(pixmap)
        label.setStyleSheet(style or "background: transparent;")

        return label

    def show_devices(
        self,
        devices,
        colors,
        theme,
        app_pixmap=None,
        cursor=None,
        updated_text="",
    ):
        """Будує вміст і показує віконце біля курсора.

        devices: список {"name", "kind", "battery"} підключених пристроїв.
        colors: словник кольорів теми (THEMES[...]).
        theme: ключ теми ("dark", "light", "copper") — для кольорів заряду.
        updated_text: напис унизу, наприклад «Оновлено о 12:31».
        """

        dpr = self.devicePixelRatioF()

        self.card.background = QColor(colors["popup"])
        self.card.footer = QColor(colors["popup_footer"])
        self.card.border = QColor(colors["border"])

        self.card.setStyleSheet(f"""
            QLabel {{ background: transparent; color: {colors['text']}; }}
        """)

        self._clear_layout(self.card_layout)

        # Заголовок: значок, назва, кнопка налаштувань
        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 12, 10, 6)
        header_layout.setSpacing(10)

        if app_pixmap is None or app_pixmap.isNull():
            app_pixmap = device_pixmap("other", colors["accent"], 16, dpr)

        header_layout.addWidget(self._icon_label(app_pixmap, 16))

        title = QLabel("Bluetooth Battery")
        title.setStyleSheet("font-size: 14px; font-weight: 600;")
        header_layout.addWidget(title, 1)

        settings_button = QToolButton()
        settings_button.setToolTip("Налаштування")
        settings_button.setFixedSize(32, 32)
        settings_button.setIcon(
            _gear_icon(colors["text"], dpr)
        )
        settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_button.setStyleSheet(f"""
            QToolButton {{
                background: transparent;
                border: none;
                border-radius: 4px;
            }}
            QToolButton:hover {{ background-color: {colors['hover']}; }}
        """)
        settings_button.clicked.connect(self._on_settings)
        header_layout.addWidget(settings_button)

        self.card_layout.addWidget(header)

        # Пристрої
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(8, 0, 8, 8)
        body_layout.setSpacing(2)

        if devices:

            for device in devices:
                body_layout.addWidget(
                    self._device_row(device, colors, theme, dpr)
                )

        else:

            empty = QLabel("Немає підключених пристроїв")
            empty.setStyleSheet(
                f"color: {colors['secondary']}; font-size: 13px; padding: 8px;"
            )
            body_layout.addWidget(empty)

        self.card_layout.addWidget(body)

        # Нижня смуга: час оновлення й кнопка
        footer = QWidget()
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(16, 12, 16, 12)
        footer_layout.setSpacing(12)

        updated = QLabel(updated_text or "")
        updated.setStyleSheet(
            f"color: {colors['secondary']}; font-size: 12px;"
        )
        footer_layout.addWidget(updated, 1)

        open_button = QPushButton("Відкрити програму")
        open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        open_button.setMinimumHeight(32)
        open_button.setStyleSheet(f"""
            QPushButton {{
                color: {colors['text']};
                background-color: {colors['card']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 0 14px;
                font-size: 14px;
            }}
            QPushButton:hover {{
                background-color: {colors['hover']};
            }}
        """)
        open_button.clicked.connect(self._on_open)
        footer_layout.addWidget(open_button)

        self.card_layout.addWidget(footer)

        self.adjustSize()

        # Де починається нижня смуга (для фону)
        self.card.footer_top = footer.geometry().top()
        self.card.update()

        # Позиція біля курсора
        cursor = cursor if cursor is not None else QCursor.pos()
        screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()

        self.move(popup_position(cursor, self.size(), screen.availableGeometry()))
        self.show()
        self.raise_()

        # Геометрія відома лише після показу: уточнюємо межу нижньої смуги
        self.card.footer_top = footer.geometry().top()
        self.card.update()

    def _device_row(self, device, colors, theme, dpr):

        row = QWidget()

        layout = QHBoxLayout(row)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(12)

        battery = device.get("battery")
        color = battery_color(battery, theme)

        # Значок пристрою в колі
        layout.addWidget(
            self._icon_label(
                device_pixmap(device.get("kind", "other"), colors["text"], 16, dpr),
                32,
                f"background-color: {colors['icon_bg']}; border-radius: 16px;"
            )
        )

        # Назва з відсотком, під ними смужка
        text = QVBoxLayout()
        text.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)

        name = ElidedLabel(device["name"], colors["text"])
        name.setFixedHeight(20)
        font = name.font()
        font.setPixelSize(14)
        name.setFont(font)
        top.addWidget(name, 1)

        percent = QLabel(f"{battery}%" if battery is not None else "--%")
        percent.setStyleSheet(
            f"color: {color}; font-size: 14px; font-weight: 600;"
        )
        top.addWidget(percent)

        text.addLayout(top)
        text.addWidget(LevelBar(battery, color, colors["bar_bg_rgba"]))

        layout.addLayout(text, 1)

        return row

    def _on_open(self):
        self.hide()
        self.open_requested.emit()

    def _on_settings(self):
        self.hide()
        self.settings_requested.emit()


def _gear_icon(color, dpr):
    """Значок шестерні для кнопки налаштувань."""

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none" '
        f'stroke="{color}" stroke-width="1.2" stroke-linecap="round">'
        '<circle cx="8" cy="8" r="2.2"/>'
        '<path d="M8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.4 3.4l1.4 1.4'
        'M11.2 11.2l1.4 1.4M3.4 12.6l1.4-1.4M11.2 4.8l1.4-1.4"/></svg>'
    )

    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))

    pixels = max(1, int(round(16 * dpr)))
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()

    pixmap.setDevicePixelRatio(dpr)

    return QIcon(pixmap)
