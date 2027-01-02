# Сторінка "Пристрої": рядки-батареї пристроїв, кнопка оновлення, сповіщення
# про заряд, значки окремих пристроїв у треї.
#
# DevicesPageMixin підмішується в BluetoothMonitor (window.py) і працює
# з його спільним станом (self.settings, self.theme_colors() тощо),
# тому його методи не викликають напряму — лише через self у BluetoothMonitor.

import logging

from PySide6.QtCore import QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QHBoxLayout,
    QLabel,
    QFrame,
    QSizePolicy,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    Action,
    FluentIcon,
    PrimaryPushButton,
    SmoothScrollArea,
    RoundMenu,
    TransparentToolButton,
    setCustomStyleSheet,
)
from qfluentwidgets.common.font import getFont
from winotify import Notification, audio

from interface.app_theme import CHARGE_NOW_LEVEL, LIGHT_THEMES, THEMES
from bluetooth.bt_pairing import (
    NOT_CONNECTED_MESSAGE,
    SELF_CONNECT_MESSAGE,
    PairingThread,
    address_key,
    is_bluetooth_address,
    is_same_device,
)
from interface.device_icons import (
    DEFAULT_KIND,
    asleep_label,
    detect_device_type,
    device_pixmap,
    moon_pixmap,
)
from translation.language import current_language, keep_translated, tr
from core.threads import start_thread
from taskbar.tray_icon import make_tray_icon, taskbar_is_light
from interface.tray_popup import (
    BOTTOM_MARGIN,
    CLOSE_SPACE,
    HEADER_HEIGHT,
    SIDE_MARGIN,
)
from interface.widgets import (
    BatteryRow,
    DeviceRow,
    ElidedLabel,
    RowDrag,
    WindowsMonitorThread,
    follow_light_theme,
    light_colors,
    make_button,
    plain,
    style_disabled,
)

logger = logging.getLogger(__name__)

# Як часто опитувати Windows про пристрої (мілісекунди).
# Більше число дає менше навантаження у фоні, але повільніше оновлення заряду.
POLL_INTERVAL_MS = 30000

# Через скільки після появи нового значка в треї Windows знає його місце
TRAY_PLACE_MS = 1500

# Якщо одразу після старту підключених пристроїв не знайдено (Bluetooth-стек
# Windows ще не піднявся), пробуємо ще кілька разів швидше, а не чекаємо
# повний інтервал POLL_INTERVAL_MS. Як тільки пристрій знайдеться, повертаємось
# до звичайного інтервалу.
FAST_POLL_DELAYS_MS = [3000, 6000, 10000]

# Скільки щонайменше крутиться значок кнопки «Оновити»: саме опитування
# триває частку секунди, і без цього натискання було б непомітним
REFRESH_SPIN_MS = 600

# Повторне сповіщення про поріг можливе, лише коли заряд піднявся вище за нього
# на стільки відсотків: інакше коливання 50–51% давало б сповіщення щоразу
NOTIFY_RESET_MARGIN = 3

# Усі пороги, з яких можна вибрати для окремого пристрою
NOTIFY_LEVELS = tuple(range(100, 0, -5))

# Про вищі пороги не нагадуємо після кожного запуску програми: лише коли
# заряд перетнув їх на наших очах
QUIET_START_LEVEL = 50

# Висота рядка пристрою (пікселі): не залежить від розміру вікна
DEVICE_ROW_HEIGHT = 64
DISCONNECTED_ROW_HEIGHT = 48
EMPTY_ROW_HEIGHT = 116

# Напис «підключення…» тримаємо, доки його не замінить результат дії
ACTION_MESSAGE_MS = 30000

# Скільки символів назви показувати в підказці трею
TRAY_NAME_LENGTH = 80

def make_scroll_page(page, header):
    """Прозора сторінка: нерухомий заголовок і прокручуваний вміст під ним.

    Повертає (область прокрутки, вертикальний layout вмісту).
    """

    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    outer.addWidget(header)

    scroll = SmoothScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    # Доріжка прокрутки: на кремовому тлі біла вибивалася б
    follow_light_theme(
        scroll.delegate.vScrollBar,
        lambda bar: bar.setGrooveColor(
            QColor(light_colors()["hover"]), QColor(44, 44, 44, 245)
        )
    )

    content = QWidget()
    content.setObjectName("pageContent")

    # Фон не заливаємо: під сторінкою видно фон віконця
    scroll.viewport().setAutoFillBackground(False)
    content.setAutoFillBackground(False)
    # Лише сама область: без назви стиль забрав би фон і в рядків на ній
    scroll.viewport().setObjectName("pageViewport")
    scroll.viewport().setStyleSheet("#pageViewport { background: transparent; }")

    layout = QVBoxLayout(content)
    layout.setContentsMargins(SIDE_MARGIN, 0, SIDE_MARGIN, BOTTOM_MARGIN)
    layout.setSpacing(8)

    scroll.setWidget(content)
    outer.addWidget(scroll)

    return scroll, layout


# Підписи з другорядним текстом: їм оновлюємо колір при зміні теми
MUTED_LABELS = []


def with_moon(level, size):
    """Місяць ліворуч від заряду: (розкладка, підпис для місяця)."""

    moon = QLabel()
    # Трохи нижче за середину: так він стоїть рівно з цифрами
    moon.setFixedSize(size, size + 3)
    moon.setAlignment(Qt.AlignmentFlag.AlignBottom)

    layout = QHBoxLayout()
    layout.setSpacing(6)
    layout.addWidget(moon)
    layout.addWidget(level)

    return layout, moon


def update_muted_colors(theme_key):
    """Колір другорядного тексту в підписах бібліотеки.

    Бібліотека знає лише світлий і темний режими, тож відтінок для темного
    режиму беремо з поточної теми (у мідної він теплий)."""

    dark_key = "dark" if theme_key in LIGHT_THEMES else theme_key

    for label in list(MUTED_LABELS):
        try:
            label.setTextColor(
                QColor(light_colors()["secondary"]),
                QColor(THEMES[dark_key]["secondary"])
            )
        except RuntimeError:
            # Підпис уже видалено разом зі сторінкою
            MUTED_LABELS.remove(label)


def muted(label, size=None):
    """Другорядний сірий текст. Підписи бібліотеки мають власний колір,
    тож задаємо його через її ж метод, окремо для світлої й темної теми."""

    label.setTextColor(
        QColor(light_colors()["secondary"]),
        QColor(THEMES["dark"]["secondary"])
    )
    MUTED_LABELS.append(label)

    if size is not None:
        font = label.font()
        font.setPixelSize(size)
        label.setFont(font)

    return label


def page_header(title_text, subtitle_label=None, buttons=(), back=None):
    """Верхній рядок сторінки: «Назад», назва й підпис ліворуч, кнопки праворуч.

    title_text — функція, що повертає назву поточною мовою, або None.
    """

    header = QWidget()
    header.setFixedHeight(HEADER_HEIGHT)

    row = QHBoxLayout(header)
    row.setContentsMargins(SIDE_MARGIN, 0, CLOSE_SPACE, 0)
    row.setSpacing(8)

    if back is not None:
        row.addWidget(back)

    if title_text:
        title = QLabel()
        keep_translated(lambda: title.setText(title_text()))
        title.setFont(getFont(18, QFont.Weight.DemiBold))
        row.addWidget(title)

    if subtitle_label is not None:
        # Підпис стоїть біля нижнього краю назви
        if title_text:
            subtitle_label.setContentsMargins(0, 4, 0, 0)
        row.addWidget(subtitle_label, 1)
    else:
        row.addStretch(1)

    for button in buttons:
        row.addWidget(button)

    return header


