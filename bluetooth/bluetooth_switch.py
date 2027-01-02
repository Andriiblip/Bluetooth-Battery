# Перемикач Bluetooth: рядок угорі сторінки «Пристрої» і шапка огляду.
#
# BluetoothSwitchMixin підмішується в BluetoothMonitor (window.py).

import asyncio
import logging
import time

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    IconWidget,
    PrimaryPushButton,
)
from qfluentwidgets.common.font import getFont
from winrt.windows.devices.radios import (
    Radio,
    RadioAccessStatus,
    RadioKind,
    RadioState,
)

from bluetooth.bt_pairing import is_bluetooth_address
from interface.device_icons import detect_device_type
from translation.language import keep_translated, tr
from pages.page_devices import muted
from pages.page_settings import SettingRow
from core.threads import run_interruptible, start_thread
from interface.widgets import BatteryRow, FocusSwitch, plain

logger = logging.getLogger(__name__)

# Скільки чекати, доки Windows справді змінить стан (секунди)
SWITCH_WAIT_S = 6

# Скільки чекати на відповідь про стан (секунди)
READ_TIMEOUT_S = 20

# Через скільки після перемикання перечитати пристрої (мілісекунди)
REFRESH_DELAY_MS = 1500

OFF_CARD_HEIGHT = 176


async def _bluetooth_radios():

    return [
        radio for radio in await Radio.get_radios_async()
        if radio.kind == RadioKind.BLUETOOTH
    ]


async def read_state():
    """True — увімкнено, False — вимкнено, None — адаптера немає."""

    radios = await _bluetooth_radios()

    if not radios:
        return None

    return any(radio.state == RadioState.ON for radio in radios)


async def switch_state(on):
    """Вмикає або вимикає Bluetooth. Повертає справжній стан після цього."""

    if await Radio.request_access_async() == RadioAccessStatus.ALLOWED:

        for radio in await _bluetooth_radios():
            status = await radio.set_state_async(
                RadioState.ON if on else RadioState.OFF
            )
            if status != RadioAccessStatus.ALLOWED:
                logger.warning("Windows не дала змінити стан Bluetooth: %s", status)

        deadline = time.monotonic() + SWITCH_WAIT_S

        while await read_state() != on and time.monotonic() < deadline:
            await asyncio.sleep(0.2)

    return await read_state()


class RadioThread(QThread):
    """Читає стан Bluetooth (target=None) або змінює його."""

    # Стан після дії; дія не вдалася, якщо він не дорівнює target
    done = Signal(object)

    def __init__(self, target=None):
        super().__init__()
        self.target = target

    def run(self):

        work = (
            lambda: asyncio.wait_for(read_state(), READ_TIMEOUT_S)
        ) if self.target is None else (lambda: switch_state(self.target))

        try:
            state = asyncio.run(run_interruptible(self, work()))
        except asyncio.CancelledError:
            return
        except TimeoutError:
            # Лишається попередній стан
            logger.warning("Windows не відповіла про стан Bluetooth")
            return
        except Exception:
            logger.exception("Не вдалося прочитати або змінити стан Bluetooth")
            state = None if self.target is None else not self.target

        self.done.emit(state)


