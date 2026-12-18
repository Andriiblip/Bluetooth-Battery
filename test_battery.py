
import asyncio
import uuid

from winrt.windows.devices.bluetooth import (
    BluetoothLEDevice,
    BluetoothCacheMode,
)
from winrt.windows.devices.bluetooth.genericattributeprofile import (
    GattCommunicationStatus,
)
from winrt.windows.storage.streams import DataReader


DEVICE_ID = (
    "BluetoothLE#BluetoothLEbc:fc:e7:21:95:d0-"
    "d1:01:77:3b:49:ad"
)

BATTERY_SERVICE = uuid.UUID(
    "0000180f-0000-1000-8000-00805f9b34fb"
)

BATTERY_LEVEL = uuid.UUID(
    "00002a19-0000-1000-8000-00805f9b34fb"
)


async def read_battery():

    device = await BluetoothLEDevice.from_id_async(
        DEVICE_ID
    )

    if device is None:
        print("Could not open Bluetooth device.")
        return

    try:
        print(f"Device: {device.name}")
        print("Searching for battery service...")

        services_result = await device.get_gatt_services_async(
            BluetoothCacheMode.UNCACHED
        )

        if services_result.status != GattCommunicationStatus.SUCCESS:
            print("Could not read GATT services.")
            return

        battery_service = None

        for service in services_result.services:
            if service.uuid == BATTERY_SERVICE:
                battery_service = service
                break

        if battery_service is None:
            print("Battery service (0x180F) not found.")
            return

        print("Battery service found!")

        characteristics_result = (
            await battery_service.get_characteristics_for_uuid_async(
                BATTERY_LEVEL,
                BluetoothCacheMode.UNCACHED
            )
        )

        if characteristics_result.status != GattCommunicationStatus.SUCCESS:
            print("Could not read battery characteristic.")
            return

        characteristics = characteristics_result.characteristics

        if not characteristics:
            print("Battery Level characteristic not found.")
            return

        characteristic = characteristics[0]

        value_result = await characteristic.read_value_async(
            BluetoothCacheMode.UNCACHED
        )

        if value_result.status != GattCommunicationStatus.SUCCESS:
            print("Could not read battery value.")
            return

        reader = DataReader.from_buffer(value_result.value)
        battery = reader.read_byte()

        print(f"Battery level: {battery}%")

    finally:
        device.close()


if __name__ == "__main__":
    asyncio.run(read_battery())
