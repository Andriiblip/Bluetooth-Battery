# Сторінка "Налаштування": пороги сповіщень, тема оформлення,
# віджет, перевірка оновлень і автозапуск разом із Windows.
#
# SettingsPageMixin підмішується в BluetoothMonitor (window.py).

from PySide6.QtCore import QRectF, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    IconWidget,
    PillPushButton,
    PushButton,
    Slider,
    SwitchButton,
)
from qfluentwidgets.common.font import getFont
from qfluentwidgets.components.widgets.slider import SliderHandle

import startup
from app_theme import THEMES, battery_color, battery_fill
from desktop_widget import ARC_SPAN, ARC_START, SIZE_PRESETS
from page_devices import (
    make_scroll_page,
    muted,
    page_header,
    section_label,
    style_notice_button,
)
from page_search import style_disabled
from update_install import UpdateError, can_install, start_install
from updates import (
    APP_VERSION,
    RELEASE_PAGE,
    UpdateChecker,
    UpdateDownloader,
)
from widgets import NoticeMark

# Назва теми в налаштуваннях -> ключ у THEMES
THEME_KEYS = {
    "Темна": "dark",
    "Світла": "light",
    "Мідна": "copper",
}
DEFAULT_THEME = "Темна"

# Розмір віджета: ключ у desktop_widget.SIZE_PRESETS -> назва, радіус і товщина дуги
# на зразку (близько третини справжніх)
WIDGET_SIZES = {
    "small": ("Малий", 5.25, 2),
    "medium": ("Середній", 7.25, 2.5),
    "large": ("Великий", 10.25, 3),
}

SETTING_ROW_HEIGHT = 60

# Відступ керування під назвою: значок і проміжок
CONTROL_INDENT = 32

UPDATE_HINT = "Нові версії виходять на GitHub"


