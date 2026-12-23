# Вкладка "Налаштування": тема оформлення, прозорість вікна
# й автозапуск разом із Windows.
#
# SettingsPageMixin підмішується в BluetoothMonitor (window.py).

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QLabel, QVBoxLayout

from qfluentwidgets import (
    ComboBox,
    FluentIcon,
    IndicatorPosition,
    SettingCard,
    Slider,
    StrongBodyLabel,
    SwitchButton,
)
from qfluentwidgets.components.widgets.slider import SliderHandle

import startup
from page_devices import make_scroll_page, page_header


class ThemedComboBox(ComboBox):
    """Випадний список, чий список вибору фарбується кольорами теми.

    Бібліотека створює список заново при кожному відкритті, тож фарбуємо
    його саме тоді (у мідній темі він інакше був би темним)."""

    def __init__(self, style_menu, parent=None):
        super().__init__(parent)
        self._style_menu = style_menu

    def _createComboMenu(self):
        menu = super()._createComboMenu()
        self._style_menu(menu)
        return menu


class ThemedSliderHandle(SliderHandle):
    """Кружок повзунка в кольорах теми (у бібліотеки він лише сірий або білий)."""

    def paintEvent(self, event):

        c = self.parent().colors

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.setPen(QColor(*c["slider_border"]))
        painter.setBrush(QColor(c["slider_handle"]))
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

        painter.setBrush(QColor(*self.colors["slider_groove"]))
        painter.drawRoundedRect(
            QRectF(margin, top, self.grooveLength, 4), 2, 2
        )

        painter.setBrush(QColor(self.colors["accent"]))
        painter.drawRoundedRect(
            QRectF(margin, top, center - margin, 4), 2, 2
        )


def settings_group(title, cards):
    """Заголовок групи й картки під ним, як у Параметрах Windows 11."""

    group = QVBoxLayout()
    group.setSpacing(6)

    group.addWidget(StrongBodyLabel(title))

    for card in cards:
        group.addWidget(card)

    return group


class SettingsPageMixin:
    """Усе, що стосується вкладки "Налаштування"."""

    def init_settings_page(self):

        self.settings_scroll, layout = make_scroll_page(self.settings_page)
        layout.setSpacing(20)

        layout.addLayout(page_header("Налаштування", None, None))

        # -------------------------
        # Оформлення
        # -------------------------

        theme_card = SettingCard(
            FluentIcon.PALETTE,
            "Тема програми",
            "Світла, темна або мідна"
        )

        self.theme_combo = ThemedComboBox(self.style_menu)
        self.theme_combo.addItems(["Темна", "Світла", "Мідна"])
        self.theme_combo.setMinimumWidth(180)
        self.theme_combo.setCurrentText(
            self.settings.value("theme", "Темна")
        )
        self.theme_combo.currentTextChanged.connect(
            self.apply_theme
        )

        theme_card.hBoxLayout.addWidget(self.theme_combo)
        theme_card.hBoxLayout.addSpacing(16)

        layout.addLayout(settings_group("Оформлення", [
            theme_card,
            self.make_transparency_card(),
        ]))

        # -------------------------
        # Запуск
        # -------------------------

        startup_card = SettingCard(
            FluentIcon.POWER_BUTTON,
            "Запускати разом із Windows",
            "Програма стартує після входу в систему"
        )

        # Підпис «Увімкнено/Вимкнено» ліворуч від перемикача, як у Windows 11
        self.startup_checkbox = SwitchButton(
            indicatorPos=IndicatorPosition.RIGHT
        )
        self.startup_checkbox.setOnText("Увімкнено")
        self.startup_checkbox.setOffText("Вимкнено")
        self.startup_checkbox.setChecked(
            self.is_startup_enabled()
        )
        self.startup_checkbox.checkedChanged.connect(
            self.toggle_startup
        )

        startup_card.hBoxLayout.addWidget(self.startup_checkbox)
        startup_card.hBoxLayout.addSpacing(16)

        layout.addLayout(settings_group("Запуск", [startup_card]))

        # Картки, яким задаємо кольори теми
        self.setting_cards = [
            theme_card, self.transparency_card, startup_card
        ]

        layout.addStretch()

    def make_transparency_card(self):

        self.transparency_card = SettingCard(
            FluentIcon.TRANSPARENT,
            "Прозорість вікна",
            "0 — непрозоре, 100 — повністю прозоре"
        )

        value = self.transparency()

        self.transparency_slider = ThemedSlider(self.theme_colors())
        self.transparency_slider.setRange(0, 100)
        self.transparency_slider.setValue(value)
        # У вузькому вікні повзунок стискається, щоб число не обрізалося
        self.transparency_slider.setMinimumWidth(100)
        self.transparency_slider.setMaximumWidth(220)
        self.transparency_slider.setAccessibleName("Прозорість вікна")

        # Ширина під «100», щоб повзунок не зсувався від зміни числа
        self.transparency_value = QLabel(str(value))
        self.transparency_value.setFixedWidth(32)
        self.transparency_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        self.transparency_slider.valueChanged.connect(
            self.on_transparency_changed
        )

        row = self.transparency_card.hBoxLayout
        row.addWidget(self.transparency_slider, 100)
        row.addSpacing(8)
        row.addWidget(self.transparency_value)
        row.addSpacing(16)

        return self.transparency_card

    def on_transparency_changed(self, value):
        self.transparency_value.setText(str(value))
        self.apply_transparency(value)

    def apply_settings_cards_theme(self):
        """Кольори повзунка й тексту карток налаштувань для поточної теми."""

        c = self.theme_colors()

        self.transparency_slider.set_colors(c)

        for card in self.setting_cards:
            card.titleLabel.setStyleSheet(f"color: {c['text']};")
            card.contentLabel.setStyleSheet(f"color: {c['secondary']};")

        self.transparency_value.setStyleSheet(
            f"color: {c['accent']}; font-weight: 600;"
        )

    def is_startup_enabled(self):
        return startup.is_startup_enabled()

    def toggle_startup(self, enabled):

        if not startup.set_startup(enabled):
            # Не вдалося змінити реєстр: повертаємо перемикач назад
            self.startup_checkbox.blockSignals(True)
            self.startup_checkbox.setChecked(not enabled)
            self.startup_checkbox.blockSignals(False)
