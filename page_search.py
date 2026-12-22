# Вкладка "Пошук": сканування Bluetooth-пристроїв поблизу й додавання
# знайденого пристрою до списку.
#
# SearchPageMixin підмішується в BluetoothMonitor (window.py).

from datetime import datetime

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QVBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidgetItem,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    FluentIconBase,
    InfoBar,
    InfoBarPosition,
    MessageBoxBase,
    PrimaryPushButton,
    PushButton,
    TableWidget,
    Theme,
    isDarkTheme,
    setCustomStyleSheet,
)

from app_theme import battery_color
from bt_pairing import PairingThread, is_bluetooth_address
from device_manager import BluetoothScanner
from page_devices import POLL_INTERVAL_MS, make_scroll_page, muted, page_header

SCAN_TEXT = "Почати пошук"
SCANNING_TEXT = "Виконується пошук..."

PAIR_TEXT = "Підключити"
PAIRING_TEXT = "Підключення..."


def device_state(device):
    """Стан пристрою для таблиці: (текст, чи показувати зелену крапку)."""

    if device.get("connected") is True:
        return "Підключено", True
    if device.get("paired") is True:
        return "Сполучено · не підключено", False
    if device.get("paired") is False:
        return "Не сполучено", False
    return "", False

# Сторінка Bluetooth у Параметрах Windows
WINDOWS_BLUETOOTH_URL = "ms-settings:bluetooth"


def open_windows_bluetooth():
    """Відкриває Параметри Windows → Bluetooth і пристрої."""
    QDesktopServices.openUrl(QUrl(WINDOWS_BLUETOOTH_URL))

UNKNOWN_ADDRESS = "Невідома адреса"
UNNAMED_DEVICE = "Без назви"


def signal_bars(rssi):
    """Скільки рисок сигналу з чотирьох показати для RSSI (дБм)."""

    if rssi is None:
        return 0
    if rssi >= -55:
        return 4
    if rssi >= -67:
        return 3
    if rssi >= -78:
        return 2
    return 1


class SignalBars(QWidget):
    """Чотири риски сигналу, як у значка Wi-Fi."""

    def __init__(self, bars, color, track, parent=None):
        super().__init__(parent)

        self.bars = bars
        self.color = QColor(color)
        self.track = QColor(*track)

        self.setFixedSize(18, 14)

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        for index in range(4):
            height = 5 + index * 3
            painter.setBrush(self.color if index < self.bars else self.track)
            painter.drawRoundedRect(
                index * 5, self.height() - height, 3, height, 1, 1
            )


class AddDeviceDialog(MessageBoxBase):
    """Вікно «Додати пристрій» поверх головного вікна: пошук і підключення.

    Вміст (сторінка пошуку) один і той самий, вікно лише тимчасово його
    показує, а після закриття повертає головному вікну.
    """

    def __init__(self, content, owner, colors=None):
        super().__init__(owner)

        self.content = content
        self.owner = owner

        self.viewLayout.setContentsMargins(0, 0, 0, 0)
        content.setParent(self.widget)
        self.viewLayout.addWidget(content)
        content.show()

        width = max(700, min(940, owner.width() - 60))
        height = max(460, min(640, owner.height() - 80))
        self.widget.setFixedSize(width, height)

        # Лише кнопка «Закрити» праворуч
        self.yesButton.hide()
        self.cancelButton.setText("Закрити")
        self.cancelButton.setMinimumWidth(120)
        self.buttonLayout.insertStretch(0, 1)
        self.buttonLayout.setStretchFactor(self.cancelButton, 0)

        # Мідна тема: бібліотека знає лише світлий і темний фон вікна
        if colors is not None:
            self.widget.setStyleSheet(
                f"#centerWidget {{ background-color: {colors['popup']}; "
                f"border: 1px solid {colors['border']}; border-radius: 10px; }}"
            )
            self.buttonGroup.setStyleSheet(
                f"QFrame {{ background-color: {colors['popup_footer']}; "
                f"border: none; border-top: 1px solid {colors['border']}; "
                "border-bottom-left-radius: 10px; border-bottom-right-radius: 10px; }"
                f"QPushButton {{ background-color: {colors['hover']}; color: {colors['text']}; "
                f"border: 1px solid {colors['border']}; border-radius: 5px; padding: 5px 12px; }}"
                f"QPushButton:hover {{ background-color: {colors['card']}; }}"
            )

    def done(self, code):
        # Повертаємо сторінку пошуку головному вікну для наступного відкриття
        self.viewLayout.removeWidget(self.content)
        self.content.setParent(self.owner)
        self.content.hide()
        super().done(code)


