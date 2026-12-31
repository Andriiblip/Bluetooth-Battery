# Перевірка оновлень: порівнює версію програми з останнім випуском (Release)
# на GitHub.
#
# Запити виконує Qt у циклі подій, тож вікно не зависає. Розпаковує архів
# окремий потік, а файли програми замінює update_install.py.

import hashlib
import json
import logging
import os
import re

from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Signal
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)

from updates import update_install
from translation.language import tr
from core.threads import start_thread
from updates.update_install import UpdateError

logger = logging.getLogger(__name__)

# Версія програми. Перед новим випуском збільшити тут і створити на GitHub
# Release з таким самим тегом, наприклад v1.1.0, і zip-архівом програми
APP_VERSION = "1.7.3"

GITHUB_REPO = "Andriiblip/Bluetooth-Battery"
LATEST_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASE_PAGE = f"https://github.com/{GITHUB_REPO}/releases/latest"

# Архів беремо лише з випусків цього репозиторію
DOWNLOAD_PREFIX = f"https://github.com/{GITHUB_REPO}/releases/download/"

TIMEOUT_MS = 10_000

# Коли перевіряти у фоні (мс): після запуску, далі раз на добу,
# а після невдачі (наприклад, немає інтернету) — за годину
FIRST_CHECK_MS = 15_000
NEXT_CHECK_MS = 24 * 60 * 60 * 1000
RETRY_CHECK_MS = 60 * 60 * 1000


def parse_version(text):
    """«v1.2.0» -> (1, 2). None, якщо це не номер версії."""

    match = re.fullmatch(r"[vV]?(\d+(?:\.\d+)*)", str(text).strip())

    if not match:
        return None

    numbers = [int(part) for part in match[1].split(".")]

    # 1.2 і 1.2.0 — та сама версія
    while numbers and numbers[-1] == 0:
        numbers.pop()

    return tuple(numbers)


def find_archive(release):
    """Архів програми у випуску: (адреса, розмір, sha256) або None."""

    for asset in release.get("assets") or []:
        url = asset["browser_download_url"]
        digest = asset.get("digest") or ""

        # Без контрольної суми архів не перевірити, тож не встановлюємо його
        if (
            asset["name"].lower().endswith(".zip")
            and url.startswith(DOWNLOAD_PREFIX)
            and digest.startswith("sha256:")
        ):
            return url, int(asset["size"]), digest.removeprefix("sha256:")

    return None


class UnpackThread(QThread):
    """Розпаковує архів у фоні."""

    unpacked = Signal(str)
    failed = Signal(str)

    def __init__(self, archive, folder):
        super().__init__()
        self.archive = archive
        self.folder = folder

    def run(self):
        try:
            self.unpacked.emit(update_install.unpack(self.archive, self.folder))
        except UpdateError as error:
            self.failed.emit(str(error))
        except Exception:
            logger.exception("Не вдалося розпакувати оновлення")
            self.failed.emit(tr("Не вдалося розпакувати оновлення"))


