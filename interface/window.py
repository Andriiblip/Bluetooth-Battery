import ctypes
import os

from datetime import datetime

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QWidget

from qfluentwidgets import (
    Action,
    FluentIcon,
    MenuAnimationType,
    RoundMenu,
    Theme,
    setCustomStyleSheet,
    setTheme,
    setThemeColor,
)

from core.app_log import log_dir
from interface.app_theme import LIGHT_THEMES, THEME_ACCENTS, THEMES, battery_fill
from battery.battery_forecast import BatteryForecasts
from battery.battery_history import BatteryHistory
from interface.desktop_widget import DEFAULT_SIZE, DesktopWidget, size_value
from interface.device_icons import DEFAULT_KIND
from translation.language import (
    current_language,
    keep_translated,
    load_language,
    set_language,
    tr,
)
from taskbar.taskbar_panel import UNAVAILABLE, TaskbarPanel, panel_theme
from taskbar.tray_icon import (
    keep_icon_near_clock,
    make_no_devices_icon,
    make_tray_icon,
    needs_manual_pin,
    taskbar_is_light,
)
from interface.tray_popup import TrayWindow, popup_position
from interface.widgets import set_light_theme
from updates.updates import APP_VERSION, RELEASE_PAGE
from updates.whats_new import SEEN_VERSION_KEY, changes_text, mark_seen, was_updated

from bluetooth.bluetooth_switch import BluetoothSwitchMixin
from pages.page_device import DevicePageMixin
from pages.page_devices import (
    DevicesPageMixin,
    POLL_INTERVAL_MS,
    device_count_text,
    update_muted_colors,
)
from pages.page_history import HistoryPageMixin
from pages.page_overview import OverviewPageMixin
from pages.page_search import SearchPageMixin
from bluetooth.paired_devices import PairedDevicesMixin
from pages.page_settings import DEFAULT_THEME, THEME_KEYS, SettingsPageMixin
from core.saved_settings import keep_user_settings

ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
    "BluetoothDeviceMonitor.BluetoothBattery"
)

setTheme(Theme.DARK)
setThemeColor(THEME_ACCENTS["dark"])

# Коли після запуску закріпити значок трею біля годинника
TRAY_PIN_DELAYS_MS = (500, 2000, 5000)

WINDOWS_TASKBAR_URL = "ms-settings:taskbar"

# Як часто дивимося, чи не змінився режим Windows (світлий або темний)
WINDOWS_MODE_INTERVAL_MS = 500