class BusyPrimaryButton(PrimaryPushButton):
    """Акцентна кнопка, яка у вимкненому стані не тьмяніє.

    Під час пошуку кнопка неактивна, але лишається того ж кольору,
    а змінюється лише її текст."""

    # Вимкнений стан малюємо так само, як звичайний (кольори теми бібліотеки)
    _DISABLED_LIKE_NORMAL = """
        PrimaryPushButton:disabled {{
            color: {text};
            background-color: --ThemeColorPrimary;
            border: 1px solid --ThemeColorLight1;
            border-bottom: 1px solid --ThemeColorLight2;
        }}
    """

    def __init__(self, *args, **kwargs):
        # Бібліотека сама перевантажує __init__ (значок, текст, батько),
        # тож передаємо аргументи як є
        super().__init__(*args, **kwargs)

        setCustomStyleSheet(
            self,
            self._DISABLED_LIKE_NORMAL.format(text="white"),
            self._DISABLED_LIKE_NORMAL.format(text="black"),
        )

    def _drawIcon(self, icon, painter, rect, state=QIcon.State.Off):
        # Значок завжди як у звичайному стані, без притемнення
        # (бібліотека перед цим робить його напівпрозорим)
        if not self.isEnabled():
            painter.setOpacity(1.0)

        if isinstance(icon, FluentIconBase):
            icon = icon.icon(Theme.DARK if not isDarkTheme() else Theme.LIGHT)

        PushButton._drawIcon(self, icon, painter, rect, state)


