# Захист від другого запуску.
#
# Перша копія програми займає системний замок (mutex) і відкриває локальний
# сервер. Друга бачить, що замок зайнято, через сервер просить першу показати
# вікно і завершується, не створюючи ще одного значка в треї.
#
# Самого сервера замало: Windows дозволяє двом копіям відкрити сервер
# з однаковою назвою.

import ctypes
import getpass
import hashlib
import time
from ctypes import wintypes

from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

APP_ID = "BluetoothDeviceMonitor"

# Скільки чекати на підключення до першої копії
CONNECT_TIMEOUT_MS = 500

# Скільки чекати підтвердження від першої копії (вона може ще завантажуватись)
ACK_TIMEOUT_MS = 2000

# Скільки чекати на копію, яка саме закривається: трохи довше, ніж вона
# чекає на свої потоки (threads.STOP_TIMEOUT_S)
CLOSING_TIMEOUT_S = 17

# Як часто перевіряти, чи звільнився замок
LOCK_CHECK_MS = 200

# Відповіді Windows: замок наш (друга — попередній власник аварійно завершився)
WAIT_OBJECT_0 = 0x00
WAIT_ABANDONED = 0x80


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


class SystemLock:
    """Замок Windows. Зникає сам, щойно процес завершиться, навіть аварійно."""

    def __init__(self, name):

        self.kernel32 = ctypes.WinDLL("kernel32")
        self.kernel32.CreateMutexW.argtypes = [
            wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR
        ]
        self.kernel32.CreateMutexW.restype = wintypes.HANDLE
        self.kernel32.WaitForSingleObject.argtypes = [
            wintypes.HANDLE, wintypes.DWORD
        ]
        self.kernel32.WaitForSingleObject.restype = wintypes.DWORD
        self.kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]

        # None, якщо Windows не дала створити замок
        self.handle = self.kernel32.CreateMutexW(None, False, f"Local\\{name}")

    def take(self, timeout_ms):
        """True, якщо замок тепер наш."""

        return self.kernel32.WaitForSingleObject(self.handle, timeout_ms) in (
            WAIT_OBJECT_0, WAIT_ABANDONED
        )

    def release(self):
        self.kernel32.ReleaseMutex(self.handle)


class SingleInstance(QObject):

    # Друга копія попросила показати вікно
    show_requested = Signal()

    def __init__(self, name=None, parent=None):
        super().__init__(parent)

        self.name = name or make_server_name()

        self.lock = SystemLock(self.name)

        self.server = QLocalServer(self)
        self.server.newConnection.connect(self._on_new_connection)

    # -------------------------
    # Перша копія
    # -------------------------

    def acquire(self):
        """True, якщо ми перша копія. False, якщо програма вже запущена."""

        if self.lock.handle and not self._take_lock():
            return False

        # Замок вільний, але може працювати стара версія, яка його не займає
        if self._is_answering():

            if self.lock.handle:
                self.lock.release()

            return False

        # Під час виходу програма ще кілька секунд чекає на потоки. Сервер
        # закриваємо раніше, щоб новий запуск не прийняв її за робочу
        QCoreApplication.instance().aboutToQuit.connect(self.server.close)

        # Навіть якщо сервер не відкрився, ми перша копія: замок наш
        self.server.listen(self.name)

        return True

    def _take_lock(self):
        """Займає замок. False, якщо інша копія вже працює."""

        deadline = time.monotonic() + CLOSING_TIMEOUT_S

        while time.monotonic() < deadline:

            if self.lock.take(LOCK_CHECK_MS):
                return True

            # Відповідає — працює. Не відповідає — закривається: чекаємо
            if self._is_answering():
                return False

        return False

    def _is_answering(self):

        socket = self._connect()

        if socket is None:
            return False

        socket.abort()
        return True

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
