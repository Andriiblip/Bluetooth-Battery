# Віконце програми біля трею: сторінки, нижні кнопки, повідомлення,
# фон і правила, коли віконце закривається саме.
#
# TrayWindow — основа для BluetoothMonitor (window.py), який додає сторінки.

import ctypes

from ctypes import wintypes

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from qfluentwidgets import (
    FluentIcon,
    LineEdit,
    PrimaryPushButton,
    TransparentToolButton,
)
from qfluentwidgets.common.font import getFont

from interface.app_theme import battery_fill
from translation.language import keep_translated, tr
from core.notification_windows import notification_under_cursor
from interface.widgets import (
    ElidedLabel,
    KeyboardFocus,
    NoticeMark,
    make_button,
    style_disabled,
    style_line_edit,
)
from core.windows_version import is_windows_11

POPUP_WIDTH = 400
POPUP_RADIUS = 8

# Найбільша висота; на малому екрані віконце нижче, а сторінка прокручується
PAGE_HEIGHT = 560

HEADER_HEIGHT = 48
FOOTER_HEIGHT = 56
BAND_HEIGHT = 40

# Поля сторінок: разом із рамкою віконця виходить 12
SIDE_MARGIN = 11
BOTTOM_MARGIN = 10

# PIN-код старих Bluetooth-пристроїв має до 16 знаків
PIN_MAX_LENGTH = 16

# Кнопка закриття стоїть поверх усіх сторінок у правому верхньому куті
CLOSE_SIZE = 32
CLOSE_MARGIN = 7

# Скільки місця праворуч лишають для неї шапки сторінок
CLOSE_SPACE = CLOSE_MARGIN + CLOSE_SIZE + 8

# Відстань від курсора (значка в треї) і від краю екрана
EDGE_GAP = 10

# Як часто перевіряти, чи натиснули мишею поза віконцем (мс)
WATCH_INTERVAL_MS = 40

# Скільки після відпускання кнопки миші чекати на клік від значка в треї (мс)
ICON_CLICK_WAIT_MS = 400

# Кути віконця у Windows 11: заокруглені
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2

VK_LBUTTON = 1
VK_RBUTTON = 2

user32 = ctypes.WinDLL("user32")
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short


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


def clock_corner(screen):
    """Точка біля годинника: там віконце стоїть, коли відкрите не зі значка."""

    area, available = screen.geometry(), screen.availableGeometry()

    if available.top() > area.top():
        return available.topRight()

    if available.left() > area.left():
        return available.bottomLeft()

    return available.bottomRight()


def mouse_pressed(*buttons):
    return any(user32.GetAsyncKeyState(button) & 0x8000 for button in buttons)


def mouse_clicked(*buttons):
    """Чи натиснута кнопка зараз або була натиснута після минулої перевірки.

    Швидкий дотик до тачпада коротший за WATCH_INTERVAL_MS.
    """

    # Список, а не генератор: перевірити треба кожну кнопку
    return any([user32.GetAsyncKeyState(button) & 0x8001 for button in buttons])


