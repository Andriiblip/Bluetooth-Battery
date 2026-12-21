# Вкладка "Налаштування": тема оформлення й автозапуск разом із Windows.
#
# SettingsPageMixin підмішується в BluetoothMonitor (window.py).

from PySide6.QtWidgets import QVBoxLayout

from qfluentwidgets import (
    ComboBox,
    FluentIcon,
    IndicatorPosition,
    SettingCard,
    StrongBodyLabel,
    SwitchButton,
)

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

        layout.addLayout(settings_group("Оформлення", [theme_card]))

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

        layout.addStretch()

    def is_startup_enabled(self):
        return startup.is_startup_enabled()

    def toggle_startup(self, enabled):

        if not startup.set_startup(enabled):
            # Не вдалося змінити реєстр: повертаємо перемикач назад
            self.startup_checkbox.blockSignals(True)
            self.startup_checkbox.setChecked(not enabled)
            self.startup_checkbox.blockSignals(False)