class Swatch(QAbstractButton):
    """Кнопка вибору зі зразком: рамка, назва й позначка вибраного."""

    def __init__(self, name, parent=None):
        super().__init__(parent)

        self._accent = QColor()
        self._border = QColor()

        self.setText(name)
        self.setCheckable(True)
        self.setFixedSize(96, 56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_colors(self, colors):
        """Кольори поточної теми програми: для рамки зразка."""

        self._accent = QColor(colors["accent"])
        self._border = QColor(colors["border"])
        self.update()

    def draw_frame(self, painter, background, text):

        # Вибраний зразок, а також зразок під курсором чи у фокусі клавіатури
        active = self.isEnabled() and (
            self.isChecked() or self.underMouse() or self.hasFocus()
        )
        width = 2 if active else 1
        edge = width / 2

        painter.setPen(QPen(self._accent if active else self._border, width))
        painter.setBrush(QColor(background))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(edge, edge, -edge, -edge), 8, 8
        )

        painter.setPen(QColor(text))
        painter.setFont(getFont(12, QFont.Weight.DemiBold))
        painter.drawText(
            QRectF(9, 7, 66, 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.text()
        )

        if self.isChecked():
            pen = QPen(QColor(text), 1.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)

            mark = QPainterPath()
            mark.moveTo(77, 16)
            mark.lineTo(80, 19)
            mark.lineTo(86, 12.5)
            painter.drawPath(mark)


class ThemeSwatch(Swatch):
    """Кнопка вибору теми: маленький зразок вікна в її кольорах."""

    def __init__(self, name, parent=None):
        super().__init__(name, parent)

        self._theme = THEME_KEYS[name]
        self._colors = THEMES[self._theme]
        self.setAccessibleName(f"Тема: {name}")

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        self.draw_frame(
            painter, self._colors["background"], self._colors["text"]
        )

        # Зменшений рядок-батарея
        bar = QRectF(9, 36, 78, 11)
        shape = QPainterPath()
        shape.addRoundedRect(bar, 3, 3)
        painter.fillPath(shape, QColor(self._colors["card"]))

        for top, color in (
            (bar.top(), battery_fill(85, self._theme)),
            (bar.bottom() - 2, battery_color(85, self._theme)),
        ):
            part = QPainterPath()
            part.addRect(QRectF(bar.left(), top, 50, bar.bottom() - top))
            painter.fillPath(shape.intersected(part), QColor(color))


class SizeSwatch(Swatch):
    """Кнопка вибору розміру віджета: його дуга, зменшена втричі."""

    def __init__(self, size, parent=None):

        name, self._radius, self._width = WIDGET_SIZES[size]
        super().__init__(name, parent)

        self._colors = THEMES["dark"]
        self._theme = "dark"
        self.setAccessibleName(f"Розмір віджета: {name.lower()}")

    def set_theme(self, theme):
        self._theme = theme
        self._colors = THEMES[theme]
        self.set_colors(self._colors)

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        enabled = self.isEnabled()

        self.draw_frame(
            painter,
            self._colors["background" if enabled else "card"],
            self._colors["text" if enabled else "secondary"]
        )

        circle = QRectF(
            48 - self._radius, 38 - self._radius,
            2 * self._radius, 2 * self._radius
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)

        for percent, color in (
            (100, self._colors["bar_bg"]),
            (85, battery_color(85, self._theme) if enabled
             else self._colors["secondary"]),
        ):
            pen = QPen(QColor(color), self._width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            # Кути Qt рахує в 1/16 градуса
            painter.drawArc(
                circle, ARC_START * 16, -round(ARC_SPAN * 16 * percent / 100)
            )


class SettingRow(QFrame):
    """Картка налаштувань: значок, назва з поясненням і керування.

    row — рядок, де керування праворуч; under — місце під назвою (stacked=True)
    для керування, яке праворуч не вміщується.
    """

    def __init__(
        self, icon, title, hint="", height=SETTING_ROW_HEIGHT, stacked=False
    ):
        super().__init__()

        self.setObjectName("settingRow")
        self.setFixedHeight(height)

        self._icon = icon
        self.icon_widget = IconWidget(icon)
        self.icon_widget.setFixedSize(20, 20)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, *((10, 12, 10) if stacked else (0, 12, 0)))
        outer.setSpacing(0)

        self.row = QHBoxLayout()
        self.row.setSpacing(12)
        outer.addLayout(self.row)

        if stacked:
            self.under = QHBoxLayout()
            self.under.setContentsMargins(CONTROL_INDENT, 0, 0, 0)
            self.under.setSpacing(8)
            outer.addStretch()
            outer.addLayout(self.under)

        self.row.addWidget(self.icon_widget)

        text = QVBoxLayout()
        text.setSpacing(1)
        text.addStretch()
        self.title_label = BodyLabel(title)
        text.addWidget(self.title_label)

        if hint:
            self.hint_label = muted(CaptionLabel(hint))
            self.hint_label.setWordWrap(True)
            text.addWidget(self.hint_label)

        text.addStretch()

        self.row.addLayout(text, 1)

    def set_colors(self, colors):
        self.icon_widget.setIcon(
            self._icon.icon(color=QColor(colors["secondary"]))
        )


class ThemedSliderHandle(SliderHandle):
    """Кружок повзунка в кольорах теми (у бібліотеки він лише сірий або білий)."""

    def paintEvent(self, event):

        c = self.parent().colors

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.setPen(QColor(c["border"]))
        painter.setBrush(QColor(c["card"]))
        painter.drawEllipse(self.rect().adjusted(1, 1, -1, -1))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(c["accent" if self.isEnabled() else "secondary"]))
        # Центр рахуємо дробовим: цілочисельний зсунутий на піксель угору й ліворуч
        painter.drawEllipse(
            QRectF(self.rect()).center(), self.radius, self.radius
        )


class ThemedSlider(Slider):
    """Горизонтальний повзунок, пофарбований кольорами теми програми."""

    def __init__(self, colors, parent=None):
        self.colors = colors
        super().__init__(Qt.Orientation.Horizontal, parent)

        # Замінюємо кружок бібліотеки своїм
        self.handle.hide()
        self.handle.deleteLater()
        self.handle = ThemedSliderHandle(self)
        self.handle.pressed.connect(self.sliderPressed)
        self.handle.released.connect(self.sliderReleased)

    def set_colors(self, colors):
        self.colors = colors
        self.update()
        self.handle.update()

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        # Доріжка починається й закінчується в центрі кружка
        margin = self.handle.width() / 2
        top = self.handle.y() + self.handle.height() / 2 - 2
        center = self.handle.x() + margin

        painter.setBrush(QColor(self.colors["bar_bg"]))
        painter.drawRoundedRect(
            QRectF(margin, top, self.grooveLength, 4), 2, 2
        )

        painter.setBrush(QColor(
            self.colors["accent" if self.isEnabled() else "secondary"]
        ))
        painter.drawRoundedRect(
            QRectF(margin, top, center - margin, 4), 2, 2
        )


