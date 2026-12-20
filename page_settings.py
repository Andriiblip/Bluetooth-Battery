# Вкладка "Налаштування": автозапуск разом із Windows і вибір теми.
#
# SettingsPageMixin підмішується в BluetoothMonitor (window.py).

from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
)

import startup
from widgets import ToggleSwitch


class SettingsPageMixin:
    """Усе, що стосується вкладки "Налаштування"."""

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
        self.theme_combo.addItems(["Темна", "Світла", "Неон", "Мідна"])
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

    def is_startup_enabled(self):
        return startup.is_startup_enabled()

    def toggle_startup(self, enabled):

        if not startup.set_startup(enabled):
            # Не вдалося змінити реєстр: повертаємо перемикач назад
            self.startup_checkbox.blockSignals(True)
            self.startup_checkbox.setChecked(not enabled)
            self.startup_checkbox.blockSignals(False)

    def show_settings_message(self):

        self.windows_status.setText(
            "Ця функція з’явиться в наступному оновленні."
        )
