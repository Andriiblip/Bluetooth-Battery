# Bluetooth Battery

**English** | [Українська](README.ua.md)

A Windows app that displays the battery levels of Bluetooth devices and helps you manage them.

![Bluetooth Battery](docs/screenshot-en.png)

## Features

- Battery levels for mice, keyboards, headphones, gamepads, and other devices: in the system tray, on the taskbar (Windows 11), and in a desktop widget
- Low-battery notifications, separate thresholds for each device
- Estimated runtime and charge history with a chart
- Turning Bluetooth on and off, pairing, connecting, and disconnecting devices
- Battery levels of devices connected via a 2.4 GHz dongle (experimental, supported models only)
- Ukrainian and English languages, dark, light, cream, and copper themes

The accuracy of the charge level depends on the device: some devices report only an approximate value, while others do not report it at all.

## How to install

1. Download the `Bluetooth.Battery.zip` archive from the [latest release](https://github.com/Andriiblip/Bluetooth-Battery/releases/latest) page.
2. Unzip it into any writable folder.
3. Run `Bluetooth Battery.exe`.

The app does not have a digital signature, so Windows may display a warning when you run it for the first time. Please download the app only from the releases page of this repository.

## Requirements

- Windows 11 or Windows 10. Windows 10 does not display the battery level on the taskbar, and the app itself has not been thoroughly tested yet.
- A Bluetooth adapter, either external or built-in (for example, in a laptop).

## Privacy

Settings and battery history are stored only on your computer. The app connects to the internet only to check GitHub for updates and download them.

## Report a bug

Create an [issue](https://github.com/Andriiblip/Bluetooth-Battery/issues) and describe what happened, specifying the device model and the versions of Windows and the app.

## License

The program is distributed under the [GNU GPL version 3](LICENSE). The program uses the PySide6 and PySide6-Fluent-Widgets libraries.
