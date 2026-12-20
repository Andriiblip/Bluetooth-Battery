# Вкладка "Пошук": сканування Bluetooth-пристроїв поблизу й додавання
# знайденого пристрою до списку.
#
# SearchPageMixin підмішується в BluetoothMonitor (window.py).

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from device_manager import BluetoothScanner
from page_devices import POLL_INTERVAL_MS


class SearchPageMixin:
    """Усе, що стосується вкладки "Пошук"."""

    def init_scanner_page(self):

        layout = QVBoxLayout(self.scanner_page)
        layout.setContentsMargins(35, 30, 35, 30)
        layout.setSpacing(18)

        title = QLabel("Пошук Bluetooth-пристроїв")
        title.setStyleSheet(
            "font-size: 30px; font-weight: 600;"
        )

        subtitle = QLabel(
            "Пошук пристроїв Bluetooth поблизу"
        )
        subtitle.setStyleSheet(
            "color: #999999; font-size: 14px;"
        )

        top_layout = QHBoxLayout()

        self.scan_status = QLabel("Готовий до пошуку")
        self.scan_status.setObjectName("scanStatus")

        self.scan_button = QPushButton("Знайти пристрої")
        self.scan_button.setObjectName("scanButton")
        self.scan_button.setMinimumHeight(38)

        self.scan_button.clicked.connect(self.start_scan)

        top_layout.addWidget(self.scan_status)
        top_layout.addStretch()
        top_layout.addWidget(self.scan_button)

        self.table = QTableWidget()
        self.table.setObjectName("deviceTable")
        self.table.setColumnCount(3)

        self.table.setHorizontalHeaderLabels([
            "Назва пристрою",
            "Bluetooth-адреса",
            "Рівень сигналу (RSSI)"
        ])

        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )

        self.table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )

        self.table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)



        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addLayout(top_layout)
        layout.addWidget(self.table)
        self.table.setMinimumHeight(150)
        self.table.setMaximumHeight(16777215)
        self.add_device_button = QPushButton(
            "＋ Додати до пристроїв"
        )
        self.add_device_button.setMinimumHeight(40)
        self.add_device_button.setEnabled(False)

        self.table.itemSelectionChanged.connect(
            lambda: self.add_device_button.setEnabled(
                self.table.currentRow() >= 0
            )
        )

        self.add_device_button.clicked.connect(
            self.add_selected_device
        )

        layout.addWidget(self.add_device_button)
        self.add_device_button.setVisible(True)

    def start_scan(self):

        # Не запускаємо нове сканування, якщо попереднє ще працює
        if (
            self.scanner is not None
            and self.scanner.isRunning()
        ):
            return

        self.scan_button.setEnabled(False)
        self.scan_status.setText("Виконується пошук...")

        self.scanned_devices.clear()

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

    def add_selected_device(self):

        row = self.table.currentRow()

        if row < 0:
            return

        name_item = self.table.item(row, 0)
        address_item = self.table.item(row, 1)

        if not name_item or not address_item:
            return

        name = name_item.text()
        address = address_item.text()

        if address == "Невідома адреса":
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

        if not any(
            device.get("address") == address
            for device in saved_devices
            if isinstance(device, dict)
        ):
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

    def display_devices(self, devices):

        self.table.setRowCount(len(devices))

        for row, device in enumerate(devices):

            address = str(
                device.get("address") or "Невідома адреса"
            )

            name = str(
                device.get("name") or "Невідомий пристрій"
            )
                # Зберігаємо пристрої, знайдені сканером
            if address != "Невідома адреса":
                self.scanned_devices[address] = {
                    "name": name,
                    "address": address
                }
            rssi = device.get("rssi")

            if rssi is None:
                rssi_text = "Невідомо"
            else:
                rssi_text = f"{rssi} dBm"

            self.table.setItem(
                row, 0,
                QTableWidgetItem(name)
            )

            self.table.setItem(
                row, 1,
                QTableWidgetItem(address)
            )

            self.table.setItem(
                row, 2,
                QTableWidgetItem(rssi_text)
            )

    def show_scan_error(self, error):

        # Зупиняємо анімацію, якщо пошук завершився помилкою
        self.refresh_icon_timer.stop()
        self.refresh_angle = 0
        self.refresh_button.setIcon(QIcon(self.refresh_icon_pixmap))
        self.scan_button.setEnabled(True)

        self.scan_status.setText(
            f"Помилка: {error}"
        )

    def scan_finished(self):
        self.refresh_icon_timer.stop()
        self.windows_status.clear()
        self.refresh_angle = 0

        self.refresh_button.setIcon(
            QIcon(self.refresh_icon_pixmap)
)

        self.scan_button.setEnabled(True)

        if self.table.rowCount() > 0:
            self.scan_status.setText(
                f"Знайдено: {self.table.rowCount()} пристроїв"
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
