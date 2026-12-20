import asyncio
import os
import ctypes
import win32gui
import win32con
from PySide6.QtWidgets import QProgressBar

from datetime import datetime

from winotify import Notification, audio

from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QFrame,
    QScrollArea,
    QProgressBar,
    QComboBox,
    QCheckBox,
    QSystemTrayIcon,
    QMenu,
    QStyle,
    QApplication,
)

from PySide6.QtCore import (
    Qt,
    QTimer,
    QSettings,
    QPoint,
    QSize,
)

from PySide6.QtGui import (
    QCursor,
    QGuiApplication,
    QIcon,
    QPixmap,
    QPainter,
    QColor,
    QPalette,
    QPen,
    QPainterPath,
)

from qfluentwidgets import (
    FluentWindow,
    FluentIcon,
    NavigationItemPosition,
    Theme,
    setTheme,
)

from device_manager import BluetoothScanner
from windows_device_manager import WindowsBluetoothManager

from app_theme import THEMES, battery_color
from tray_icon import make_tray_icon
from tray_popup import TrayPopup
from device_icons import DEFAULT_KIND, detect_device_type, device_pixmap
from widgets import ToggleSwitch, WindowsMonitorThread
import startup

ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
    "BluetoothDeviceMonitor.BluetoothBattery"
)

setTheme(Theme.DARK)

# Як часто опитувати Windows про пристрої (мілісекунди).
# Більше число дає менше навантаження у фоні, але повільніше оновлення заряду.
POLL_INTERVAL_MS = 30000


