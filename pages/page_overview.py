# Огляд: короткий список підключених пристроїв, який відкриває ЛКМ
# по значку в треї. Дії з пристроями — на сторінці «Пристрої».
#
# OverviewPageMixin підмішується в BluetoothMonitor (window.py).

from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from qfluentwidgets.common.font import getFont

from interface.app_theme import battery_color
from interface.device_icons import detect_device_type, device_pixmap
from translation.language import tr
from pages.page_devices import make_scroll_page, page_header
from interface.tray_popup import BOTTOM_MARGIN, FOOTER_HEIGHT, HEADER_HEIGHT
from interface.widgets import DeviceRow, ElidedLabel, RowDrag

ROW_HEIGHT = 52
ROW_GAP = 6

# Якщо пристроїв більше, список прокручується
MAX_ROWS = 6


class OverviewPageMixin:

    def init_overview(self):

        self.overview_status = ElidedLabel("")
        self.overview_status.setFont(getFont(12))

        header = page_header(
            None, self.overview_status, (self.make_refresh_button(),),
            back=self.make_bluetooth_head()
        )
        self.overview_scroll, layout = make_scroll_page(self.overview, header)
        layout.setSpacing(ROW_GAP)

        self.overview_empty = self.make_empty_row()
        layout.addWidget(self.overview_empty)
        self.overview_off_card = self.make_bluetooth_off_card()
        layout.addWidget(self.overview_off_card)

        self.overview_list = QVBoxLayout()
        self.overview_list.setSpacing(ROW_GAP)
        layout.addLayout(self.overview_list)
        layout.addStretch()

        # Що показано зараз: щоб не перебудовувати однаковий список
        self.overview_state = None

        # Рядок, який саме тягнуть (RowDrag)
        self.overview_drag = None

    def popup_devices(self):

        # Підключені пристрої з останнього опитування, без повторів
        devices = {}

        for device in (self.last_devices or []):

            if device.get("status") != "Connected":
                continue

            key = (
                device.get("address")
                or device.get("id")
                or device.get("name")
            )

            if not key or key in devices:
                continue

            battery = device.get("battery")

            # Тип визначаємо за справжньою назвою, а не за тією, що дав користувач
            kind, type_name = detect_device_type(
                device.get("name") or "", device.get("kind")
            )

            devices[key] = {
                "key": key,
                "name": self.shown_name(key, device),
                "kind": kind,
                "type": type_name,
                "battery": int(battery) if battery is not None else None,
                "forecast": self.forecast_text(key),
                "stale": bool(device.get("stale")),
            }

        # Порядок такий самий, як на сторінці «Пристрої»
        place = self.connected_place()

        return sorted(
            devices.values(),
            key=lambda item: place(item["key"], item["battery"], item["name"])
        )

    def overview_height(self):
        """Висота віконця з оглядом: рівно під список."""

        rows = min(self.overview_list.count(), MAX_ROWS)

        if rows:
            content = rows * (ROW_HEIGHT + ROW_GAP) - ROW_GAP
        else:
            content = (
                self.overview_off_card if self.bluetooth_is_off()
                else self.overview_empty
            ).height()

        # 2 — рамка віконця
        return HEADER_HEIGHT + content + BOTTOM_MARGIN + FOOTER_HEIGHT + 2

    def render_overview(self):

        # Рядок саме тягнуть: список оновимо, коли його відпустять
        if self.overview_drag is not None:
            return

        devices = self.popup_devices()
        theme = self.theme_key()

        off = self.bluetooth_is_off()
        movable = self.manual_order() and len(devices) > 1
        state = (
            devices, theme, off, movable, self.devicePixelRatioF()
        )

        if state == self.overview_state:
            return

        self.overview_state = state

        while self.overview_list.count():
            row = self.overview_list.takeAt(0).widget()
            row.hide()
            row.deleteLater()

        for device in devices:
            row = self.make_overview_row(device, theme)
            row.set_movable(movable)
            self.overview_list.addWidget(row)

        # До першого опитування ще невідомо, чи є пристрої
        self.overview_empty.setVisible(
            not devices and self.last_devices is not None and not off
        )
        self.overview_off_card.setVisible(not devices and off)

        if self.stackedWidget.currentWidget() is self.overview:
            self.fit_to_page()

    def start_overview_drag(self, row):
        self.overview_drag = RowDrag(
            row, self.overview_list, self.overview_scroll,
            self.theme_colors()["secondary"]
        )

    def move_overview_row(self, offset):
        if self.overview_drag is not None:
            self.overview_drag.move(offset)

    def finish_overview_drag(self):

        if self.overview_drag is None:
            return

        drag, self.overview_drag = self.overview_drag, None
        drag.finish()

        self.save_order([
            self.overview_list.itemAt(index).widget().device_key
            for index in range(self.overview_list.count())
        ])

        # Той самий порядок одразу всюди, і цей список теж
        self.redraw_last_devices()

    def make_overview_row(self, device, theme):

        colors = self.theme_colors()
        battery = device["battery"]

        row = DeviceRow(radius=8, strip=3)
        row.device_key = device["key"]
        row.drag_started.connect(lambda: self.start_overview_drag(row))
        row.drag_moved.connect(self.move_overview_row)
        row.drag_finished.connect(self.finish_overview_drag)
        row.setFixedHeight(ROW_HEIGHT)
        row.setToolTip(device["name"])
        row.set_state(battery, theme, stale=device["stale"])

        layout = QHBoxLayout(row)
        # Знизу смужка заряду
        layout.setContentsMargins(12, 0, 14, 3)
        layout.setSpacing(12)

        icon = QLabel()
        icon.setFixedSize(20, 20)
        icon.setPixmap(device_pixmap(
            device["kind"], colors["text"], 20, self.devicePixelRatioF()
        ))
        layout.addWidget(icon)

        name = ElidedLabel(device["name"], colors["text"])
        name.setFont(getFont(14))

        # Під назвою прогноз часу роботи, а поки його немає — тип пристрою
        hint = ElidedLabel(
            device["forecast"] or device["type"], colors["secondary"]
        )
        hint.setFont(getFont(12))

        text = QVBoxLayout()
        text.setSpacing(0)
        text.addStretch()
        text.addWidget(name)
        text.addWidget(hint)
        text.addStretch()
        layout.addLayout(text, 1)

        if battery is None:
            level = QLabel(tr("Немає даних"))
            level.setStyleSheet(
                f"color: {colors['secondary']}; font-size: 12px;"
            )
        else:
            level = QLabel(f"{battery}%")
            level.setStyleSheet(
                f"color: {colors['text']}; font-size: 20px; font-weight: 600;"
            )

        layout.addWidget(level)

        return row

    def show_overview_status(self):

        failed = bool(self.last_error)

        self.overview_status.setText(
            self.update_status_text() or tr("Оновлення пристроїв…")
        )
        self.overview_status.setToolTip(self.last_error)
        self.overview_status.set_color(
            battery_color(0, self.theme_key()) if failed
            else self.theme_colors()["secondary"]
        )
