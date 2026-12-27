# Сторінка "Налаштування пристрою": своя назва, свої пороги сповіщень
# і де показувати пристрій. Відкривається з меню «⋯» на сторінці «Пристрої».
#
# DevicePageMixin підмішується в BluetoothMonitor (window.py).

from urllib.parse import quote

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QGridLayout,
    QWidget,
)
from qfluentwidgets import (
    FluentIcon,
    LineEdit,
    TransparentToolButton,
    setCustomStyleSheet,
)
from qfluentwidgets.common.font import getFont

from language import keep_translated, tr
from page_devices import (
    NOTIFY_LEVELS,
    address_key,
    make_scroll_page,
    page_header,
)
from page_settings import CONTROL_INDENT, SettingRow, settings_group
from widgets import ElidedLabel, KeyboardFocus, PillButton, make_button

# Налаштування пристрою в QSettings: devices/<адреса>/<назва поля>
SETTINGS_GROUP = "devices"

# Звідки брати пороги сповіщень
MODE_DEFAULT = "default"
MODE_CUSTOM = "custom"
MODE_OFF = "off"

# Скільки порогів у ряду сітки
LEVELS_IN_ROW = 10

# Свої пороги, якщо всі загальні вимкнено
FALLBACK_LEVELS = (20,)

# Більше порогів у пояснення не вміщується: показуємо лише кількість
MAX_LISTED_LEVELS = 6

NOTIFY_ROW_HEIGHT = 104
NOTIFY_ROW_HEIGHT_CUSTOM = 174

NAME_MAX_LENGTH = 60

# Списки перемальовуємо, коли в назві перестали друкувати
NAME_DELAY_MS = 400


def levels_text(levels):
    """Пояснення під назвою рядка: які пороги вибрано."""

    levels = sorted(levels, reverse=True)

    if not levels:
        return tr("Виберіть хоча б один поріг")

    if len(levels) > MAX_LISTED_LEVELS:
        return tr("Вибрано порогів: {count}", count=len(levels))

    # Повний заряд — ще не привід для сповіщення, лише менший за 100%
    if levels == [100]:
        return tr("Сповіщати, щойно стане менше 100%")

    listed = ", ".join(str(level) for level in levels if level != 100)

    if 100 in levels:
        return tr("Сповіщати нижче 100% і за {levels}%", levels=listed)

    return tr("Сповіщати за {levels}%", levels=listed)


class LevelButton(KeyboardFocus, QAbstractButton):
    """Кнопка одного порога в сітці."""

    def __init__(self, level, parent=None):
        super().__init__(parent)

        self._colors = None

        self.setText(str(level))
        self.setCheckable(True)
        self.setFixedSize(28, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_colors(self, colors):
        self._colors = colors
        self.update()

    def paintEvent(self, event):

        c = self._colors
        checked = self.isChecked()
        focused = self.shows_focus()

        if checked:
            background = c["accent"]
        elif self.underMouse():
            background = c["hover"]
        else:
            background = c.get("button", c["background"])

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(background))

        if checked:
            edge = 0
            painter.setPen(Qt.PenStyle.NoPen)
        else:
            width = 2 if focused else 1
            edge = width / 2
            border = c["accent"] if focused else c.get("button_border", c["border"])
            painter.setPen(QPen(QColor(border), width))

        rect = QRectF(self.rect())
        painter.drawRoundedRect(rect.adjusted(edge, edge, -edge, -edge), 6, 6)

        if checked and focused:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(c["background"]), 1.5))
            painter.drawRoundedRect(rect.adjusted(3, 3, -3, -3), 4, 4)

        painter.setPen(QColor(c["background" if checked else "text"]))
        painter.setFont(getFont(
            12, QFont.Weight.DemiBold if checked else QFont.Weight.Normal
        ))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())


