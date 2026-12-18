
import asyncio

from windows_device_manager import WindowsBluetoothManager


async def main():

    manager = WindowsBluetoothManager()

    devices = await manager.get_devices()

    print("\n=== WINDOWS BLUETOOTH DEVICES ===\n")

    for device in devices:

        print(f'Name:    {device["name"]}')
        print(f'Status:  {device["status"]}')
        print(f'Battery: {device["battery"]}%'
              if device["battery"] is not None
              else 'Battery: Not available')
        print(f'ID:      {device["id"]}')
        print("-" * 50)


if __name__ == "__main__":
    asyncio.run(main())
