# Вкладка "Пристрої": картки пристроїв, кнопка оновлення, сповіщення
# про заряд, значки окремих пристроїв у треї.
#
# DevicesPageMixin підмішується в BluetoothMonitor (window.py) і працює
# з його спільним станом (self.settings, self.theme_colors() тощо),
# тому його методи не викликають напряму — лише через self у BluetoothMonitor.

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    Action,
    FluentIcon,
    IconWidget,
    InfoBar,
    InfoBarPosition,
    MessageBox,
    PillPushButton,
    PrimaryPushButton,
    PushButton,
    SimpleCardWidget,
    SmoothScrollArea,
    RoundMenu,
    StrongBodyLabel,
    TitleLabel,
    TransparentToolButton,
)
from qfluentwidgets.common.font import getFont
from winotify import Notification, audio

from app_theme import CRITICAL_LEVEL, THEMES, WARNING_SIGN, battery_color
from bt_pairing import PairingThread, is_bluetooth_address
from device_icons import DEFAULT_KIND, detect_device_type, device_pixmap
from threads import start_thread
from tray_icon import make_tray_icon, taskbar_is_light
from widgets import ElidedLabel, WindowsMonitorThread

# Як часто опитувати Windows про пристрої (мілісекунди).
# Більше число дає менше навантаження у фоні, але повільніше оновлення заряду.
POLL_INTERVAL_MS = 30000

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

# Ширина смужки заряду в картці
CARD_BAR_WIDTH = 180

# Висота картки пристрою (пікселі): не залежить від розміру вікна
DEVICE_CARD_HEIGHT = 68


def make_scroll_page(page):
    """Прозора прокручувана сторінка. Повертає (область, вертикальний layout)."""

    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)

    scroll = SmoothScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    content = QWidget()
    content.setObjectName("pageContent")

    # Фон не заливаємо: під сторінкою видно фон вікна
    scroll.viewport().setAutoFillBackground(False)
    content.setAutoFillBackground(False)
    scroll.viewport().setStyleSheet("background: transparent;")

    layout = QVBoxLayout(content)
    layout.setContentsMargins(36, 28, 36, 28)
    layout.setSpacing(16)

    scroll.setWidget(content)
    outer.addWidget(scroll)

    return scroll, layout


# Підписи з другорядним текстом: їм оновлюємо колір при зміні теми
MUTED_LABELS = []


def update_muted_colors(theme_key):
    """Колір другорядного тексту в підписах бібліотеки.

    Бібліотека знає лише світлий і темний режими, тож відтінок для темного
    режиму беремо з поточної теми (у мідної він теплий)."""

    dark_key = theme_key if theme_key != "light" else "dark"

    for label in list(MUTED_LABELS):
        try:
            label.setTextColor(
                QColor(THEMES["light"]["secondary"]),
                QColor(THEMES[dark_key]["secondary"])
            )
        except RuntimeError:
            # Підпис уже видалено разом зі сторінкою
            MUTED_LABELS.remove(label)


def muted(label, size=None):
    """Другорядний сірий текст. Підписи бібліотеки мають власний колір,
    тож задаємо його через її ж метод, окремо для світлої й темної теми."""

    label.setTextColor(
        QColor(THEMES["light"]["secondary"]),
        QColor(THEMES["dark"]["secondary"])
    )
    MUTED_LABELS.append(label)

    if size is not None:
        font = label.font()
        font.setPixelSize(size)
        label.setFont(font)

    return label


def wrapping(label):
    """Довгий текст переносить на новий рядок і не розтягує ним вікно."""

    label.setWordWrap(True)
    label.setSizePolicy(
        QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
    )
    return label


def page_header(title_text, subtitle_label, button):
    """Рядок заголовка: назва й підпис ліворуч, кнопка (або кілька) праворуч."""

    row = QHBoxLayout()
    row.setSpacing(16)

    text = QVBoxLayout()
    text.setSpacing(2)

    title = TitleLabel(title_text)
    font = title.font()
    font.setPixelSize(28)
    title.setFont(font)
    text.addWidget(title)

    if subtitle_label is not None:
        text.addWidget(subtitle_label)

    row.addLayout(text, 1)

    buttons = button if isinstance(button, (list, tuple)) else [button]

    for item in buttons:
        if item is not None:
            row.addWidget(item, 0, Qt.AlignmentFlag.AlignBottom)

    return row