class BluetoothSwitchMixin:

    def init_bluetooth_switch(self):

        # True / False; None — адаптера немає або стан ще невідомий
        self.bluetooth_on = None

        # Перемикання, що триває зараз
        self.radio_thread = None

        # Читання стану, що триває зараз
        self.state_thread = None

        self.bluetooth_switches = []
        self.bluetooth_off_cards = []

    # -------------------------
    # Елементи сторінок
    # -------------------------

    def make_bluetooth_switch(self):

        switch = FocusSwitch()
        switch.indicator.setAccessibleName("Bluetooth")
        switch.checkedChanged.connect(self.on_bluetooth_switch)
        self.bluetooth_switches.append(switch)

        return switch

    def make_bluetooth_row(self):
        """Рядок угорі сторінки «Пристрої»."""

        self.bluetooth_row = SettingRow(
            FluentIcon.BLUETOOTH, lambda: "Bluetooth", self.bluetooth_hint
        )
        self.bluetooth_row.row.addWidget(self.make_bluetooth_switch())
        self.bluetooth_row.hide()

        return self.bluetooth_row

    def make_bluetooth_head(self):
        """Значок, назва й перемикач у шапці огляду."""

        self.bluetooth_head = QWidget()

        row = QHBoxLayout(self.bluetooth_head)
        row.setContentsMargins(0, 0, 4, 0)
        row.setSpacing(6)

        self.bluetooth_head_icon = IconWidget(FluentIcon.BLUETOOTH)
        self.bluetooth_head_icon.setFixedSize(16, 16)

        title = plain(BodyLabel("Bluetooth"))
        title.setFont(getFont(14, QFont.Weight.DemiBold))

        row.addWidget(self.bluetooth_head_icon)
        row.addWidget(title)
        row.addSpacing(2)
        row.addWidget(self.make_bluetooth_switch())
        self.bluetooth_head.hide()

        return self.bluetooth_head

    def make_bluetooth_off_card(self):
        """Картка замість списку, коли Bluetooth вимкнено."""

        card = BatteryRow(radius=10, strip=0, dashed=True)
        card.setFixedHeight(OFF_CARD_HEIGHT)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(2)

        card.icon = IconWidget(FluentIcon.BLUETOOTH)
        card.icon.setFixedSize(32, 32)

        title = plain(CaptionLabel())
        hint = muted(CaptionLabel(), 13)
        title.setFont(getFont(15, QFont.Weight.DemiBold))
        keep_translated(lambda: title.setText(tr("Bluetooth вимкнено")))
        keep_translated(lambda: hint.setText(
            tr("Пристрої з'являться, коли його ввімкнути")
        ))

        card.button = PrimaryPushButton("")
        keep_translated(lambda: card.button.setText(tr("Увімкнути Bluetooth")))
        card.button.setFixedHeight(32)
        card.button.setCursor(Qt.CursorShape.PointingHandCursor)
        card.button.clicked.connect(lambda: self.request_bluetooth(True))

        center = Qt.AlignmentFlag.AlignHCenter

        layout.addStretch()
        layout.addWidget(card.icon, 0, center)
        layout.addSpacing(6)
        layout.addWidget(title, 0, center)
        layout.addWidget(hint, 0, center)
        layout.addSpacing(8)
        layout.addWidget(card.button, 0, center)
        layout.addStretch()

        card.hide()
        self.bluetooth_off_cards.append(card)

        return card

    def apply_bluetooth_theme(self):

        c = self.theme_colors()
        gray = FluentIcon.BLUETOOTH.icon(color=QColor(c["secondary"]))

        self.bluetooth_row.set_colors(c)
        self.bluetooth_head_icon.setIcon(
            FluentIcon.BLUETOOTH.icon(color=QColor(c["accent"]))
            if self.bluetooth_on else gray
        )

        for switch in self.bluetooth_switches:
            switch.set_colors(c)

        for card in self.bluetooth_off_cards:
            card.set_state(None, self.theme_key())
            card.icon.setIcon(gray)

    # -------------------------
    # Стан
    # -------------------------

    def bluetooth_is_off(self):
        """Чи точно вимкнено: невідомий стан вимкненим не вважаємо."""

        return self.bluetooth_on is False

    def bluetooth_hint(self):

        if self.radio_thread is not None:
            return (
                tr("Вмикаємо…") if self.radio_thread.target
                else tr("Вимикаємо…")
            )

        return tr("Увімкнено") if self.bluetooth_on else tr("Вимкнено")

    def read_bluetooth_state(self):
        """Стан могли змінити й у самій Windows."""

        # Якщо Windows зависне, потоки не накопичуються
        if self.state_thread is not None:
            return

        self.state_thread = RadioThread()
        self.state_thread.done.connect(self.bluetooth_state_read)
        self.state_thread.finished.connect(self.bluetooth_state_finished)
        start_thread(self.state_thread)

    def bluetooth_state_finished(self):
        self.state_thread = None

    def bluetooth_state_read(self, state):

        # Поки триває перемикання, прочитане вже застаріло
        if self.radio_thread is not None or state == self.bluetooth_on:
            return

        self.bluetooth_on = state
        self.show_bluetooth_state()

    def show_bluetooth_state(self):

        busy = self.radio_thread is not None
        known = self.bluetooth_on is not None

        self.bluetooth_row.setVisible(known)
        self.bluetooth_head.setVisible(known)
        self.bluetooth_row.hint_label.setText(self.bluetooth_hint())

        for switch in self.bluetooth_switches:
            switch.setChecked(
                self.radio_thread.target if busy else bool(self.bluetooth_on)
            )
            switch.setEnabled(not busy)

        for card in self.bluetooth_off_cards:
            card.button.setEnabled(not busy)

        self.apply_bluetooth_theme()
        self.update_sections()
        self.render_overview()

    # -------------------------
    # Перемикання
    # -------------------------

    def on_bluetooth_switch(self, on):

        # Перемикач змінила сама програма, а не користувач
        if self.radio_thread is not None or on == bool(self.bluetooth_on):
            return

        self.request_bluetooth(on)

    def request_bluetooth(self, on):

        if self.radio_thread is not None:
            return

        warning = None if on else self.bluetooth_off_warning()

        if warning is None:
            self.switch_bluetooth(on)
            return

        # Поки відповіді немає, Bluetooth ще ввімкнено
        self.show_bluetooth_state()
        self.ask(
            tr("Вимкнути Bluetooth?"), warning,
            tr("Вимкнути"), tr("Скасувати"),
            lambda yes: self.switch_bluetooth(False) if yes else None
        )

    def bluetooth_off_warning(self):
        """Текст питання, якщо разом із Bluetooth зникне миша чи клавіатура."""

        if self.last_devices is None:
            return tr(
                "Миша й клавіатура, підключені через Bluetooth, не "
                "працюватимуть, доки ви не ввімкнете його знову."
            )

        names, kinds = [], set()

        for device in self.last_devices:

            address = str(device.get("address") or "")

            # Донгли працюють і без Bluetooth
            if (
                device.get("status") != "Connected"
                or not is_bluetooth_address(address)
            ):
                continue

            name = self.shown_name(address, device)

            if name not in names:
                names.append(name)

            kinds.add(detect_device_type(
                device.get("name") or "", device.get("kind")
            )[0])

        if {"mouse", "keyboard"} <= kinds:
            effect = tr(
                "Миша й клавіатура не працюватимуть, доки ви не ввімкнете "
                "Bluetooth знову."
            )
        elif "mouse" in kinds:
            effect = tr(
                "Миша не працюватиме, доки ви не ввімкнете Bluetooth знову."
            )
        elif "keyboard" in kinds:
            effect = tr(
                "Клавіатура не працюватиме, доки ви не ввімкнете Bluetooth "
                "знову."
            )
        else:
            return None

        return tr("Відключаться: {names}.", names=", ".join(names)) + " " + effect

    def switch_bluetooth(self, on):

        if self.radio_thread is not None:
            return

        self.radio_thread = RadioThread(on)
        self.radio_thread.done.connect(
            lambda state: self.bluetooth_switched(on, state)
        )
        start_thread(self.radio_thread)
        self.show_bluetooth_state()

    def bluetooth_switched(self, on, state):

        self.radio_thread = None
        self.bluetooth_on = state
        self.show_bluetooth_state()

        if state != on:
            self.show_message(
                tr("Windows не дала змінити стан Bluetooth. "
                   "Спробуйте в Параметрах Windows."),
                error=True, duration=6000
            )

        # Пристрої підключаються не одразу: пробуємо кілька разів, як на старті
        self.fast_poll_attempts = 0
        QTimer.singleShot(REFRESH_DELAY_MS, self.refresh_windows_devices)