class CloseButton(KeyboardFocus, QAbstractButton):
    """Хрестик у кутку віконця. Не червоний: програма працює далі."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self._colors = None

        self.setFixedSize(CLOSE_SIZE, CLOSE_SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def set_colors(self, colors):
        self._colors = colors
        self.update()

    def paintEvent(self, event):

        colors = self._colors

        if colors is None:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect())
        active = self.isDown() or self.underMouse()

        if active:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(
                QColor(colors["border" if self.isDown() else "hover"])
            )
            painter.drawRoundedRect(rect, 6, 6)

        if self.shows_focus():
            painter.setPen(QPen(QColor(colors["accent"]), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)

        color = QColor(colors["text" if active else "secondary"])

        FluentIcon.CLOSE.icon(color=color).paint(
            painter, self.rect().adjusted(10, 10, -10, -10)
        )


class NavButton(KeyboardFocus, QAbstractButton):
    """Кнопка внизу віконця: значок, назва й риска під вибраною сторінкою."""

    def __init__(self, icon, parent=None):
        super().__init__(parent)

        self._icon = icon
        self._colors = None
        self._mark = None

        self.setCheckable(True)
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def set_text(self, text):
        self.setText(text)
        self.setAccessibleName(text)
        # Напис стоїть по центру, тож зсувається і значок
        self._place_mark()

    def set_colors(self, colors):
        self._colors = colors
        self.update()

    def _content(self):
        """Де стоять значок і напис."""

        width = 24 + self.fontMetrics().horizontalAdvance(self.text())
        return (self.width() - width) // 2

    def set_mark(self, mark):
        """Знак на правому верхньому куті значка."""

        self._mark = mark
        self._place_mark()

    def _place_mark(self):
        if self._mark is not None:
            self._mark.move(self._content() + 8, 4)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_mark()

    def nextCheckState(self):
        # Вибрану сторінку задає лише сам перехід на неї (switchTo)
        pass

    def paintEvent(self, event):

        colors = self._colors

        if colors is None:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        selected = self.isChecked()
        rect = QRectF(self.rect())

        painter.setPen(Qt.PenStyle.NoPen)

        if selected or self.underMouse():
            painter.setBrush(QColor(colors["hover"]))
            painter.drawRoundedRect(rect, 6, 6)

        if selected:
            painter.setBrush(QColor(colors["accent"]))
            painter.drawRoundedRect(
                QRectF(rect.center().x() - 12, rect.bottom() - 3, 24, 3),
                1.5, 1.5
            )

        if self.shows_focus():
            painter.setPen(QPen(QColor(colors["accent"]), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)

        color = QColor(colors["text" if selected else "secondary"])
        left = self._content()

        self._icon.icon(color=color).paint(
            painter, QRect(left, (self.height() - 16) // 2, 16, 16)
        )

        painter.setPen(color)
        painter.setFont(self.font())
        painter.drawText(
            self.rect().adjusted(left + 24, 0, 0, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.text()
        )


class TrayWindow(QWidget):

    def __init__(self):

        # Tool: без кнопки на панелі задач. Не Popup: такі вікна закриваються
        # від будь-якого кліку поза ними, навіть під час підключення пристрою
        QWidget.__init__(
            self,
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
        )

        # Прозорі лише кути за заокругленою рамкою (для Windows 10)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self._background = QColor()
        self._border = QColor()

        # Значок чи кут екрана, біля якого стоїть віконце
        self._anchor = None

        self._mouse_down = False
        self._menu_open = False
        self._over_notification = False

        # Віконце закрив клік по значку в треї: сам цей клік
        # не має відкрити його знову
        self._ignore_icon_click = False

        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(WATCH_INTERVAL_MS)
        self._watch_timer.timeout.connect(self._watch_mouse)

        self._release_timer = QTimer(self)
        self._release_timer.setInterval(WATCH_INTERVAL_MS)
        self._release_timer.timeout.connect(self._watch_release)

        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)

        self.stackedWidget = QStackedWidget()
        root.addWidget(self.stackedWidget, 1)
        root.addWidget(self._make_band())
        root.addWidget(self._make_footer())

        self._make_close_button()
        self._make_message()
        self._make_dialog_page()
        self._round_corners()

    # -------------------------
    # Частини віконця
    # -------------------------

    def _make_footer(self):

        self.footer = QStackedWidget()
        self.footer.setObjectName("popupFooter")
        self.footer.setFixedHeight(FOOTER_HEIGHT)

        self.devices_nav = NavButton(FluentIcon.IOT)
        self.settings_nav = NavButton(FluentIcon.SETTING)
        keep_translated(lambda: self.devices_nav.set_text(tr("Пристрої")))
        keep_translated(lambda: self.settings_nav.set_text(tr("Налаштування")))

        # Знак на шестерні: вийшла нова версія
        self.new_version_mark = NoticeMark(16, True, self.settings_nav)
        self.new_version_mark.hide()
        self.settings_nav.set_mark(self.new_version_mark)

        self.dialog_yes = PrimaryPushButton()
        self.dialog_no = make_button()

        for buttons in (
            (self.devices_nav, self.settings_nav),
            (self.dialog_yes, self.dialog_no),
        ):
            page = QWidget()
            row = QHBoxLayout(page)
            row.setContentsMargins(SIDE_MARGIN, 0, SIDE_MARGIN, 0)
            row.setSpacing(8)

            for button in buttons:
                button.setFont(getFont(13, QFont.Weight.DemiBold))
                button.setFixedHeight(40)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                row.addWidget(button, 1)

            self.footer.addWidget(page)

        self.dialog_yes.clicked.connect(lambda: self._close_dialog(True))
        self.dialog_no.clicked.connect(lambda: self._close_dialog(False))

        return self.footer

    def _make_band(self):
        """Смужка над нижніми кнопками: «Що нового» або підказка."""

        self.band = QWidget()
        outer = QVBoxLayout(self.band)
        outer.setContentsMargins(SIDE_MARGIN, 0, SIDE_MARGIN, 8)

        frame = QFrame()
        frame.setObjectName("popupBand")
        frame.setFixedHeight(BAND_HEIGHT)
        outer.addWidget(frame)

        row = QHBoxLayout(frame)
        row.setContentsMargins(12, 0, 4, 0)
        row.setSpacing(6)

        self.band_label = ElidedLabel("")
        self.band_label.setFont(getFont(13))
        row.addWidget(self.band_label, 1)

        self.band_button = make_button()
        self.band_button.setFixedHeight(28)
        self.band_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.band_button.clicked.connect(lambda: self._close_band(True))
        row.addWidget(self.band_button)

        close = TransparentToolButton(FluentIcon.CLOSE)
        close.setFixedSize(28, 28)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        keep_translated(lambda: close.setToolTip(tr("Закрити повідомлення")))
        keep_translated(
            lambda: close.setAccessibleName(tr("Закрити повідомлення"))
        )
        close.clicked.connect(lambda: self._close_band(False))
        row.addWidget(close)

        # (що показати, що зробити після закриття смужки), або None
        self._band_actions = None
        self.band.hide()

        return self.band

    def _make_close_button(self):

        self.close_button = CloseButton(self)
        keep_translated(
            lambda: self.close_button.setToolTip(tr("Закрити віконце"))
        )
        keep_translated(
            lambda: self.close_button.setAccessibleName(tr("Закрити віконце"))
        )
        keep_translated(lambda: self.close_button.setAccessibleDescription(
            tr("Програма працюватиме далі")
        ))
        self.close_button.clicked.connect(self.close_popup)

    def _make_message(self):
        """Повідомлення про результат дії: над нижніми кнопками, поверх списку."""

        self.message = QLabel(self)
        self.message.setObjectName("popupMessage")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )
        self.message.hide()

        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(self.message.hide)

    def _make_dialog_page(self):
        """Сторінка-питання з двома кнопками замість нижніх."""

        self.dialog_page = QWidget()
        layout = QVBoxLayout(self.dialog_page)
        layout.setContentsMargins(SIDE_MARGIN, 0, SIDE_MARGIN, BOTTOM_MARGIN)
        layout.setSpacing(4)

        self.dialog_title = ElidedLabel("")
        self.dialog_title.setFont(getFont(18, QFont.Weight.DemiBold))
        self.dialog_title.setFixedHeight(HEADER_HEIGHT)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, CLOSE_SPACE - SIDE_MARGIN, 0)
        title_row.addWidget(self.dialog_title)
        layout.addLayout(title_row)

        self.dialog_text = QLabel()
        self.dialog_text.setTextFormat(Qt.TextFormat.PlainText)
        self.dialog_text.setWordWrap(True)
        self.dialog_text.setAlignment(Qt.AlignmentFlag.AlignTop)

        # Довгий текст прокручується
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        scroll.viewport().setAutoFillBackground(False)
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.dialog_text)
        self.dialog_text.setAutoFillBackground(False)

        # Поле для PIN-коду, у звичайних питаннях сховане
        self.dialog_edit = LineEdit()
        self.dialog_edit.setMaxLength(PIN_MAX_LENGTH)
        self.dialog_edit.setFixedHeight(36)
        self.dialog_edit.textChanged.connect(self._on_dialog_text)
        self.dialog_edit.returnPressed.connect(self.dialog_yes.click)
        self.dialog_edit.hide()
        layout.addWidget(self.dialog_edit)
        layout.addSpacing(8)

        layout.addWidget(scroll, 1)

        self.stackedWidget.addWidget(self.dialog_page)

        self._dialog_action = None
        self._dialog_cancelled = None
        self._dialog_return = None

    # -------------------------
    # Сторінки
    # -------------------------

    def nav_page(self, page):
        """Кнопка внизу, до якої належить сторінка; None — жодна."""
        return None

    def page_height(self, page):
        """Бажана висота віконця для сторінки."""
        return PAGE_HEIGHT

    def shows_band(self, page):
        """Чи може на цій сторінці бути смужка «Що нового»."""
        return False

    def switchTo(self, page, keep_message=False):

        # Пішли зі сторінки-питання інакше, ніж кнопкою: відповіді немає
        if page is not self.dialog_page:
            self._dialog_action = None
            cancelled, self._dialog_cancelled = self._dialog_cancelled, None

            if cancelled is not None:
                cancelled()

        self.stackedWidget.setCurrentWidget(page)
        self.footer.setCurrentIndex(1 if page is self.dialog_page else 0)

        selected = self.nav_page(page)

        for button in (self.devices_nav, self.settings_nav):
            button.setChecked(button is selected)

        if not keep_message:
            self.message.hide()

        self.fit_to_page()

    def ask_text(self, title, text, label, yes, no, action, cancelled):
        """Питання з полем введення: action(текст) або cancelled(), якщо
        користувач відмовився чи закрив сторінку."""

        self.ask(
            title, text, yes, no,
            lambda answer: action(self.dialog_edit.text().strip())
            if answer else cancelled()
        )
        self._dialog_cancelled = cancelled

        self.dialog_edit.clear()
        self.dialog_edit.setPlaceholderText(label)
        self.dialog_edit.setAccessibleName(label)
        self.dialog_edit.show()
        self.dialog_yes.setEnabled(False)
        self.dialog_edit.setFocus()

    def _on_dialog_text(self, text):
        self.dialog_yes.setEnabled(bool(text.strip()))

    def ask(self, title, text, yes, no, action):
        """Питання на окремій сторінці. action(True/False) — після відповіді."""

        # Попереднє питання лишилося без відповіді
        cancelled, self._dialog_cancelled = self._dialog_cancelled, None

        if cancelled is not None:
            cancelled()

        self.dialog_edit.hide()
        self.dialog_yes.setEnabled(True)

        current = self.stackedWidget.currentWidget()

        if current is not self.dialog_page:
            self._dialog_return = current

        self.dialog_title.setText(title)
        self.dialog_title.setToolTip(title)
        self.dialog_text.setText(text)
        self.dialog_yes.setText(yes)
        self.dialog_no.setText(no)

        self.switchTo(self.dialog_page)
        self._dialog_action = action

    def _close_dialog(self, answer):

        action, self._dialog_action = self._dialog_action, None

        if answer is not None:
            self._dialog_cancelled = None

        self.switchTo(self._dialog_return)

        if action is not None and answer is not None:
            action(answer)

    def show_band(self, text, button, opened, closed):
        """opened: натиснули кнопку; closed: після будь-якого закриття."""

        self.band_label.setText(text)
        self.band_label.setToolTip(text)
        self.band_button.setText(button)
        self._band_actions = (opened, closed)
        self.fit_to_page()

    def _close_band(self, open_it):

        opened, closed = self._band_actions
        self._band_actions = None
        self.fit_to_page()
        closed()

        if open_it:
            opened()

    def show_message(self, text, error=False, duration=4000):
        """Повідомлення внизу. Повертає False, якщо віконце сховане."""

        if not self.isVisible():
            return False

        self.message.setProperty("error", error)
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)

        self.message.setText(text)
        self._place_message()
        self.message.show()
        self.message.raise_()
        self._message_timer.start(duration)

        return True

    def _place_message(self):

        width = self.width() - 2 * (SIDE_MARGIN + 1)
        height = max(BAND_HEIGHT, self.message.heightForWidth(width))

        self.message.setGeometry(
            SIDE_MARGIN + 1,
            self.height() - FOOTER_HEIGHT - 1 - 8 - height,
            width, height
        )

    # -------------------------
    # Місце на екрані
    # -------------------------

    def fit_to_page(self):
        """Розмір під поточну сторінку; віконце лишається біля значка."""

        page = self.stackedWidget.currentWidget()

        band = self._band_actions is not None and self.shows_band(page)
        self.band.setVisible(band)

        anchor = self._anchor or clock_corner(QGuiApplication.primaryScreen())
        screen = (
            QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
        )
        available = screen.availableGeometry()

        height = self.page_height(page) + (BAND_HEIGHT + 8 if band else 0)
        height = min(height, PAGE_HEIGHT, available.height() - 2 * EDGE_GAP)

        self.setFixedSize(POPUP_WIDTH, height)
        self.move(popup_position(anchor, self.size(), available))

        # 1 — рамка віконця
        self.close_button.move(
            self.width() - 1 - CLOSE_MARGIN - CLOSE_SIZE,
            1 + (HEADER_HEIGHT - CLOSE_SIZE) // 2
        )
        self.close_button.raise_()

        if self.message.isVisible():
            self._place_message()

    def open_at(self, page, anchor=None):
        """Показує сторінку біля точки anchor, а без неї — біля годинника."""

        self._anchor = anchor
        self.switchTo(page)

        if not self.isVisible():
            self._menu_open = False
            self._over_notification = False
            self.show()

        # Кнопку, якою сторінку відкрили, ще можуть тримати. Це не клік
        # повз віконце, навіть якщо воно вже було видно (подвійний клік)
        self._mouse_down = True

        self.raise_()
        self.activateWindow()
        # Esc має працювати одразу, а жодна кнопка — не бути виділеною
        self.setFocus()
        self._watch_timer.start()

    # -------------------------
    # Закриття: хрестик, Esc, клік по значку або повз віконце.
    # Втрата фокуса віконця не закриває: його забирають і сповіщення
    # -------------------------

    def close_popup(self):
        """Хрестик. Дію, яка триває, не перериває."""

        # Питання лишається без відповіді
        if self.stackedWidget.currentWidget() is self.dialog_page:
            self._close_dialog(None)

        self.hide()

    def is_busy(self):
        """Триває дія, яку не можна сховати випадковим кліком повз віконце."""
        return self.stackedWidget.currentWidget() is self.dialog_page

    def tray_icon_rects(self):
        """Де на екрані стоять значки програми в треї."""
        return []

    def close_by_click(self):

        if self.is_busy() or not self.isVisible():
            return

        if any(
            rect.contains(QCursor.pos()) for rect in self.tray_icon_rects()
        ):
            self._ignore_icon_click = True
            self._release_timer.start()

        self.hide()

    def take_icon_click(self):
        """False, якщо цей клік по значку вже закрив віконце."""

        ignore = self._ignore_icon_click
        self._ignore_icon_click = False
        self._release_timer.stop()

        return not ignore

    def _watch_release(self):

        if mouse_pressed(VK_LBUTTON):
            return

        # Кнопку могли відпустити вже не над значком: тоді кліку не буде
        self._release_timer.stop()
        QTimer.singleShot(ICON_CLICK_WAIT_MS, self._forget_icon_click)

    def _forget_icon_click(self):
        if not self._release_timer.isActive():
            self._ignore_icon_click = False

    def _watch_mouse(self):
        """Клік поза віконцем. Windows про нього програмі не повідомляє."""

        menu_was_open = self._menu_open
        self._menu_open = QApplication.activePopupWidget() is not None

        was_down = self._mouse_down
        self._mouse_down = mouse_clicked(VK_LBUTTON, VK_RBUTTON)

        # Сповіщення може зникнути від кліку раніше за цю перевірку,
        # тому враховується й попередня
        was_over_notification = self._over_notification
        self._over_notification = notification_under_cursor()

        # Такий клік лише закриває меню, а не віконце
        if menu_was_open or self._menu_open:
            return

        if (
            self._mouse_down and not was_down
            and not self.geometry().contains(QCursor.pos())
            and not (self._over_notification or was_over_notification)
        ):
            self.close_by_click()

    def keyPressEvent(self, event):

        if event.key() != Qt.Key.Key_Escape:
            super().keyPressEvent(event)

        elif self.stackedWidget.currentWidget() is self.dialog_page:
            self._close_dialog(None)

        else:
            self.hide()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._watch_timer.stop()
        self.message.hide()

    # -------------------------
    # Вигляд
    # -------------------------

    def _round_corners(self):
        """Windows 11 сама заокруглює вікно й додає йому тінь."""

        if is_windows_11():
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(int(self.winId())),
                DWMWA_WINDOW_CORNER_PREFERENCE,
                ctypes.byref(ctypes.c_int(DWMWCP_ROUND)), 4
            )

    def style_popup(self, theme, colors):

        self._background = QColor(colors["background"])
        self._border = QColor(colors["border"])
        self.update()

        for button in (self.devices_nav, self.settings_nav):
            button.set_colors(colors)

        self.close_button.set_colors(colors)
        self.new_version_mark.set_colors(colors["notice"], colors["card"])

        self.footer.setStyleSheet(f"""
            #popupFooter {{
                background-color: {colors['card']};
                border-top: 1px solid {colors['border']};
                border-bottom-left-radius: {POPUP_RADIUS - 1}px;
                border-bottom-right-radius: {POPUP_RADIUS - 1}px;
            }}
        """)
        self.band.setStyleSheet(f"""
            #popupBand {{
                background-color: {colors['card']};
                border: 1px solid {colors['border']};
                border-radius: 8px;
            }}
        """)
        self.band_label.set_color(colors["text"])

        self.message.setStyleSheet(f"""
            #popupMessage {{
                color: {colors['text']};
                background-color: {colors['hover']};
                border: 1px solid {colors['border']};
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 13px;
            }}
            #popupMessage[error="true"] {{
                background-color: {battery_fill(0, theme)};
            }}
        """)

        self.dialog_title.set_color(colors["text"])
        self.dialog_text.setStyleSheet(
            f"color: {colors['text']}; font-size: 14px; background: transparent;"
        )
        style_line_edit(self.dialog_edit, colors)
        style_disabled(self.dialog_yes, colors)
        self.dialog_page.setStyleSheet("QScrollArea { background: transparent; }")

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self._border, 1))
        painter.setBrush(self._background)
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
            POPUP_RADIUS, POPUP_RADIUS
        )