class LevelGrid(QWidget):
    """Сітка порогів від 100 до 5%. Tab заходить у неї один раз,
    далі між кнопками ходять стрілками."""

    def __init__(self, on_changed, parent=None):
        super().__init__(parent)

        self.buttons = {}

        layout = QGridLayout(self)
        layout.setContentsMargins(CONTROL_INDENT, 10, 0, 0)
        layout.setSpacing(4)

        for index, level in enumerate(NOTIFY_LEVELS):
            button = LevelButton(level)
            button.clicked.connect(lambda _=False: on_changed())
            button.installEventFilter(self)
            keep_translated(
                lambda button=button, level=level: self.name_button(button, level)
            )
            self.buttons[level] = button
            layout.addWidget(button, *divmod(index, LEVELS_IN_ROW))

        self.set_tab_stop(0)

    def name_button(self, button, level):

        text = (
            tr("Сповіщати, щойно стане менше 100%") if level == 100
            else tr("Сповіщати за {level}% заряду", level=level)
        )
        button.setToolTip(text)
        button.setAccessibleName(text)

    def levels(self):
        return {
            level for level, button in self.buttons.items() if button.isChecked()
        }

    def set_levels(self, levels):
        for level, button in self.buttons.items():
            button.setChecked(level in levels)

    def set_colors(self, colors):
        for button in self.buttons.values():
            button.set_colors(colors)

    def set_tab_stop(self, index):
        """Єдина кнопка, на яку веде Tab; решту можна натиснути мишею."""

        for place, button in enumerate(self.buttons.values()):
            button.setFocusPolicy(
                Qt.FocusPolicy.StrongFocus if place == index
                else Qt.FocusPolicy.ClickFocus
            )

    def eventFilter(self, obj, event):

        buttons = list(self.buttons.values())

        if event.type() == event.Type.FocusIn and obj in buttons:
            self.set_tab_stop(buttons.index(obj))

        elif event.type() == event.Type.KeyPress and obj in buttons:

            index = buttons.index(obj)
            row_start = index - index % LEVELS_IN_ROW

            target = {
                Qt.Key.Key_Left: index - 1,
                Qt.Key.Key_Right: index + 1,
                Qt.Key.Key_Up: index - LEVELS_IN_ROW,
                Qt.Key.Key_Down: index + LEVELS_IN_ROW,
                Qt.Key.Key_Home: row_start,
                Qt.Key.Key_End: row_start + LEVELS_IN_ROW - 1,
            }.get(event.key())

            if target is not None:
                if 0 <= target < len(buttons):
                    # Як після Tab: інакше рамки фокуса не видно
                    buttons[target].setFocus(Qt.FocusReason.TabFocusReason)
                return True

        return super().eventFilter(obj, event)


