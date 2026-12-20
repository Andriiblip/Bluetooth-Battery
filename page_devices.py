# Вкладка "Пристрої": картки пристроїв, кнопка оновлення, сповіщення
# про заряд, значки окремих пристроїв у треї.
#
# DevicesPageMixin підмішується в BluetoothMonitor (window.py) і працює
# з його спільним станом (self.settings, self.theme_colors() тощо),
# тому його методи не викликають напряму — лише через self у BluetoothMonitor.

from datetime import datetime

from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)
from winotify import Notification, audio

from app_theme import battery_color
from device_icons import DEFAULT_KIND, detect_device_type, device_pixmap
from tray_icon import make_tray_icon
from widgets import WindowsMonitorThread

# Як часто опитувати Windows про пристрої (мілісекунди).
# Більше число дає менше навантаження у фоні, але повільніше оновлення заряду.
POLL_INTERVAL_MS = 30000

# Якщо одразу після старту підключених пристроїв не знайдено (Bluetooth-стек
# Windows ще не піднявся), пробуємо ще кілька разів швидше, а не чекаємо
# повний інтервал POLL_INTERVAL_MS. Як тільки пристрій знайдеться, повертаємось
# до звичайного інтервалу.
FAST_POLL_DELAYS_MS = [3000, 6000, 10000]


