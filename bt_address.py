# Bluetooth-адреса у вигляді AA:BB:CC:DD:EE:FF.

import re


def address_to_int(address):
    """«AA:BB:CC:DD:EE:FF» → число. ValueError, якщо це не адреса."""

    digits = re.sub(r"[^0-9A-Fa-f]", "", str(address or ""))

    if len(digits) != 12:
        raise ValueError(f"Некоректна Bluetooth-адреса: {address}")

    return int(digits, 16)


def is_bluetooth_address(address):

    try:
        address_to_int(address)
        return True
    except ValueError:
        return False