class DevicePageMixin:
    """Усе, що стосується сторінки "Налаштування пристрою"."""

    # -------------------------
    # Збережені налаштування. key — ключ пристрою, як у device_cards
    # -------------------------

    def device_setting_path(self, key, field=""):

        # Пристрій без адреси має ключем назву чи ідентифікатор, а «/» у ньому
        # QSettings прийняв би за вкладену групу
        device = quote(address_key(key), safe="")

        return f"{SETTINGS_GROUP}/{device}" + (f"/{field}" if field else "")

    def device_setting(self, key, field, default):
        return self.settings.value(
            self.device_setting_path(key, field), default, type=type(default)
        )

    def set_device_setting(self, key, field, value):
        self.settings.setValue(self.device_setting_path(key, field), value)

    def shown_name(self, key, device, unknown="Невідомий пристрій"):
        """Назва, яку дав користувач, а якщо її немає — справжня."""

        return (
            self.device_setting(key, "name", "")
            or device.get("name")
            or tr(unknown)
        )

    def shown_in_tray(self, key):
        return self.device_setting(key, "tray", True)

    def shown_in_widget(self, key):
        return self.device_setting(key, "widget", True)

    def notify_mode(self, key):
        return self.device_setting(key, "notify", MODE_DEFAULT)

    def default_levels(self):
        """Пороги, увімкнені в загальних «Налаштуваннях»."""

        return {
            level for level, button in self.notify_buttons.items()
            if button.isChecked()
        }

    def custom_levels(self, key):
        """Свої пороги пристрою; None — ще не вибирали."""

        path = self.device_setting_path(key, "levels")

        if not self.settings.contains(path):
            return None

        saved = str(self.settings.value(path) or "").split(",")

        return {level for level in NOTIFY_LEVELS if str(level) in saved}

    def save_custom_levels(self, key, levels):
        self.set_device_setting(
            key, "levels",
            ",".join(str(level) for level in sorted(levels, reverse=True))
        )

    def notify_levels(self, key):
        """Пороги, про які сповіщати для цього пристрою."""

        mode = self.notify_mode(key)

        if mode == MODE_OFF:
            return set()

        if mode == MODE_CUSTOM:
            return self.custom_levels(key) or set()

        return self.default_levels()

    def device_is_customized(self, key):
        return (
            bool(self.device_setting(key, "name", ""))
            or self.notify_mode(key) != MODE_DEFAULT
            or not self.shown_in_tray(key)
            or not self.shown_in_widget(key)
        )

    # -------------------------
    # Сторінка
    # -------------------------

    def init_device_page(self):

        # Ключ пристрою, який налаштовують
        self.edited_device = None

        back = TransparentToolButton(FluentIcon.LEFT_ARROW)
        back.setFixedSize(32, 32)
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        keep_translated(lambda: back.setToolTip(tr("Назад")))
        keep_translated(lambda: back.setAccessibleName(tr("Назад")))
        back.clicked.connect(lambda: self.switchTo(self.dashboard))

        self.device_title = ElidedLabel("")
        self.device_title.setFont(getFont(18, QFont.Weight.DemiBold))

        self.device_reset = make_button()
        keep_translated(lambda: self.device_reset.setText(tr("Скинути")))
        self.device_reset.setFixedHeight(32)
        self.device_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.device_reset.clicked.connect(self.reset_device)

        self.device_scroll, layout = make_scroll_page(
            self.device_page,
            page_header(
                None, self.device_title, (self.device_reset,), back=back
            )
        )
        layout.setSpacing(16)

        name_row = self.make_device_name_row()
        self.device_notify_row = self.make_device_notify_row()

        self.device_tray_row = SettingRow(
            FluentIcon.VIEW, lambda: tr("Біля годинника"),
            lambda: tr("На панелі задач або в треї")
        )
        self.device_tray_switch = self.make_switch(
            True, lambda on: self.change_device_setting("tray", on)
        )
        self.device_tray_row.row.addWidget(self.device_tray_switch)
        keep_translated(
            lambda: self.device_tray_switch.indicator.setAccessibleName(
                tr("Біля годинника")
            )
        )

        widget_row = SettingRow(
            FluentIcon.PIN, lambda: tr("У віджеті"),
            lambda: tr("Значок поверх усіх вікон")
        )
        self.device_widget_switch = self.make_switch(
            True, lambda on: self.change_device_setting("widget", on)
        )
        widget_row.row.addWidget(self.device_widget_switch)
        keep_translated(
            lambda: self.device_widget_switch.indicator.setAccessibleName(
                tr("У віджеті")
            )
        )

        layout.addWidget(name_row)
        layout.addLayout(settings_group(
            lambda: tr("Сповіщення"), [self.device_notify_row]
        ))
        layout.addLayout(settings_group(
            lambda: tr("Де показувати"), [self.device_tray_row, widget_row]
        ))
        layout.addStretch()

        self.device_rows = (
            name_row, self.device_notify_row, self.device_tray_row, widget_row
        )

    def make_device_name_row(self):

        row = SettingRow(FluentIcon.EDIT, lambda: tr("Назва"))

        self.device_name_edit = LineEdit()
        self.device_name_edit.setFixedWidth(240)
        self.device_name_edit.setMaxLength(NAME_MAX_LENGTH)
        self.device_name_edit.setClearButtonEnabled(True)
        keep_translated(
            lambda: self.device_name_edit.setAccessibleName(tr("Назва пристрою"))
        )
        self.device_name_edit.textChanged.connect(self.on_device_name_changed)
        self.device_name_edit.returnPressed.connect(
            self.device_name_edit.clearFocus
        )
        row.row.addWidget(self.device_name_edit)

        self.device_name_timer = QTimer(self)
        self.device_name_timer.setSingleShot(True)
        self.device_name_timer.setInterval(NAME_DELAY_MS)
        self.device_name_timer.timeout.connect(self.redraw_last_devices)

        return row

    def make_device_notify_row(self):

        row = SettingRow(
            FluentIcon.RINGER, lambda: tr("Сповіщення про низький заряд"),
            # Текст залежить від пристрою (див. show_device_hints)
            lambda: "", height=NOTIFY_ROW_HEIGHT, stacked=True
        )

        group = QButtonGroup(self)
        self.device_mode_buttons = {}

        for mode, text in (
            (MODE_DEFAULT, lambda: tr("Загальні")),
            (MODE_CUSTOM, lambda: tr("Свої")),
            (MODE_OFF, lambda: tr("Вимкнено")),
        ):
            button = PillButton()
            keep_translated(
                lambda button=button, text=text: button.setText(text())
            )
            button.setFixedSize(100, 32)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda _=False, mode=mode: self.choose_notify_mode(mode)
            )
            group.addButton(button)
            self.device_mode_buttons[mode] = button
            row.under.addWidget(button)

        row.under.addStretch()

        self.device_levels = LevelGrid(self.on_device_levels_changed)
        row.layout().addWidget(
            self.device_levels, 0, Qt.AlignmentFlag.AlignLeft
        )

        return row

    def open_device_page(self, key):
        """Меню «⋯» → «Налаштувати пристрій»."""

        if key not in self.card_devices:
            return

        self.edited_device = key
        self.fill_device_page()
        self.device_scroll.verticalScrollBar().setValue(0)
        self.switchTo(self.device_page)

        # Інакше курсор одразу стояв би в полі назви
        self.device_page.setFocus()

    def fill_device_page(self):
        """Показує збережені налаштування пристрою."""

        key = self.edited_device
        device = self.card_devices.get(key, {})

        # Поля заповнюємо ми, а не користувач: зберігати нічого
        for field, fill in (
            (self.device_name_edit, lambda: self.device_name_edit.setText(
                self.device_setting(key, "name", "")
            )),
            (self.device_tray_switch, lambda: self.device_tray_switch.setChecked(
                self.shown_in_tray(key)
            )),
            (self.device_widget_switch, lambda: self.device_widget_switch.setChecked(
                self.shown_in_widget(key)
            )),
        ):
            field.blockSignals(True)
            fill()
            field.blockSignals(False)

        self.device_name_edit.setPlaceholderText(
            device.get("name") or tr("Невідомий пристрій")
        )
        # Довгу назву видно з початку
        self.device_name_edit.setCursorPosition(0)

        self.device_mode_buttons[self.notify_mode(key)].setChecked(True)
        self.device_levels.set_levels(self.custom_levels(key) or set())
        self.show_device_state()

    def show_device_state(self):
        """Усе, що залежить від вибраного: заголовок, сітка, пояснення."""

        key = self.edited_device
        device = self.card_devices.get(key)

        # Пристрій міг зникнути, поки сторінка відкрита: лишаємо, що було
        if device is None:
            return

        custom = self.notify_mode(key) == MODE_CUSTOM

        self.device_title.setText(self.shown_name(key, device))
        self.device_title.setToolTip(self.device_title.text())
        self.device_reset.setVisible(self.device_is_customized(key))

        self.device_levels.setVisible(custom)
        self.device_notify_row.setFixedHeight(
            NOTIFY_ROW_HEIGHT_CUSTOM if custom else NOTIFY_ROW_HEIGHT
        )

        no_data = (
            device.get("status") == "Connected" and device.get("battery") is None
        )

        self.device_notify_row.hint_label.setText(
            self.device_notify_hint(key, no_data)
        )
        self.device_tray_row.hint_label.setText(
            tr("Значок з'явиться, коли буде заряд")
            if no_data and self.uses_tray_icons()
            else tr("На панелі задач або в треї")
        )

    def device_notify_hint(self, key, no_data):

        mode = self.notify_mode(key)
        levels = self.notify_levels(key)

        if mode == MODE_OFF:
            return tr("Без сповіщень для цього пристрою")

        if mode == MODE_DEFAULT and not levels:
            return tr("Загальні сповіщення вимкнено")

        if no_data and levels:
            return tr("Сповіщень не буде, доки немає даних про заряд")

        if mode == MODE_CUSTOM:
            return levels_text(levels)

        return tr(
            "Загальні пороги: {levels}%",
            levels=", ".join(str(level) for level in sorted(levels, reverse=True))
        )

    # -------------------------
    # Дії користувача
    # -------------------------

    def on_device_name_changed(self, text):

        self.set_device_setting(self.edited_device, "name", text.strip())
        self.show_device_state()
        self.device_name_timer.start()

    def change_device_setting(self, field, value):

        self.set_device_setting(self.edited_device, field, value)
        self.show_device_state()
        self.redraw_last_devices()

    def choose_notify_mode(self, mode):

        key = self.edited_device

        # Уперше «Свої» — ті самі пороги, що й загальні: далі їх змінюють
        if mode == MODE_CUSTOM and self.custom_levels(key) is None:
            levels = self.default_levels() or set(FALLBACK_LEVELS)
            self.save_custom_levels(key, levels)
            self.device_levels.set_levels(levels)

        self.set_device_setting(key, "notify", mode)
        self.show_device_state()

    def on_device_levels_changed(self):
        self.save_custom_levels(self.edited_device, self.device_levels.levels())
        self.show_device_state()

    def reset_device(self):
        """Кнопка «Скинути»: пристрій знову має загальні налаштування."""

        self.settings.remove(self.device_setting_path(self.edited_device))
        self.fill_device_page()
        self.redraw_last_devices()
        self.show_message(tr("Налаштування пристрою скинуто"))

    # -------------------------
    # Тема
    # -------------------------

    def apply_device_page_theme(self):

        c = self.theme_colors()

        self.device_title.set_color(c["text"])
        self.device_levels.set_colors(c)
        self.device_tray_switch.set_colors(c)
        self.device_widget_switch.set_colors(c)

        for row in self.device_rows:
            row.set_colors(c)

        border = c.get("button_border", c["border"])
        qss = f"""
            LineEdit, LineEdit:hover {{
                color: {c['text']};
                background-color: {c['background']};
                border: 1px solid {border};
                border-bottom: 1px solid {c['secondary']};
                border-radius: 5px;
                padding: 0 10px;
            }}
            LineEdit:focus, LineEdit:focus:hover {{
                background-color: {c['background']};
                border-bottom: 2px solid {c['accent']};
            }}
        """
        edit = self.device_name_edit
        setCustomStyleSheet(edit, qss, qss)
        edit.setCustomFocusedBorderColor(c["accent"], c["accent"])

        palette = edit.palette()
        palette.setColor(
            QPalette.ColorRole.PlaceholderText, QColor(c["secondary"])
        )
        edit.setPalette(palette)
