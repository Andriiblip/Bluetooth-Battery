import os
import ctypes
import win32gui
import win32con

from PySide6.QtWidgets import (
    QApplication,
    QMenu,
    QSystemTrayIcon,
    QWidget,
)

from PySide6.QtCore import (
    QTimer,
    QSettings,
    QPoint,
    QSize,
)

from PySide6.QtGui import (
    QCursor,
    QGuiApplication,
    QIcon,
    QColor,
    QPalette,
)

from qfluentwidgets import (
    FluentWindow,
    FluentIcon,
    NavigationItemPosition,
    Theme,
    setTheme,
)

from app_theme import THEMES
from device_icons import detect_device_type
from tray_popup import TrayPopup
from neon_background import ThemedPage

from page_devices import DevicesPageMixin, POLL_INTERVAL_MS
from page_search import SearchPageMixin
from page_settings import SettingsPageMixin

ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
    "BluetoothDeviceMonitor.BluetoothBattery"
)

setTheme(Theme.DARK)


class BluetoothMonitor(
    FluentWindow,
    DevicesPageMixin,
    SearchPageMixin,
    SettingsPageMixin,
):

    def __init__(self):
        super().__init__()
        self.force_quit = False

        # Вимикаємо ефект Mica: крізь прозорі місця заголовка (значок,
        # назва програми) він показує системний напівпрозорий фон,
        # відмінний від кольору нашої теми
        self.setMicaEffectEnabled(False)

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

        # Лічильник швидких повторних опитувань одразу після старту
        # (поки Bluetooth-стек Windows ще не піднявся)
        self.fast_poll_attempts = 0

        # Перше оновлення
        self.refresh_windows_devices()

    def init_interfaces(self):

        self.dashboard = ThemedPage(self.wave_palette)
        self.dashboard.setObjectName("dashboard")

        self.scanner_page = ThemedPage(self.wave_palette)
        self.scanner_page.setObjectName("scanner")

        self.settings_page = ThemedPage(self.wave_palette)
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

    # Назва теми в налаштуваннях -> внутрішній ключ THEMES/палітри хвиль
    THEME_KEYS = {
        "Світла": "light",
        "Неон": "neon",
        "Мідна": "copper",
    }

    # Теми з хвилястим фоном: ключ теми -> назва палітри в neon_background.py
    WAVE_THEMES = {
        "light": "light",
        "neon": "neon",
        "copper": "copper",
    }

    def theme_key(self):

        saved = self.settings.value("theme", "Темна")
        return self.THEME_KEYS.get(saved, "dark")

    def is_light_theme(self):
        return self.theme_key() == "light"

    def wave_palette(self):
        """Назва хвильової палітри для поточної теми, або None, якщо хвиль нема."""
        return self.WAVE_THEMES.get(self.theme_key())

    def theme_colors(self):
        return THEMES[self.theme_key()]

    def apply_theme(self, theme_name):

        # Неон і Мідна будуються на темній базі qfluentwidgets: лише кольори
        # наших власних стилів (THEMES[...]) і хвилі роблять решту вигляду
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

        # FluentWindow сам малює фон найнижчого рівня вікна захардкодженим
        # сірим (#202020), коли Mica вимкнено. Саме він проступає крізь
        # прозорі значок і назву програми в заголовку. Підміняємо його на
        # колір нашої теми, щоб ніде не лишалося чужої плашки
        self.setCustomBackgroundColor(QColor(background), QColor(background))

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

        # Хвилі тем "Неон"/"Мідна": перемальовуємо після зміни теми
        for page in (self.dashboard, self.scanner_page, self.settings_page):
            page.refresh()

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