def section_label(text):
    """Заголовок групи рядків. text — функція, що повертає його."""

    label = muted(CaptionLabel())
    keep_translated(lambda: label.setText(text()))
    label.setFont(getFont(13, QFont.Weight.DemiBold))
    return label


def style_notice_button(button, colors):
    """Кнопка про нову версію: такого ж кольору, як знак на шестерні."""

    hover = QColor(colors["notice"]).darker(110).name()

    qss = f"""
        PushButton {{
            color: {colors['background']};
            background-color: {colors['notice']};
            border: none;
            border-radius: 6px;
            padding: 0 12px;
        }}
        PushButton:hover, PushButton:pressed {{
            color: {colors['background']};
            background-color: {hover};
            border: none;
        }}
        PushButton:disabled {{
            color: {colors['secondary']};
            background-color: {colors['card']};
            border: 1px solid {colors['border']};
        }}
    """
    setCustomStyleSheet(button, qss, qss)


def settings_tooltip(new_version):
    """Підказка кнопки «Налаштування»."""

    if new_version:
        return tr("Налаштування. Доступна версія {version}", version=new_version)

    return tr("Налаштування")


class SectionToggle(QAbstractButton):
    """Заголовок групи: натискання розгортає або згортає її рядки."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setCheckable(True)
        self.setFixedHeight(28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Після кліку мишею заголовок не лишається підкресленим
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._color = QColor()

    def set_color(self, color):
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        pen = QPen(self._color, 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)

        # Стрілка: униз, коли список розгорнуто, інакше праворуч
        painter.save()
        painter.translate(6, self.height() / 2)
        painter.rotate(90 if self.isChecked() else 0)
        painter.drawLine(QPointF(-2, -4), QPointF(2, 0))
        painter.drawLine(QPointF(2, 0), QPointF(-2, 4))
        painter.restore()

        font = getFont(13, QFont.Weight.DemiBold)
        font.setUnderline(self.hasFocus())
        painter.setFont(font)
        painter.drawText(
            self.rect().adjusted(18, 0, 0, 0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.text()
        )


def join_states(*states):
    """«Зарядіть» і «Дані за 14:20» -> «Зарядіть · дані за 14:20»."""

    first, *rest = [state for state in states if state]

    return " · ".join([first, *(text[0].lower() + text[1:] for text in rest)])


class DevicesPageMixin:
    """Усе, що стосується сторінки "Пристрої"."""

    def set_device_icon(self, label, kind, color="text"):

        # Невідомий пристрій отримує загальний значок Bluetooth
        label.setPixmap(
            device_pixmap(
                kind if kind else DEFAULT_KIND,
                self.theme_colors()[color],
                label.width(),
                self.devicePixelRatioF()
            )
        )

    def create_device_row(self, key, name, connected):
        """Рядок пристрою. Повертає (рядок, його віджети)."""

        card = DeviceRow(radius=10, strip=4, dashed=not connected)
        card.drag_started.connect(lambda: self.start_row_drag(key))
        card.drag_moved.connect(self.move_dragged_row)
        card.drag_finished.connect(self.finish_row_drag)
        card.setFixedHeight(
            DEVICE_ROW_HEIGHT if connected else DISCONNECTED_ROW_HEIGHT
        )

        row = QHBoxLayout(card)
        row.setContentsMargins(12, 0, 6, 0)
        row.setSpacing(12)

        icon = QLabel()
        icon.setFixedSize(*((24, 24) if connected else (20, 20)))
        row.addWidget(icon)

        name_label = ElidedLabel(name)
        name_label.setFont(
            getFont(15, QFont.Weight.DemiBold) if connected else getFont(14)
        )

        widgets = {"type_icon": icon, "name": name_label}

        if connected:

            # Під назвою тип пристрою, а за низького заряду «Зарядіть»,
            # і прогноз часу роботи
            widgets["hint"] = ElidedLabel()

            text = QVBoxLayout()
            text.setSpacing(1)
            text.addStretch()
            text.addWidget(name_label)
            text.addWidget(widgets["hint"])
            text.addStretch()
            row.addLayout(text, 1)

            widgets["battery_label"] = QLabel()
            level, widgets["moon"] = with_moon(widgets["battery_label"], 18)
            widgets["moon"].hide()
            row.addLayout(level)

        else:

            row.addWidget(name_label, 1)

            connect = make_button(tr("Підключити"))
            connect.setFixedSize(104, 32)
            connect.setCursor(Qt.CursorShape.PointingHandCursor)
            connect.setAccessibleName(tr("Підключити {name}", name=name))
            connect.clicked.connect(
                lambda _=False: self.reconnect_from_card(key)
            )
            widgets["connect"] = connect
            row.addWidget(connect)

        # Меню дій з пристроєм (див. show_card_menu)
        more_button = TransparentToolButton(FluentIcon.MORE)
        more_button.setFixedSize(32, 32)
        more_button.setCursor(Qt.CursorShape.PointingHandCursor)
        more_button.setToolTip(tr("Дії з пристроєм"))
        more_button.setAccessibleName(tr("Дії з пристроєм {name}", name=name))
        more_button.clicked.connect(
            lambda _=False: self.show_card_menu(key)
        )
        widgets["more"] = more_button
        row.addWidget(more_button)

        return card, widgets

    def init_dashboard(self):

        # Час останнього оновлення біля заголовка
        self.windows_status = ElidedLabel("")
        self.windows_status.setFont(getFont(12))

        # Пошук і підключення нових пристроїв (сторінка «Додати пристрій»)
        self.add_device_button = self.make_add_button(lambda: tr("Додати"))

        self.dashboard_scroll, layout = make_scroll_page(
            self.dashboard,
            page_header(
                lambda: tr("Пристрої"),
                self.windows_status,
                (self.make_refresh_button(), self.add_device_button)
            )
        )

        layout.addWidget(self.make_error_band())
        layout.addWidget(self.make_bluetooth_row())
        self.empty_row = self.make_empty_row()
        layout.addWidget(self.empty_row)
        self.dashboard_off_card = self.make_bluetooth_off_card()
        layout.addWidget(self.dashboard_off_card)

        # Контейнер рядків займає рівно стільки місця, скільки самі рядки:
        # вільне місце вікна лишається внизу сторінки, а не між блоками
        self.cards_container = QWidget()
        self.cards_container.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(8)
        layout.addWidget(self.cards_container)

        # Не підключені пристрої: заголовок, що розгортає список
        self.disconnected_expanded = self.settings.value(
            "disconnected_expanded", True, type=bool
        )

        self.disconnected_toggle = SectionToggle()
        self.disconnected_toggle.setChecked(self.disconnected_expanded)
        self.disconnected_toggle.clicked.connect(
            self.toggle_disconnected
        )
        layout.addWidget(self.disconnected_toggle)

        self.disconnected_container = QWidget()
        self.disconnected_layout = QVBoxLayout(
            self.disconnected_container
        )
        self.disconnected_layout.setContentsMargins(0, 0, 0, 0)
        self.disconnected_layout.setSpacing(8)
        self.disconnected_container.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        layout.addWidget(self.disconnected_container)

        self.disconnected_toggle.hide()
        self.disconnected_container.hide()

        self.device_widgets = {}
        self.device_cards = {}
        self.card_connected = {}
        self.card_devices = {}

        # Рядок, який зараз тягнуть мишею: (ключ, порожнє місце в списку,
        # початкове y разом із прокруткою), або None
        self.row_drag = None

        # Дія з пристроєм у Windows, що виконується зараз
        self.unpair_thread = None
        # Що підключають зараз: (ключ, назва, адреса, дія)
        self.connecting = None
        # Сторінка PIN-коду чекає на відповідь: кому її передати
        self.pin_reply = None

        layout.addStretch()

    def make_refresh_button(self):
        """Кнопка «Оновити список»: є в огляді й на сторінці «Пристрої»."""

        button = TransparentToolButton()
        button.setFixedSize(32, 32)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        keep_translated(lambda: button.setToolTip(tr("Оновити список")))
        keep_translated(lambda: button.setAccessibleName(tr("Оновити список")))
        button.clicked.connect(self.refresh_now)
        self.refresh_buttons.append(button)

        return button

    def init_refresh_animation(self):

        self.refresh_buttons = []
        self.refresh_angle = 0

        self.refresh_icon_timer = QTimer(self)
        self.refresh_icon_timer.setInterval(60)
        self.refresh_icon_timer.timeout.connect(self.rotate_refresh_icon)

    def make_add_button(self, text=lambda: tr("Додати пристрій")):

        button = PrimaryPushButton(FluentIcon.ADD, "")
        keep_translated(lambda: button.setText(text()))
        keep_translated(lambda: button.setAccessibleName(tr("Додати пристрій")))
        button.setFixedHeight(32)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(self.open_add_device_page)

        return button

    def make_error_band(self):
        """Смуга над списком, коли останнє оновлення не вдалося."""

        self.error_band = QFrame()
        self.error_band.setObjectName("errorBand")
        self.error_band.setFixedHeight(40)

        row = QHBoxLayout(self.error_band)
        row.setContentsMargins(12, 0, 6, 0)
        row.setSpacing(10)

        self.error_label = ElidedLabel("")
        self.error_label.setFont(getFont(13))
        row.addWidget(self.error_label, 1)

        retry = make_button()
        keep_translated(lambda: retry.setText(tr("Повторити")))
        retry.setFixedHeight(28)
        retry.setCursor(Qt.CursorShape.PointingHandCursor)
        retry.clicked.connect(self.refresh_now)
        row.addWidget(retry)

        self.error_band.hide()

        return self.error_band

    def make_empty_row(self):
        """Картка замість списку, коли нічого не підключено."""

        card = BatteryRow(radius=10, strip=0, dashed=True)
        card.setFixedHeight(EMPTY_ROW_HEIGHT)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(2)

        title = plain(CaptionLabel())
        hint = muted(CaptionLabel(), 13)
        keep_translated(lambda: title.setText(tr("Немає підключених пристроїв")))
        keep_translated(
            lambda: hint.setText(tr("Увімкніть пристрій або додайте новий"))
        )
        title.setFont(getFont(15, QFont.Weight.DemiBold))
        center = Qt.AlignmentFlag.AlignHCenter

        layout.addStretch()
        layout.addWidget(title, 0, center)
        layout.addWidget(hint, 0, center)
        layout.addSpacing(8)
        layout.addWidget(self.make_add_button(), 0, center)
        layout.addStretch()

        card.hide()

        return card

    def set_refresh_icon(self):

        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        pen = QPen(QColor(self.theme_colors()["text"]))
        pen.setWidthF(2.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # Верхня стрілка
        path = QPainterPath()
        path.moveTo(5, 15)
        path.cubicTo(5, 8, 10, 5, 16, 5)
        path.cubicTo(21, 5, 24, 8, 26, 11)

        painter.drawPath(path)

        painter.drawLine(26, 11, 21, 10)
        painter.drawLine(26, 11, 26, 6)

        # Нижня стрілка
        path = QPainterPath()
        path.moveTo(27, 17)
        path.cubicTo(27, 24, 22, 27, 16, 27)
        path.cubicTo(11, 27, 8, 24, 6, 21)

        painter.drawPath(path)

        painter.drawLine(6, 21, 11, 22)
        painter.drawLine(6, 21, 6, 26)

        painter.end()

        self.refresh_icon_pixmap = pixmap

        self.show_refresh_icon(pixmap)

    def show_refresh_icon(self, pixmap):
        for button in self.refresh_buttons:
            button.setIcon(QIcon(pixmap))

    def rotate_refresh_icon(self):
        self.refresh_angle = (self.refresh_angle + 15) % 360

        rotated = QPixmap(32, 32)
        rotated.fill(Qt.GlobalColor.transparent)

        painter = QPainter(rotated)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Точка обертання — центр значка
        painter.translate(16, 16)
        painter.rotate(self.refresh_angle)

        # Малюємо значок відносно центру
        painter.drawPixmap(
            -16, -16,
            self.refresh_icon_pixmap
        )

        painter.end()

        self.show_refresh_icon(rotated)

    def refresh_now(self):
        """Кнопка «Оновити»: одразу перечитує пристрої та їхній заряд."""

        self.refresh_icon_timer.start()
        QTimer.singleShot(REFRESH_SPIN_MS, self.stop_refresh_animation)
        self.refresh_windows_devices()

    def stop_refresh_animation(self):

        # Опитування ще триває: значок зупинить monitor_finished
        if self.monitor_thread is not None:
            return

        self.refresh_icon_timer.stop()
        self.refresh_angle = 0
        self.show_refresh_icon(self.refresh_icon_pixmap)

    def refresh_windows_devices(self):

        # Потік міг щойно закінчитися, а monitor_finished ще в черзі: другий
        # запуск тоді дав би два опитування одразу
        if self.monitor_thread is not None:
            return

        self.read_bluetooth_state()
        self.read_paired_devices()

        # Далі опитування йде непомітно: напис не блимає кожні 30 секунд
        if not self.last_update_time and not self.last_error:
            self.windows_status.setText(tr("Оновлення пристроїв…"))

        self.monitor_thread = WindowsMonitorThread()

        self.monitor_thread.devices_updated.connect(
            self.devices_polled
        )

        self.monitor_thread.monitor_error.connect(
            self.show_windows_error
        )

        self.monitor_thread.finished.connect(
            self.monitor_finished
        )

        start_thread(self.monitor_thread)

    def monitor_finished(self):

        self.monitor_thread = None

        if self.refresh_icon_timer.isActive():
            QTimer.singleShot(REFRESH_SPIN_MS, self.stop_refresh_animation)

    def update_device_tray_icons(self, devices, light_taskbar):
        """Значки пристроїв у треї: зліва той, що перший у списку.

        devices: ключ -> (назва, тип, заряд, прогноз, чи дані застарілі,
        напис про сон).

        Пересувати значки Windows програмам не дозволяє. Тому вони стоять
        на місці, а пристрої між ними розподіляємо за порядком списку.
        """

        # Програма вже закривається: значки прибрано
        if self.force_quit:
            return

        trays = self.tray_icons_from_left()

        while len(trays) > len(devices):
            tray = trays.pop()
            self.tray_state.pop(tray, None)
            tray.hide()
            tray.deleteLater()

        added = len(trays) < len(devices)

        while len(trays) < len(devices):
            tray = QSystemTrayIcon(self)
            tray.activated.connect(self.on_tray_activated)
            # Кожен новий значок Windows ставить ліворуч від попередніх
            trays.insert(0, tray)

        place = self.connected_place()
        keys = sorted(
            devices, key=lambda key: place(key, devices[key][2], devices[key][0])
        )

        self.device_tray_icons = dict(zip(keys, trays))

        # Показуємо справа наліво: тоді нові значки одразу стають за порядком
        for key, tray in reversed(self.device_tray_icons.items()):

            name, kind, battery, forecast, stale, asleep = devices[key]

            # Значок перемальовуємо лише коли на його місці щось змінилося:
            # пристрій, заряд, тема панелі задач або дані застаріли
            state = (
                key, name, kind, battery, forecast, light_taskbar, stale, asleep
            )

            if self.tray_state.get(tray) == state:
                continue

            self.tray_state[tray] = state

            # Одразу в кількох розмірах: Windows візьме потрібний під свій DPI
            tray.setIcon(make_tray_icon(
                battery, light_taskbar, stale, kind, bool(asleep)
            ))
            tray.setToolTip(
                self.device_tray_tooltip(name, battery, stale, forecast, asleep)
            )
            tray.show()

        # Де Windows справді поставила новий значок, видно лише трохи згодом:
        # якщо не там, де чекали, пристрої розподілимо ще раз
        if added:
            QTimer.singleShot(TRAY_PLACE_MS, self.redraw_last_devices)

    def tray_icons_from_left(self):
        """Значки пристроїв у тому порядку, в якому стоять на панелі задач."""

        trays = list(self.device_tray_icons.values())
        places = {tray: tray.geometry() for tray in trays}

        # Місце ще невідоме: лишаємо попередній порядок
        if not all(place.isValid() for place in places.values()):
            return trays

        return sorted(
            trays, key=lambda tray: (places[tray].y(), places[tray].x())
        )

    def device_tray_tooltip(self, name, battery, stale, forecast="", asleep=""):
        """Підказка значка пристрою. Windows показує до 127 символів.

        asleep: напис про сон (asleep_label), тоді прогнозу не пишемо.
        """

        if len(name) > TRAY_NAME_LENGTH:
            name = name[:TRAY_NAME_LENGTH - 1].rstrip() + "…"

        text = f"{name}: {battery}%"

        # Час невідомий, якщо повного оновлення ще не було
        if stale and self.last_update_time:
            return tr("{text}\nДані за {time}", text=text, time=self.last_update_time)

        if forecast and not asleep:
            text += f", {forecast}"

        if battery <= CHARGE_NOW_LEVEL:
            text = tr("{text}. Зарядіть", text=text)

        return f"{text}\n{asleep}" if asleep else text

    def forecast_text(self, key):
        """Прогноз часу роботи або порожній рядок: ще невідомо чи дані старі."""

        key = address_key(key)
        return "" if key in self.stale_keys else self.forecasts.text(key)

    def remove_device_card(self, key):

        # Пристрій зник, поки його рядок тягнули
        if self.row_drag is not None and self.row_drag[0] == key:
            self.finish_row_drag(save=False)

        card = self.device_cards.pop(key)

        self.device_widgets.pop(key, None)
        self.card_connected.pop(key, None)
        self.card_state.pop(key, None)
        self.card_devices.pop(key, None)

        self.cards_layout.removeWidget(card)
        self.disconnected_layout.removeWidget(card)
        card.hide()
        card.deleteLater()

    def device_order(self):
        """Порядок, який задав користувач: ключі address_key, або []."""

        order = self.settings.value("device_order", [], type=list)

        return [str(key) for key in order] if isinstance(order, list) else []

    def manual_order(self):
        """Чи вибрано в «Налаштуваннях» порядок «Вручну»."""
        return self.settings.value("device_sort") == "manual"

    def set_manual_order(self, manual):

        self.settings.setValue("device_sort", "manual" if manual else "charge")
        self.sort_device_cards()

        # Далі рядки стоять так, як є, доки їх не перетягнуть
        if manual:
            self.save_device_order(self.cards_layout, self.disconnected_layout)

        self.redraw_last_devices()

    def connected_place(self):
        """Функція (ключ, заряд, назва) -> місце підключеного пристрою.

        Спільна для сторінки «Пристрої», короткого списку, панелі заряду
        й трею, щоб порядок усюди був однаковий.
        """

        places = {}

        if self.manual_order():
            places = {
                key: index for index, key in enumerate(self.device_order())
            }

        def place(key, battery, name):
            return (
                places.get(address_key(key), len(places)),
                battery is None,
                battery or 0,
                name.casefold(),
                key,
            )

        return place

    def sort_device_cards(self):
        """Підключені: найнижчий заряд угорі, без даних — унизу.

        Не підключені, а за порядку «Вручну» й підключені: так, як їх
        розставив користувач, а нові — після них.
        """

        # Рядок саме тягнуть: порядок оновимо, коли його відпустять
        if self.row_drag is not None:
            return

        places = {key: index for index, key in enumerate(self.device_order())}
        manual = self.manual_order()
        connected_place = self.connected_place()

        def order(key):
            device = self.card_devices[key]
            name = self.shown_name(key, device)

            if self.card_connected[key]:
                return connected_place(key, device.get("battery"), name)

            return places.get(address_key(key), len(places)), name.casefold()

        for layout, connected in (
            (self.cards_layout, True),
            (self.disconnected_layout, False),
        ):
            keys = [
                key for key, state in self.card_connected.items()
                if state == connected
            ]

            for index, key in enumerate(sorted(keys, key=order)):
                card = self.device_cards[key]

                # Рядок уже на своєму місці: не чіпаємо
                if layout.indexOf(card) != index:
                    layout.removeWidget(card)
                    layout.insertWidget(index, card)

            for key in keys:
                # Коли місце визначає заряд, перетягувати рядки нема сенсу
                self.device_cards[key].set_movable(
                    len(keys) > 1 and (manual or not connected)
                )

    def drag_layout(self, key):
        return (
            self.cards_layout if self.card_connected[key]
            else self.disconnected_layout
        )

    def start_row_drag(self, key):

        self.row_drag = (key, RowDrag(
            self.device_cards[key], self.drag_layout(key),
            self.dashboard_scroll, self.theme_colors()["secondary"]
        ))

    def move_dragged_row(self, offset):

        if self.row_drag is not None:
            self.row_drag[1].move(offset)

    def finish_row_drag(self, save=True):
        """Ставить рядок на вибране місце й запам'ятовує порядок."""

        if self.row_drag is None:
            return

        key, drag = self.row_drag
        self.row_drag = None
        drag.finish()

        if save:
            self.save_device_order(self.drag_layout(key))

        self.sort_device_cards()

        # Трей, панель заряду й короткий список переставляємо одразу,
        # не чекаючи наступного опитування
        if save:
            self.redraw_last_devices()

    def save_device_order(self, *layouts):
        """Запам'ятовує порядок рядків у цих списках."""

        keys = {card: key for key, card in self.device_cards.items()}

        self.save_order([
            keys[layout.itemAt(index).widget()]
            for layout in layouts
            for index in range(layout.count())
        ])

    def save_order(self, keys):
        """Запам'ятовує порядок цих пристроїв. Решта лишається на місцях."""

        shown = [address_key(key) for key in keys]
        saved = self.device_order()
        rest = iter(shown)
        order = [next(rest) if key in shown else key for key in saved]

        self.settings.setValue("device_order", order + list(rest))

    def update_sections(self):
        """Що показувати: список, порожній рядок, «Не підключені»."""

        connected = sum(self.card_connected.values())
        count = len(self.card_connected) - connected

        self.cards_container.setVisible(connected > 0)

        # Коли Bluetooth вимкнено, шукати й підключати пристрої не можна.
        # Пристрої на донглах працюють і далі, тож лишаються у списку
        off = self.bluetooth_is_off()
        self.empty_row.setVisible(connected == 0 and not off)
        self.dashboard_off_card.setVisible(connected == 0 and off)

        # У порожньому рядку є своя така сама кнопка
        self.add_device_button.setVisible(connected > 0 and not off)

        self.disconnected_toggle.setText(tr("Не підключені ({count})", count=count))
        self.disconnected_toggle.setVisible(count > 0 and not off)
        self.disconnected_container.setVisible(
            count > 0 and not off and self.disconnected_expanded
        )

    def toggle_disconnected(self):

        self.disconnected_expanded = not self.disconnected_expanded

        self.settings.setValue(
            "disconnected_expanded",
            self.disconnected_expanded
        )

        self.update_sections()

    def devices_polled(self, devices, error=""):
        """Свіжі дані від Windows (на відміну від перемальовування старих).

        error: частину пристроїв оновити не вдалося, вони мають "stale".
        """

        # За невдачі лишається час останнього повного оновлення
        if not error:
            self.mark_updated()

        self.last_error = error
        self.show_update_status()
        self.update_forecasts(devices)

        # Якщо одразу після старту підключених пристроїв ще не видно,
        # пробуємо ще раз швидше, а не чекаємо повний інтервал опитування
        if any(device.get("status") == "Connected" for device in devices):
            self.fast_poll_attempts = 0
        elif self.fast_poll_attempts < len(FAST_POLL_DELAYS_MS):

            delay = FAST_POLL_DELAYS_MS[self.fast_poll_attempts]
            self.fast_poll_attempts += 1

            QTimer.singleShot(delay, self.refresh_windows_devices)

        self.display_windows_devices(devices)

    def update_forecasts(self, devices):

        levels = {}
        charging = {}
        unknown = set()

        for device in devices:

            key = device.get("address") or device.get("id") or device.get("name")
            battery = device.get("battery")

            # Старий заряд не записуємо, але пристрій і не відключено
            if key and device.get("stale"):
                unknown.add(address_key(key))
                continue

            if key and battery is not None and device.get("status") == "Connected":
                levels[address_key(key)] = int(battery)

                if device.get("charging") is not None:
                    charging[address_key(key)] = device["charging"]

        self.forecasts.update(levels, charging, unknown)

    def display_windows_devices(self, devices):
        """Показує пристрої всюди: у списку, треї, на панелі задач, у віджеті."""

        # Запам'ятовуємо останні дані: ними можна швидко оновити вікно,
        # коли його відкриють, не опитуючи Windows ще раз
        self.last_devices = devices

        found_devices = self.connected_by_key(devices)

        # Ці пристрої оновити не вдалося: заряд показуємо сірим
        self.stale_keys = {
            address_key(key) for key, device in found_devices.items()
            if device.get("stale")
        }

        found_devices.update(self.absent_devices(found_devices))

        self.update_device_cards(found_devices)
        self.sort_device_cards()
        self.update_sections()

        # Цифри в треї мають бути видні на панелі задач Windows,
        # тож їхній колір залежить від теми самої Windows, а не програми
        light_taskbar = taskbar_is_light()

        # Окремі значки трею для підключених пристроїв
        self.update_device_tray_icons(
            self.devices_for_tray(found_devices), light_taskbar
        )

        # Немає жодного значка пристрою: показуємо значок програми
        self.update_app_tray(light_taskbar)
        self.update_taskbar_panel(light_taskbar)

        self.render_overview()
        self.update_desktop_widget()

        # Заряд міг з'явитися або зникнути, поки пристрій налаштовують
        if self.stackedWidget.currentWidget() is self.device_page:
            self.show_device_state()

        if self.stackedWidget.currentWidget() is self.history_page:
            self.show_history()

    @staticmethod
    def connected_by_key(devices):
        """Підключені пристрої: ключ -> пристрій."""

        found = {}

        for device in devices:

            if device.get("status") != "Connected":
                continue

            key = (
                device.get("address")
                or device.get("id")
                or device.get("name")
            )

            if key:
                found[key] = device

        return found

    def absent_devices(self, connected_devices):
        """Не підключені пристрої, які лишаються на сторінці.

        Це додані кнопкою «Додати» на сторінці «Додати пристрій» і решта
        сполучених із Windows. Заразом оновлює збережений список.
        """

        connected = {
            address_key(key): device for key, device in connected_devices.items()
        }
        self.remember_kinds(connected)
        self.note_connected_devices(connected)

        absent = {}

        for saved in (
            self.saved_device_list() + self.extra_paired_devices(connected)
        ):

            address = saved["address"]

            if address_key(address) in connected:
                continue

            # Старий запис пристрою, який зараз підключено під новою адресою
            if any(
                is_same_device(saved, device) for device in connected.values()
            ):
                continue

            absent[address.upper()] = {
                "name": saved.get("name") or tr("Невідомий пристрій"),
                "address": address.upper(),
                "kind": saved.get("kind"),
                "status": "Disconnected",
                "connection_type": "Bluetooth",
                "battery": None
            }

        return absent

    def update_device_cards(self, found_devices):
        """Рядки на сторінці: прибирає зайві, створює нові, оновлює решту."""

        for key in list(self.device_cards.keys()):
            if key not in found_devices:
                self.remove_device_card(key)

        for key, device in found_devices.items():

            name = self.shown_name(key, device)
            connected = device.get("status") == "Connected"

            # Підключений і не підключений рядки різні: міняємо цілком
            if self.card_connected.get(key, connected) != connected:
                self.remove_device_card(key)

            if key not in self.device_cards:

                card, widgets = self.create_device_row(key, name, connected)

                self.device_cards[key] = card
                self.device_widgets[key] = widgets
                self.card_connected[key] = connected

                (
                    self.cards_layout if connected else self.disconnected_layout
                ).addWidget(card)

            # Дані пристрою для меню «⋯» і порядку рядків
            self.card_devices[key] = device

            # Сповіщення перевіряємо щоразу: це дешево
            if device.get("battery") is not None:
                self.check_battery_notifications(
                    int(device["battery"]), name, key
                )

            self.update_device_card(key, device, name, connected)

    def update_device_card(self, key, device, name, connected):
        """Один рядок. Якщо нічого не змінилося, віджетів не чіпає."""

        theme_key = self.theme_key()
        stale = bool(device.get("stale"))

        address = device.get("address", "--")
        connection_type = device.get("connection_type", "Bluetooth")

        battery = device.get("battery")
        battery = int(battery) if battery is not None else None

        # Тип визначаємо за справжньою назвою, а не за своєю
        device_kind, device_type = detect_device_type(
            device.get("name") or name, device.get("kind")
        )

        forecast = self.forecast_text(key) if connected else ""
        asleep = asleep_label(device, device_kind) if connected else ""
        stale_text = self.stale_text(device)

        state = (
            name, device_kind, connected, address, connection_type, battery,
            forecast, theme_key, stale, stale_text, asleep,
            self.devicePixelRatioF(),
        )

        if self.card_state.get(key) == state:
            return

        self.card_state[key] = state

        card = self.device_cards[key]
        widgets = self.device_widgets[key]

        # Назва, тип і значок пристрою
        widgets["name"].setText(name)
        widgets["name"].set_color(self.theme_colors()["text"])

        self.set_device_icon(
            widgets["type_icon"], device_kind,
            "text" if connected else "secondary"
        )

        # Повна назва, з'єднання й адреса — у підказці при наведенні
        tooltip = f"{name}\n{connection_type} • {address}"

        if asleep:
            tooltip += f"\n{asleep}"
            if battery is not None:
                tooltip += "\n" + tr("Показано останній відомий заряд")

        # Чому прогнозу немає
        elif (
            connected and battery is not None and battery < 100
            and not forecast and not stale
        ):
            tooltip += "\n" + tr("Прогноз з'явиться, коли заряд знизиться")

        card.setToolTip(tooltip)

        card.set_state(battery, theme_key, stale=stale)

        if connected:
            self.show_card_battery(
                widgets, battery, device_type, forecast, asleep,
                stale_text
            )
        else:
            self.update_connect_button(key)

    def stale_text(self, device):
        """Напис для пристрою, якого не вдалося оновити, або ""."""

        if not device.get("stale"):
            return ""

        if not self.last_update_time:
            return tr("Дані застаріли")

        return tr("Дані за {time}", time=self.last_update_time)

    def show_card_battery(
        self, widgets, battery, device_type, forecast, asleep="", stale=""
    ):
        """Заряд і напис під назвою в рядку підключеного пристрою."""

        tc = self.theme_colors()

        # Низький заряд видно не лише за кольором
        low = battery is not None and battery <= CHARGE_NOW_LEVEL
        hint = tr("Зарядіть") if low else asleep or device_type

        # Два стани разом: прогнозу для них місця вже немає
        if low and asleep:
            hint = join_states(hint, asleep)
            forecast = ""

        if stale:
            hint = join_states(hint, stale)

        widgets["hint"].setText(f"{hint} · {forecast}" if forecast else hint)
        # Стан важливіший: прогноз, що не вмістився, не обрізаємо, а ховаємо
        widgets["hint"].set_short(hint if asleep else stale)
        widgets["hint"].setFont(
            getFont(12, QFont.Weight.DemiBold) if low else getFont(12)
        )
        widgets["hint"].set_color(tc["text" if low else "secondary"])

        widgets["moon"].setPixmap(
            moon_pixmap(tc["text"], 18, self.devicePixelRatioF())
        )
        widgets["moon"].setVisible(bool(asleep) and battery is not None)

        if battery is None:
            widgets["battery_label"].setText(tr("Немає даних"))
            widgets["battery_label"].setStyleSheet(
                f"color: {tc['secondary']}; font-size: 13px;"
            )
        else:
            widgets["battery_label"].setText(f"{battery}%")
            widgets["battery_label"].setStyleSheet(
                f"color: {tc['text']}; font-size: 26px; font-weight: 600;"
            )

    def devices_for_tray(self, found_devices):
        """Кому потрібен значок у треї (див. update_device_tray_icons)."""

        if not self.uses_tray_icons():
            return {}

        devices = {}

        for key, device in found_devices.items():

            battery = device.get("battery")

            if (
                device.get("status") != "Connected"
                or battery is None
                or not self.shown_in_tray(key)
            ):
                continue

            name = self.shown_name(key, device, "Bluetooth-пристрій")
            kind, _label = detect_device_type(
                device.get("name") or name, device.get("kind")
            )
            devices[key] = (
                name, kind, int(battery), self.forecast_text(key),
                bool(device.get("stale")), asleep_label(device, kind)
            )

        return devices

    def remember_kinds(self, connected):
        """Зберігає тип доданих пристроїв, щоб знати його й після відключення."""

        saved_devices = self.saved_device_list()
        changed = False

        for saved in saved_devices:

            device = connected.get(address_key(saved["address"]))
            kind = device.get("kind") if device else None

            if kind and saved.get("kind") != kind:
                saved["kind"] = kind
                changed = True

        if changed:
            self.settings.setValue("saved_devices", saved_devices)

    def saved_device_list(self):
        """Пристрої, додані на сторінці «Додати пристрій»: [{"name", "address"}, ...]."""

        saved_devices = self.settings.value(
            "saved_devices",
            [],
            type=list
        )

        if not isinstance(saved_devices, list):
            return []

        return [
            device for device in saved_devices
            if isinstance(device, dict) and device.get("address")
        ]

    def save_known_device(self, address, name, kind):
        """Додає пристрій до списку програми, якщо його там ще немає."""

        self.show_paired_device(address)
        saved = self.saved_device_list()

        if address_key(address) in {address_key(item["address"]) for item in saved}:
            return

        # «Без назви» не зберігаємо: напис залежить від мови програми
        self.settings.setValue("saved_devices", saved + [{
            "name": name or "",
            "address": address,
            "kind": kind,
        }])

    def show_card_menu(self, key):
        """Меню кнопки «⋯» на картці пристрою."""

        device = self.card_devices.get(key)
        widgets = self.device_widgets.get(key)

        if device is None or widgets is None:
            return

        name = self.shown_name(key, device, "Пристрій")
        address = str(device.get("address") or "")
        saved = address_key(address) in {
            address_key(item["address"]) for item in self.saved_device_list()
        }

        menu = RoundMenu(parent=self)
        # Інакше кожне відкрите меню лишалося б у пам'яті
        menu.closedSignal.connect(menu.deleteLater)
        self.style_menu(menu)

        customize = Action(FluentIcon.SETTING, tr("Налаштувати пристрій"))
        customize.triggered.connect(lambda _=False: self.open_device_page(key))
        menu.addAction(customize)

        if self.has_history(key):
            history = Action(FluentIcon.HISTORY, tr("Історія заряду"))
            history.triggered.connect(lambda _=False: self.open_history_page(key))
            menu.addAction(history)

        menu.addSeparator()

        # Пристрої на донглі живуть не в Bluetooth: відключити їх нема як
        if device.get("status") == "Connected" and is_bluetooth_address(address):
            disconnect = Action(FluentIcon.POWER_BUTTON, tr("Відключити пристрій"))
            disconnect.setEnabled(self.unpair_thread is None)
            disconnect.triggered.connect(
                lambda _=False: self.confirm_disconnect_device(key)
            )
            menu.addAction(disconnect)

        forget = Action(FluentIcon.DELETE, tr("Забути пристрій"))
        forget.setEnabled(
            is_bluetooth_address(address)
            and (self.unpair_thread is None or not self.unpair_thread.isRunning())
        )
        forget.triggered.connect(
            lambda _=False: self.confirm_forget_device(name, address)
        )
        menu.addAction(forget)

        if saved or (
            device.get("status") != "Connected" and self.is_extra_paired(address)
        ):
            remove = Action(FluentIcon.REMOVE, tr("Прибрати зі списку"))
            remove.triggered.connect(
                lambda _=False: self.remove_saved_device(address, name)
            )
            menu.addAction(remove)

        button = widgets["more"]
        # Меню відкривається ліворуч від кнопки: праворуч край віконця
        menu.adjustSize()
        menu.exec(button.mapToGlobal(QPoint(
            button.width() - menu.view.width()
            - menu.layout().contentsMargins().left(),
            button.height()
        )))

    def update_connect_button(self, key):
        """«Підключити» неактивна без адреси й поки триває інша дія."""

        button = self.device_widgets[key].get("connect")

        if button is None:
            return

        address = str(self.card_devices[key].get("address") or "")

        button.setEnabled(
            self.unpair_thread is None and is_bluetooth_address(address)
        )
        style_disabled(button, self.theme_colors())

    def set_device_thread(self, thread):
        """Дія з пристроєм почалася (потік) або закінчилася (None)."""

        self.unpair_thread = thread

        for key in self.device_widgets:
            self.update_connect_button(key)

    def reconnect_from_card(self, key, action="connect"):
        """«Підключити» в рядку: повертає зв'язок, а несполучений пристрій
        сполучає. action="repair" — сполучити заново."""

        device = self.card_devices.get(key)

        # Одна дія з пристроєм за раз
        if device is None or self.unpair_thread is not None:
            return

        name = self.shown_name(key, device, "Пристрій")
        address = str(device.get("address") or "")

        thread = PairingThread(
            action, address, name=device.get("name") or "",
            kind=device.get("kind")
        )

        # Сигнали приходять із потоків Windows, тому під'єднуємо методи вікна,
        # а не lambda (див. pair_from_search)
        self.connecting = (key, name, address, action)
        thread.search_started.connect(self.connect_search_started)
        thread.pin_shown.connect(self.show_connect_pin)
        thread.pin_requested.connect(self.ask_connect_pin)
        thread.found.connect(self.replace_connecting_address)
        thread.done.connect(self.connect_finished)
        thread.old_removed.connect(self.old_pairing_removed)

        # Той самий слот, що й «Забути»
        self.set_device_thread(thread)
        start_thread(thread)

        self.show_message(
            tr("{name}: підключення…", name=name), duration=ACTION_MESSAGE_MS
        )

    def connect_search_started(self):

        self.show_message(
            f"{self.connecting[1]}: "
            f"{tr('Увімкніть на пристрої режим сполучення')}",
            duration=ACTION_MESSAGE_MS
        )

    def show_connect_pin(self, pin):

        name = self.connecting[1]
        text = (
            f"{tr('PIN-код: {pin}', pin=pin)}. "
            f"{tr('Введіть або підтвердьте його на пристрої')}"
        )

        if not self.show_message(f"{name}: {text}", duration=ACTION_MESSAGE_MS):
            self.show_test_toast(name, text)

    def ask_connect_pin(self, reply):
        self.ask_pin(self.connecting[1], reply)

    def ask_pin(self, name, reply):
        """Сторінка введення PIN-коду. reply(pin) або reply(None)."""

        def send(pin):
            self.pin_reply = None
            reply(pin)
            self.show_message(
                tr("{name}: підключення…", name=name), duration=ACTION_MESSAGE_MS
            )

        def cancel():
            self.pin_reply = None
            reply(None)

        self.ask_text(
            tr("Введіть PIN-код"),
            tr("Щоб підключити «{name}», введіть його PIN-код.", name=name)
            + "\n\n" + tr(
                "Код зазвичай указано в інструкції до пристрою. "
                "Найчастіше це 0000 або 1234."
            ),
            tr("PIN-код"), tr("Підключити"), tr("Скасувати"), send, cancel
        )
        self.pin_reply = reply

        # Пристрій чекає на код недовго, тож сховане віконце показуємо
        if not self.isVisible():
            self.open_at(self.dialog_page)
            self.dialog_edit.setFocus()

    def close_pin_page(self):
        """Сполучення закінчилося раніше, ніж ввели код."""

        if self.pin_reply is not None:
            self._close_dialog(None)

    def replace_connecting_address(self, address, name):
        """Пристрій сполучено з іншою адресою: оновлюємо його у списку."""

        old = self.connecting[2]
        new_key, old_key = address_key(address), address_key(old)

        saved, seen = [], set()

        for item in self.saved_device_list():

            if address_key(item["address"]) == old_key:
                item = {**item, "address": address, "name": name or item["name"]}

            if address_key(item["address"]) not in seen:
                seen.add(address_key(item["address"]))
                saved.append(item)

        self.settings.setValue("saved_devices", saved)
        self.show_paired_device(address)

        # Своя назва, пороги й місце у списку лишаються за пристроєм
        self.move_device_settings(old, address)

        order = self.device_order()

        if old_key in order and new_key not in order:
            self.settings.setValue(
                "device_order",
                [new_key if key == old_key else key for key in order]
            )

        self.redraw_last_devices()

    def connect_finished(self, ok, message):

        self.close_pin_page()

        key, name, _address, action = self.connecting

        # Сполучення могло застаріти: пропонуємо створити нове
        if (
            not ok and action == "connect" and key in self.card_devices
            and message in (tr(NOT_CONNECTED_MESSAGE), tr(SELF_CONNECT_MESSAGE))
            and self.isVisible()
            and self.stackedWidget.currentWidget() is self.dashboard
        ):
            self.set_device_thread(None)
            self.message.hide()
            self.ask(
                tr("Сполучити {name} знову?", name=name),
                message + "\n\n" + tr(
                    "Якщо пристроєм давно не користувалися або його скинули, "
                    "сполучіть його знову. Спершу ввімкніть на ньому режим "
                    "сполучення. Windows видалить старе сполучення і створить нове."
                ),
                tr("Сполучити"), tr("Скасувати"),
                lambda yes: self.repair_from_card(key) if yes else None
            )
            return

        self.card_action_finished(name, ok, message)

    def repair_from_card(self, key):

        device = self.card_devices.get(key)

        if device is None or self.unpair_thread is not None:
            return

        # Не вдасться сполучити — пристрій лишиться у списку
        self.save_known_device(
            device["address"], device.get("name"), device.get("kind")
        )
        self.reconnect_from_card(key, "repair")

    def confirm_disconnect_device(self, key):
        """«Відключити пристрій» у меню «⋯»."""

        device = self.card_devices.get(key)

        if device is None:
            return

        name = self.shown_name(key, device, "Пристрій")
        kind, _label = detect_device_type(
            device.get("name") or name, device.get("kind")
        )

        # Без миші чи клавіатури можна лишитися випадково, тому перепитуємо
        if kind not in ("mouse", "keyboard"):
            self.disconnect_device(key)
            return

        self.ask(
            tr("Відключити {name}?", name=name),
            tr("Цей пристрій не працюватиме, доки не підключиться знову. "
            "Щоб повернути його, скористайтеся ним або натисніть «Підключити»."),
            tr("Відключити"), tr("Скасувати"),
            lambda yes: self.disconnect_device(key) if yes else None
        )

    def disconnect_device(self, key):

        device = self.card_devices.get(key)

        # Поки думали над відповіддю, могла початися інша дія
        if device is None or self.unpair_thread is not None:
            return

        name = self.shown_name(key, device, "Пристрій")

        thread = PairingThread("disconnect", str(device.get("address") or ""))
        thread.done.connect(
            lambda ok, message, n=name, d=dict(device):
                self.disconnect_finished(n, d, ok, message)
        )

        self.set_device_thread(thread)
        start_thread(thread)

        self.show_message(
            tr("{name}: відключення…", name=name), duration=ACTION_MESSAGE_MS
        )

    def disconnect_finished(self, name, device, ok, message):

        # Без цього пристрій зник би зі списку разом із кнопкою «Підключити»
        if ok:
            self.save_known_device(
                device["address"], device.get("name"), device.get("kind")
            )
            self.render_search()

        self.card_action_finished(name, ok, message)

    def card_action_finished(self, name, ok, message):

        self.set_device_thread(None)

        self.show_result(name, message, ok)

        QTimer.singleShot(1500, self.refresh_windows_devices)

    def show_result(self, name, message, ok):
        """Чим закінчилася дія. Якщо віконце вже сховали — сповіщенням Windows."""

        if not self.show_message(
            f"{name}: {message}", error=not ok, duration=4000 if ok else 6000
        ):
            self.show_test_toast(name, message)

    def confirm_forget_device(self, name, address):

        self.ask(
            tr("Забути {name}?", name=name),
            tr("Пристрій буде видалено з Windows і з цього списку. "
            "Щоб користуватися ним знову, його треба буде підключити "
            "кнопкою «Додати пристрій» або в Параметрах Windows."),
            tr("Забути"), tr("Скасувати"),
            lambda yes: self.forget_device(name, address) if yes else None
        )

    def forget_device(self, name, address):

        # Поки думали над відповіддю, могла початися інша дія
        if self.unpair_thread is not None:
            return

        thread = PairingThread("unpair", address)
        thread.done.connect(
            lambda ok, message, n=name, a=address: self.forget_finished(n, a, ok, message)
        )

        self.set_device_thread(thread)
        start_thread(thread)

        self.show_message(
            tr("{name}: видалення…", name=name), duration=ACTION_MESSAGE_MS
        )

    def forget_finished(self, name, address, ok, message):

        self.set_device_thread(None)

        if ok:
            self.forget_paired_device(address)
            self.remove_saved_device(address, name, quiet=True)

        self.show_result(name, message, ok)

        # Windows відключає пристрій не миттєво: оновлюємо картки трохи згодом
        QTimer.singleShot(1500, self.refresh_windows_devices)

    def old_pairing_removed(self, address):
        """Пристрій змінив адресу: старої вже немає у Windows, прибираємо й тут."""

        self.forget_paired_device(address)
        self.remove_saved_device(address, quiet=True)

    def remove_saved_device(self, address, name="", quiet=False):
        """Прибирає пристрій зі списку, доданого на сторінці «Додати пристрій»."""

        key = address_key(address)
        saved = self.saved_device_list()
        kept = [item for item in saved if address_key(item["address"]) != key]

        if len(kept) != len(saved):
            self.settings.setValue("saved_devices", kept)

        # Сполучений пристрій інакше одразу повернувся б до списку
        if self.is_extra_paired(address):
            self.hide_paired_device(address)

        self.forecasts.forget(key)
        self.redraw_last_devices()

        # У результатах пошуку пристрій знову можна додати
        self.render_search()

        if not quiet:
            self.show_message(tr(
                "{name}: прибрано зі списку.", name=name or tr("Пристрій")
            ))

    def show_windows_error(self, error):

        # Подробиці — у підказці й журналі, на екрані лише суть
        self.last_error = str(error) or tr("Невідома помилка")

        # Не оновилося нічого: застаріли всі пристрої
        if self.last_devices is not None:
            self.last_devices = [
                {**device, "stale": True} for device in self.last_devices
            ]

        self.show_update_status()
        self.redraw_last_devices()

    def update_status_text(self):
        """Напис про останнє оновлення для сторінки й віконця трею."""

        if not self.last_error:
            return self.last_update_text

        if not self.last_update_time:
            return tr("Не вдалося отримати дані")

        return tr("Не вдалося оновити. Дані за {time}", time=self.last_update_time)

    def show_update_status(self):

        colors = self.theme_colors()

        # Час показуємо біля заголовка, а помилку — смугою над списком
        self.windows_status.setText(self.last_update_text if not self.last_error else "")
        self.windows_status.set_color(colors["secondary"])

        self.error_label.setText(self.update_status_text())
        self.error_label.set_color(colors["text"])
        self.error_band.setToolTip(self.last_error)
        self.error_band.setVisible(bool(self.last_error))

        self.show_overview_status()

    def show_update_notice(self):
        """Знак на кнопці «Налаштування»: вийшла нова версія."""

        tooltip = settings_tooltip(self.new_version)

        self.new_version_mark.setVisible(bool(self.new_version))
        self.settings_nav.setToolTip(tooltip)
        self.settings_nav.setAccessibleName(tooltip)

    def show_test_toast(self, title, message):

        toast = Notification(
            app_id="Bluetooth Battery",
            title=toast_text(title),
            msg=toast_text(message)
        )

        toast.set_audio(audio.Default, loop=False)

        # Сповіщення показує PowerShell: його можуть заборонити. Список
        # пристроїв однаково має оновитися
        try:
            toast.show()
        except OSError:
            logger.exception("Не вдалося показати сповіщення")

    def check_battery_notifications(self, battery, device_name, device_key):

        battery_level = int(battery)
        levels = self.notify_levels(device_key)

        # Перші дані про пристрій після запуску програми
        first_reading = device_key not in self.checked_devices
        self.checked_devices.add(device_key)

        # Чи перетнув заряд щойно поріг, про який треба повідомити
        crossed = False

        for level in NOTIFY_LEVELS:

            # За адресою, а не назвою: назви двох пристроїв можуть збігатися
            notification_key = (device_key, level)

            # Повний заряд ще не нижчий за поріг 100%
            if battery_level > level or battery_level == 100:
                # Заряд знову вищий за поріг (зарядили): можна повідомити ще раз
                if battery_level > level + NOTIFY_RESET_MARGIN or battery_level == 100:
                    self.notified_thresholds.discard(notification_key)
                continue

            if notification_key in self.notified_thresholds:
                continue

            # Позначаємо навіть вимкнений поріг: щоб, увімкнувши його пізніше,
            # не отримати застаріле сповіщення
            self.notified_thresholds.add(notification_key)

            if first_reading and level > QUIET_START_LEVEL:
                continue

            crossed = crossed or level in levels

        # Одне сповіщення, навіть якщо перетнуто кілька порогів
        if not crossed:
            return

        # Заголовок — за фактичним зарядом: деякі пристрої повідомляють його
        # великими кроками, і заряд буває набагато нижчим за поріг
        if battery_level <= 5:
            title = tr("Майже розряджено")
        elif battery_level <= 10:
            title = tr("Критичний заряд")
        elif battery_level <= 20:
            title = tr("Низький заряд")
        else:
            title = tr("Заряд знижується")

        ending = "!" if battery_level <= 10 else "."

        self.show_test_toast(
            title,
            tr(
                "{device_name}: залишилося {battery_level}% заряду{ending}",
                device_name=device_name, battery_level=battery_level,
                ending=ending
            )
        )


def toast_text(text):
    """Текст, безпечний для сповіщення.

    winotify вставляє його в скрипт PowerShell, тож назва пристрою на кшталт
    «$(команда)» без цього виконалася б як команда.
    """

    # Прибираємо переноси рядків і невидимі керівні символи
    text = "".join(
        char if char.isprintable() else " " for char in str(text)
    )

    # Кінець блоку CDATA, у якому стоїть текст
    text = text.replace("]]>", "]] >")

    # Спецсимволи PowerShell
    return text.replace("`", "``").replace("$", "`$")


def device_count_text(count):
    """"1 пристрій", "2 пристрої", "5 пристроїв"."""

    if current_language() == "en":
        return f"{count} device" if count == 1 else f"{count} devices"

    if count % 10 == 1 and count % 100 != 11:
        word = "пристрій"
    elif count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        word = "пристрої"
    else:
        word = "пристроїв"

    return f"{count} {word}"
