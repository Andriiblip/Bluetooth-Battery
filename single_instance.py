# Захист від другого запуску.
#
# Перша копія програми відкриває локальний сервер із фіксованою назвою.
# Друга копія бачить, що назва зайнята, просить першу показати вікно
# і завершується, не створюючи ще одного значка в треї.

import ctypes
import getpass
import hashlib

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

APP_ID = "BluetoothDeviceMonitor"

# Скільки чекати на підключення до першої копії
CONNECT_TIMEOUT_MS = 500

# Скільки чекати підтвердження від першої копії (вона може ще завантажуватись)
ACK_TIMEOUT_MS = 2000


def make_server_name(app_id=APP_ID):
    """Назва сервера з відбитком імені користувача Windows.

    Так різні користувачі одного ПК не заважають один одному.
    """

    try:
        user = getpass.getuser()
    except Exception:
        user = "user"

    digest = hashlib.sha1(user.encode("utf-8")).hexdigest()[:10]

    return f"{app_id}-{digest}"


class SingleInstance(QObject):

    # Друга копія попросила показати вікно
    show_requested = Signal()

    def __init__(self, name=None, parent=None):
        super().__init__(parent)

        self.name = name or make_server_name()

        self.server = QLocalServer(self)
        self.server.newConnection.connect(self._on_new_connection)

    # -------------------------
    # Перша копія
    # -------------------------

    def acquire(self):
        """True, якщо ми перша копія. False, якщо програма вже запущена."""

        # Спроба зайняти назву: сама вона служить перевіркою без гонки
        if self.server.listen(self.name):
            return True

        # Назва зайнята: або копія працює, або лишився старий сокет після збою
        socket = self._connect()

        if socket is not None:
            socket.abort()
            return False

        QLocalServer.removeServer(self.name)

        return self.server.listen(self.name)

    def _on_new_connection(self):

        while self.server.hasPendingConnections():

            socket = self.server.nextPendingConnection()

            socket.readyRead.connect(
                lambda s=socket: self._read(s)
            )
            socket.disconnected.connect(socket.deleteLater)

            # Дані могли прийти до підключення сигналу
            self._read(socket)

    def _read(self, socket):

        data = bytes(socket.readAll())

        if b"show" in data:
            socket.write(b"ok")
            socket.flush()
            self.show_requested.emit()

    # -------------------------
    # Друга копія
    # -------------------------

    def _connect(self):

        socket = QLocalSocket(self)
        socket.connectToServer(self.name)

        if socket.waitForConnected(CONNECT_TIMEOUT_MS):
            return socket

        socket.abort()
        return None

    def notify_running(self):
        """Просить першу копію показати вікно. True, якщо вона відповіла."""

        socket = self._connect()

        if socket is None:
            return False

        # Дозволяємо першій копії вийти на передній план
        try:
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        except Exception:
            pass

        socket.write(b"show")
        socket.flush()
        socket.waitForBytesWritten(CONNECT_TIMEOUT_MS)

        answered = socket.waitForReadyRead(ACK_TIMEOUT_MS)

        socket.abort()

        return answered
