# Bluetooth Battery

**English** | [Українська](README.ua.md)

A Windows app that displays the battery levels of Bluetooth devices and helps you manage them.

### [⬇ Download for Windows](https://github.com/Andriiblip/Bluetooth-Battery/releases/latest)

Free · Windows 11 and 10 · open source

![Battery levels on the taskbar and in the system tray](docs/taskbar-en.png)

## Features

- Battery levels for mice, keyboards, headphones, gamepads, and other devices: in the system tray, on the taskbar (Windows 11), and in a desktop widget
- Low-battery notifications, separate thresholds for each device
- Estimated runtime and charge history with a chart
- Turning Bluetooth on and off, pairing, connecting, and disconnecting devices
- Battery levels of devices connected via a 2.4 GHz dongle (experimental, [some models only](#questions-and-answers))
- Ukrainian and English languages, dark, light, cream, and copper themes

![App windows and the desktop widget](docs/screenshot-en.png)

The accuracy of the charge level depends on the device: some devices report only an approximate value, while others do not report it at all.

## How to install

1. Download the `Bluetooth.Battery.zip` archive from the [latest release](https://github.com/Andriiblip/Bluetooth-Battery/releases/latest) page.
2. Unzip it into any writable folder.
3. Run `Bluetooth Battery.exe`.

**Does Windows show a warning?** The app does not have a digital signature, so the "Windows protected your PC" window may appear when you run it for the first time. If you downloaded the app from the releases page of this repository, click "More info" and then "Run anyway". Do not download the app from other sites.

### Updating and uninstalling

The app automatically checks for a new version and can install it.

To uninstall the app, turn off "Start with Windows" in the settings, close the app, and delete its folder. The battery history and error log are stored separately in `%LOCALAPPDATA%\Bluetooth Battery`, which you can also delete. The app's settings are stored in the Windows registry, under `HKEY_CURRENT_USER\Software\BluetoothDeviceMonitor`, which you can also delete.

## Requirements

- Windows 11 or Windows 10. Windows 10 does not display the battery level on the taskbar, and the app itself has not been thoroughly tested yet.
- A Bluetooth adapter, either external or built-in (for example, in a laptop).

## Questions and answers

**The device is on the list, but without a percentage. Why?**\
Most likely, the device does not report its battery level, or it does so in a way the app does not recognize yet. Please create an [issue](https://github.com/Andriiblip/Bluetooth-Battery/issues) and specify the exact model.

**The device is not on the list. What should I do?**\
Check whether it is paired with Windows. If not, add it in the app: "Devices" → "Add".

If the device works via a 2.4 GHz dongle, you don't need to pair it: the app most likely does not recognize this model yet. Create an [issue](https://github.com/Andriiblip/Bluetooth-Battery/issues) and specify its exact name.

**Does the app work with a 2.4 GHz dongle?**\
Partially. Only the Proove Superfight and Proove Taipan mice have been tested on real hardware. Support for other models is based on protocol descriptions from open-source projects, so it may not work.

## Privacy

Settings and battery history are stored only on your computer. The app connects to the internet only to check GitHub for updates and download them.

## Report a bug

Create an [issue](https://github.com/Andriiblip/Bluetooth-Battery/issues) and describe what happened, specifying the device model and the versions of Windows and the app.

## Running from source

Python 3.14 is required.

```
git clone https://github.com/Andriiblip/Bluetooth-Battery
cd Bluetooth-Battery
python -m pip install -r requirements.txt
python main.py
```

## How it was made

The code was written by ChatGPT and Claude Code. The ideas and testing are the author's.

Dongle support is based on protocol descriptions from these open-source projects, thanks to their authors: [aj179-linux](https://github.com/Rockeyxx/aj179-linux), [cheddar](https://github.com/Wachitugo/cheddar), [battery-hub](https://github.com/battery-hub/battery-hub), [Solaar](https://github.com/pwr-Solaar/Solaar), [openrazer](https://github.com/openrazer/openrazer), [rivalcfg](https://github.com/flozz/rivalcfg), [g-helper](https://github.com/seerge/g-helper), [BatteryTray](https://github.com/qu1ncky/BatteryTray), [vxe-ctl](https://github.com/Konzumik/vxe-ctl), [mxw](https://github.com/korkje/mxw), [HeadsetControl](https://github.com/Sapd/HeadsetControl).

## License

The program is distributed under the [GNU GPL version 3](LICENSE). The program uses the PySide6 and PySide6-Fluent-Widgets libraries.