def settings_group(title, rows):
    """Заголовок групи й рядки під ним."""

    group = QVBoxLayout()
    group.setSpacing(6)
    group.addWidget(section_label(title))

    for row in rows:
        group.addWidget(row)

    return group


class SettingsPageMixin:
    """Усе, що стосується сторінки "Налаштування"."""

    # Номер знайденої новішої версії (або порожньо)
    new_version = ""

    def init_settings_page(self):

        self.settings_scroll, layout = make_scroll_page(
            self.settings_page, page_header("Налаштування")
        )
        self.settings_layout = layout
        layout.setSpacing(16)

        notify_row = self.make_notify_row()
        theme_row = self.make_theme_row()
        widget_row = self.make_widget_row()
        size_row = self.make_widget_size_row()
        update_row = self.make_update_row()
        startup_row = self.make_startup_row()

        layout.addLayout(settings_group("Сповіщення", [notify_row]))
        layout.addLayout(settings_group("Оформлення", [theme_row]))
        layout.addLayout(settings_group("Віджет", [widget_row, size_row]))

        # Окремим віджетом, бо група змінює місце (див. arrange_settings_page)
        self.update_group = QWidget()
        group = settings_group("Оновлення", [update_row])
        group.setContentsMargins(0, 0, 0, 0)
        self.update_group.setLayout(group)
        layout.addWidget(self.update_group)
        self.update_group_index = layout.indexOf(self.update_group)

        layout.addLayout(settings_group("Запуск", [startup_row]))

        # Рядки, яким задаємо кольори теми
        self.setting_rows = [
            notify_row, theme_row, widget_row, size_row, update_row,
            startup_row,
        ]

        layout.addStretch()

    def arrange_settings_page(self):
        """Коли є нова версія, ставить групу «Оновлення» першою.

        Поки сторінка відкрита, нічого не рухаємо під курсором.
        """

        if self.settings_page.isVisible():
            return

        index = 0 if self.new_version else self.update_group_index
        self.settings_layout.removeWidget(self.update_group)
        self.settings_layout.insertWidget(index, self.update_group)

        if self.new_version:
            self.settings_scroll.verticalScrollBar().setValue(0)

    def make_notify_row(self):
        """Пороги сповіщень про низький заряд: чотири кнопки-перемикачі."""

        row = SettingRow(
            FluentIcon.RINGER,
            "Сповіщення про низький заряд",
            "Коли заряд опускається до порогу",
            height=104, stacked=True
        )

        # Поріг -> кнопка; їх читає check_battery_notifications
        self.notify_buttons = {}

        for level, hint in (
            (50, "Заряд знижується"),
            (20, "Низький заряд"),
            (10, "Критичний заряд"),
            (5, "Майже розряджено"),
        ):
            button = PillPushButton(f"{level}%")
            button.setFixedSize(72, 32)
            button.setToolTip(hint)
            button.setAccessibleName(f"Сповіщати за {level}% заряду")
            button.setCheckable(True)
            button.setChecked(
                self.settings.value(f"notifications/{level}", True, type=bool)
            )
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.toggled.connect(
                lambda checked, level=level: self.settings.setValue(
                    f"notifications/{level}", checked
                )
            )
            self.notify_buttons[level] = button
            row.under.addWidget(button)

        row.under.addStretch()

        return row

    def make_theme_row(self):

        row = SettingRow(FluentIcon.PALETTE, "Тема програми", height=110, stacked=True)

        group = QButtonGroup(self)
        current = self.settings.value("theme", DEFAULT_THEME)

        # Назва теми -> її зразок
        self.theme_swatches = {}

        for name in THEME_KEYS:
            swatch = ThemeSwatch(name)
            swatch.setChecked(name == current)
            swatch.clicked.connect(
                lambda _=False, name=name: self.apply_theme(name)
            )
            group.addButton(swatch)
            self.theme_swatches[name] = swatch
            row.under.addWidget(swatch)

        row.under.addStretch()

        return row

    def make_update_row(self):

        row = SettingRow(
            FluentIcon.UPDATE,
            f"Версія {APP_VERSION}",
            UPDATE_HINT
        )
        self.update_row = row
        self.update_hint = row.hint_label

        # Стоїть замість значка рядка, коли є нова версія
        self.update_mark = NoticeMark(20)
        self.update_mark.hide()
        row.row.insertWidget(0, self.update_mark)

        # Триває завантаження: результати фонової перевірки чекають
        self.updating = False

        self.update_button = PushButton("Перевірити")
        self.update_button.setAccessibleName("Перевірити оновлення")
        self.update_button.setFixedHeight(32)
        self.update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_button.clicked.connect(self.on_update_clicked)
        row.row.addWidget(self.update_button)

        self.update_checker = UpdateChecker(self)
        self.update_checker.available.connect(self.on_update_available)
        self.update_checker.up_to_date.connect(self.on_up_to_date)
        self.update_checker.failed.connect(self.finish_update_check)

        self.update_downloader = UpdateDownloader(self)
        self.update_downloader.progress.connect(
            lambda percent: self.update_hint.setText(f"Завантажуємо… {percent}%")
        )
        self.update_downloader.unpacking.connect(
            lambda: self.update_hint.setText("Розпаковуємо…")
        )
        self.update_downloader.ready.connect(self.install_update)
        self.update_downloader.failed.connect(self.on_download_failed)

        return row

    def on_update_clicked(self):
        """Перевіряє оновлення, а коли нову версію знайдено — встановлює її."""

        if self.new_version and self.can_self_update():
            self.updating = True
            self.update_button.setEnabled(False)
            self.update_hint.setText("Завантажуємо…")
            self.update_downloader.start(self.update_checker.archive)
            return

        if self.new_version:
            QDesktopServices.openUrl(QUrl(RELEASE_PAGE))
            return

        self.update_button.setEnabled(False)
        self.update_hint.setText("Перевіряємо…")
        self.update_checker.check()

    def on_update_available(self, version):

        if self.updating:
            return

        self.set_new_version(version)
        self.update_button.setText(
            "Оновити" if self.can_self_update() else "Відкрити на GitHub"
        )

        # Фонова перевірка не стирає текст помилки, яку ще не прочитали
        if not self.update_checker.quiet or self.update_hint.text() == UPDATE_HINT:
            self.finish_update_check(f"Зараз встановлено {APP_VERSION}")

    def on_up_to_date(self):

        if self.updating:
            return

        # Новіший випуск могли прибрати з GitHub
        had_version = bool(self.new_version)

        if had_version:
            self.set_new_version("")
            self.update_button.setText("Перевірити")

        if had_version or not self.update_checker.quiet:
            self.finish_update_check("У вас найновіша версія")

    def on_download_failed(self, text):
        self.updating = False
        self.finish_update_check(text)

    def set_new_version(self, version):
        """Показує або прибирає всі позначки про нову версію."""

        self.new_version = version
        self.update_row.title_label.setText(
            f"Доступна версія {version}" if version else f"Версія {APP_VERSION}"
        )
        self.update_mark.setVisible(bool(version))
        self.update_row.icon_widget.setVisible(not version)
        self.style_update_button()
        self.show_update_notice()

    def style_update_button(self):

        if self.new_version:
            style_notice_button(self.update_button, self.theme_colors())
        else:
            style_disabled(self.update_button, self.theme_colors())

    def can_self_update(self):
        """Інакше (запуск із коду, немає архіву чи прав) — лише через GitHub."""

        return self.update_checker.archive is not None and can_install()

    def install_update(self, folder):
        """Нова версія замінить файли, щойно ця програма закриється."""

        # Поки архів розпаковувався, програму могли закрити
        if self.force_quit:
            return

        try:
            start_install(folder)
        except UpdateError as error:
            self.on_download_failed(str(error))
            return

        self.update_hint.setText("Перезапускаємо…")
        self.exit_application()

    def show_update_failed(self):
        """Файли замінити не вдалося: стара версія запустилася знову."""

        self.show_settings_page()
        self.finish_update_check("Не вдалося встановити оновлення")

    def finish_update_check(self, text):
        self.update_hint.setText(text)
        self.update_button.setEnabled(True)

    def make_switch(self, checked, on_changed):
        """Перемикач без підпису: стан видно з його вигляду."""

        switch = SwitchButton()
        switch.setOnText("")
        switch.setOffText("")
        # Лише сам перемикач: порожній підпис теж займав би місце
        switch.label.hide()
        switch.setSpacing(0)
        switch.setFixedWidth(switch.indicator.width() + 4)
        switch.setChecked(checked)
        switch.checkedChanged.connect(on_changed)

        return switch

    def make_widget_row(self):

        row = SettingRow(
            FluentIcon.PIN,
            "Віджет заряду",
            "Значки пристроїв поверх усіх вікон"
        )

        self.widget_switch = self.make_switch(
            self.widget_enabled(), self.set_widget_enabled
        )
        self.widget_switch.setAccessibleName("Віджет заряду")
        row.row.addWidget(self.widget_switch)

        return row

    def make_widget_size_row(self):
        """Три готові розміри, а під ними повзунок від малого до великого."""

        row = SettingRow(
            FluentIcon.ZOOM, "Розмір віджета", height=146, stacked=True
        )

        # Ключ розміру -> його зразок
        self.size_swatches = {}

        for size, value in SIZE_PRESETS.items():
            swatch = SizeSwatch(size)
            swatch.setEnabled(self.widget_enabled())
            swatch.clicked.connect(
                lambda _=False, value=value: self.choose_widget_size(value)
            )
            self.size_swatches[size] = swatch
            row.under.addWidget(swatch)

        row.under.addStretch()

        self.size_slider = ThemedSlider(self.theme_colors())
        self.size_slider.setRange(0, 100)
        self.size_slider.setValue(self.widget_size())
        self.size_slider.setEnabled(self.widget_enabled())
        self.size_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.size_slider.setAccessibleName("Розмір віджета від 0 до 100")

        # Ширина під «100», щоб повзунок не зсувався від зміни числа
        self.size_value_label = QLabel()
        self.size_value_label.setFixedWidth(32)
        self.size_value_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        line = QHBoxLayout()
        line.setContentsMargins(CONTROL_INDENT, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(self.size_slider, 1)
        line.addWidget(self.size_value_label)
        row.layout().addSpacing(12)
        row.layout().addLayout(line)

        self.show_widget_size()
        self.size_slider.valueChanged.connect(self.on_widget_size_changed)

        return row

    def choose_widget_size(self, value):
        """Клік по готовому розміру пересуває повзунок."""

        self.size_slider.setValue(value)
        # Повзунок міг уже стояти там, а клік зняв позначку зі зразка
        self.show_widget_size()

    def on_widget_size_changed(self, value):
        self.set_widget_size(value)
        self.show_widget_size()

    def show_widget_size(self):

        value = self.size_slider.value()
        self.size_value_label.setText(str(value))

        for size, swatch in self.size_swatches.items():
            swatch.setChecked(SIZE_PRESETS[size] == value)

    def color_size_value(self):

        color = "text" if self.widget_enabled() else "secondary"
        self.size_value_label.setStyleSheet(
            f"color: {self.theme_colors()[color]}; "
            "font-size: 14px; font-weight: 600;"
        )

    def make_startup_row(self):

        row = SettingRow(
            FluentIcon.POWER_BUTTON,
            "Запускати разом із Windows",
            "Після входу в систему"
        )

        self.startup_checkbox = self.make_switch(
            self.is_startup_enabled(), self.toggle_startup
        )
        self.startup_checkbox.setAccessibleName("Запускати разом із Windows")
        row.row.addWidget(self.startup_checkbox)

        return row

    def apply_settings_theme(self):
        """Кольори значків і зразків для поточної теми."""

        c = self.theme_colors()

        self.style_update_button()
        self.update_mark.set_colors(c["notice"], c["card"])

        for row in self.setting_rows:
            row.set_colors(c)

        for swatch in self.theme_swatches.values():
            swatch.set_colors(c)

        for swatch in self.size_swatches.values():
            swatch.set_theme(self.theme_key())

        self.size_slider.set_colors(c)
        self.color_size_value()

    def is_startup_enabled(self):
        return startup.is_startup_enabled()

    def toggle_startup(self, enabled):

        if not startup.set_startup(enabled):
            # Не вдалося змінити реєстр: повертаємо перемикач назад
            self.startup_checkbox.blockSignals(True)
            self.startup_checkbox.setChecked(not enabled)
            self.startup_checkbox.blockSignals(False)