class DevicesPageMixin:
    """Усе, що стосується вкладки "Пристрої"."""

    def set_device_icon(self, label, kind):

        # Коло під значком у кольорах поточної теми
        label.setStyleSheet(
            f"background-color: {self.theme_colors()['icon_bg']};"
            "border-radius: 20px;"
        )

        # Невідомий пристрій отримує загальний значок Bluetooth
        label.setPixmap(
            device_pixmap(
                kind if kind else DEFAULT_KIND,
                self.theme_colors()["text"],
                20,
                self.devicePixelRatioF()
            )
        )

    def create_mouse_card(self, name):

        card = SimpleCardWidget()
        card.setObjectName("deviceCard")

        # Однакова висота картки за будь-якого розміру вікна
        card.setFixedHeight(DEVICE_CARD_HEIGHT)

        row = QHBoxLayout(card)
        row.setContentsMargins(20, 14, 20, 14)
        row.setSpacing(16)

        device_kind, device_type = detect_device_type(name)

        # Значок пристрою в колі
        type_icon_label = QLabel()
        type_icon_label.setObjectName("iconCircle")
        type_icon_label.setFixedSize(40, 40)
        type_icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_device_icon(type_icon_label, device_kind)

        row.addWidget(type_icon_label)

        # Назва та рядок "Тип · З'єднання · ● Стан"
        text = QVBoxLayout()
        text.setSpacing(2)

        name_label = ElidedLabel(name, self.theme_colors()["text"])
        name_label.setFont(getFont(14, QFont.Weight.DemiBold))

        status_label = QLabel("Перевірка...")
        status_label.setObjectName("mutedLabel")
        status_label.setTextFormat(Qt.TextFormat.RichText)
        status_label.setStyleSheet("font-size: 12px;")
        status_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )

        text.addStretch()
        text.addWidget(name_label)
        text.addWidget(status_label)
        text.addStretch()

        row.addLayout(text, 1)

        # Відсоток і смужка заряду
        battery_box = QVBoxLayout()
        battery_box.setSpacing(8)

        battery_label = QLabel("--%")
        battery_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        battery_label.setStyleSheet("font-size: 20px; font-weight: 600;")

        battery_bar = QProgressBar()
        battery_bar.setObjectName("batteryBar")
        battery_bar.setRange(0, 100)
        battery_bar.setValue(0)
        battery_bar.setTextVisible(False)
        battery_bar.setFixedSize(CARD_BAR_WIDTH, 4)

        battery_box.addStretch()
        battery_box.addWidget(battery_label)
        battery_box.addWidget(battery_bar)
        battery_box.addStretch()

        row.addLayout(battery_box)

        # Меню дій з пристроєм: «Забути пристрій», «Прибрати зі списку»
        more_button = TransparentToolButton(FluentIcon.MORE)
        more_button.setFixedSize(32, 32)
        more_button.setCursor(Qt.CursorShape.PointingHandCursor)
        more_button.setToolTip("Дії з пристроєм")
        row.addWidget(more_button, 0, Qt.AlignmentFlag.AlignVCenter)

        return card, {
            "more": more_button,
            "type_icon": type_icon_label,
            "name": name_label,
            "status": status_label,
            "battery_label": battery_label,
            "battery_bar": battery_bar,
        }

    def init_dashboard(self):

        self.dashboard_scroll, layout = make_scroll_page(self.dashboard)

        # Час останнього оновлення під заголовком
        self.windows_status = wrapping(muted(CaptionLabel(""), 14))

        # Пошук і підключення нових пристроїв (вікно «Додати пристрій»)
        self.add_device_button = PushButton(FluentIcon.ADD, "Додати пристрій")
        self.add_device_button.setMinimumHeight(32)
        self.add_device_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_device_button.clicked.connect(self.open_add_device_dialog)

        self.refresh_button = PrimaryPushButton("Оновити")
        self.refresh_button.setMinimumHeight(32)
        self.refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)

        # Анімація значка
        self.refresh_angle = 0

        self.refresh_icon_timer = QTimer(self)
        self.refresh_icon_timer.setInterval(60)
        self.refresh_icon_timer.timeout.connect(
            self.rotate_refresh_icon
        )

        self.set_refresh_icon()

        self.refresh_button.clicked.connect(
            self.refresh_now
        )

        layout.addLayout(
            page_header(
                "Пристрої",
                self.windows_status,
                (self.add_device_button, self.refresh_button)
            )
        )

        # Підключені пристрої: завжди видно
        connected_title = StrongBodyLabel("Підключені")
        layout.addSpacing(4)
        layout.addWidget(connected_title)

        # Контейнер карток займає рівно стільки місця, скільки самі картки:
        # вільне місце вікна лишається внизу сторінки, а не між блоками
        self.cards_container = QWidget()
        self.cards_container.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(4)
        layout.addWidget(self.cards_container)

        # Не підключені пристрої: рядок, що розгортає список
        self.disconnected_expanded = self.settings.value(
            "disconnected_expanded", False, type=bool
        )

        self.disconnected_toggle = CardWidget()
        self.disconnected_toggle.setObjectName("disconnectedToggle")
        self.disconnected_toggle.setFixedHeight(48)
        self.disconnected_toggle.setCursor(Qt.CursorShape.PointingHandCursor)

        toggle_row = QHBoxLayout(self.disconnected_toggle)
        toggle_row.setContentsMargins(20, 0, 20, 0)
        toggle_row.setSpacing(12)

        self.disconnected_arrow = IconWidget(FluentIcon.CHEVRON_RIGHT_MED)
        self.disconnected_arrow.setFixedSize(12, 12)

        self.disconnected_count = muted(CaptionLabel(""))

        toggle_row.addWidget(self.disconnected_arrow)
        toggle_row.addWidget(BodyLabel("Не підключені"), 1)
        toggle_row.addWidget(self.disconnected_count)

        self.disconnected_toggle.clicked.connect(
            self.toggle_disconnected
        )
        layout.addWidget(self.disconnected_toggle)

        self.disconnected_container = QWidget()
        self.disconnected_layout = QVBoxLayout(
            self.disconnected_container
        )
        self.disconnected_layout.setContentsMargins(0, 0, 0, 0)
        self.disconnected_layout.setSpacing(4)
        self.disconnected_container.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        layout.addWidget(self.disconnected_container)

        self.disconnected_toggle.hide()
        self.disconnected_container.hide()

        self.mouse_widgets = {}
        self.device_cards = {}
        self.card_connected = {}
        self.card_devices = {}

        # Видалення пристрою з Windows, що виконується зараз
        self.unpair_thread = None

        # Сповіщення про низький заряд: картка з трьома порогами
        notify_card = SimpleCardWidget()
        notify_card.setObjectName("notifyCard")

        notify_row = QHBoxLayout(notify_card)
        notify_row.setContentsMargins(20, 16, 20, 16)
        notify_row.setSpacing(16)

        bell = IconWidget(FluentIcon.RINGER)
        bell.setFixedSize(20, 20)
        notify_row.addWidget(bell)

        notify_text = QVBoxLayout()
        notify_text.setSpacing(2)
        notify_text.addWidget(BodyLabel("Сповіщення про низький заряд"))

        notify_hint = muted(CaptionLabel(
            "Нагадування, коли заряд опускається до порогу"
        ))
        notify_text.addWidget(notify_hint)

        notify_row.addLayout(notify_text, 1)

        # Пороги — кнопки-перемикачі; інтерфейс такий самий, як у чекбокса
        # (isChecked/setChecked/toggled), тож решта коду не змінилась
        self.notify_50_checkbox = PillPushButton("50%")
        self.notify_50_checkbox.setToolTip("Заряд знижується")

        self.notify_20_checkbox = PillPushButton("20%")
        self.notify_20_checkbox.setToolTip("Низький заряд")

        self.notify_10_checkbox = PillPushButton("10%")
        self.notify_10_checkbox.setToolTip("Критичний заряд")

        self.notify_5_checkbox = PillPushButton("5%")
        self.notify_5_checkbox.setToolTip("Майже розряджено")

        for level, button in (
            (50, self.notify_50_checkbox),
            (20, self.notify_20_checkbox),
            (10, self.notify_10_checkbox),
            (5, self.notify_5_checkbox),
        ):
            button.setCheckable(True)
            button.setChecked(
                self.settings.value(
                    f"notifications/{level}", True, type=bool
                )
            )
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.toggled.connect(
                lambda checked, level=level: self.settings.setValue(
                    f"notifications/{level}", checked
                )
            )
            notify_row.addWidget(button)

        layout.addSpacing(4)
        layout.addWidget(notify_card)

        layout.addStretch()

    def set_refresh_icon(self):

        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Колір тексту на акцентній кнопці
        pen = QPen(QColor(self.theme_colors()["accent_text"]))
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

        self.refresh_button.setIcon(QIcon(pixmap))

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

        self.refresh_button.setIcon(QIcon(rotated))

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
        self.refresh_button.setIcon(QIcon(self.refresh_icon_pixmap))

    def refresh_windows_devices(self):

        if (
            self.monitor_thread is not None
            and self.monitor_thread.isRunning()
        ):
            return

        self.windows_status.setText("Оновлення пристроїв...")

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

    def update_device_tray_icon(self, key, name, battery, light_taskbar=None):

        # Іконка одразу в кількох розмірах: Windows візьме потрібний під свій DPI
        icon = make_tray_icon(battery, light_taskbar)

        if key not in self.device_tray_icons:
            self.device_tray_icons[key] = QSystemTrayIcon(self)
            self.device_tray_icons[key].activated.connect(
                self.on_tray_activated
            )

        tray = self.device_tray_icons[key]

        tray.setIcon(icon)
        tray.setToolTip(
            f"{name}: залишилось {battery}%" if battery is not None else name
        )
        tray.show()

    def place_device_card(self, key, connected):

        card = self.device_cards[key]

        # Картка вже в правильному списку
        if self.card_connected.get(key) == connected:
            return

        self.cards_layout.removeWidget(card)
        self.disconnected_layout.removeWidget(card)

        if connected:
            self.cards_layout.addWidget(card)
        else:
            self.disconnected_layout.addWidget(card)

        self.card_connected[key] = connected

    def update_disconnected_section(self):

        count = sum(
            1 for is_connected in self.card_connected.values()
            if not is_connected
        )

        self.disconnected_arrow.setIcon(
            FluentIcon.CHEVRON_DOWN_MED if self.disconnected_expanded
            else FluentIcon.CHEVRON_RIGHT_MED
        )

        self.disconnected_count.setText(device_count_text(count))

        self.disconnected_toggle.setVisible(count > 0)
        self.disconnected_container.setVisible(
            count > 0 and self.disconnected_expanded
        )

    def toggle_disconnected(self):

        self.disconnected_expanded = not self.disconnected_expanded

        self.settings.setValue(
            "disconnected_expanded",
            self.disconnected_expanded
        )

        self.update_disconnected_section()

    def devices_polled(self, devices):
        """Свіжі дані від Windows (на відміну від перемальовування старих)."""

        self.mark_updated()
        self.last_error = ""
        self.show_update_status()

        # Якщо одразу після старту підключених пристроїв ще не видно,
        # пробуємо ще раз швидше, а не чекаємо повний інтервал опитування
        if any(device.get("status") == "Connected" for device in devices):
            self.fast_poll_attempts = 0
        elif self.fast_poll_attempts < len(FAST_POLL_DELAYS_MS):

            delay = FAST_POLL_DELAYS_MS[self.fast_poll_attempts]
            self.fast_poll_attempts += 1

            QTimer.singleShot(delay, self.refresh_windows_devices)

        self.display_windows_devices(devices)

    def display_windows_devices(self, devices):

        # Запам'ятовуємо останні дані: ними можна швидко оновити вікно,
        # коли його відкриють, не опитуючи Windows ще раз
        self.last_devices = devices

        theme_key = self.theme_key()
        tc = self.theme_colors()

        # Підключені пристрої
        found_devices = {}

        for device in devices:

            if device.get("status") != "Connected":
                continue

            key = (
                device.get("address")
                or device.get("id")
                or device.get("name")
            )

            if key:
                found_devices[key] = device

        # Пристрої, додані кнопкою «Додати» у вкладці «Пошук».
        # Підключені вже є в списку від Windows; решту показуємо
        # як не підключені, щоб вони не зникали з вкладки
        connected = {address_key(key) for key in found_devices}

        for saved in self.saved_device_list():

            address = saved["address"]

            if address_key(address) in connected:
                continue

            found_devices[address.upper()] = {
                "name": saved.get("name") or "Невідомий пристрій",
                "address": address.upper(),
                "status": "Disconnected",
                "connection_type": "Bluetooth",
                "battery": None
            }

        # Видаляємо картки пристроїв, яких більше немає
        for key in list(self.device_cards.keys()):

            if key not in found_devices:

                card = self.device_cards.pop(key)
                self.mouse_widgets.pop(key, None)
                self.card_connected.pop(key, None)
                self.card_state.pop(key, None)
                self.card_devices.pop(key, None)

                self.cards_layout.removeWidget(card)
                self.disconnected_layout.removeWidget(card)
                card.deleteLater()

        # Створюємо або оновлюємо картки
        for key, device in found_devices.items():

            name = device.get("name") or "Невідомий пристрій"

            # Створюємо картку, якщо пристрій новий
            if key not in self.device_cards:

                card, widgets = self.create_mouse_card(name)

                self.device_cards[key] = card
                self.mouse_widgets[key] = widgets

                widgets["more"].clicked.connect(
                    lambda _=False, k=key: self.show_card_menu(k)
                )

            widgets = self.mouse_widgets[key]
            card = self.device_cards[key]

            # Дані пристрою для меню «⋯»
            self.card_devices[key] = device

            connected = device.get("status") == "Connected"
            address = device.get("address", "--")
            connection_type = device.get("connection_type", "Bluetooth")

            battery = device.get("battery")
            battery = int(battery) if battery is not None else None

            # Сповіщення перевіряємо щоразу: це дешево
            if battery is not None:
                self.check_battery_notifications(battery, name, key)

            self.place_device_card(key, connected)

            # Нічого не змінилося: віджети не чіпаємо
            state = (
                name, connected, address, connection_type,
                battery, theme_key,
            )

            if self.card_state.get(key) == state:
                continue

            self.card_state[key] = state

            # Назва, тип і значок пристрою
            widgets["name"].setText(name)
            widgets["name"].set_color(tc["text"])

            device_kind, device_type = detect_device_type(name)
            self.set_device_icon(widgets["type_icon"], device_kind)

            # Повна назва й адреса — у підказці при наведенні на картку
            card.setToolTip(f"{name}\n{connection_type} • {address}")

            # Рядок "Тип · З'єднання · ● Стан"
            if connected:
                dot_color = tc["connected"]
                state_text = "Підключено"
            else:
                dot_color = tc["secondary"]
                state_text = "Не підключено"

            widgets["status"].setText(
                f"{device_type} · {connection_type} · "
                f"<span style='color: {dot_color};'>●</span> {state_text}"
            )
            widgets["status"].setStyleSheet(
                f"color: {tc['secondary']}; font-size: 12px;"
            )

            # Заряд батареї
            if battery is None:

                widgets["battery_label"].setText("--%")
                widgets["battery_bar"].setValue(0)

                widgets["battery_label"].setStyleSheet(
                    f"font-size: 20px; font-weight: 600; color: {tc['secondary']};"
                )

                continue

            # Низький заряд видно не лише за кольором: у мідній темі кольори близькі
            low = battery < CRITICAL_LEVEL
            widgets["battery_label"].setText(
                f"{WARNING_SIGN} {battery}%" if low else f"{battery}%"
            )
            widgets["battery_bar"].setValue(battery)

            # Колір залежно від заряду
            color = battery_color(battery, theme_key)

            widgets["battery_label"].setStyleSheet(
                f"font-size: 20px; font-weight: 600; color: {color};"
            )

            widgets["battery_bar"].setStyleSheet(f"""
                QProgressBar {{
                    background-color: {tc['bar_bg']};
                    border: none;
                    border-radius: 2px;
                }}

                QProgressBar::chunk {{
                    background-color: {color};
                    border-radius: 2px;
                }}
            """)

        # Оновлюємо окремі значки трею для підключених пристроїв
        self.update_disconnected_section()
        connected_keys = set()

        # Цифри в треї мають бути видні на панелі задач Windows,
        # тож їхній колір залежить від теми самої Windows, а не програми
        light_taskbar = taskbar_is_light()

        for key, device in found_devices.items():

            battery = device.get("battery")

            if (
                device.get("status") != "Connected"
                or battery is None
            ):
                continue

            connected_keys.add(key)

            name = device.get("name") or "Bluetooth-пристрій"

            battery = int(battery)

            # Значок перемальовуємо лише коли змінився заряд, назва
            # або тема панелі задач
            tray_key = (name, battery, light_taskbar)

            if (
                self.tray_state.get(key) == tray_key
                and key in self.device_tray_icons
            ):
                continue

            self.tray_state[key] = tray_key

            self.update_device_tray_icon(
                key,
                name,
                battery,
                light_taskbar
            )

        # Видаляємо значки відключених пристроїв
        for key in list(self.device_tray_icons.keys()):

            if key not in connected_keys:

                self.device_tray_icons[key].hide()
                self.device_tray_icons[key].deleteLater()

                del self.device_tray_icons[key]
                self.tray_state.pop(key, None)

        # Немає жодного значка пристрою: показуємо значок програми
        self.update_app_tray_visibility()

    def saved_device_list(self):
        """Пристрої, додані у вкладці «Пошук»: [{"name", "address"}, ...]."""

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

    def show_card_menu(self, key):
        """Меню кнопки «⋯» на картці пристрою."""

        device = self.card_devices.get(key)
        widgets = self.mouse_widgets.get(key)

        if device is None or widgets is None:
            return

        name = device.get("name") or "Пристрій"
        address = str(device.get("address") or "")
        saved = address_key(address) in {
            address_key(item["address"]) for item in self.saved_device_list()
        }

        menu = RoundMenu(parent=self)
        self.style_menu(menu)

        busy = self.unpair_thread is not None and self.unpair_thread.isRunning()

        if not self.card_connected.get(key) and is_bluetooth_address(address):
            connect = Action(FluentIcon.CONNECT, "Підключити")
            connect.setEnabled(not busy)
            connect.triggered.connect(
                lambda _=False: self.reconnect_from_card(name, address)
            )
            menu.addAction(connect)
            menu.addSeparator()

        forget = Action(FluentIcon.DELETE, "Забути пристрій")
        forget.setEnabled(
            is_bluetooth_address(address)
            and (self.unpair_thread is None or not self.unpair_thread.isRunning())
        )
        forget.triggered.connect(
            lambda _=False: self.confirm_forget_device(name, address)
        )
        menu.addAction(forget)

        if saved:
            remove = Action(FluentIcon.REMOVE, "Прибрати зі списку")
            remove.triggered.connect(
                lambda _=False: self.remove_saved_device(address, name)
            )
            menu.addAction(remove)

        button = widgets["more"]
        menu.exec(button.mapToGlobal(QPoint(0, button.height())))

    def reconnect_from_card(self, name, address):
        """«Підключити» з меню картки: повторне підключення сполученого пристрою."""

        thread = PairingThread("reconnect", address)
        thread.done.connect(
            lambda ok, message, n=name: self.card_action_finished(n, ok, message)
        )

        # Той самий слот, що й «Забути»: одна дія з карткою за раз
        self.unpair_thread = thread
        start_thread(thread)

        InfoBar.info(
            name, "Підключення...", parent=self,
            position=InfoBarPosition.TOP_RIGHT, duration=3000,
        )

    def card_action_finished(self, name, ok, message):

        self.unpair_thread = None

        if ok:
            InfoBar.success(
                name, message, parent=self,
                position=InfoBarPosition.TOP_RIGHT, duration=4000,
            )
        else:
            InfoBar.error(
                name, message, parent=self,
                position=InfoBarPosition.TOP_RIGHT, duration=6000,
            )

        QTimer.singleShot(1500, self.refresh_windows_devices)

    def confirm_forget_device(self, name, address):

        box = MessageBox(
            f"Забути {name}?",
            "Пристрій буде видалено з Windows і з цього списку. "
            "Щоб користуватися ним знову, його треба буде підключити заново: "
            "кнопкою «Додати пристрій» або в Параметрах Windows.",
            self,
        )
        box.yesButton.setText("Забути")
        box.cancelButton.setText("Скасувати")

        if not box.exec():
            return

        thread = PairingThread("unpair", address)
        thread.done.connect(
            lambda ok, message, n=name, a=address: self.forget_finished(n, a, ok, message)
        )

        self.unpair_thread = thread
        start_thread(thread)

    def forget_finished(self, name, address, ok, message):

        self.unpair_thread = None

        if ok:
            self.remove_saved_device(address, name, quiet=True)
            InfoBar.success(
                name, message, parent=self,
                position=InfoBarPosition.TOP_RIGHT, duration=4000,
            )
        else:
            InfoBar.error(
                name, message, parent=self,
                position=InfoBarPosition.TOP_RIGHT, duration=6000,
            )

        # Windows відключає пристрій не миттєво: оновлюємо картки трохи згодом
        QTimer.singleShot(1500, self.refresh_windows_devices)

    def remove_saved_device(self, address, name="", quiet=False):
        """Прибирає пристрій зі списку, доданого у вкладці «Пошук»."""

        key = address_key(address)
        saved = self.saved_device_list()
        kept = [item for item in saved if address_key(item["address"]) != key]

        if len(kept) != len(saved):
            self.settings.setValue("saved_devices", kept)

        self.redraw_last_devices()

        # У таблиці пошуку пристрій знову можна додати
        if getattr(self, "last_scan_devices", None) is not None:
            self.display_devices(self.last_scan_devices)

        if not quiet:
            InfoBar.info(
                name or "Пристрій", "Прибрано зі списку.", parent=self,
                position=InfoBarPosition.TOP_RIGHT, duration=3000,
            )

    def show_windows_error(self, error):

        # Подробиці — у підказці й журналі, на екрані лише суть
        self.last_error = str(error) or "Невідома помилка"
        self.show_update_status()

    def update_status_text(self):
        """Напис про останнє оновлення для вкладки й віконця трею."""

        if not self.last_error:
            return self.last_update_text

        if not self.last_update_time:
            return f"{WARNING_SIGN} Не вдалося отримати дані"

        return f"{WARNING_SIGN} Не вдалося оновити. Дані за {self.last_update_time}"

    def show_update_status(self):

        self.windows_status.setText(self.update_status_text())
        self.windows_status.setToolTip(self.last_error)

        if self.last_error:
            self.windows_status.setTextColor(
                QColor(battery_color(0, "light")),
                QColor(battery_color(0, self.theme_key()))
            )
        else:
            update_muted_colors(self.theme_key())

    def show_test_toast(self, title, message):

        toast = Notification(
            app_id="Bluetooth Battery",
            title=toast_text(title),
            msg=toast_text(message)
        )

        toast.set_audio(audio.Default, loop=False)
        toast.show()

    def check_battery_notifications(self, battery, device_name, device_key):

        battery_level = int(battery)

        # Від вищого порогу до нижчого: (поріг, перемикач, заголовок)
        thresholds = [
            (50, self.notify_50_checkbox, "Заряд знижується"),
            (20, self.notify_20_checkbox, "Низький заряд"),
            (10, self.notify_10_checkbox, "Критичний заряд"),
            (5, self.notify_5_checkbox, "Майже розряджено"),
        ]

        if not hasattr(self, "notified_thresholds"):
            self.notified_thresholds = set()

        # Пороги, які заряд щойно перетнув і про які ще не повідомляли
        crossed = []

        for threshold, checkbox, title in thresholds:

            # За адресою, а не назвою: назви двох пристроїв можуть збігатися
            notification_key = (device_key, threshold)

            if battery_level > threshold:
                # Заряд знову вищий за поріг (зарядили): можна повідомити ще раз
                if battery_level > threshold + NOTIFY_RESET_MARGIN:
                    self.notified_thresholds.discard(notification_key)
                continue

            if notification_key in self.notified_thresholds:
                continue

            # Позначаємо навіть вимкнений поріг: щоб, увімкнувши його пізніше,
            # не отримати застаріле сповіщення
            self.notified_thresholds.add(notification_key)

            if checkbox.isChecked():
                crossed.append((threshold, title))

        if not crossed:
            return

        # Одне сповіщення про найнижчий перетнутий поріг, з фактичним зарядом.
        # Наприклад, якщо програма стартувала при 15%, буде лише «Низький заряд»,
        # а не два сповіщення поспіль
        threshold, title = min(crossed)

        ending = "!" if threshold <= 10 else "."

        self.show_test_toast(
            title,
            f"{device_name}: залишилося {battery_level}% заряду{ending}"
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


def address_key(address):
    """Адреса для порівняння: без регістру й роздільників."""

    return (
        str(address or "")
        .upper()
        .replace(":", "")
        .replace("-", "")
    )


def device_count_text(count):
    """"1 пристрій", "2 пристрої", "5 пристроїв"."""

    if count % 10 == 1 and count % 100 != 11:
        word = "пристрій"
    elif count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        word = "пристрої"
    else:
        word = "пристроїв"

    return f"{count} {word}"
