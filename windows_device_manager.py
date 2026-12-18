
import asyncio
import uuid

from winrt.windows.devices.bluetooth import (
    BluetoothLEDevice,
    BluetoothDevice,
    BluetoothConnectionStatus,
    BluetoothCacheMode,
)

from winrt.windows.devices.enumeration import DeviceInformation

from winrt.windows.devices.bluetooth.genericattributeprofile import (
    GattCommunicationStatus,
)

from winrt.windows.storage.streams import DataReader


BATTERY_SERVICE_UUID = uuid.UUID(
    "0000180f-0000-1000-8000-00805f9b34fb"
)

BATTERY_LEVEL_UUID = uuid.UUID(
    "00002a19-0000-1000-8000-00805f9b34fb"
)


def format_bluetooth_address(address):

    return ":".join(
        f"{(address >> shift) & 0xFF:02X}"
        for shift in (40, 32, 24, 16, 8, 0)
    )


class WindowsBluetoothManager:

    # =====================================
    # BLE: отримання заряду акумулятора
    # =====================================

    async def get_battery_level(self, device_id):
    

        device = None

        try:
            print("TRY BATTERY:", device_id)
            device = await BluetoothLEDevice.from_id_async(
                device_id
            )
            print(
                "BLE DEVICE OPENED:",
                device_id,
                device is not None
)
            if device is None:
                return None
            print("BLE DEVICE IS NONE:", device_id)

            services_result = await device.get_gatt_services_async(
                BluetoothCacheMode.UNCACHED
            )
            print(
                "GATT STATUS:",
                services_result.status
            )

            print(
                "GATT SERVICES:",
                [str(service.uuid) for service in services_result.services]
            )

            if (
                services_result.status
                != GattCommunicationStatus.SUCCESS
            ):
                return None

            for service in services_result.services:

                if service.uuid != BATTERY_SERVICE_UUID:
                    continue

                characteristics_result = (
                    await service.get_characteristics_for_uuid_async(
                        BATTERY_LEVEL_UUID,
                        BluetoothCacheMode.UNCACHED
                    )
                )

                if (
                    characteristics_result.status
                    != GattCommunicationStatus.SUCCESS
                ):
                    return None

                for characteristic in characteristics_result.characteristics:

                    value_result = await characteristic.read_value_async(
                        BluetoothCacheMode.UNCACHED
                    )

                    if (
                        value_result.status
                        != GattCommunicationStatus.SUCCESS
                    ):
                        return None

                    reader = DataReader.from_buffer(
                        value_result.value
                    )

                    return reader.read_byte()

            return None

        except Exception as error:
            print(
        "BATTERY ERROR:",
        device_id,
        repr(error)
    )
            return None

        finally:
            if device is not None:
                device.close()

    # =====================================
    # BLE: пошук пристроїв
    # =====================================

    async def get_devices(self):

        devices = []

        selector = BluetoothLEDevice.get_device_selector()

        device_infos = await DeviceInformation.find_all_async_aqs_filter(
            selector
        )

        for info in device_infos:

            device = None

            try:
                device = await BluetoothLEDevice.from_id_async(
                    info.id
                )

    
                if device is None:
                    continue

                if (
                    device.connection_status
                    != BluetoothConnectionStatus.CONNECTED
                ):
                    continue

                device_name = device.name or info.name

                device_address = format_bluetooth_address(
                    device.bluetooth_address
                )

                print(
                    "BLE DEVICE:",
                    device_name,
                    device_address
                )

                battery = None

                if device_name in (
                    "PG Superfight",
                    "PG Taipan"
                ):
                    battery = await self.get_battery_level(
                        info.id
                    )

                devices.append({
                    "name": device_name,
                    "id": info.id,
                    "address": device_address,
                    "status": "Connected",
                    "battery": battery,
                    "connection_type": "Bluetooth LE",
                    "rssi": None
                })

            except Exception as error:
                print(f"BLE device error: {error}")

            finally:
                if device is not None:
                    device.close()

        return devices

    # =====================================
    # Classic Bluetooth: пошук пристроїв
    # =====================================

    async def get_classic_devices(self):

        devices = []

        selector = BluetoothDevice.get_device_selector()

        device_infos = await DeviceInformation.find_all_async_aqs_filter(
            selector
        )

        print(
            "CLASSIC DEVICES FOUND:",
            len(device_infos)
        )

        for info in device_infos:

            print("DEVICE:", info.name)

            try:
                print("PROPERTIES:", dict(info.properties))
            except Exception as error:
                print("PROPERTIES ERROR:", error)

            device = None

            try:
                device = await BluetoothDevice.from_id_async(
                    info.id
                )

                if device is None:
                    continue

                print("DEVICE NAME:", device.name)
                print("CONNECTION STATUS:", device.connection_status)

                if (
                    device.connection_status
                    != BluetoothConnectionStatus.CONNECTED
                ):
                    continue

                device_name = device.name or info.name

                device_address = format_bluetooth_address(
                    device.bluetooth_address
                )

                # Спочатку пробуємо отримати заряд
                # зі стандартних властивостей Windows

                battery = info.properties.get(
                    "System.Devices.BatteryLife"
                )
                print("CLASSIC ID:", info.id)

                ble_device_id = info.id.replace(
                    "Bluetooth#Bluetooth",
                    "BluetoothLE#BluetoothLE",
                    1
                )

                print("CONVERTED BLE ID:", ble_device_id)

                battery = await self.get_battery_level(
                    ble_device_id
)

                print("MAJOR IV BATTERY TEST:", battery)

                if battery is not None:

                    try:
                        battery = int(battery)

                        if not 0 <= battery <= 100:
                            battery = None

                    except (ValueError, TypeError):
                        battery = None

                if battery is None:

                    print(
                    "CLASSIC DEVICE:",
                    device_name,
                    device_address
                )

                print(
                    "BATTERY PROPERTY:",
                    device_name,
                    battery
                )

                devices.append({
                    "name": device_name,
                    "id": info.id,
                    "address": device_address,
                    "status": "Connected",
                    "battery": battery,
                    "connection_type": "Classic Bluetooth",
                    "rssi": None
                })

            except Exception as error:
                print(
                    "Classic Bluetooth error:",
                    error
                )

            finally:
                if device is not None:
                    device.close()

        return devices

    # =====================================
    # AEP: додатковий пошук пристроїв
    # =====================================

    async def get_aep_devices(self):

        devices = []

        selector = (
            'System.Devices.Aep.ProtocolId:='
            '"{e0cbf06c-cd8b-4647-bb8a-263b43f0f974}" '
            'AND System.Devices.Aep.IsConnected:='
            'System.StructuredQueryType.Boolean#True'
        )

        properties = [
            "System.Devices.Aep.DeviceAddress",
            "System.Devices.Aep.IsConnected"
        ]

        try:
            device_infos = (
                await DeviceInformation.find_all_async_aqs_filter(
                    selector
                )
            )

            for info in device_infos:

                address = info.properties.get(
                    "System.Devices.Aep.DeviceAddress"
                )

                print(
                    "AEP DEVICE:",
                    info.name,
                    address
                )

                devices.append({
                    "name": info.name or "Невідомий пристрій",
                    "id": info.id,
                    "address": address or info.id,
                    "status": "Connected",
                    "battery": None,
                    "connection_type": "Bluetooth",
                    "rssi": None
                })

        except Exception as error:
            print(
                "AEP device error:",
                error
            )

        return devices


# =====================================
# Загальна функція отримання пристроїв
# =====================================

def get_bluetooth_devices():

    print("NEW get_bluetooth_devices() CALLED")

    async def collect_devices():

        manager = WindowsBluetoothManager()

        ble_devices = await manager.get_devices()
        classic_devices = await manager.get_classic_devices()
        aep_devices = await manager.get_aep_devices()

        print("BLE DEVICES:", ble_devices)
        print("CLASSIC DEVICES:", classic_devices)
        print("AEP DEVICES:", aep_devices)

        all_devices = {}

        for device in (
            ble_devices
            + classic_devices
            + aep_devices
        ):

            key = (
                device.get("address")
                or device.get("id")
                or device.get("name")
            )

            if key and key not in all_devices:
                all_devices[key] = device

        result = list(all_devices.values())

        print("FINAL DEVICES:", result)

        return result

    return asyncio.run(collect_devices())


def get_classic_bluetooth_devices():

    manager = WindowsBluetoothManager()

    return asyncio.run(
        manager.get_classic_devices()
    )