class BluetoothMonitor(
    TrayWindow,
    OverviewPageMixin,
    DevicesPageMixin,
    DevicePageMixin,
    BluetoothSwitchMixin,
    PairedDevicesMixin,
    HistoryPageMixin,
    SearchPageMixin,
    SettingsPageMixin,
):

    def __init__(self):
        settings = QSettings(
            "BluetoothDeviceMonitor",
            "BluetoothDeviceMonitor"
        )

        # Перевіряємо до інших записів у налаштування (див. was_updated)
        first_run = not settings.allKeys()
        seen_version = settings.value(SEEN_VERSION_KEY)
        whats_new_pending = was_updated(settings)

        # До super(): він уже створює кнопки з текстом
        load_language(settings, first_run)
        keep_user_settings(settings, seen_version)

        super().__init__()
        self.settings = settings
        self.whats_new_pending = whats_new_pending
        self.force_quit = False

        self.setWindowTitle("Bluetooth Battery")

        icon_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "assets",
            "bluetooth_battery.ico"
        )

        self.app_icon = QIcon(icon_path)
        self.setWindowIcon(self.app_icon)

        self.scanner = None
        self.notified_thresholds = set()
        self.checked_devices = set()
        self.history = BatteryHistory(os.path.join(log_dir(), "history"))
        self.forecasts = BatteryForecasts(settings, self.history)

        # Кеші: щоб не перемальовувати те, що не змінилося
        self.last_devices = None
        self.last_scan_devices = None
        self.last_update_text = ""
        self.last_update_time = ""
        self.last_error = ""
        # Пристрої (address_key), чиї дані застаріли: їх не вдалося оновити
        self.stale_keys = set()
        self.card_state = {}
        self.tray_state = {}
        self.monitor_thread = None

        # Тема "Неон" прибрана: збережену стару тему міняємо на темну
        if self.settings.value("theme", DEFAULT_THEME) not in THEME_KEYS:
            self.settings.setValue("theme", DEFAULT_THEME)

        self.set_library_theme(self.theme_key())

        # Заряд на панелі задач. Вмикаємо її, коли готові й значки трею
        self.taskbar_panel = TaskbarPanel(self)

        # Спочатку створюємо всі сторінки та їхні віджети.
        # Лише після цього можна запускати оновлення пристроїв.
        self.init_interfaces()

        # Окремі значки системного трею для пристроїв
        self.device_tray_icons = {}

        # Системний трей
        self.tray_icon = QSystemTrayIcon(self)

        # Який вигляд значка зараз: (чи є пристрої без заряду, світла панель)
        self.app_tray_state = None
        self.update_app_tray_icon(None, taskbar_is_light())

        self.make_tray_menu()

        # Віджет заряду поверх усіх вікон (вмикається в «Налаштуваннях»)
        self.desktop_widget = DesktopWidget(
            self.settings.value("widget/rect"), self.widget_size()
        )
        self.desktop_widget.open_requested.connect(self.show_window)
        self.desktop_widget.menu_requested.connect(self.show_widget_menu)
        self.desktop_widget.moved.connect(
            lambda rect: self.settings.setValue("widget/rect", rect)
        )
        self.desktop_widget.setVisible(self.widget_enabled())

        # Значок програми в треї видно, лише коли немає жодного значка
        # пристрою (нічого не підключено): тоді програму відкривають через нього
        keep_translated(lambda: self.tray_icon.setToolTip(
            tr("Bluetooth Battery: немає підключених пристроїв")
        ))
        self.tray_icon.activated.connect(self.on_tray_activated)

        self.taskbar_panel.clicked.connect(self.show_tray_popup)
        self.taskbar_panel.double_clicked.connect(self.on_tray_double_click)
        self.taskbar_panel.menu_requested.connect(self.show_panel_menu)
        # У черзі: значки трею перебудовуємо вже після зміни стану панелі
        self.taskbar_panel.state_changed.connect(
            self.on_panel_state_changed, Qt.ConnectionType.QueuedConnection
        )
        self.taskbar_panel.set_enabled(self.charge_on_taskbar())
        self.tray_icon.setVisible(self.uses_tray_icons())
        self.show_charge_place_hint()

        # Windows запам'ятовує новий значок не одразу, тож пробуємо кілька разів
        for delay in TRAY_PIN_DELAYS_MS:
            QTimer.singleShot(delay, keep_icon_near_clock)

        # Автоматичне оновлення кожні 30 секунд
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(
            self.refresh_windows_devices
        )
        self.refresh_timer.start(POLL_INTERVAL_MS)

        # Кольори біля годинника залежать від режиму Windows, а його
        # можуть змінити будь-коли: не чекаємо наступного опитування
        self._light_taskbar = taskbar_is_light()
        self.windows_mode_timer = QTimer(self)
        self.windows_mode_timer.timeout.connect(self.follow_windows_mode)
        self.windows_mode_timer.start(WINDOWS_MODE_INTERVAL_MS)

        # Лічильник швидких повторних опитувань одразу після старту
        # (поки Bluetooth-стек Windows ще не піднявся)
        self.fast_poll_attempts = 0

        # Перше оновлення
        self.refresh_windows_devices()

        # Чи вийшла нова версія програми
        self.update_checker.start_background()

    def make_tray_menu(self):
        """Контекстне меню в стилі Windows 11 (тема підхоплюється сама)."""

        self.tray_menu = RoundMenu(parent=self)

        open_action = Action(FluentIcon.IOT, tr("Пристрої"))
        open_action.triggered.connect(self.show_window)

        settings_action = Action(FluentIcon.SETTING, tr("Налаштування"))
        settings_action.triggered.connect(self.show_settings_page)

        exit_action = Action(FluentIcon.CLOSE, tr("Вихід"))
        exit_action.triggered.connect(self.exit_application)

        self.tray_menu.addAction(open_action)
        self.tray_menu.addAction(settings_action)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction(exit_action)

        self.apply_tray_menu_theme()

    def init_interfaces(self):

        self.init_refresh_animation()

        self.overview = QWidget()
        self.dashboard = QWidget()
        self.device_page = QWidget()
        self.history_page = QWidget()
        self.scanner_page = QWidget()
        self.settings_page = QWidget()

        self.init_bluetooth_switch()
        self.init_paired_devices()
        self.init_overview()
        self.init_dashboard()
        self.init_device_page()
        self.init_history_page()
        self.init_scanner_page()
        self.init_settings_page()

        for page in self.pages():
            self.stackedWidget.addWidget(page)

        self.devices_nav.clicked.connect(
            lambda: self.switchTo(self.dashboard)
        )
        self.settings_nav.clicked.connect(self.open_settings_page)

        self.switchTo(self.overview)
        self.show_update_notice()
        self.set_refresh_icon()
        self.offer_news()
        self.apply_app_theme()

    def pages(self):
        return (
            self.overview, self.dashboard, self.device_page, self.history_page,
            self.scanner_page, self.settings_page,
        )

    # -------------------------
    # Правила віконця (див. TrayWindow)
    # -------------------------

    def nav_page(self, page):

        if page in (
            self.dashboard, self.device_page, self.history_page, self.scanner_page
        ):
            return self.devices_nav

        return self.settings_nav if page is self.settings_page else None

    def page_height(self, page):

        if page is self.overview:
            return self.overview_height()

        return super().page_height(page)

    def shows_band(self, page):
        return page in (self.overview, self.dashboard)

    def is_busy(self):
        return (
            super().is_busy()
            or self.scanning
            or self.pairing_address is not None
            or self.updating
        )

    def tray_icon_rects(self):
        return [
            icon.geometry()
            for icon in (self.tray_icon, *self.device_tray_icons.values())
            if icon.isVisible()
        ] + [self.taskbar_panel.rect()]

    # -------------------------
    # Тема
    # -------------------------

    def theme_key(self):

        saved = self.settings.value("theme", DEFAULT_THEME)
        return THEME_KEYS.get(saved, "dark")

    def theme_colors(self):
        return THEMES[self.theme_key()]

    def apply_theme(self, theme_name):

        if theme_name not in THEME_KEYS:
            return

        self.settings.setValue("theme", theme_name)

        # Віджети бібліотеки перемикаються самі
        self.set_library_theme(self.theme_key())

        self.apply_app_theme()

        # Наші власні кольори в рядках перемальовуємо
        if self.last_devices is not None:
            self.display_windows_devices(self.last_devices)

        self.render_search()

        self.set_refresh_icon()
        self.apply_tray_menu_theme()

    # -------------------------
    # Мова
    # -------------------------

    def apply_language(self, code):
        """Кнопка мови в «Налаштуваннях»: змінює всі написи без перезапуску."""

        if code == current_language():
            return

        # Постійні написи (див. keep_translated)
        set_language(self.settings, code)

        # Далі те, що залежить від стану програми
        self.message.hide()
        self.translate_update_row()

        if self._band_actions is not None:
            self.offer_news()

        self.tray_menu.deleteLater()
        self.make_tray_menu()

        if self.last_update_time:
            self.show_update_time()

        self.show_update_status()

        # Рядки й підказки пристроїв створюємо заново
        for key in list(self.device_cards):
            self.remove_device_card(key)

        self.overview_state = None
        self.tray_state.clear()
        self.redraw_last_devices()
        self.update_sections()

        # Текст помилки підключення готовий лише попередньою мовою
        self.pair_error = None
        self.render_search()

    def apply_tray_menu_theme(self):
        """Кольори меню трею (ПКМ по значку)."""

        self.style_menu(self.tray_menu)

    def style_menu(self, menu):
        """Кольори випадного меню бібліотеки: меню трею, список вибору теми.

        Бібліотека знає лише стандартні світлий і темний вигляд.
        """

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

        set_light_theme(key)
        setTheme(Theme.LIGHT if key in LIGHT_THEMES else Theme.DARK)
        setThemeColor(THEME_ACCENTS[key])

    def apply_app_theme(self):

        c = self.theme_colors()

        # Сірий другорядний текст у підписах бібліотеки — відтінку поточної теми
        update_muted_colors(self.theme_key())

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

            QFrame#settingRow {{
                background-color: {c['card']};
                border-radius: 10px;
            }}

            QFrame#errorBand {{
                background-color: {battery_fill(0, self.theme_key())};
                border-radius: 10px;
            }}
        """

        for page in self.pages():
            page.setStyleSheet(page_style)

        self.style_popup(self.theme_key(), c)
        self.apply_settings_theme()
        self.apply_device_page_theme()
        self.apply_history_page_theme()
        self.apply_bluetooth_theme()

        # Елементи сторінок, що малюються самі
        for card in (self.empty_row, self.overview_empty):
            card.set_state(None, self.theme_key())

        self.disconnected_toggle.set_color(c["secondary"])
        self.show_update_status()

    # -------------------------
    # Відкриття віконця
    # -------------------------

    def show_window(self):
        """Сторінка «Пристрої» біля годинника: ярлик програми, меню, віджет."""

        self.open_at(self.current_task_page() or self.dashboard)

    def show_settings_page(self):
        self.arrange_settings_page()
        self.open_at(self.settings_page)

    def open_settings_page(self):
        """Кнопка «Налаштування» внизу віконця."""

        self.arrange_settings_page()
        self.switchTo(self.settings_page)

    def current_task_page(self):
        """Сторінка дії, яка ще триває; None — нічого не триває."""

        if self.pin_reply is not None:
            return self.dialog_page

        if self.scanning or self.pairing_address is not None:
            return self.scanner_page

        return self.settings_page if self.updating else None

    def show_tray_popup(self):
        """ЛКМ по значку в треї: відкриває огляд або закриває віконце."""

        # Цей самий клік щойно закрив віконце: він припав повз нього
        if not self.take_icon_click():
            return

        if self.isVisible():
            self.hide()
            return

        self.open_at(self.current_task_page() or self.overview, QCursor.pos())

    # -------------------------
    # Заряд на панелі задач
    # -------------------------

    def charge_on_taskbar(self):
        """Чи вибрано панель; False — значки в треї."""

        return (
            self.taskbar_panel.supported()
            and self.settings.value("charge_place", "taskbar") == "taskbar"
        )

    def set_charge_place(self, on_taskbar):

        self.settings.setValue(
            "charge_place", "taskbar" if on_taskbar else "tray"
        )
        self.taskbar_panel.set_enabled(on_taskbar)

    def uses_tray_icons(self):
        """Значки в треї потрібні, лише коли панелі немає."""

        return self.taskbar_panel.state == UNAVAILABLE

    def on_panel_state_changed(self):

        self.show_charge_place_hint()

        if self.last_devices is None:
            self.update_app_tray(taskbar_is_light())
        else:
            self.redraw_last_devices()

    def add_tooltips(self, devices):

        for device in devices:
            name, battery = device["name"], device["battery"]
            device["tooltip"] = (
                tr("{name}: немає даних", name=name) if battery is None
                else self.device_tray_tooltip(
                    name, battery, device["stale"], device["forecast"],
                    device["asleep"]
                )
            )

    def update_taskbar_panel(self, light_taskbar):
        """Передає панелі підключені пристрої з останнього опитування."""

        connected = self.popup_devices()
        devices = [
            device for device in connected if self.shown_in_tray(device["key"])
        ]
        self.add_tooltips(devices)
        self.taskbar_panel.set_devices(
            devices, panel_theme(self.theme_key(), light_taskbar),
            self.no_icons_text(connected)
        )

    def show_panel_menu(self, position):

        # Панель не забирає фокус, а без нього меню не закрилося б
        # кліком повз нього
        QTimer.singleShot(0, self.tray_menu.activateWindow)
        self.show_tray_menu(position)

    # -------------------------
    # Віджет
    # -------------------------

    def widget_enabled(self):
        return self.settings.value("widget/enabled", False, type=bool)

    def set_widget_enabled(self, enabled):
        self.settings.setValue("widget/enabled", enabled)
        self.desktop_widget.setVisible(enabled)

        for swatch in self.size_swatches.values():
            swatch.setEnabled(enabled)

        self.size_slider.setEnabled(enabled)
        self.color_size_value()

    def widget_size(self):
        """Розмір віджета від 0 до 100."""

        return size_value(self.settings.value("widget/size", DEFAULT_SIZE))

    def set_widget_size(self, size):
        self.settings.setValue("widget/size", size)
        self.desktop_widget.set_size(size)

    def update_desktop_widget(self):
        """Передає віджету підключені пристрої з останнього опитування."""

        connected = self.popup_devices()
        devices = [
            device for device in connected if self.shown_in_widget(device["key"])
        ]

        self.add_tooltips(devices)
        self.desktop_widget.set_devices(
            devices, hidden=len(devices) < len(connected),
            ordered=self.manual_order()
        )

    def show_widget_menu(self, position):
        """Меню віджета (ПКМ)."""

        menu = RoundMenu(parent=self)
        # Інакше кожне відкрите меню лишалося б у пам'яті
        menu.closedSignal.connect(menu.deleteLater)
        self.style_menu(menu)

        for icon, text, action in (
            (FluentIcon.IOT, tr("Пристрої"), self.show_window),
            (FluentIcon.SETTING, tr("Налаштування"), self.show_settings_page),
            (None, "", None),
            # Перемикач у «Налаштуваннях» вимкне й сам віджет
            (FluentIcon.HIDE, tr("Сховати віджет"),
             lambda: self.widget_switch.setChecked(False)),
        ):
            if action is None:
                menu.addSeparator()
                continue

            item = Action(icon, text)
            item.triggered.connect(lambda _=False, action=action: action())
            menu.addAction(item)

        # Віджет не забирає фокус, а без нього меню не закрилося б
        # кліком повз нього
        QTimer.singleShot(0, menu.activateWindow)
        menu.exec(position)

    def update_app_tray_icon(self, kind, light_taskbar):
        """«?» зі значком типу kind, коли заряд невідомий.

        kind=None: пристроїв немає або всі приховано, лише знак Bluetooth.
        """

        state = (kind, light_taskbar)

        if state == self.app_tray_state:
            return

        self.app_tray_state = state
        self.tray_icon.setIcon(
            make_no_devices_icon(light_taskbar) if kind is None
            else make_tray_icon(None, light_taskbar, kind=kind)
        )

    def update_app_tray(self, light_taskbar):
        """Показує значок програми в треї, коли немає значків пристроїв."""

        if self.force_quit:
            return

        # Пристрій може бути підключений, але не повідомляти свій заряд
        connected = self.popup_devices()
        devices = [
            device for device in connected if self.shown_in_tray(device["key"])
        ]
        count = len(devices)

        # Один значок на всі пристрої: тип показуємо, лише якщо пристрій один
        if count == 1:
            kind = devices[0]["kind"]
        else:
            kind = DEFAULT_KIND if count else None

        self.update_app_tray_icon(kind, light_taskbar)

        if count:
            tooltip = tr(
                "Bluetooth Battery: підключено {devices}, заряд невідомий",
                devices=device_count_text(count)
            )
        else:
            tooltip = self.no_icons_text(connected)

        self.tray_icon.setToolTip(tooltip)

        self.tray_icon.setVisible(
            self.uses_tray_icons() and not self.device_tray_icons
        )
        keep_icon_near_clock()

    def no_icons_text(self, connected):
        """Чому немає жодного значка пристрою: підказка трею й панелі."""

        if connected:
            return tr("Bluetooth Battery: значки пристроїв приховано")

        return tr("Bluetooth Battery: немає підключених пристроїв")

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_tray_popup()

        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.on_tray_double_click()

        elif reason == QSystemTrayIcon.ActivationReason.Context:
            pos = QCursor.pos()
            QTimer.singleShot(100, lambda: self.show_tray_menu(pos))

    def on_tray_double_click(self):
        """Перший клік уже відкрив або закрив віконце, другий відкриває
        сторінку «Пристрої»."""

        self.take_icon_click()
        self.show_window()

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
        # Час останнього оновлення: у заголовку сторінки й у віконці трею
        self.last_update_time = datetime.now().strftime("%H:%M")
        self.show_update_time()

    def show_update_time(self):
        self.last_update_text = tr("Оновлено о {time}", time=self.last_update_time)

    def showEvent(self, event):
        super().showEvent(event)

        # Bluetooth могли перемкнути в Windows після останнього опитування
        self.read_bluetooth_state()

        QTimer.singleShot(0, self.redraw_last_devices)

    def follow_windows_mode(self):
        """Перемальовує значки й панель, коли панель задач Windows стала
        світлою чи темною."""

        light = taskbar_is_light()

        if light == self._light_taskbar:
            return

        self._light_taskbar = light

        if self.last_devices is not None:
            self.redraw_last_devices()
        else:
            self.update_app_tray(light)
            self.update_taskbar_panel(light)

    def redraw_last_devices(self):
        # Дані ті самі, тож час останнього оновлення не змінюємо
        if self.last_devices is not None:
            self.display_windows_devices(self.last_devices)

    # -------------------------
    # Смужка: «Що нового» або підказка про значок
    # -------------------------

    def offer_news(self):
        """Не більше однієї смужки: підказка зачекає до наступного запуску."""

        if self.whats_new_pending:
            self.show_band(
                tr("Програму оновлено до {version}", version=APP_VERSION), tr("Що нового"),
                self.show_whats_new, lambda: mark_seen(self.settings)
            )

        elif (
            needs_manual_pin()
            and not self.settings.value("tray_hint_shown", False, type=bool)
        ):
            self.show_band(
                tr("Заряд біля годинника"), tr("Як показати"),
                self.show_tray_hint,
                lambda: self.settings.setValue("tray_hint_shown", True)
            )

    def show_whats_new(self):
        self.ask(
            tr("Що нового у версії {version}", version=APP_VERSION), changes_text(),
            tr("Зрозуміло"), tr("Відкрити на GitHub"),
            lambda read: None if read
            else QDesktopServices.openUrl(QUrl(RELEASE_PAGE))
        )

    def show_tray_hint(self):
        """Windows 10: пояснює, як закріпити значок біля годинника."""

        self.ask(
            tr("Показувати заряд біля годинника?"),
            tr("Windows 10 може сховати значок програми під стрілкою «^». "
            "Щоб заряд було видно завжди, відкрийте параметри панелі задач, "
            "перейдіть до вибору значків і ввімкніть Bluetooth Battery. "
            "Або просто перетягніть значок зі стрілки «^» до годинника."),
            tr("Відкрити параметри"), tr("Не зараз"),
            lambda yes: QDesktopServices.openUrl(QUrl(WINDOWS_TASKBAR_URL))
            if yes else None
        )

    def exit_application(self):

        self.force_quit = True
        self.refresh_timer.stop()
        self.windows_mode_timer.stop()
        self.forecasts.save()

        # Приховуємо індикатори окремих пристроїв
        for tray_icon in self.device_tray_icons.values():
            tray_icon.hide()

        self.device_tray_icons.clear()

        # Приховуємо головний значок програми
        self.tray_icon.hide()

        self.taskbar_panel.set_enabled(False)
        self.desktop_widget.hide()
        self.close()

        # Завершуємо роботу програми
        QApplication.instance().quit()

    def closeEvent(self, event):

        if self.force_quit:
            # На фонові потоки чекає main.py (threads.finish_process)
            event.accept()

        else:
            self.hide()

            event.ignore()