class UpdateChecker(QObject):
    """Питає GitHub про останній випуск і повідомляє результат сигналом."""

    available = Signal(str)     # номер новішої версії
    up_to_date = Signal()
    failed = Signal(str)        # короткий текст для користувача

    def __init__(self, parent=None):
        super().__init__(parent)
        self._network = QNetworkAccessManager(self)
        self._reply = None

        # Архів знайденої новішої версії (див. find_archive)
        self.archive = None

        # Фонова перевірка: про помилку користувачу не повідомляємо
        self.quiet = False

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self.check(quiet=True))

    def start_background(self):
        self._timer.start(FIRST_CHECK_MS)

    def check(self, quiet=False):

        if self._reply is not None:
            # Користувач натиснув кнопку під час фонової перевірки:
            # тепер її результат треба показати
            if not quiet:
                self.quiet = False
            return

        self.quiet = quiet

        request = QNetworkRequest(QUrl(LATEST_URL))
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setTransferTimeout(TIMEOUT_MS)

        self._reply = self._network.get(request)
        self._reply.finished.connect(self._finished)

    def _finished(self):

        reply, self._reply = self._reply, None
        reply.deleteLater()

        status = reply.attribute(
            QNetworkRequest.Attribute.HttpStatusCodeAttribute
        )
        error = (
            "" if reply.error() == QNetworkReply.NetworkError.NoError
            else reply.errorString()
        )
        self.handle_response(status, bytes(reply.readAll().data()), error)

    def handle_response(self, status, body, error=""):

        self._timer.start(NEXT_CHECK_MS)

        if status is None:
            logger.warning("Перевірка оновлень: %s", error)
            self._fail(tr("Немає зв'язку з GitHub"))
            return

        # Випусків ще немає, або репозиторій закритий
        if status == 404:
            logger.info("Перевірка оновлень: випусків не знайдено")
            self._fail(tr("Випусків на GitHub не знайдено"))
            return

        try:
            if status != 200 or error:
                raise ValueError(error or "неочікувана відповідь")

            release = json.loads(body)
            tag = release["tag_name"]
            latest = parse_version(tag)

            if latest is None:
                raise ValueError(f"незрозумілий тег {tag!r}")

            newer = latest > parse_version(APP_VERSION)
            self.archive = find_archive(release) if newer else None

        except (ValueError, KeyError, TypeError, AttributeError) as problem:
            logger.warning("Перевірка оновлень: HTTP %s, %s", status, problem)
            self._fail(tr("Помилка GitHub, спробуйте пізніше"))
            return

        if newer:
            self.available.emit(tag.strip().lstrip("vV"))
        else:
            self.up_to_date.emit()

    def _fail(self, text):

        self._timer.start(RETRY_CHECK_MS)

        if not self.quiet:
            self.failed.emit(text)


class UpdateDownloader(QObject):
    """Завантажує архів нової версії, звіряє його й розпаковує."""

    progress = Signal(int)      # відсотки
    unpacking = Signal()
    ready = Signal(str)         # тека з новою версією
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._network = QNetworkAccessManager(self)
        self._reply = None

    def start(self, archive):

        if self._reply is not None:
            return

        url, self._size, self._sha256 = archive

        try:
            self._folder = update_install.new_download_dir()
            self._path = os.path.join(self._folder, "update.zip")
            self._file = open(self._path, "wb")
        except OSError as error:
            self._fail(tr("Немає доступу до диска"), error)
            return

        self._hash = hashlib.sha256()
        self._received = 0
        self._problem = ""

        request = QNetworkRequest(QUrl(url))
        # Час рахується від останніх отриманих даних, а не від початку
        request.setTransferTimeout(3 * TIMEOUT_MS)

        self._reply = self._network.get(request)
        self._reply.readyRead.connect(self._read)
        self._reply.finished.connect(self._finished)

    def _read(self):

        if self._problem:
            return

        data = self._reply.readAll().data()

        try:
            self._file.write(data)
        except OSError as error:
            self._stop(tr("Не вдалося записати файл на диск"), error)
            return

        self._hash.update(data)
        self._received += len(data)

        if self._received > self._size:
            self._stop(tr("Архів оновлення пошкоджений"), "зайві дані")
            return

        self.progress.emit(self._received * 100 // self._size)

    def _stop(self, text, error):
        logger.warning("Завантаження оновлення: %s", error)
        self._problem = text
        self._reply.abort()

    def _finished(self):

        if not self._problem:
            self._read()

        reply, self._reply = self._reply, None
        reply.deleteLater()

        try:
            self._file.close()
        except OSError as error:
            self._fail(tr("Не вдалося записати файл на диск"), error)
            return

        if self._problem:
            self._fail(self._problem, "завантаження зупинено")

        elif reply.error() != QNetworkReply.NetworkError.NoError:
            self._fail(tr("Завантаження перервалося"), reply.errorString())

        elif (
            self._received != self._size
            or self._hash.hexdigest() != self._sha256.lower()
        ):
            self._fail(tr("Архів оновлення пошкоджений"), "не збігається sha256")

        else:
            self.unpacking.emit()
            thread = UnpackThread(self._path, self._folder)
            thread.unpacked.connect(self.ready)
            thread.failed.connect(self.failed)
            start_thread(thread)

    def _fail(self, text, error):
        logger.warning("Завантаження оновлення: %s", error)
        self.failed.emit(text)
