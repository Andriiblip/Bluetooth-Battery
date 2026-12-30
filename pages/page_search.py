# Сторінка "Додати пристрій": пошук Bluetooth-пристроїв поблизу, підключення
# й додавання знайденого пристрою до списку.
#
# SearchPageMixin підмішується в BluetoothMonitor (window.py). Увесь стан
# пошуку й підключення зберігається у вікні, а не у віджетах: render_search()
# щоразу будує список із нього заново.

from collections import Counter

from PySide6.QtCore import QPoint, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    FluentIcon,
    IndeterminateProgressBar,
    PrimaryPushButton,
    TransparentToolButton,
)
from qfluentwidgets.common.font import getFont

from interface.app_theme import battery_color
from bluetooth.bt_pairing import (
    NO_ADAPTER,
    NO_ADAPTER_HINT,
    PairingThread,
    is_bluetooth_address,
)
from interface.device_icons import detect_device_type, device_pixmap
from bluetooth.device_manager import BluetoothScanner
from translation.language import keep_translated, tr
from pages.page_devices import (
    SectionToggle,
    address_key,
    make_scroll_page,
    page_header,
)
from core.threads import start_thread
from interface.widgets import BatteryRow, ElidedLabel, make_button, style_disabled

# Сторінка Bluetooth у Параметрах Windows
WINDOWS_BLUETOOTH_URL = "ms-settings:bluetooth"

UNKNOWN_ADDRESS = "Невідома адреса"
UNNAMED_DEVICE = "Без назви"

ROW_HEIGHT = 64
MESSAGE_ROW_HEIGHT = 96
ACTION_WIDTH = 112

# Відступ тексту під рядком: поле + значок + проміжок
TEXT_INDENT = 36

# Скільки показувати «Додано», перш ніж повернутися до списку пристроїв
RETURN_DELAY_MS = 1200


def open_windows_bluetooth():
    """Відкриває Параметри Windows → Bluetooth і пристрої."""
    QDesktopServices.openUrl(QUrl(WINDOWS_BLUETOOTH_URL))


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


def signal_text(rssi):
    """Сила сигналу словами, для підказки рядка."""

    if rssi is None:
        return tr("невідомий")

    word = tr(
        ("слабкий", "середній", "добрий", "сильний")[signal_bars(rssi) - 1]
    )

    return tr("{word} ({rssi} дБм)", word=word, rssi=rssi)


def device_state_text(device):
    """Стан пристрою в Windows для другого рядка."""

    if device.get("connected") is True:
        return tr("Підключено")
    if device.get("paired") is False:
        return tr("Не сполучено")
    if device.get("paired") is True:
        if device.get("connected") is False:
            return tr("Сполучено, не підключено")
        return tr("Сполучено")
    return tr("Стан невідомий")


def pair_action(device):
    """Що зробить «Підключити»: "pair", "reconnect" або None (лише «Додати»)."""

    if not is_bluetooth_address(device_address(device)):
        return None
    if device.get("connected") is True:
        return None
    if device.get("paired") is False:
        return "pair"
    if device.get("paired") is True and device.get("connected") is False:
        return "reconnect"
    return None


def device_address(device):
    return str(device.get("address") or UNKNOWN_ADDRESS)


def group_devices(devices):
    """Ділить знайдені пристрої на групи: (поруч, підключені, без назви)."""

    nearby, connected, unnamed = [], [], []

    for device in devices:
        if device.get("connected") is True:
            connected.append(device)
        elif device.get("name"):
            nearby.append(device)
        else:
            unnamed.append(device)

    return nearby, connected, unnamed


class SignalBars(QWidget):
    """Чотири риски сигналу. Якщо сигнал невідомий, місце лишається порожнім."""

    def __init__(self, bars, color, track, parent=None):
        super().__init__(parent)

        self.bars = bars
        self.color = QColor(color)
        self.track = QColor(track)

        self.setFixedSize(18, 14)

    def paintEvent(self, event):

        if not self.bars:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        for index in range(4):
            height = 5 + index * 3
            painter.setBrush(self.color if index < self.bars else self.track)
            painter.drawRoundedRect(
                index * 5, self.height() - height, 3, height, 1, 1
            )


class CheckMark(QWidget):
    """Галочка. Намальована лінією, бо символ шрифту виходить ступінчастим."""

    def __init__(self, color, parent=None):
        super().__init__(parent)

        self.color = QColor(color)
        self.setFixedSize(18, 18)

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(
            self.color, 2, Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
        ))
        painter.drawPolyline([QPoint(3, 9), QPoint(7, 13), QPoint(14, 6)])