class BluetoothMonitor(FluentWindow):

    def __init__(self):
        super().__init__()
        self.force_quit = False

        self.setWindowTitle("Bluetooth Battery")

        icon_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "bluetooth_battery.ico"
        )

        self.app_icon = QIcon(icon_path)
        self.setWindowIcon(self.app_icon)
        self.titleBar.hBoxLayout.insertSpacing(1, 6)

        self.resize(1100, 750)

        self.scanner = None
        self.scanned_devices = {}
        self.notified_thresholds = set()

        # Кеші: щоб не перемальовувати те, що не змінилося
        self.last_devices = None
        self.card_state = {}
        self.tray_state = {}
        self.monitor_thread = None

        # Збереження налаштувань
        self.settings = QSettings(
            "BluetoothDeviceMonitor",
            "BluetoothDeviceMonitor"
        )
        saved_theme = self.settings.value(
            "theme",
            "Темна"
        )

        if saved_theme == "Світла":
            setTheme(Theme.LIGHT)
        else:
            setTheme(Theme.DARK)

            # Спочатку створюємо всі сторінки та їхні віджети.
            # Лише після цього можна запускати оновлення пристроїв.
        self.init_interfaces()
            # Прибираємо кнопку "Назад" з панелі навігації
        self.navigationInterface.setReturnButtonVisible(False)

            # Окремі значки системного трею для пристроїв
        self.device_tray_icons = {}

            # Системний трей
        self.tray_icon = QSystemTrayIcon(self)

        self.tray_icon.setIcon(self.app_icon)

        tray_menu = QMenu(self)

        open_action = tray_menu.addAction("Відкрити")
        open_action.triggered.connect(self.show_window)

        tray_menu.addSeparator()

        exit_action = tray_menu.addAction("Вихід")
        exit_action.triggered.connect(self.exit_application)

        self.tray_menu = tray_menu
        self.apply_tray_menu_theme()

        # Маленьке віконце зі станом пристроїв (ЛКМ по значку в треї)
        self.tray_popup = TrayPopup()
        self.tray_popup.open_requested.connect(self.show_window)
        self.tray_icon.activated.connect(self.on_tray_activated)

        # Автоматичне оновлення кожні 30 секунд
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(
            self.refresh_windows_devices
        )
        self.refresh_timer.start(POLL_INTERVAL_MS)

        # Перше оновлення
        self.refresh_windows_devices()

    def init_settings_page(self):

        layout = QVBoxLayout(self.settings_page)
        layout.setContentsMargins(35, 30, 35, 30)
        layout.setSpacing(20)

        title = QLabel("Налаштування")
        title.setStyleSheet(
            "font-size: 30px; font-weight: 600;"
        )

        subtitle = QLabel(
            "Налаштуйте параметри програми"
        )
        subtitle.setStyleSheet(
            "color: #999999; font-size: 14px;"
        )

        layout.addWidget(title)
        layout.addWidget(subtitle)

        # -------------------------
        # Автозапуск Windows
        # -------------------------

        startup_title = QLabel("Автозапуск")
        startup_title.setStyleSheet(
            "font-size: 19px; font-weight: 600;"
        )

        layout.addWidget(startup_title)

        startup_card = QFrame()
        startup_card.setObjectName("settingsCard")


        startup_row = QHBoxLayout(startup_card)
        startup_row.setContentsMargins(20, 18, 20, 18)
        startup_row.setSpacing(15)

        startup_text = QVBoxLayout()

        startup_name = QLabel("Запускати разом із Windows")
        startup_name.setStyleSheet(
            "font-size: 15px; font-weight: 600;"
        )

        startup_description = QLabel(
            "Автоматично запускати програму під час запуску Windows."
        )
        startup_description.setStyleSheet(
            "color: #999999; font-size: 12px;"
        )
        startup_description.setWordWrap(True)

        startup_text.addWidget(startup_name)
        startup_text.addWidget(startup_description)

        startup_row.addLayout(startup_text)
        startup_row.addStretch()

        self.startup_checkbox = ToggleSwitch()
        self.startup_checkbox.setStyleSheet("""
            QCheckBox {
            spacing: 8px;
            }

            QCheckBox::indicator {
            width: 42px;
            height: 22px;
            }
            """)

        self.startup_checkbox.setChecked(
        self.is_startup_enabled()
        )

        self.startup_checkbox.toggled.connect(
        self.toggle_startup
        )

        startup_row.addWidget(self.startup_checkbox)

        layout.addWidget(startup_card)

                # -------------------------
        # Тема оформлення
        # -------------------------

        theme_title = QLabel("Тема оформлення")
        theme_title.setStyleSheet(
            "font-size: 19px; font-weight: 600;"
        )

        layout.addWidget(theme_title)

        theme_card = QFrame()
        theme_card.setObjectName("themeCard")


        theme_row = QHBoxLayout(theme_card)
        theme_row.setContentsMargins(20, 18, 20, 18)
        theme_row.setSpacing(15)

        theme_text = QVBoxLayout()

        theme_name = QLabel("Оформлення програми")
        theme_name.setStyleSheet(
            "font-size: 15px; font-weight: 600;"
        )

        theme_description = QLabel(
            "Виберіть світлу або темну тему інтерфейсу."
        )
        theme_description.setStyleSheet(
            "color: #999999; font-size: 12px;"
        )

        theme_text.addWidget(theme_name)
        theme_text.addWidget(theme_description)

        theme_row.addLayout(theme_text)
        theme_row.addStretch()

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Темна", "Світла"])
        self.theme_combo.setFixedWidth(130)
        self.theme_combo.setFixedHeight(35)

        saved_theme = self.settings.value("theme", "Темна")
        self.theme_combo.setCurrentText(saved_theme)

        self.theme_combo.currentTextChanged.connect(
            self.apply_theme
        )

        theme_row.addWidget(self.theme_combo)

        layout.addWidget(theme_card)

        layout.addStretch()

    def is_light_theme(self):
        return self.settings.value("theme", "Темна") == "Світла"

    def theme_colors(self):
        return THEMES["light" if self.is_light_theme() else "dark"]

    def apply_theme(self, theme_name):

        if theme_name == "Світла":
            setTheme(Theme.LIGHT)
        else:
            setTheme(Theme.DARK)

        self.settings.setValue("theme", theme_name)
        self.apply_app_theme()
        self.refresh_windows_devices()
        self.set_refresh_icon()

    def apply_app_theme(self):
        c = self.theme_colors()

        background = c["background"]
        card = c["card"]
        text = c["text"]
        secondary = c["secondary"]
        border = c["border"]
        field_border = c["field_border"]
        hover = c["hover"]
        selection = c["selection"]
        accent = c["accent"]
        progress_background = c["bar_bg"]

        # Загальна палітра
        palette = self.palette()
        palette.setColor(QPalette.Window, QColor(background))
        palette.setColor(QPalette.WindowText, QColor(text))
        palette.setColor(QPalette.Text, QColor(text))
        palette.setColor(QPalette.ButtonText, QColor(text))
        palette.setColor(QPalette.Base, QColor(card))
        palette.setColor(QPalette.AlternateBase, QColor(background))
        palette.setColor(QPalette.Button, QColor(card))
        palette.setColor(QPalette.Highlight, QColor(selection))
        palette.setColor(QPalette.HighlightedText, QColor(text))
        palette.setColor(QPalette.PlaceholderText, QColor(secondary))
        self.setPalette(palette)

        # Загальні стилі інтерфейсу
        self.setStyleSheet(f"""
            QWidget {{
                color: {text};
                background-color: transparent;
            }}

            QLabel {{
                color: {text};
                background-color: transparent;
            }}

            QCheckBox {{
                color: {text};
                background-color: transparent;
                spacing: 8px;
            }}

            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border: 1px solid {field_border};
                border-radius: 4px;
                background-color: {card};
            }}

            QCheckBox::indicator:hover {{
                border: 1px solid {accent};
            }}

            QCheckBox::indicator:checked {{
                background-color: {accent};
                border: 1px solid {accent};
                image: none;
            }}

            QCheckBox::indicator:unchecked {{
                background-color: {card};
            }}

            QFrame#deviceCard,
            QFrame#settingsCard,
            QFrame#themeCard {{
                background-color: {card};
                border: 1px solid {border};
                border-radius: 10px;
            }}

            QLineEdit,
            QComboBox,
            QTableWidget {{
                background-color: {card};
                color: {text};
                border: 1px solid {field_border};
                border-radius: 6px;
                selection-background-color: {selection};
                selection-color: {text};
            }}

            QComboBox QAbstractItemView {{
                background-color: {card};
                color: {text};
                selection-background-color: {selection};
                selection-color: {text};
                border: 1px solid {field_border};
            }}

            QPushButton,
            QToolButton {{
                background-color: {card};
                color: {text};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 6px 10px;
            }}

            QPushButton:hover,
            QToolButton:hover {{
                background-color: {hover};
            }}

            QCheckBox,
            QRadioButton {{
                color: {text};
                spacing: 8px;
            }}

            QHeaderView::section {{
                background-color: {card};
                color: {text};
                border: none;
                border-bottom: 1px solid {border};
                padding: 6px;
            }}

            QTableWidget {{
                gridline-color: {border};
            }}

            QScrollArea {{
                background-color: transparent;
                border: none;
            }}

            QScrollBar:vertical {{
                background-color: transparent;
                width: 9px;
                margin: 0;
            }}

            QScrollBar::handle:vertical {{
                background-color: {field_border};
                border-radius: 4px;
                min-height: 25px;
            }}

            QScrollBar::handle:vertical:hover {{
                background-color: {secondary};
            }}

            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {{
                height: 0;
            }}

            QProgressBar {{
                background-color: {progress_background};
                color: {text};
                border: none;
                border-radius: 3px;
                text-align: center;
            }}

            QProgressBar::chunk {{
                background-color: {accent};
                border-radius: 3px;
            }}

            QLabel#mutedLabel {{
                color: {secondary};
            }}

            QProgressBar#batteryBar {{
                background-color: {progress_background};
                border: none;
                border-radius: 2px;
            }}

            QProgressBar#batteryBar::chunk {{
                background-color: {accent};
                border-radius: 2px;
            }}

            QPushButton#disconnectedToggle {{
                text-align: left;
                border: none;
                border-radius: 0;
                background-color: transparent;
                color: {secondary};
                font-size: 12px;
                padding: 4px 0;
            }}

            QPushButton#disconnectedToggle:hover {{
                background-color: transparent;
                color: {accent};
            }}
            """)

        # Стиль навігації
        nav = self.navigationInterface

        nav.setStyleSheet(f"""
            NavigationInterface {{
                background-color: {background};
                border: none;
            }}

            NavigationInterface QPushButton {{
                color: {secondary};
                background-color: transparent;
                border: none;
                border-radius: 6px;
                padding: 8px;
            }}

            NavigationInterface QPushButton:hover {{
                color: {text};
                background-color: {hover};
            }}

            NavigationInterface QPushButton:checked {{
                color: {accent};
                background-color: {selection};
            }}

            NavigationInterface QLabel {{
                color: {secondary};
            }}
        """)

        # Оновлення кольорів елементів навігації
        for widget in nav.findChildren(QWidget):
            widget_palette = widget.palette()
            widget_palette.setColor(QPalette.WindowText, QColor(secondary))
            widget_palette.setColor(QPalette.Text, QColor(text))
            widget_palette.setColor(QPalette.ButtonText, QColor(text))
            widget.setPalette(widget_palette)

        # Верхня панель вікна
        title_bar = getattr(self, "titleBar", None)

        if title_bar:
            title_bar.setStyleSheet(f"""
                QWidget {{
                    background-color: {background};
                    color: {text};
                }}

                QLabel {{
                    color: {text};
                }}

                QToolButton {{
                    color: {text};
                    background-color: transparent;
                    border: none;
                    border-radius: 5px;
                }}

                QToolButton:hover {{
                    background-color: {hover};
                }}
            """)

        self.apply_tray_menu_theme()

    def apply_tray_menu_theme(self):

        # Меню створюється пізніше за першу тему, тож перевіряємо, чи воно є
        menu = getattr(self, "tray_menu", None)

        if menu is None:
            return

        c = self.theme_colors()

        # Свій стиль потрібен, бо загальний стиль вікна робить фон
        # усіх віджетів прозорим, і меню втрачало власний фон.
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {c['card']};
                color: {c['text']};
                border: 1px solid {c['border']};
                padding: 4px;
            }}

            QMenu::item {{
                background-color: transparent;
                color: {c['text']};
                padding: 6px 28px 6px 14px;
                min-width: 90px;
            }}

            QMenu::item:selected {{
                background-color: {c['selection']};
                color: {c['text']};
            }}

            QMenu::separator {{
                height: 1px;
                background-color: {c['border']};
                margin: 4px 6px;
            }}
        """)



    def is_startup_enabled(self):
        return startup.is_startup_enabled()

    def toggle_startup(self, enabled):

        if not startup.set_startup(enabled):
            # Не вдалося змінити реєстр: повертаємо перемикач назад
            self.startup_checkbox.blockSignals(True)
            self.startup_checkbox.setChecked(not enabled)
            self.startup_checkbox.blockSignals(False)



    def init_interfaces(self):

        self.dashboard = QWidget()
        self.dashboard.setObjectName("dashboard")

        self.scanner_page = QWidget()
        self.scanner_page.setObjectName("scanner")

        self.settings_page = QWidget()
        self.settings_page.setObjectName("settings")

        self.init_dashboard()
        self.init_scanner_page()
        self.init_settings_page()

        self.addSubInterface(
            self.dashboard,
            FluentIcon.HOME,
            "Пристрої"
        )

        self.addSubInterface(
            self.scanner_page,
            FluentIcon.SEARCH,
            "Пошук"
        )

        self.addSubInterface(
            self.settings_page,
            FluentIcon.SETTING,
            "Налаштування",
            NavigationItemPosition.BOTTOM
        )
        self.apply_app_theme()
            # -------------------------
            # Dashboard
            # -------------------------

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

        # -------------------------
        # BLE Scanner page
        # -------------------------

    def init_scanner_page(self):

        layout = QVBoxLayout(self.scanner_page)
        layout.setContentsMargins(35, 30, 35, 30)
        layout.setSpacing(18)

        title = QLabel("Пошук Bluetooth-пристроїв")
        title.setStyleSheet(
            "font-size: 30px; font-weight: 600;"
        )

        subtitle = QLabel(
            "Пошук пристроїв Bluetooth поблизу"
        )
        subtitle.setStyleSheet(
            "color: #999999; font-size: 14px;"
        )

        top_layout = QHBoxLayout()

        self.scan_status = QLabel("Готовий до пошуку")
        self.scan_status.setObjectName("scanStatus")

        self.scan_button = QPushButton("Знайти пристрої")
        self.scan_button.setObjectName("scanButton")
        self.scan_button.setMinimumHeight(38)

        self.scan_button.clicked.connect(self.start_scan)

        top_layout.addWidget(self.scan_status)
        top_layout.addStretch()
        top_layout.addWidget(self.scan_button)

        self.table = QTableWidget()
        self.table.setObjectName("deviceTable")
        self.table.setColumnCount(3)

        self.table.setHorizontalHeaderLabels([
            "Назва пристрою",
            "Bluetooth-адреса",
            "Рівень сигналу (RSSI)"
        ])

        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )

        self.table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )

        self.table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)



        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addLayout(top_layout)
        layout.addWidget(self.table)
        self.table.setMinimumHeight(150)
        self.table.setMaximumHeight(16777215)
        self.add_device_button = QPushButton(
            "＋ Додати до пристроїв"
        )
        self.add_device_button.setMinimumHeight(40)
        self.add_device_button.setEnabled(False)

        self.table.itemSelectionChanged.connect(
            lambda: self.add_device_button.setEnabled(
                self.table.currentRow() >= 0
            )
        )

        self.add_device_button.clicked.connect(
            self.add_selected_device
        )

        layout.addWidget(self.add_device_button)
        self.add_device_button.setVisible(True)

    # -------------------------
    # Оновлення Windows-пристроїв
    # -------------------------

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
            state = (name, connected, address, connection_type, battery, light)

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

    # -------------------------
    # Тестові сповіщення
    # -------------------------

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

    # -------------------------
    # Автоматичні сповіщення
    # -------------------------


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


                # -------------------------
                # Системний трей
                # -------------------------

    def popup_devices(self):

        # Підключені пристрої з останнього опитування, без повторів
        devices = {}

        for device in (self.last_devices or []):

            if device.get("status") != "Connected":
                continue

            key = (
                device.get("address")
                or device.get("id")
                or device.get("name")
            )

            if not key or key in devices:
                continue

            name = device.get("name") or "Невідомий пристрій"
            battery = device.get("battery")

            kind, _ = detect_device_type(name)

            devices[key] = {
                "name": name,
                "kind": kind,
                "battery": int(battery) if battery is not None else None,
            }

        # Спершу пристрої з відомим зарядом
        return sorted(
            devices.values(),
            key=lambda item: item["battery"] is None
        )

    def show_tray_popup(self):

        # Клік по значку, коли віконце відкрите, спершу закриває його
        # (клік повз віконце), тож одразу знову не відкриваємо
        if self.tray_popup.recently_closed():
            return

        if self.tray_popup.isVisible():
            self.tray_popup.hide()
            return

        app_pixmap = self.app_icon.pixmap(QSize(48, 48))
        app_pixmap.setDevicePixelRatio(2.0)

        self.tray_popup.show_devices(
            self.popup_devices(),
            self.theme_colors(),
            self.is_light_theme(),
            app_pixmap
        )

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_tray_popup()

        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.tray_popup.hide()
            self.show_window()

        elif reason == QSystemTrayIcon.ActivationReason.Context:
            pos = QCursor.pos()
            screen = QGuiApplication.screenAt(pos)

            if screen:
                available = screen.availableGeometry()
                menu_size = self.tray_menu.sizeHint()

                x = min(
                    pos.x(),
                    available.right() - menu_size.width() + 1
                )

                y = min(
                    pos.y(),
                    available.bottom() - menu_size.height() + 1
                )

                x = max(x, available.left())
                y = max(y, available.top())

                QTimer.singleShot(
                    100,
                    lambda: self.tray_menu.popup(QPoint(x, y))
                )

    def hide_from_taskbar(self):
        return
        hwnd = int(self.winId())

        ex_style = win32gui.GetWindowLong(
            hwnd,
            win32con.GWL_EXSTYLE
        )

        ex_style |= win32con.WS_EX_TOOLWINDOW
        ex_style &= ~win32con.WS_EX_APPWINDOW

        win32gui.SetWindowLong(
            hwnd,
            win32con.GWL_EXSTYLE,
            ex_style
        )
        check_style = win32gui.GetWindowLong(
            hwnd,
            win32con.GWL_EXSTYLE
        )

        print("HWND:", hwnd)
        print("TOOLWINDOW:", bool(check_style & win32con.WS_EX_TOOLWINDOW))
        print("APPWINDOW:", bool(check_style & win32con.WS_EX_APPWINDOW))

        win32gui.SetWindowPos(
            hwnd,
            0,
            0, 0, 0, 0,
            win32con.SWP_NOMOVE
            | win32con.SWP_NOSIZE
            | win32con.SWP_NOZORDER
            | win32con.SWP_NOACTIVATE
            | win32con.SWP_FRAMECHANGED
        )

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.hide_from_taskbar)
        QTimer.singleShot(0, self.redraw_last_devices)

    def redraw_last_devices(self):
        # Поки вікно було сховане, час оновлення не міняли: оновлюємо його зараз
        if self.last_devices is not None:
            self.display_windows_devices(self.last_devices)

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(0, self.hide_from_taskbar)

    def exit_application(self):

        self.force_quit = True

        # Приховуємо індикатори окремих пристроїв
        for tray_icon in self.device_tray_icons.values():
            tray_icon.hide()

        self.device_tray_icons.clear()

        # Приховуємо головний значок програми
        self.tray_icon.hide()

        self.tray_popup.hide()

        # Закриваємо головне вікно
        self.close()

        # Завершуємо роботу програми
        QApplication.instance().quit()

    def closeEvent(self, event):

        if self.force_quit:

            # Очікуємо завершення потоку моніторингу
            if (
                self.monitor_thread is not None
                and self.monitor_thread.isRunning()
            ):
                self.monitor_thread.quit()

                if not self.monitor_thread.wait(5000):
                    event.ignore()
                    return

            event.accept()

        else:
            self.hide()

            event.ignore()

    # -------------------------
    # Помилки та налаштування
    # -------------------------

    def show_windows_error(self, error):

        self.windows_status.setText(
            f"Помилка Windows: {error}"
        )

    def show_settings_message(self):

        self.windows_status.setText(
            "Ця функція з’явиться в наступному оновленні."
        )

    # -------------------------
    # BLE scanning
    # -------------------------

    def start_scan(self):

        # Не запускаємо нове сканування, якщо попереднє ще працює
        if (
            self.scanner is not None
            and self.scanner.isRunning()
        ):
            return

        self.scan_button.setEnabled(False)
        self.scan_status.setText("Виконується пошук...")

        self.scanned_devices.clear()

        self.table.setRowCount(0)

        self.scanner = BluetoothScanner()

        self.scanner.devices_found.connect(
            self.display_devices
        )

        self.scanner.scan_error.connect(
            self.show_scan_error
        )

        self.scanner.scan_finished.connect(
            self.scan_finished
        )

        self.scanner.start()

    def add_selected_device(self):

        row = self.table.currentRow()

        if row < 0:
            return

        name_item = self.table.item(row, 0)
        address_item = self.table.item(row, 1)

        if not name_item or not address_item:
            return

        name = name_item.text()
        address = address_item.text()

        if address == "Невідома адреса":
            self.scan_status.setText(
                "Неможливо додати пристрій без адреси."
            )
            return

        saved_devices = self.settings.value(
            "saved_devices",
            [],
            type=list
        )

        if not isinstance(saved_devices, list):
            saved_devices = []

        if not any(
            device.get("address") == address
            for device in saved_devices
            if isinstance(device, dict)
        ):
            saved_devices.append({
                "name": name,
                "address": address
            })

            self.settings.setValue(
                "saved_devices",
                saved_devices
            )

            self.scan_status.setText(
                f"{name} додано до пристроїв."
            )
        else:
            self.scan_status.setText(
                f"{name} вже є у списку."
            )

    def display_devices(self, devices):

        self.table.setRowCount(len(devices))

        for row, device in enumerate(devices):

            address = str(
                device.get("address") or "Невідома адреса"
            )

            name = str(
                device.get("name") or "Невідомий пристрій"
            )
                # Зберігаємо пристрої, знайдені сканером
            if address != "Невідома адреса":
                self.scanned_devices[address] = {
                    "name": name,
                    "address": address
                }
            rssi = device.get("rssi")

            if rssi is None:
                rssi_text = "Невідомо"
            else:
                rssi_text = f"{rssi} dBm"

            self.table.setItem(
                row, 0,
                QTableWidgetItem(name)
            )

            self.table.setItem(
                row, 1,
                QTableWidgetItem(address)
            )

            self.table.setItem(
                row, 2,
                QTableWidgetItem(rssi_text)
            )

    def show_scan_error(self, error):

        # Зупиняємо анімацію, якщо пошук завершився помилкою
        self.refresh_icon_timer.stop()
        self.refresh_angle = 0
        self.refresh_button.setIcon(QIcon(self.refresh_icon_pixmap))
        self.scan_button.setEnabled(True)

        self.scan_status.setText(
            f"Помилка: {error}"
        )

    def scan_finished(self):
        self.refresh_icon_timer.stop()
        self.windows_status.clear()
        self.refresh_angle = 0

        self.refresh_button.setIcon(
            QIcon(self.refresh_icon_pixmap)
)

        self.scan_button.setEnabled(True)

        if self.table.rowCount() > 0:
            self.scan_status.setText(
                f"Знайдено: {self.table.rowCount()} пристроїв"
            )
        else:
            self.scan_status.setText("Пристроїв не знайдено")

        # Оновлюємо картки після завершення сканування
        QTimer.singleShot(
            POLL_INTERVAL_MS,
            self.refresh_windows_devices
        )

        # Безпечне видалення завершеного сканера
        if self.scanner is not None:
            self.scanner.finished.connect(
                self.scanner.deleteLater
            )
            self.scanner = None