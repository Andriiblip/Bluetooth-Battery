
import sys
from PySide6.QtWidgets import QApplication
from window import BluetoothMonitor

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    window = BluetoothMonitor()

    if "--background" not in sys.argv:
        window.show()

    sys.exit(app.exec())