class DevicesPageMixin:
    """Усе, що стосується вкладки "Пристрої"."""

    def set_device_icon(self, label, kind):

        # Для невідомих пристроїв значок не показуємо
        if kind == DEFAULT_KIND:
            label.clear()
            return

        label.setPixmap(
            device_pixmap(
                kind,
                self.theme_colors()["secondary"],
                18,
                self.devicePixelRatioF()
            )
        )

    def create_mouse_card(self, name):

        card = QFrame()
        card.setObjectName("deviceCard")

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 12, 16, 12)
        card_layout.setSpacing(8)

        device_kind, device_type = detect_device_type(name)

        header = QHBoxLayout()
        header.setSpacing(8)

        name_label = QLabel(name)
        name_label.setStyleSheet(
            "font-size: 14px; font-weight: 600;"
        )

        type_label = QLabel(device_type)
        type_label.setObjectName("mutedLabel")
        type_label.setStyleSheet("font-size: 11px;")

        type_icon_label = QLabel()
        type_icon_label.setFixedSize(18, 18)
        type_icon_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.set_device_icon(type_icon_label, device_kind)

        status_label = QLabel("Перевірка...")
        status_label.setObjectName("mutedLabel")
        status_label.setStyleSheet("font-size: 11px;")

        battery_label = QLabel("--%")
        battery_label.setObjectName("mutedLabel")
        battery_label.setMinimumWidth(52)
        battery_label.setAlignment(
            Qt.AlignmentFlag.AlignRight |
            Qt.AlignmentFlag.AlignVCenter
        )
        battery_label.setStyleSheet(
            "font-size: 20px; font-weight: 700;"
        )

        header.addWidget(name_label)
        header.addWidget(type_label)
        header.addWidget(type_icon_label)
        header.addStretch()
        header.addWidget(status_label)
        header.addWidget(battery_label)

        card_layout.addLayout(header)

        battery_bar = QProgressBar()
        battery_bar.setObjectName("batteryBar")
        battery_bar.setRange(0, 100)
        battery_bar.setValue(0)
        battery_bar.setTextVisible(False)
        battery_bar.setFixedHeight(4)

        card_layout.addWidget(battery_bar)

        footer = QHBoxLayout()

        device_id_label = QLabel("Bluetooth • Очікування пристрою")
        device_id_label.setObjectName("mutedLabel")
        device_id_label.setStyleSheet("font-size: 10px;")

        last_update_label = QLabel("--")
        last_update_label.setObjectName("mutedLabel")
        last_update_label.setStyleSheet("font-size: 10px;")

        footer.addWidget(device_id_label)
        footer.addStretch()
        footer.addWidget(last_update_label)

        card_layout.addLayout(footer)

        return card, {
            "type_icon": type_icon_label,
            "name": name_label,
            "status": status_label,
            "battery_label": battery_label,
            "battery_bar": battery_bar,
            "device_id": device_id_label,
            "last_update": last_update_label,
            "type": type_label
        }

    def init_dashboard(self):

        main_layout = QVBoxLayout(self.dashboard)
        main_layout.setContentsMargins(0, 0, 0, 0)

        self.dashboard_scroll = QScrollArea()
        self.dashboard_scroll.setWidgetResizable(True)
        self.dashboard_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.dashboard_scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.dashboard_content = QWidget()

        # Фон не заливаємо: видно фон вікна, як на вкладці "Пошук"
        self.dashboard_scroll.viewport().setAutoFillBackground(False)
        self.dashboard_content.setAutoFillBackground(False)

        layout = QVBoxLayout(self.dashboard_content)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(16)

        self.dashboard_scroll.setWidget(self.dashboard_content)
        main_layout.addWidget(self.dashboard_scroll)

        # Заголовок
        title = QLabel("Пристрої")
        title.setObjectName("dashboardTitle")
        title.setStyleSheet(
            "font-size: 24px; font-weight: 600;"
        )
        layout.addWidget(title)

            # Підключені пристрої: завжди видно
        connected_title = QLabel("ПІДКЛЮЧЕНІ")
        connected_title.setObjectName("mutedLabel")
        connected_title.setStyleSheet("font-size: 11px; font-weight: 600;")

        layout.addWidget(connected_title)

        self.cards_layout = QVBoxLayout()
        self.cards_layout.setSpacing(10)
        self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addLayout(self.cards_layout)

        # Не підключені пристрої: можна згорнути
        self.disconnected_expanded = self.settings.value(
            "disconnected_expanded", False, type=bool
        )

        self.disconnected_toggle = QPushButton("▸ Не підключені (0)")
        self.disconnected_toggle.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.disconnected_toggle.setObjectName("disconnectedToggle")
        self.disconnected_toggle.clicked.connect(
            self.toggle_disconnected
        )
        layout.addWidget(self.disconnected_toggle)

        self.disconnected_container = QWidget()
        self.disconnected_layout = QVBoxLayout(
            self.disconnected_container
        )
        self.disconnected_layout.setContentsMargins(0, 0, 0, 0)
        self.disconnected_layout.setSpacing(10)
        self.disconnected_layout.setAlignment(
            Qt.AlignmentFlag.AlignTop
        )
        layout.addWidget(self.disconnected_container)

        self.disconnected_toggle.hide()
        self.disconnected_container.hide()

        self.mouse_widgets = {}
        self.device_cards = {}
        self.card_connected = {}

        # Рядок оновлення: кнопка + статус праворуч
        refresh_row = QHBoxLayout()
        refresh_row.setSpacing(12)

        self.refresh_button = QPushButton("Оновити")
        self.refresh_button.setFixedWidth(140)
        self.refresh_button.setMinimumHeight(32)
        self.refresh_button.setIconSize(QSize(18, 18))
        self.refresh_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )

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

        # Статус оновлення
        self.windows_status = QLabel("")
        self.windows_status.setObjectName("mutedLabel")
        self.windows_status.setStyleSheet("font-size: 11px;")

        refresh_row.addWidget(self.refresh_button)
        refresh_row.addWidget(self.windows_status)
        refresh_row.addStretch()

        layout.addLayout(refresh_row)


        # Сповіщення: заголовок і три пороги в один ряд
        notification_title = QLabel("Сповіщення про заряд")
        notification_title.setObjectName("notificationTitle")
        notification_title.setStyleSheet(
            "font-size: 14px; font-weight: 600;"
        )
        layout.addWidget(notification_title)

        notify_row = QHBoxLayout()
        notify_row.setSpacing(24)

        self.notify_50_checkbox = QCheckBox("50%")
        self.notify_50_checkbox.setToolTip("Заряд знижується")

        self.notify_20_checkbox = QCheckBox("20%")
        self.notify_20_checkbox.setToolTip("Низький заряд")

        self.notify_10_checkbox = QCheckBox("10%")
        self.notify_10_checkbox.setToolTip("Критичний заряд")

        self.notify_50_checkbox.setChecked(
            self.settings.value(
                "notifications/50", True, type=bool
            )
        )

        self.notify_20_checkbox.setChecked(
            self.settings.value(
                "notifications/20", True, type=bool
            )
        )

        self.notify_10_checkbox.setChecked(
            self.settings.value(
                "notifications/10", True, type=bool
            )
        )

        notify_row.addWidget(self.notify_50_checkbox)
        notify_row.addWidget(self.notify_20_checkbox)
        notify_row.addWidget(self.notify_10_checkbox)
        notify_row.addStretch()

        layout.addLayout(notify_row)

        self.notify_50_checkbox.toggled.connect(
            lambda checked: self.settings.setValue(
                "notifications/50", checked
            )
        )

        self.notify_20_checkbox.toggled.connect(
            lambda checked: self.settings.setValue(
                "notifications/20", checked
            )
        )

        self.notify_10_checkbox.toggled.connect(
            lambda checked: self.settings.setValue(
                "notifications/10", checked
            )
        )

        layout.addStretch()

    def set_refresh_icon(self):

        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        pen = QPen(QColor(self.theme_colors()["accent"]))
        pen.setWidthF(2.4)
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
        self.windows_status.setText("Оновлення пристроїв...")
        self.refresh_icon_timer.start()
        self.start_scan()

    def refresh_windows_devices(self):

        if (
            self.monitor_thread is not None
            and self.monitor_thread.isRunning()
        ):
            return

        self.windows_status.setText("Оновлення пристроїв...")

        self.monitor_thread = WindowsMonitorThread()

        self.monitor_thread.devices_updated.connect(
            self.display_windows_devices
        )

        self.monitor_thread.monitor_error.connect(
            self.show_windows_error
        )

        self.monitor_thread.finished.connect(
            self.monitor_finished
        )

        self.monitor_thread.start()

    def monitor_finished(self):

        thread = self.monitor_thread

        if thread is not None:
            thread.deleteLater()

        self.monitor_thread = None

    def update_device_tray_icon(self, key, name, battery):

        # Іконка одразу в кількох розмірах: Windows візьме потрібний під свій DPI
        icon = make_tray_icon(battery)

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

        arrow = "▾" if self.disconnected_expanded else "▸"

        self.disconnected_toggle.setText(
            f"{arrow} Не підключені ({count})"
        )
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

    def display_windows_devices(self, devices):

        # Запам'ятовуємо останні дані: ними можна швидко оновити вікно,
        # коли його відкриють, не опитуючи Windows ще раз
        self.last_devices = devices

        now = datetime.now().strftime("%H:%M:%S")
        theme_key = self.theme_key()
        tc = self.theme_colors()
        light = self.is_light_theme()
        window_visible = self.isVisible()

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

        # Якщо одразу після старту підключених пристроїв ще не видно,
        # пробуємо ще раз швидше, а не чекаємо повний інтервал опитування
        if found_devices:
            self.fast_poll_attempts = 0
        elif self.fast_poll_attempts < len(FAST_POLL_DELAYS_MS):

            delay = FAST_POLL_DELAYS_MS[self.fast_poll_attempts]
            self.fast_poll_attempts += 1

            QTimer.singleShot(delay, self.refresh_windows_devices)

        # Додаємо пристрої, знайдені останнім скануванням
        for address, scanned in self.scanned_devices.items():

            if address not in found_devices:

                found_devices[address] = {
                    "name": scanned.get("name", "Невідомий пристрій"),
                    "address": address,
                    "status": "Disconnected",
                    "connection_type": "Bluetooth LE",
                    "battery": None
                }

        # Видаляємо картки пристроїв, яких більше немає
        for key in list(self.device_cards.keys()):

            if key not in found_devices:

                card = self.device_cards.pop(key)
                self.mouse_widgets.pop(key, None)
                self.card_connected.pop(key, None)
                self.card_state.pop(key, None)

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

                # Зберігаємо сумісність зі старими посиланнями
                if name == "PG Superfight":

                    self.device_name = widgets["name"]
                    self.device_status = widgets["status"]
                    self.battery_label = widgets["battery_label"]
                    self.battery_bar = widgets["battery_bar"]
                    self.device_id_label = widgets["device_id"]
                    self.last_update_label = widgets["last_update"]

            widgets = self.mouse_widgets[key]

            connected = device.get("status") == "Connected"
            address = device.get("address", "--")
            connection_type = device.get("connection_type", "Bluetooth")

            battery = device.get("battery")
            battery = int(battery) if battery is not None else None

            # Сповіщення перевіряємо щоразу: це дешево
            if battery is not None:
                self.check_battery_notifications(battery, name)

            self.place_device_card(key, connected)

            # Нічого не змінилося: віджети не чіпаємо.
            # Час оновлення міняємо лише коли вікно видно.
            state = (
                name, connected, address, connection_type,
                battery, theme_key,
            )

            if self.card_state.get(key) == state:

                if window_visible:
                    widgets["last_update"].setText(
                        f"Останнє оновлення: {now}"
                    )

                continue

            self.card_state[key] = state

            # Назва і тип пристрою
            widgets["name"].setText(name)

            device_kind, device_type = detect_device_type(name)
            widgets["type"].setText(device_type)
            self.set_device_icon(widgets["type_icon"], device_kind)

            # Статус пристрою
            if connected:

                widgets["status"].setText("● Підключено")
                widgets["status"].setStyleSheet(
                    f"color: {tc['connected']}; font-size: 11px;"
                )

            else:

                widgets["status"].setText("● Не підключено")
                widgets["status"].setStyleSheet(
                    f"color: {tc['warning']}; font-size: 11px;"
                )

            # Інформація про пристрій і час оновлення
            widgets["device_id"].setText(
                f"{connection_type} • {address}"
            )

            widgets["last_update"].setText(
                f"Останнє оновлення: {now}"
            )

            # Заряд батареї
            if battery is None:

                widgets["battery_label"].setText("--%")
                widgets["battery_bar"].setValue(0)

                widgets["battery_label"].setStyleSheet(
                    f"font-size: 20px; font-weight: 700; color: {tc['secondary']};"
                )

                continue

            widgets["battery_label"].setText(f"{battery}%")
            widgets["battery_bar"].setValue(battery)

            # Колір залежно від заряду
            color = battery_color(battery, light)

            widgets["battery_label"].setStyleSheet(
                f"font-size: 20px; font-weight: 700; color: {color};"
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

            # Значок перемальовуємо лише коли змінився заряд або назва
            if (
                self.tray_state.get(key) == (name, battery)
                and key in self.device_tray_icons
            ):
                continue

            self.tray_state[key] = (name, battery)

            self.update_device_tray_icon(
                key,
                name,
                battery
            )

        # Видаляємо значки відключених пристроїв
        for key in list(self.device_tray_icons.keys()):

            if key not in connected_keys:

                self.device_tray_icons[key].hide()
                self.device_tray_icons[key].deleteLater()

                del self.device_tray_icons[key]
                self.tray_state.pop(key, None)

    def show_windows_error(self, error):

        self.windows_status.setText(
            f"Помилка Windows: {error}"
        )

    def test_notifications(self):

        level = self.test_notification_level.currentIndex()

        if level == 0:
            title = "Тест: заряд 50%"
            message = "PG Superfight: залишилося 50% заряду."

        elif level == 1:
            title = "Тест: заряд 20%"
            message = "PG Superfight: залишилося 20% заряду."

        else:
            title = "Тест: заряд 10%"
            message = "PG Superfight: критичний рівень заряду!"

        self.show_test_toast(title, message)

    def show_test_toast(self, title, message):

        toast = Notification(
            app_id="Bluetooth Battery",
            title=title,
            msg=message
        )

        toast.set_audio(audio.Default, loop=False)
        toast.show()

    def check_battery_notifications(self, battery, device_name):

        battery_level = int(battery)

        thresholds = [
            (
                50,
                self.notify_50_checkbox,
                "Заряд знижується",
                f"{device_name}: залишилося 50% заряду."
            ),
            (
                20,
                self.notify_20_checkbox,
                "Низький заряд",
                f"{device_name}: залишилося 20% заряду."
            ),
            (
                10,
                self.notify_10_checkbox,
                "Критичний заряд",
                f"{device_name}: залишилося 10% заряду!"
            )
        ]

        if not hasattr(self, "notified_thresholds"):
            self.notified_thresholds = set()

        for threshold, checkbox, title, message in thresholds:

            notification_key = (device_name, threshold)

            if (
                battery_level <= threshold
                and notification_key not in self.notified_thresholds
                and checkbox.isChecked()
            ):

                self.show_test_toast(title, message)

                self.notified_thresholds.add(notification_key)

            elif battery_level > threshold:

                self.notified_thresholds.discard(notification_key)
