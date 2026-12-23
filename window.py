import os
import sys
import ctypes

from datetime import datetime

from PySide6.QtWidgets import (
    QApplication,
    QSystemTrayIcon,
    QWidget,
)

from PySide6.QtCore import (
    QEvent,
    QRect,
    QTimer,
    QSettings,
    QSize,
    Qt,
)

from PySide6.QtGui import (
    QColor,
    QCursor,
    QGuiApplication,
    QIcon,
)

from qfluentwidgets import (
    Action,
    FluentWindow,
    FluentIcon,
    MenuAnimationType,
    NavigationItemPosition,
    RoundMenu,
    Theme,
    setCustomStyleSheet,
    setTheme,
    setThemeColor,
)

from app_theme import ACCENT_COLOR, DEFAULT_TRANSPARENCY, THEME_ACCENTS, THEMES
from device_icons import detect_device_type
from tray_popup import TrayPopup, popup_position
from window_place import choose_place, default_place, screen_for

from page_devices import (
    DevicesPageMixin,
    POLL_INTERVAL_MS,
    device_count_text,
    update_muted_colors,
)
from page_search import SearchPageMixin
from page_settings import SettingsPageMixin

ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
    "BluetoothDeviceMonitor.BluetoothBattery"
)

setTheme(Theme.DARK)
setThemeColor(ACCENT_COLOR)

# Атрибут Windows 11, що задає системний фон вікна (1 — без фону)
DWMWA_SYSTEMBACKDROP_TYPE = 38

# Через скільки після переміщення чи зміни розміру запам'ятати місце вікна (мс)
SAVE_PLACE_DELAY_MS = 500

# Стан фону вікна Windows: прозорий без розмиття
ACCENT_ENABLE_TRANSPARENTGRADIENT = 2


def glass_supported():
    """Чи вміє система напівпрозоре розмите скло (Windows 10 1803 і новіші)."""

    return (
        sys.platform == "win32"
        and sys.getwindowsversion().build >= 17134
    )


# Назви тем у налаштуваннях -> ключі THEMES
THEME_KEYS = {
    "Темна": "dark",
    "Світла": "light",
    "Мідна": "copper",
}
DEFAULT_THEME = "Темна"