class SearchPageMixin:
    """Усе, що стосується вкладки "Пошук"."""

    def init_scanner_page(self):

        self.scanner_scroll, layout = make_scroll_page(self.scanner_page)

        # У вікні «Додати пристрій» відступи менші, ніж на сторінці
        layout.setContentsMargins(28, 24, 28, 8)

        subtitle = muted(CaptionLabel(
            "Увімкніть на пристрої режим сполучення й натисніть «Підключити»"
        ), 14)
        subtitle.setWordWrap(True)

        # Сполучення, що виконується зараз (одне за раз)
        self.pair_thread = None
        self.pairing_address = None

        self.windows_bt_button = PushButton(
            FluentIcon.BLUETOOTH, "Параметри Bluetooth"
        )
        self.windows_bt_button.setMinimumHeight(32)
        self.windows_bt_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.windows_bt_button.setToolTip("Відкрити Bluetooth у Параметрах Windows")
        self.windows_bt_button.clicked.connect(open_windows_bluetooth)

        self.scan_button = BusyPrimaryButton(FluentIcon.SEARCH, SCAN_TEXT)
        self.scan_button.setObjectName("scanButton")
        self.scan_button.setMinimumHeight(32)
        self.scan_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_button.clicked.connect(self.start_scan)

        # Вікно «Додати пристрій», коли воно відкрите
        self.add_device_dialog = None

        layout.addLayout(page_header(
            "Додати пристрій", subtitle, (self.windows_bt_button, self.scan_button)
        ))

        self.scan_status = muted(CaptionLabel("Готовий до пошуку"))
        layout.addWidget(self.scan_status)

        # Таблиця знайдених пристроїв у стилі Windows 11
        self.table = TableWidget()
        self.table.setObjectName("deviceTable")
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels([
            "Назва",
            "Адреса",
            "Сигнал",
            "Дія",
        ])

        self.table.setBorderVisible(True)
        self.table.setBorderRadius(8)
        self.table.setWordWrap(False)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(52)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 150)
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.table.setMinimumHeight(260)
        layout.addWidget(self.table, 1)

        hint = muted(CaptionLabel(
            "«Підключити» сполучає новий пристрій з Windows або підключає вже сполучений. "
            "Новий пристрій спершу переведіть у режим сполучення."
        ))
        hint.setWordWrap(True)
        layout.addWidget(hint)

    def start_scan(self):

        # Не запускаємо нове сканування, якщо попереднє ще працює
        if (
            self.scanner is not None
            and self.scanner.isRunning()
        ):
            return

        # Кнопка неактивна до кінця пошуку, колір той самий, змінюється текст
        self.scan_button.setEnabled(False)
        self.scan_button.setText(SCANNING_TEXT)
        self.scan_status.setText("Виконується пошук...")

        self.scanned_devices.clear()
        self.last_scan_devices = None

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

    def saved_addresses(self):

        saved_devices = self.settings.value(
            "saved_devices",
            [],
            type=list
        )

        if not isinstance(saved_devices, list):
            return set()

        return {
            str(device.get("address")).upper()
            for device in saved_devices
            if isinstance(device, dict) and device.get("address")
        }

    def add_device(self, name, address):

        if address == UNKNOWN_ADDRESS:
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

        if address.upper() not in self.saved_addresses():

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

        # Кнопка «Додати» в рядку стає позначкою «Додано»
        if self.last_scan_devices is not None:
            self.display_devices(self.last_scan_devices)

        # Доданий пристрій одразу з'являється у вкладці «Пристрої»
        self.redraw_last_devices()

    def add_selected_device(self):

        row = self.table.currentRow()

        if row < 0:
            return

        name_item = self.table.item(row, 0)
        address_item = self.table.item(row, 1)

        if not name_item or not address_item:
            return

        self.add_device(name_item.text(), address_item.text())

    def display_devices(self, devices):

        self.last_scan_devices = devices

        tc = self.theme_colors()
        theme_key = self.theme_key()
        added = self.saved_addresses()

        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPixelSize(13)

        self.table.setRowCount(len(devices))

        for row, device in enumerate(devices):

            address = str(
                device.get("address") or UNKNOWN_ADDRESS
            )

            name = str(
                device.get("name") or UNNAMED_DEVICE
            )

            # Зберігаємо пристрої, знайдені сканером
            if address != UNKNOWN_ADDRESS:
                self.scanned_devices[address] = {
                    "name": name,
                    "address": address
                }

            rssi = device.get("rssi")

            # Назва і під нею стан пристрою в Windows
            name_item = QTableWidgetItem("")
            name_item.setData(Qt.ItemDataRole.UserRole, name)
            self.table.setItem(row, 0, name_item)

            name_cell = QWidget()
            name_layout = QVBoxLayout(name_cell)
            name_layout.setContentsMargins(16, 6, 8, 6)
            name_layout.setSpacing(1)

            name_label = QLabel(name)
            name_label.setStyleSheet(
                f"color: {tc['secondary'] if name == UNNAMED_DEVICE else tc['text']}; "
                "font-size: 14px; background: transparent;"
            )
            name_layout.addWidget(name_label)

            state_text, state_on = device_state(device)

            if state_text:
                dot = (
                    f"<span style='color: {tc['connected']};'>●</span> "
                    if state_on else ""
                )
                state_label = QLabel(f"{dot}{state_text}")
                state_label.setTextFormat(Qt.TextFormat.RichText)
                state_label.setStyleSheet(
                    f"color: {tc['secondary']}; font-size: 12px; background: transparent;"
                )
                name_layout.addWidget(state_label)

            self.table.setCellWidget(row, 0, name_cell)

            # Адреса моноширинним шрифтом
            address_item = QTableWidgetItem(address)
            address_item.setFont(mono)
            address_item.setForeground(QColor(tc["secondary"]))
            self.table.setItem(row, 1, address_item)

            # Сигнал: риски й значення
            bars = signal_bars(rssi)
            bar_color = (
                tc["connected"] if bars >= 3
                else tc["warning"] if bars == 2
                else battery_color(0, theme_key)
            )

            signal_cell = QWidget()
            signal_layout = QHBoxLayout(signal_cell)
            signal_layout.setContentsMargins(12, 0, 16, 0)
            signal_layout.setSpacing(8)
            signal_layout.addWidget(
                SignalBars(bars, bar_color, tc["bar_bg_rgba"])
            )

            rssi_label = QLabel(
                "Невідомо" if rssi is None else f"{rssi} дБм"
            )
            rssi_label.setStyleSheet(
                f"color: {tc['secondary']}; font-size: 13px; background: transparent;"
            )
            signal_layout.addWidget(rssi_label)
            signal_layout.addStretch()

            # Порожній елемент під віджетом: щоб рядок виділявся цілком
            self.table.setItem(row, 2, QTableWidgetItem(""))
            self.table.setCellWidget(row, 2, signal_cell)

            # Дія: «Додати» або позначка «Додано»
            action_cell = QWidget()
            action_layout = QHBoxLayout(action_cell)
            action_layout.setContentsMargins(8, 0, 12, 0)
            action_layout.addStretch()

            # «Підключити»: сполучити новий пристрій або підключити сполучений
            pair_action = None

            if is_bluetooth_address(address):
                if device.get("paired") is False:
                    pair_action = "pair"
                elif device.get("paired") is True and device.get("connected") is False:
                    pair_action = "reconnect"

            if pair_action is None and address.upper() in added:

                done = QLabel(
                    f"<span style='color: {tc['connected']};'>✓</span> Додано"
                )
                done.setTextFormat(Qt.TextFormat.RichText)
                done.setStyleSheet(
                    f"color: {tc['secondary']}; font-size: 13px; background: transparent;"
                )
                action_layout.addWidget(done)

            elif pair_action is not None:

                busy = (
                    self.pairing_address is not None
                    and self.pairing_address.upper() == address.upper()
                )

                pair_button = PrimaryPushButton(
                    PAIRING_TEXT if busy else PAIR_TEXT
                )
                pair_button.setFixedHeight(28)
                pair_button.setCursor(Qt.CursorShape.PointingHandCursor)
                pair_button.setEnabled(self.pairing_address is None)
                pair_button.clicked.connect(
                    lambda _=False, n=name, a=address, i=device.get("device_id"), act=pair_action:
                        self.pair_from_search(n, a, i, act)
                )
                action_layout.addWidget(pair_button)

            else:

                add_button = PushButton("Додати")
                add_button.setFixedHeight(28)
                add_button.setCursor(Qt.CursorShape.PointingHandCursor)
                add_button.setEnabled(address != UNKNOWN_ADDRESS)
                add_button.clicked.connect(
                    lambda _=False, n=name, a=address: self.add_device(n, a)
                )
                action_layout.addWidget(add_button)

            self.table.setItem(row, 3, QTableWidgetItem(""))
            self.table.setCellWidget(row, 3, action_cell)

        # Після перезаповнення таблиця інколи лишає віджети клітинок зі старим
        # зсувом (кнопки й сигнал «з'їжджають» вниз до зміни розміру вікна).
        # Перерахунок розкладки ставить їх точно в центр рядків
        self.table.doItemsLayout()
        QTimer.singleShot(0, self.table.doItemsLayout)

    def open_add_device_dialog(self):
        """Кнопка «Додати пристрій» на вкладці «Пристрої»."""

        if self.add_device_dialog is not None:
            return

        colors = self.theme_colors() if self.theme_key() == "copper" else None
        dialog = AddDeviceDialog(self.scanner_page, self, colors)
        self.add_device_dialog = dialog

        # Пошук запускається одразу: зазвичай вікно відкривають саме для нього
        QTimer.singleShot(0, self.start_scan)

        try:
            dialog.exec()
        finally:
            self.add_device_dialog = None

    def pair_from_search(self, name, address, device_id=None, action="pair"):
        """«Підключити»: сполучає новий пристрій з Windows або підключає вже сполучений."""

        if self.pair_thread is not None and self.pair_thread.isRunning():
            return

        self.pairing_address = address
        self.scan_status.setText(
            f"Підключення {name}... Якщо пристрій попросить, підтвердьте на ньому."
        )

        # Кнопки рядків: ця показує «Підключення...», інші неактивні
        if self.last_scan_devices is not None:
            self.display_devices(self.last_scan_devices)

        thread = PairingThread(action, address, device_id)
        thread.pin_shown.connect(
            lambda pin, n=name: self.scan_status.setText(
                f"{n}: введіть або звірте на пристрої PIN {pin}"
            )
        )
        thread.done.connect(
            lambda ok, message, n=name, a=address: self.pair_finished(n, a, ok, message)
        )
        thread.finished.connect(thread.deleteLater)

        self.pair_thread = thread
        thread.start()

    def pair_finished(self, name, address, ok, message):

        self.pair_thread = None
        self.pairing_address = None

        if ok:
            # Позначаємо пристрій як сполучений і додаємо до списку
            for device in self.last_scan_devices or []:
                if str(device.get("address", "")).upper() == address.upper():
                    device["paired"] = True
                    if "підключено" in message.lower():
                        device["connected"] = True

            self.add_device(name, address)

            # Пристрій підключається кілька секунд: тоді оновлюємо картки
            QTimer.singleShot(3000, self.refresh_windows_devices)

            self.scan_status.setText(
                f"{name}: {message} Він з'явиться у вкладці «Пристрої»."
            )

            # Пристрій підключено: закриваємо вікно й показуємо результат
            dialog = self.add_device_dialog
            if dialog is not None:
                QTimer.singleShot(1200, dialog.accept)
                InfoBar.success(
                    name, f"{message} Пристрій додано до списку.", parent=self,
                    position=InfoBarPosition.TOP_RIGHT, duration=5000,
                )
        else:
            if self.last_scan_devices is not None:
                self.display_devices(self.last_scan_devices)

            self.scan_status.setText(f"{name}: {message}")

    def show_scan_error(self, error):

        # Зупиняємо анімацію, якщо пошук завершився помилкою
        self.refresh_icon_timer.stop()
        self.refresh_angle = 0
        self.refresh_button.setIcon(QIcon(self.refresh_icon_pixmap))
        self.scan_button.setEnabled(True)
        self.scan_button.setText(SCAN_TEXT)

        self.scan_status.setText(
            f"Помилка: {error}"
        )

    def scan_finished(self):
        self.refresh_icon_timer.stop()
        self.windows_status.setText(self.last_update_text)
        self.refresh_angle = 0

        self.refresh_button.setIcon(
            QIcon(self.refresh_icon_pixmap)
        )

        self.scan_button.setEnabled(True)
        self.scan_button.setText(SCAN_TEXT)

        count = self.table.rowCount()

        if count > 0:
            finished_at = datetime.now().strftime("%H:%M")
            self.scan_status.setText(
                f"Знайдено: {count} · пошук завершено о {finished_at}"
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
