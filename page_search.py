# Вкладка "Пошук": сканування Bluetooth-пристроїв поблизу й додавання
# знайденого пристрою до списку.
#
# SearchPageMixin підмішується в BluetoothMonitor (window.py).

from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidgetItem,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    FluentIconBase,
    PrimaryPushButton,
    PushButton,
    TableWidget,
    Theme,
    isDarkTheme,
    setCustomStyleSheet,
)

from app_theme import battery_color
from device_manager import BluetoothScanner
from page_devices import POLL_INTERVAL_MS, make_scroll_page, muted, page_header

SCAN_TEXT = "Почати пошук"
SCANNING_TEXT = "Виконується пошук..."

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

        subtitle = muted(CaptionLabel(
            "Знайдіть Bluetooth-пристрої поблизу й додайте їх до списку"
        ), 14)

        self.scan_button = BusyPrimaryButton(FluentIcon.SEARCH, SCAN_TEXT)
        self.scan_button.setObjectName("scanButton")
        self.scan_button.setMinimumHeight(32)
        self.scan_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_button.clicked.connect(self.start_scan)

        layout.addLayout(page_header("Пошук", subtitle, self.scan_button))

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
        self.table.setColumnWidth(3, 120)
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.table.setMinimumHeight(260)
        layout.addWidget(self.table, 1)

        hint = muted(CaptionLabel(
            "Додані пристрої з'являться у вкладці «Пристрої», "
            "навіть коли вони не підключені."
        ))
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

            # Назва
            name_item = QTableWidgetItem(name)

            if name == UNNAMED_DEVICE:
                name_item.setForeground(QColor(tc["secondary"]))

            self.table.setItem(row, 0, name_item)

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

            if address.upper() in added:

                done = QLabel(
                    f"<span style='color: {tc['connected']};'>✓</span> Додано"
                )
                done.setTextFormat(Qt.TextFormat.RichText)
                done.setStyleSheet(
                    f"color: {tc['secondary']}; font-size: 13px; background: transparent;"
                )
                action_layout.addWidget(done)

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