class BluetoothMonitor(
    FluentWindow,
    DevicesPageMixin,
    SearchPageMixin,
    SettingsPageMixin,
):

    # Бібліотека змінює розмір вікна ще у своєму __init__, до створення таймера
    save_place_timer = None

    def __init__(self):
        super().__init__()
        self.force_quit = False

        # Прозорість вікна (Mica) у Windows 11 FluentWindow вмикає сам.
        # У Windows 10 замість неї буде суцільний фон теми.

        self.setWindowTitle("Bluetooth Battery")

        icon_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "bluetooth_battery.ico"
        )

        self.app_icon = QIcon(icon_path)
        self.setWindowIcon(self.app_icon)
        self.titleBar.hBoxLayout.insertSpacing(1, 12)
        self.titleBar.hBoxLayout.setContentsMargins(16, 0, 0, 0)

        # Місце вікна зберігаємо, коли його перестали рухати
        self.placed_rect = None
        self.normal_rect = None
        self.save_place_timer = QTimer(self)
        self.save_place_timer.setSingleShot(True)
        self.save_place_timer.setInterval(SAVE_PLACE_DELAY_MS)
        self.save_place_timer.timeout.connect(self.save_window_place)

        self.scanner = None
        self.notified_thresholds = set()

        # Кеші: щоб не перемальовувати те, що не змінилося
        self.last_devices = None
        self.last_scan_devices = None
        self.last_update_text = ""
        self.last_update_time = ""
        self.last_error = ""
        self.card_state = {}
        self.tray_state = {}
        self.monitor_thread = None

        # Збереження налаштувань
        self.settings = QSettings(
            "BluetoothDeviceMonitor",
            "BluetoothDeviceMonitor"
        )

        # Тема "Неон" прибрана: збережену стару тему міняємо на темну
        if self.settings.value("theme", DEFAULT_THEME) not in THEME_KEYS:
            self.settings.setValue("theme", DEFAULT_THEME)

        self.set_library_theme(self.theme_key())

        # Спочатку створюємо всі сторінки та їхні віджети.
        # Лише після цього можна запускати оновлення пристроїв.
        self.init_interfaces()

        # Ліва панель завжди розгорнута, як у Параметрах Windows 11
        nav = self.navigationInterface
        nav.setReturnButtonVisible(False)
        nav.setExpandWidth(220)
        nav.setMinimumExpandWidth(700)
        nav.setCollapsible(False)
        nav.setMenuButtonVisible(False)

        # Без кнопки меню пункти піднялися б під заголовок вікна:
        # лишаємо над ними порожнє місце такої ж висоти
        nav.panel.topLayout.insertSpacing(0, 40)

        # Окремі значки системного трею для пристроїв
        self.device_tray_icons = {}

        # Системний трей
        self.tray_icon = QSystemTrayIcon(self)

        self.tray_icon.setIcon(self.app_icon)

        # Контекстне меню в стилі Windows 11 (тема підхоплюється сама)
        self.tray_menu = RoundMenu(parent=self)

        open_action = Action(FluentIcon.HOME, "Відкрити")
        open_action.triggered.connect(self.show_window)

        exit_action = Action(FluentIcon.CLOSE, "Вихід")
        exit_action.triggered.connect(self.exit_application)

        self.tray_menu.addAction(open_action)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction(exit_action)

        self.apply_tray_menu_theme()

        # Маленьке віконце зі станом пристроїв (ЛКМ по значку в треї)
        self.tray_popup = TrayPopup()
        self.tray_popup.open_requested.connect(self.show_window)
        self.tray_popup.settings_requested.connect(self.show_settings_page)
        # Значок програми в треї видно, лише коли немає жодного значка
        # пристрою (нічого не підключено): тоді через нього можна відкрити
        # програму. Будь-який клік по ньому відкриває вікно
        self.tray_icon.setToolTip("Bluetooth Battery: немає підключених пристроїв")
        self.tray_icon.activated.connect(self.on_app_tray_activated)
        self.tray_icon.show()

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

        # Сторінки прозорі: під ними видно фон вікна (Mica)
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
            FluentIcon.IOT,
            "Пристрої"
        )

        # Пошук більше не окрема вкладка: він відкривається вікном
        # «Додати пристрій» з вкладки «Пристрої»
        self.scanner_page.setParent(self)
        self.scanner_page.hide()

        self.addSubInterface(
            self.settings_page,
            FluentIcon.SETTING,
            "Налаштування",
            NavigationItemPosition.BOTTOM
        )
        self.apply_app_theme()

    def theme_key(self):

        saved = self.settings.value("theme", DEFAULT_THEME)
        return THEME_KEYS.get(saved, "dark")

    def theme_colors(self):
        return THEMES[self.theme_key()]

    def apply_theme(self, theme_name):

        if theme_name not in THEME_KEYS:
            return

        self.settings.setValue("theme", theme_name)

        # Віджети бібліотеки, меню трею й Mica перемикаються самі
        self.set_library_theme(self.theme_key())

        self.apply_app_theme()

        # Наші власні кольори в картках і таблиці перемальовуємо
        if self.last_devices is not None:
            self.display_windows_devices(self.last_devices)

        if self.last_scan_devices is not None:
            self.display_devices(self.last_scan_devices)

        self.set_refresh_icon()
        self.apply_tray_menu_theme()

    def apply_tray_menu_theme(self):
        """Кольори меню трею (ПКМ по значку)."""

        self.style_menu(self.tray_menu)

    def style_menu(self, menu):
        """Кольори випадного меню бібліотеки: меню трею, список вибору теми.

        Бібліотека знає лише світлий і темний режими, тож для мідної теми
        фарбуємо меню її кольорами; для інших повертаємо стандартний вигляд.
        """

        if self.theme_key() != "copper":
            setCustomStyleSheet(menu, "", "")
            return

        c = self.theme_colors()

        qss = f"""
            MenuActionListWidget {{
                background-color: {c['popup']};
                border: 1px solid {c['border']};
            }}

            MenuActionListWidget::item {{
                color: {c['text']};
            }}

            MenuActionListWidget::item:hover,
            MenuActionListWidget::item:selected {{
                background-color: {c['hover']};
                color: {c['text']};
            }}

            MenuActionListWidget::item:selected:active {{
                background-color: {c['card']};
                color: {c['secondary']};
            }}
        """

        setCustomStyleSheet(menu, qss, qss)

    def set_library_theme(self, key):
        """Світлий чи темний режим бібліотеки й акцентний колір.

        Мідна тема побудована на темному режимі з мідним акцентом.
        """

        setTheme(Theme.LIGHT if key == "light" else Theme.DARK)
        setThemeColor(THEME_ACCENTS.get(key, ACCENT_COLOR))

        self.apply_glass()

    def transparency(self):
        """Прозорість фону вікна: 0 — суцільний, 100 — повністю прозорий."""

        try:
            value = int(self.settings.value("transparency", DEFAULT_TRANSPARENCY))
        except (TypeError, ValueError):
            return DEFAULT_TRANSPARENCY

        return max(0, min(100, value))

    def apply_transparency(self, value):

        self.settings.setValue("transparency", value)
        self.apply_glass()

    def apply_glass(self):
        """Напівпрозоре скло вікна: розмиті шпалери під тоном теми.

        Щільність тону залежить від прозорості з налаштувань. Прозорим стає
        лише фон: текст і кнопки лишаються видимими. Де скло недоступне
        (не Windows або Windows старіша за 10), фон суцільний.
        """

        tint = QColor(self.theme_colors()["background"])
        transparency = self.transparency()

        # Вимикаємо Mica бібліотеки: вона майже не пропускає шпалери,
        # а поки вона ввімкнена, суцільний фон теми не малюється
        if self.isMicaEffectEnabled():
            self.setMicaEffectEnabled(False)

        if not glass_supported():
            self.setCustomBackgroundColor(tint, tint)
            return

        hwnd = int(self.winId())
        effect = self.windowEffect

        try:
            # Прибираємо системний фон Windows 11 (Mica), щоб він не накладався
            effect.DwmSetWindowAttribute(
                hwnd, DWMWA_SYSTEMBACKDROP_TYPE,
                ctypes.byref(ctypes.c_int(1)), 4
            )
        except Exception:
            pass

        alpha = max(0, min(255, round(255 * (100 - transparency) / 100)))
        color = "{:02X}{:02X}{:02X}{:02X}".format(
            tint.red(), tint.green(), tint.blue(), alpha
        )

        effect.enableBlurBehindWindow(hwnd)
        effect.setAcrylicEffect(hwnd, color)

        # На 100% прибираємо й розмиття: крізь вікно чітко видно все під ним
        if transparency == 100:
            effect.accentPolicy.AccentState = ACCENT_ENABLE_TRANSPARENTGRADIENT
            effect.SetWindowCompositionAttribute(
                hwnd, ctypes.byref(effect.winCompAttrData)
            )

        # Тінь вікна. Рамку розширюємо лише вбік, не вгору: якщо розширити
        # і вгору, Windows домальовує свої кнопки «згорнути/розгорнути/закрити»
        # поверх наших, і вони двоїться
        try:
            from qframelesswindow.windows.c_structures import MARGINS

            effect.DwmExtendFrameIntoClientArea(
                hwnd, ctypes.byref(MARGINS(16777215, 16777215, 0, 0))
            )
        except Exception:
            pass

        # Власний фон вікна прозорий: колір дає саме скло.
        # На 0% навпаки: суцільний тон теми закриває скло повністю
        background = tint if transparency == 0 else QColor(0, 0, 0, 0)
        self.setCustomBackgroundColor(background, background)

    def apply_app_theme(self):

        c = self.theme_colors()

        # Сірий другорядний текст у підписах бібліотеки — відтінку поточної теми
        update_muted_colors(self.theme_key())

        # Стилі лише для наших сторінок. Стиль самого вікна не чіпаємо:
        # його задає бібліотека, і саме він робить фон вікна прозорим
        page_style = f"""
            QWidget#pageContent {{
                background: transparent;
            }}

            QScrollArea {{
                background: transparent;
                border: none;
            }}

            QLabel {{
                background: transparent;
                color: {c['text']};
            }}

            QLabel#mutedLabel {{
                color: {c['secondary']};
            }}

            QLabel#iconCircle {{
                background-color: {c['icon_bg']};
                border-radius: 20px;
            }}

            QProgressBar#batteryBar {{
                background-color: {c['bar_bg']};
                border: none;
                border-radius: 2px;
            }}

            QProgressBar#batteryBar::chunk {{
                background-color: {c['accent']};
                border-radius: 2px;
            }}
        """

        for page in (self.dashboard, self.scanner_page, self.settings_page):
            page.setStyleSheet(page_style)

        self.apply_settings_cards_theme()

        # Колір помилки оновлення теж залежить від теми
        if self.last_error:
            self.show_update_status()

    def show_settings_page(self):
        self.show_window()
        self.switchTo(self.settings_page)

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

        # Значок одразу в масштабі екрана: інакше на 150–200% він обрізаний
        app_pixmap = self.app_icon.pixmap(
            QSize(16, 16), self.tray_popup.devicePixelRatioF()
        )

        self.tray_popup.show_devices(
            self.popup_devices(),
            self.theme_colors(),
            self.theme_key(),
            app_pixmap,
            updated_text=self.update_status_text(),
            update_failed=bool(self.last_error),
        )

    def on_app_tray_activated(self, reason):
        """Значок програми (нічого не підключено): ЛКМ чи ПКМ відкриває вікно."""

        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Context,
        ):
            self.tray_popup.hide()
            self.show_window()

    def update_app_tray_visibility(self):
        """Показує значок програми в треї, коли немає значків пристроїв."""

        if getattr(self, "force_quit", False):
            return

        # Пристрій може бути підключений, але не повідомляти свій заряд
        count = len(self.popup_devices())

        self.tray_icon.setToolTip(
            f"Bluetooth Battery: підключено {device_count_text(count)}, заряд невідомий"
            if count else "Bluetooth Battery: немає підключених пристроїв"
        )

        self.tray_icon.setVisible(not self.device_tray_icons)

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_tray_popup()

        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.tray_popup.hide()
            self.show_window()

        elif reason == QSystemTrayIcon.ActivationReason.Context:
            pos = QCursor.pos()
            QTimer.singleShot(100, lambda: self.show_tray_menu(pos))

    def show_tray_menu(self, cursor):
        """Меню трею (ПКМ): на тій самій висоті, що й віконце (ЛКМ)."""

        menu = self.tray_menu
        screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()
        available = screen.availableGeometry()

        # Місце рахуємо для видимої частини меню, без полів під тінь
        pos = popup_position(cursor, menu.view.size(), available)

        # Бібліотека сама зсуває меню відносно переданої точки
        # (на 10 px униз або на 4 px угору): враховуємо це й поля
        top = pos.y() - menu.layout().contentsMargins().top()

        # Панель задач зазвичай унизу: меню розгортається вгору
        if cursor.y() > available.center().y():
            pos.setY(top + menu.height() - 10)
            animation = MenuAnimationType.PULL_UP
        else:
            pos.setY(top + 4)
            animation = MenuAnimationType.DROP_DOWN

        menu.exec(pos, aniType=animation)

    def mark_updated(self):
        # Час останнього оновлення: у заголовку вкладки й у віконці трею
        self.last_update_time = datetime.now().strftime("%H:%M")
        self.last_update_text = f"Оновлено о {self.last_update_time}"

    def resizeEvent(self, event):
        super().resizeEvent(event)

        # Кнопки меню над навігацією немає, тож заголовок зі значком
        # починається від самого лівого краю вікна, як у Windows 11
        self.titleBar.move(0, 0)
        self.titleBar.resize(self.width(), self.titleBar.height())

        self.schedule_save_place()

    def moveEvent(self, event):
        super().moveEvent(event)
        self.schedule_save_place()

    def changeEvent(self, event):
        super().changeEvent(event)

        # Вікно розгорнули на весь екран або повернули назад
        if event.type() == QEvent.Type.WindowStateChange:
            self.schedule_save_place()

    def schedule_save_place(self):
        if self.save_place_timer is not None:
            self.save_place_timer.start()

    def restore_window_place(self):
        """Ставить вікно на збережене місце, а вперше — посередині екрана."""

        primary = QGuiApplication.primaryScreen()
        screens = [primary] + [
            screen for screen in QGuiApplication.screens() if screen != primary
        ]

        self.placed_rect = choose_place(
            self.settings.value("window/rect"),
            [screen.availableGeometry() for screen in screens],
            self.minimumSizeHint().expandedTo(self.minimumSize())
        )
        self.normal_rect = self.placed_rect
        self.setGeometry(self.placed_rect)

    def save_window_place(self):
        """Запам'ятовує місце, розмір і чи розгорнуте вікно."""

        if not self.isVisible() or self.isMinimized():
            return

        maximized = self.isMaximized() or self.isFullScreen()
        self.settings.setValue("window/maximized", maximized)

        if not maximized:
            self.normal_rect = QRect(self.geometry())

        # Для розгорнутого вікна це місце, на яке воно повернеться потім.
        # normalGeometry() не підходить: воно без невидимої рамки, і вікно
        # з кожним запуском ставало б на кілька пікселів меншим
        rect = self.normal_rect

        if maximized:
            area = self.screen().availableGeometry()

            # Розгорнули на іншому екрані: там його й відкриємо
            if screen_for(rect, [area]) is None:
                rect = default_place(area, self.minimumSizeHint())

        # Користувач вікно не рухав. Якщо програма сама підігнала його під
        # менший екран, попереднє місце лишаємо: монітор можуть підключити знову
        if rect == self.placed_rect:
            return

        self.placed_rect = None
        self.settings.setValue("window/rect", rect)

    def showEvent(self, event):
        super().showEvent(event)

        # Після показу вікно має остаточний дескриптор: накладаємо скло ще раз
        QTimer.singleShot(0, self.apply_glass)
        QTimer.singleShot(0, self.redraw_last_devices)

    def redraw_last_devices(self):
        # Дані ті самі, тож час останнього оновлення не змінюємо
        if self.last_devices is not None:
            self.display_windows_devices(self.last_devices)

    def show_window(self):

        if not self.isVisible():
            # Поки вікно було сховане, екран чи масштаб могли змінитися
            self.restore_window_place()

            if self.settings.value("window/maximized", False, type=bool):
                self.showMaximized()
            else:
                self.showNormal()

        elif self.isMinimized():
            # Розгорнуте вікно після згортання знову стане розгорнутим
            self.setWindowState(
                self.windowState() & ~Qt.WindowState.WindowMinimized
            )

        self.raise_()
        self.activateWindow()

    def exit_application(self):

        self.force_quit = True
        self.refresh_timer.stop()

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

        self.save_window_place()

        if self.force_quit:
            # На фонові потоки чекає main.py (threads.finish_process)
            event.accept()

        else:
            self.hide()

            event.ignore()
