# Сторінка "Налаштування": пороги сповіщень, тема оформлення,
# прозорість вікна, віджет, перевірка оновлень і автозапуск разом із Windows.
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
)

from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    IconWidget,
    IndicatorPosition,
    PillPushButton,
    PushButton,
    Slider,
    SwitchButton,
    TransparentToolButton,
)
from qfluentwidgets.common.font import getFont
from qfluentwidgets.components.widgets.slider import SliderHandle

import startup
from app_theme import THEMES, battery_color, battery_fill
from page_devices import (
    CONTENT_WIDTH,
    make_scroll_page,
    muted,
    section_label,
    top_bar,
)
from page_search import style_disabled
from update_install import UpdateError, can_install, start_install
from updates import (
    APP_VERSION,
    RELEASE_PAGE,
    UpdateChecker,
    UpdateDownloader,
)

# Назва теми в налаштуваннях -> ключ у THEMES
THEME_KEYS = {
    "Темна": "dark",
    "Світла": "light",
    "Мідна": "copper",
}
DEFAULT_THEME = "Темна"

SETTING_ROW_HEIGHT = 60


class ThemeSwatch(QAbstractButton):
    """Кнопка вибору теми: маленький зразок вікна в її кольорах."""

    def __init__(self, name, parent=None):
        super().__init__(parent)

        self._colors = THEMES[THEME_KEYS[name]]
        self._theme = THEME_KEYS[name]
        self._accent = QColor(self._colors["accent"])
        self._border = QColor(self._colors["border"])

        self.setText(name)
        self.setAccessibleName(f"Тема: {name}")
        self.setCheckable(True)
        self.setFixedSize(96, 56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_colors(self, colors):
        """Кольори поточної теми програми: для рамки зразка."""

        self._accent = QColor(colors["accent"])
        self._border = QColor(colors["border"])
        self.update()

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Вибрана тема, а також зразок під курсором чи у фокусі клавіатури
        active = self.isChecked() or self.underMouse() or self.hasFocus()
        width = 2 if active else 1
        edge = width / 2

        painter.setPen(QPen(self._accent if active else self._border, width))
        painter.setBrush(QColor(self._colors["background"]))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(edge, edge, -edge, -edge), 8, 8
        )

        text = QColor(self._colors["text"])
        painter.setPen(text)
        painter.setFont(getFont(12, QFont.Weight.DemiBold))
        painter.drawText(
            QRectF(9, 7, 66, 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.text()
        )

        if self.isChecked():
            pen = QPen(text, 1.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)

            mark = QPainterPath()
            mark.moveTo(77, 16)
            mark.lineTo(80, 19)
            mark.lineTo(86, 12.5)
            painter.drawPath(mark)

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


class SettingRow(QFrame):
    """Рядок налаштувань: значок, назва з поясненням, праворуч — керування."""

    def __init__(self, icon, title, hint="", height=SETTING_ROW_HEIGHT):
        super().__init__()

        self.setObjectName("settingRow")
        self.setFixedHeight(height)

        self._icon = icon
        self._icon_widget = IconWidget(icon)
        self._icon_widget.setFixedSize(20, 20)

        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(16, 0, 16, 0)
        self.row.setSpacing(14)
        self.row.addWidget(self._icon_widget)

        text = QVBoxLayout()
        text.setSpacing(1)
        text.addStretch()
        text.addWidget(BodyLabel(title))

        if hint:
            self.hint_label = muted(CaptionLabel(hint))
            text.addWidget(self.hint_label)

        text.addStretch()

        self.row.addLayout(text)
        self.row.addStretch(1)

    def set_colors(self, colors):
        self._icon_widget.setIcon(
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
        painter.setBrush(QColor(c["accent"]))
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

        painter.setBrush(QColor(self.colors["accent"]))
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

    def init_settings_page(self):

        _scroll, layout = make_scroll_page(self.settings_page, CONTENT_WIDTH)
        layout.setSpacing(18)

        self.back_button = TransparentToolButton(FluentIcon.LEFT_ARROW)
        self.back_button.setFixedSize(32, 32)
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setToolTip("Назад")
        self.back_button.setAccessibleName("Назад")
        self.back_button.clicked.connect(
            lambda: self.switchTo(self.dashboard)
        )

        layout.addLayout(top_bar("Налаштування", back=self.back_button))

        notify_row = self.make_notify_row()
        theme_row = self.make_theme_row()
        transparency_row = self.make_transparency_row()
        widget_row = self.make_widget_row()
        update_row = self.make_update_row()
        startup_row = self.make_startup_row()

        layout.addLayout(settings_group("Сповіщення", [notify_row]))
        layout.addLayout(settings_group(
            "Оформлення", [theme_row, transparency_row]
        ))
        layout.addLayout(settings_group("Віджет", [widget_row]))
        layout.addLayout(settings_group("Оновлення", [update_row]))
        layout.addLayout(settings_group("Запуск", [startup_row]))

        # Рядки, яким задаємо кольори теми
        self.setting_rows = [
            notify_row, theme_row, transparency_row, widget_row, update_row,
            startup_row
        ]

        layout.addStretch()

    def make_notify_row(self):
        """Пороги сповіщень про низький заряд: чотири кнопки-перемикачі."""

        row = SettingRow(
            FluentIcon.RINGER,
            "Сповіщення про низький заряд",
            "Коли заряд опускається до порогу"
        )

        buttons = QHBoxLayout()
        buttons.setSpacing(6)

        # Поріг -> кнопка; їх читає check_battery_notifications
        self.notify_buttons = {}

        for level, hint in (
            (50, "Заряд знижується"),
            (20, "Низький заряд"),
            (10, "Критичний заряд"),
            (5, "Майже розряджено"),
        ):
            button = PillPushButton(f"{level}%")
            button.setFixedSize(52, 32)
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
            buttons.addWidget(button)

        row.row.addLayout(buttons)

        return row

    def make_theme_row(self):

        row = SettingRow(FluentIcon.PALETTE, "Тема програми", height=76)

        swatches = QHBoxLayout()
        swatches.setSpacing(8)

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
            swatches.addWidget(swatch)

        row.row.addLayout(swatches)

        return row

    def make_update_row(self):

        row = SettingRow(
            FluentIcon.UPDATE,
            f"Версія {APP_VERSION}",
            "Нові версії виходять на GitHub"
        )
        self.update_hint = row.hint_label

        # Номер знайденої новішої версії (або порожньо)
        self.new_version = ""

        self.update_button = PushButton("Перевірити оновлення")
        self.update_button.setFixedHeight(32)
        self.update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_button.clicked.connect(self.on_update_clicked)
        row.row.addWidget(self.update_button)

        self.update_checker = UpdateChecker(self)
        self.update_checker.available.connect(self.on_update_available)
        self.update_checker.up_to_date.connect(
            lambda: self.finish_update_check("У вас найновіша версія")
        )
        self.update_checker.failed.connect(self.finish_update_check)

        self.update_downloader = UpdateDownloader(self)
        self.update_downloader.progress.connect(
            lambda percent: self.update_hint.setText(f"Завантажуємо… {percent}%")
        )
        self.update_downloader.unpacking.connect(
            lambda: self.update_hint.setText("Розпаковуємо…")
        )
        self.update_downloader.ready.connect(self.install_update)
        self.update_downloader.failed.connect(self.finish_update_check)

        return row

    def on_update_clicked(self):
        """Перевіряє оновлення, а коли нову версію знайдено — встановлює її."""

        if self.new_version and self.can_self_update():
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
        self.new_version = version
        self.update_button.setText(
            "Оновити" if self.can_self_update() else "Відкрити на GitHub"
        )
        self.finish_update_check(f"Доступна версія {version}")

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
            self.finish_update_check(str(error))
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
        """Перемикач із підписом «Увімкнено/Вимкнено» ліворуч, як у Windows 11."""

        switch = SwitchButton(indicatorPos=IndicatorPosition.RIGHT)
        switch.setOnText("Увімкнено")
        switch.setOffText("Вимкнено")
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

    def make_startup_row(self):

        row = SettingRow(
            FluentIcon.POWER_BUTTON,
            "Запускати разом із Windows",
            "Після входу в систему"
        )

        self.startup_checkbox = self.make_switch(
            self.is_startup_enabled(), self.toggle_startup
        )
        row.row.addWidget(self.startup_checkbox)

        return row

    def make_transparency_row(self):

        row = SettingRow(
            FluentIcon.TRANSPARENT,
            "Прозорість вікна",
            "Картки лишаються непрозорими"
        )

        value = self.transparency()

        self.transparency_slider = ThemedSlider(self.theme_colors())
        self.transparency_slider.setRange(0, 100)
        self.transparency_slider.setValue(value)
        # У вузькому вікні повзунок стискається, щоб число не обрізалося
        self.transparency_slider.setMinimumWidth(100)
        self.transparency_slider.setMaximumWidth(200)
        self.transparency_slider.setAccessibleName("Прозорість вікна")

        # Ширина під «100%», щоб повзунок не зсувався від зміни числа
        self.transparency_value = QLabel(f"{value}%")
        self.transparency_value.setFixedWidth(44)
        self.transparency_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        self.transparency_slider.valueChanged.connect(
            self.on_transparency_changed
        )

        row.row.addWidget(self.transparency_slider, 100)
        row.row.addWidget(self.transparency_value)

        return row

    def on_transparency_changed(self, value):
        self.transparency_value.setText(f"{value}%")
        self.apply_transparency(value)

    def apply_settings_theme(self):
        """Кольори повзунка, значків і зразків тем для поточної теми."""

        c = self.theme_colors()

        self.transparency_slider.set_colors(c)
        style_disabled(self.update_button, c)

        for row in self.setting_rows:
            row.set_colors(c)

        for swatch in self.theme_swatches.values():
            swatch.set_colors(c)

        self.transparency_value.setStyleSheet(
            f"color: {c['text']}; font-size: 14px; font-weight: 600;"
        )

    def is_startup_enabled(self):
        return startup.is_startup_enabled()

    def toggle_startup(self, enabled):

        if not startup.set_startup(enabled):
            # Не вдалося змінити реєстр: повертаємо перемикач назад
            self.startup_checkbox.blockSignals(True)
            self.startup_checkbox.setChecked(not enabled)
            self.startup_checkbox.blockSignals(False)