def text_label(text, color, size, bold=False):
    """Підпис, що переносить довгий текст на новий рядок."""

    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"color: {color}; font-size: {size}px;"
        + (" font-weight: 600;" if bold else "")
    )
    return label


class SearchPageMixin:
    """Усе, що стосується сторінки "Додати пристрій"."""

    def init_scanner_page(self):

        # Стан пошуку: чи триває, текст помилки (або порожньо)
        self.scanning = False
        self.scan_error = ""

        # Підключення, що виконується зараз (одне за раз)
        self.pairing_address = None
        self.pairing_name = ""
        self.pairing_pin = ""

        # Остання невдала спроба: (адреса, текст)
        self.pair_error = None

        # None — після цього пошуку групу «Без назви» ще не чіпали
        self.unnamed_expanded = None

        back = TransparentToolButton(FluentIcon.LEFT_ARROW)
        back.setFixedSize(32, 32)
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        keep_translated(lambda: back.setToolTip(tr("Назад")))
        keep_translated(lambda: back.setAccessibleName(tr("Назад")))
        back.clicked.connect(lambda: self.switchTo(self.dashboard))

        self.windows_bt_button = TransparentToolButton(FluentIcon.BLUETOOTH)
        self.windows_bt_button.setFixedSize(32, 32)
        self.windows_bt_button.setCursor(Qt.CursorShape.PointingHandCursor)
        keep_translated(
            lambda: self.windows_bt_button.setToolTip(tr("Параметри Bluetooth у Windows"))
        )
        keep_translated(
            lambda: self.windows_bt_button.setAccessibleName(tr("Параметри Bluetooth у Windows"))
        )
        self.windows_bt_button.clicked.connect(open_windows_bluetooth)

        self.scan_button = make_button()
        keep_translated(lambda: self.scan_button.setText(tr("Шукати")))
        self.scan_button.setFixedHeight(32)
        self.scan_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_button.clicked.connect(self.start_scan)

        self.scanner_scroll, layout = make_scroll_page(
            self.scanner_page,
            page_header(
                lambda: tr("Додати пристрій"),
                buttons=(self.windows_bt_button, self.scan_button),
                back=back
            )
        )

        # Смужка пошуку. Місце під неї є завжди, тож список не стрибає
        progress_place = QWidget()
        progress_place.setFixedHeight(4)
        place_layout = QVBoxLayout(progress_place)
        place_layout.setContentsMargins(0, 0, 0, 0)

        self.scan_progress = IndeterminateProgressBar(start=False)
        self.scan_progress.setFixedHeight(4)
        self.scan_progress.hide()
        place_layout.addWidget(self.scan_progress)

        layout.addWidget(progress_place)

        self.search_list = QVBoxLayout()
        self.search_list.setSpacing(8)
        layout.addLayout(self.search_list)

        layout.addStretch(1)

    # -------------------------
    # Пошук
    # -------------------------

    def open_add_device_page(self):
        """Кнопка «Додати пристрій» на сторінці «Пристрої»."""

        self.switchTo(self.scanner_page)

        # Попередній пошук чи підключення ще триває: показуємо його стан
        if self.scanning or self.pairing_address is not None:
            self.render_search()
        else:
            self.start_scan()

    def start_scan(self):

        # Не запускаємо пошук, поки триває попередній або підключення
        if self.scanning or self.pairing_address is not None:
            return

        self.scanning = True
        self.scan_error = ""
        self.pair_error = None
        self.last_scan_devices = None
        self.unnamed_expanded = None
        self.render_search()

        self.scanner = BluetoothScanner()
        self.scanner.devices_found.connect(self.scan_devices_found)
        self.scanner.scan_error.connect(self.show_scan_error)
        self.scanner.scan_finished.connect(self.scan_finished)

        start_thread(self.scanner)

    def scan_devices_found(self, devices):
        # Показує їх scan_finished, що приходить одразу після цього
        self.last_scan_devices = devices

        self.remember_kinds({
            address_key(device["address"]): device for device in devices
        })

    def show_scan_error(self, error):
        self.scan_error = str(error) or tr("Невідома помилка")

    def scan_finished(self):

        self.scanner = None
        self.scanning = False
        self.render_search()

        # Під час пошуку заряд чи стан пристроїв міг змінитися
        self.refresh_windows_devices()

    # -------------------------
    # Список програми
    # -------------------------

    def saved_addresses(self):
        return {
            str(device["address"]).upper()
            for device in self.saved_device_list()
        }

    def add_device(self, name, address):

        if address == UNKNOWN_ADDRESS:
            return

        found = next((
            device for device in self.last_scan_devices or []
            if address_key(device["address"]) == address_key(address)
        ), {"name": name})

        self.save_known_device(address, found.get("name"), found.get("kind"))

        # Кнопка «Додати» стає позначкою «Додано»
        self.render_search()

        # Доданий пристрій одразу з'являється на сторінці «Пристрої»
        self.redraw_last_devices()

    # -------------------------
    # Побудова сторінки
    # -------------------------

    def render_search(self):
        """Будує вміст сторінки з поточного стану пошуку й підключення."""

        colors = self.theme_colors()
        devices = self.last_scan_devices or []
        busy = self.scanning or self.pairing_address is not None

        self.scan_button.setEnabled(not busy)
        style_disabled(self.scan_button, colors)

        self.scan_progress.setVisible(self.scanning)
        if self.scanning:
            self.scan_progress.start()
        else:
            self.scan_progress.stop()

        # Після перебудови повертаємо прокручування й фокус клавіатури
        scroll_bar = self.scanner_scroll.verticalScrollBar()
        scroll_value = scroll_bar.value()
        focused = self.focusWidget()
        focus_key = focused.property("focusKey") if focused else None

        self.clear_search_list()

        if self.scanning:
            self.search_list.addWidget(self.make_message_row(
                tr("Шукаємо пристрої поруч"),
                tr("Увімкніть на пристрої режим сполучення. "
                "Це триває близько 10 секунд.")
            ))

        elif self.scan_error:
            no_adapter = self.scan_error == NO_ADAPTER

            row = self.make_message_row(
                tr(NO_ADAPTER) if no_adapter
                else tr("Не вдалося виконати пошук"),
                tr(NO_ADAPTER_HINT) if no_adapter
                else tr("Перевірте, чи ввімкнено Bluetooth"),
                button=True, error=True
            )

            # Технічні подробиці: у підказці й журналі
            if not no_adapter:
                row.setToolTip(self.scan_error)

            self.search_list.addWidget(row)

        elif devices:
            self.render_found_devices(devices)

        elif self.last_scan_devices is not None:
            self.search_list.addWidget(self.make_message_row(
                tr("Пристроїв не знайдено"),
                tr("Увімкніть на пристрої режим сполучення"),
                button=True
            ))

        if focus_key:
            for widget in self.scanner_page.findChildren(QWidget):
                if widget.property("focusKey") == focus_key and widget.isEnabled():
                    widget.setFocus()
                    break

        # Висота сторінки оновиться лише після перерахунку розкладки
        QTimer.singleShot(0, lambda: scroll_bar.setValue(scroll_value))

    def clear_search_list(self):

        while self.search_list.count():
            widget = self.search_list.takeAt(0).widget()

            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def render_found_devices(self, devices):

        colors = self.theme_colors()
        saved = self.saved_addresses()
        nearby, connected, unnamed = group_devices(devices)

        # Однакові назви розрізняємо за адресою
        names = Counter(device.get("name") for device in devices)

        def add_rows(group):
            for device in group:
                name = device.get("name")
                self.search_list.addWidget(self.make_found_row(
                    device, saved,
                    show_address=not name or names[name] > 1
                ))

        for title, group in (
            (tr("Поруч"), nearby), (tr("Уже підключені"), connected)
        ):
            if group:
                label = text_label(
                    f"{title} ({len(group)})", colors["secondary"], 13, bold=True
                )
                label.setContentsMargins(0, 6, 0, 0)
                self.search_list.addWidget(label)
                add_rows(group)

        if unnamed:

            # Поруч часто багато чужих безіменних пристроїв: спершу згорнуті
            expanded = self.unnamed_expanded
            if expanded is None:
                expanded = not nearby and not connected

            toggle = SectionToggle()
            toggle.setText(f"{tr(UNNAMED_DEVICE)} ({len(unnamed)})")
            toggle.setChecked(expanded)
            toggle.set_color(colors["secondary"])
            toggle.setProperty("focusKey", "unnamed")
            toggle.clicked.connect(self.toggle_unnamed)
            self.search_list.addWidget(toggle)

            if expanded:
                add_rows(unnamed)

        self.search_list.addWidget(text_label(
            tr("Немає потрібного пристрою? Увімкніть на ньому режим сполучення "
            "й натисніть «Шукати»."),
            colors["text"], 12
        ))

    def toggle_unnamed(self, expanded):
        self.unnamed_expanded = expanded
        self.render_search()

    def make_message_row(self, title, hint, button=False, error=False):
        """Високий рядок замість списку: пошук, порожньо або помилка."""

        colors = self.theme_colors()

        if error:
            row = QFrame()
            row.setObjectName("errorBand")
        else:
            row = BatteryRow(radius=10, strip=0, dashed=True)
            row.set_state(None, self.theme_key())

        row.setMinimumHeight(MESSAGE_ROW_HEIGHT)

        layout = QVBoxLayout(row)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(2)
        layout.addStretch()

        for label in (
            text_label(title, colors["text"], 15, bold=True),
            text_label(hint, colors["text" if error else "secondary"], 13),
        ):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(label)

        if button:
            settings = make_button(tr("Параметри Bluetooth"))
            settings.setFixedHeight(32)
            settings.setCursor(Qt.CursorShape.PointingHandCursor)
            settings.clicked.connect(open_windows_bluetooth)
            layout.addSpacing(8)
            layout.addWidget(settings, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch()

        return row

    def make_found_row(self, device, saved, show_address):
        """Рядок знайденого пристрою."""

        colors = self.theme_colors()

        name = device.get("name") or tr(UNNAMED_DEVICE)
        address = device_address(device)
        rssi = device.get("rssi")
        action = pair_action(device)
        in_list = address.upper() in saved
        pairing = (
            self.pairing_address is not None
            and self.pairing_address.upper() == address.upper()
        )

        # Без заливки, щоб рядок не сплутати із зарядом
        row = BatteryRow(radius=10, strip=0)
        row.set_state(None, self.theme_key())
        row.setMinimumHeight(ROW_HEIGHT)
        row.setToolTip(
            tr("{name}\nАдреса: {address}\nСигнал: {signal}", 
               name=name, address=tr(address), signal=signal_text(rssi))
        )

        outer = QVBoxLayout(row)
        outer.setContentsMargins(12, 0, 10, 0)
        outer.setSpacing(0)

        main = QWidget()
        main.setFixedHeight(ROW_HEIGHT)
        outer.addWidget(main)

        layout = QHBoxLayout(main)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        icon = QLabel()
        icon.setFixedSize(24, 24)
        icon.setPixmap(device_pixmap(
            detect_device_type(name, device.get("kind"))[0],
            colors["text"], 24,
            self.devicePixelRatioF()
        ))
        layout.addWidget(icon)

        named = bool(device.get("name"))
        name_label = ElidedLabel(name, colors["text" if named else "secondary"])
        name_label.setFont(getFont(
            15, QFont.Weight.DemiBold if named else QFont.Weight.Normal
        ))

        if pairing:
            hint = tr("Підключення… Підтвердьте на пристрої, якщо попросить")
        else:
            hint = device_state_text(device)
            if in_list and action is not None:
                # Довший стан не лишив би місця для «у списку»
                if action == "reconnect":
                    hint = tr("Не підключено")
                hint += tr(" · у списку")
            # Адреса розрізняє однакові назви: обрізатися може лише решта
            if show_address:
                hint = f"{address} · {hint}"

        hint_label = ElidedLabel(hint, colors["secondary"])
        hint_label.setFont(getFont(12))

        text = QVBoxLayout()
        text.setSpacing(1)
        text.addStretch()
        text.addWidget(name_label)
        text.addWidget(hint_label)
        text.addStretch()
        layout.addLayout(text, 1)

        # Під час підключення весь рядок займає підказка
        if not pairing:
            layout.addWidget(SignalBars(
                signal_bars(rssi), colors["secondary"], colors["border"]
            ))

        if pairing:
            pass

        elif action is None and in_list:
            done = QWidget()
            done.setFixedSize(ACTION_WIDTH, 32)

            done_label = QLabel(tr("Додано"))
            done_label.setStyleSheet(
                f"color: {colors['secondary']}; font-size: 13px;"
            )

            done_layout = QHBoxLayout(done)
            done_layout.setContentsMargins(0, 0, 0, 0)
            done_layout.setSpacing(3)
            done_layout.addStretch()
            done_layout.addWidget(CheckMark(colors["connected"]))
            done_layout.addWidget(done_label)
            done_layout.addStretch()
            layout.addWidget(done)

        else:
            text_on_button = tr("Додати") if action is None else tr("Підключити")
            button = (make_button if action is None else PrimaryPushButton)(
                text_on_button
            )
            button.setFixedSize(ACTION_WIDTH, 32)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(f"{text_on_button} {name}")
            button.setProperty("focusKey", address)
            button.setEnabled(
                self.pairing_address is None and address != UNKNOWN_ADDRESS
            )
            style_disabled(button, colors)

            if action is None:
                button.clicked.connect(
                    lambda _=False: self.add_device(name, address)
                )
            else:
                button.clicked.connect(
                    lambda _=False: self.pair_from_search(
                        name, address, device.get("device_id"), action
                    )
                )
            layout.addWidget(button)

        if pairing and self.pairing_pin:
            outer.addWidget(self.make_pin_block())

        elif (
            self.pair_error is not None
            and self.pair_error[0].upper() == address.upper()
        ):
            error = text_label(
                self.pair_error[1], battery_color(0, self.theme_key()), 13
            )
            error.setContentsMargins(TEXT_INDENT, 0, 8, 14)
            outer.addWidget(error)

        return row

    def make_pin_block(self):

        colors = self.theme_colors()

        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(TEXT_INDENT, 0, 0, 12)
        layout.setSpacing(2)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background-color: {colors['border']};")
        layout.addWidget(line)
        layout.addSpacing(6)

        layout.addWidget(text_label(
            tr("PIN-код: {pin}", pin=self.pairing_pin), colors["text"], 20, bold=True
        ))
        layout.addWidget(text_label(
            tr("Введіть або підтвердьте його на пристрої"), colors["text"], 13
        ))

        return block

    # -------------------------
    # Підключення
    # -------------------------

    def pair_from_search(self, name, address, device_id=None, action="pair"):
        """«Підключити»: сполучає новий пристрій з Windows або підключає вже сполучений."""

        if self.pairing_address is not None:
            return

        self.pairing_address = address
        self.pairing_name = name
        self.pairing_pin = ""
        self.pair_error = None
        self.render_search()

        # Сигнали приходять із потоків Windows. Під'єднуємо саме методи вікна,
        # а не lambda: тоді Qt виконує їх у головному потоці
        thread = PairingThread(action, address, device_id)
        thread.pin_shown.connect(self.show_pairing_pin)
        thread.pin_requested.connect(self.ask_pairing_pin)
        thread.done.connect(self.pair_finished)
        thread.old_removed.connect(self.old_pairing_removed)

        start_thread(thread)

    def show_pairing_pin(self, pin):
        self.pairing_pin = str(pin)
        self.render_search()

    def ask_pairing_pin(self, reply):
        self.ask_pin(self.pairing_name, reply)

    def pair_finished(self, ok, message):

        self.close_pin_page()

        name, address = self.pairing_name, self.pairing_address

        self.pairing_address = None
        self.pairing_pin = ""

        if not ok:
            self.pair_error = (address, message)
            self.render_search()

            # Помилку видно лише на цій сторінці: деінде показуємо повідомлення
            if (
                not self.isVisible()
                or self.stackedWidget.currentWidget() is not self.scanner_page
            ):
                self.show_result(name, message, False)
            return

        # Позначаємо пристрій як сполучений і додаємо до списку
        for device in self.last_scan_devices or []:
            if device_address(device).upper() == address.upper():
                device["paired"] = True
                if message in (
                    tr("Пристрій підключено."), tr("Пристрій уже підключено.")
                ):
                    device["connected"] = True

        self.add_device(name, address)

        # Пристрій підключається кілька секунд: тоді оновлюємо список
        QTimer.singleShot(3000, self.refresh_windows_devices)
        QTimer.singleShot(RETURN_DELAY_MS, self.return_after_pairing)

        self.show_result(name, tr("{message} Додано до списку.", message=message), True)

    def return_after_pairing(self):
        """Показує додані пристрої, якщо користувач не почав щось інше."""

        if (
            self.stackedWidget.currentWidget() is self.scanner_page
            and self.pairing_address is None
            and not self.scanning
        ):
            # Результат підключення ще мають встигнути прочитати
            self.switchTo(self.dashboard, keep_message=True)
