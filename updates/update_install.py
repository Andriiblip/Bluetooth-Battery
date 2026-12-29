# Встановлення оновлення.
#
# Запущена програма не може замінити власні файли, тому це робить нова версія:
#   1. програма розпаковує завантажений архів у тимчасову теку;
#   2. запускає звідти нову версію з "--apply-update" і закривається;
#   3. нова версія чекає на її вихід, замінює файли й запускає програму.
# Якщо замінити не вдалося, старі файли повертаються на місце.

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

from core.app_log import log_dir
from translation.language import tr

logger = logging.getLogger(__name__)

EXE_NAME = "Bluetooth Battery.exe"

# Лише ці частини належать програмі. Інших файлів у теці не чіпаємо
PARTS = ("_internal", EXE_NAME)

APPLY_FLAG = "--apply-update"
FAILED_FLAG = "--update-failed"

# Скільки чекати, доки стара версія закриється (секунди)
EXIT_TIMEOUT_S = 60

# Антивірус може ще трохи тримати файли після виходу програми
RETRY_S = 15


class UpdateError(Exception):
    """Текст помилки показуємо користувачу."""


def updates_dir():
    return os.path.join(log_dir(), "updates")


def install_dir():
    """Тека зібраної програми. None, якщо її запущено з коду."""

    if not getattr(sys, "frozen", False):
        return None

    return os.path.dirname(os.path.abspath(sys.executable))


def can_install():
    """Чи може програма оновити себе: це .exe у теці з правом запису."""

    folder = install_dir()

    if folder is None or os.path.basename(sys.executable) != EXE_NAME:
        return False

    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def new_download_dir():
    os.makedirs(updates_dir(), exist_ok=True)
    return tempfile.mkdtemp(dir=updates_dir())


def clean_downloads(attempts=10):
    """Видаляє теки минулих оновлень (не ті, що з'являться пізніше)."""

    try:
        folders = [entry.path for entry in os.scandir(updates_dir())]
    except OSError:
        return

    for _ in range(attempts):
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)

        folders = [folder for folder in folders if os.path.exists(folder)]

        if not folders:
            return

        # Нова версія, що встановлювала оновлення, могла ще не закритися
        time.sleep(1)


def unpack(archive, folder):
    """Розпаковує архів. Повертає теку, де лежить нова версія."""

    target = os.path.join(folder, "new")

    try:
        with zipfile.ZipFile(archive) as file:
            # Під час розпакування zipfile звіряє контрольні суми файлів
            file.extractall(target)

        os.remove(archive)
    except (OSError, zipfile.BadZipFile, RuntimeError) as error:
        logger.warning("Не вдалося розпакувати оновлення: %s", error)
        raise UpdateError(tr("Не вдалося розпакувати оновлення")) from error

    # Програма лежить в архіві в окремій теці або одразу в корені
    for path in [target] + [
        entry.path for entry in os.scandir(target) if entry.is_dir()
    ]:
        if all(os.path.exists(os.path.join(path, part)) for part in PARTS):
            return path

    logger.warning("В архіві оновлення немає %s", " і ".join(PARTS))
    raise UpdateError(tr("Архів оновлення неповний"))


def launch(folder, *arguments):
    """Запускає програму з теки окремо від цієї копії."""

    # Без цього PyInstaller вважав би нову копію частиною нашого процесу
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")

    subprocess.Popen(
        [os.path.join(folder, EXE_NAME), *arguments],
        cwd=folder, env=env, close_fds=True
    )


def start_install(new_folder):
    """Запускає нову версію, щоб вона замінила цю. Далі треба закритися."""

    try:
        launch(new_folder, APPLY_FLAG, install_dir(), str(os.getpid()))
    except OSError as error:
        logger.warning("Не вдалося запустити встановлення: %s", error)
        raise UpdateError(tr("Не вдалося запустити встановлення")) from error


# -------------------------
# Нова версія: заміна файлів
# -------------------------

def wait_for_exit(pid, timeout=EXIT_TIMEOUT_S):
    """True, якщо процес завершився."""

    SYNCHRONIZE = 0x00100000
    WAIT_OBJECT_0 = 0

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)

    handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)

    if not handle:
        return True

    try:
        return kernel32.WaitForSingleObject(
            handle, int(timeout * 1000)
        ) == WAIT_OBJECT_0
    finally:
        kernel32.CloseHandle(handle)


def remove(path):
    if os.path.isdir(path):
        shutil.rmtree(path)
    elif os.path.exists(path):
        os.remove(path)


def retry(action, *arguments, timeout=RETRY_S):
    deadline = time.monotonic() + timeout

    while True:
        try:
            return action(*arguments)
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


def replace_files(source, target):
    """Замінює програму в target версією із source, інакше повертає стару."""

    def path(part, suffix=""):
        return os.path.join(target, part + suffix)

    # Спершу копіюємо поруч: якщо забракне місця, стара версія ще ціла
    try:
        for part in PARTS:
            retry(remove, path(part, ".new"))
            retry(remove, path(part, ".old"))

            original = os.path.join(source, part)
            copy = shutil.copytree if os.path.isdir(original) else shutil.copy2
            copy(original, path(part, ".new"))

        moved = []

        try:
            for part in PARTS:
                retry(os.rename, path(part), path(part, ".old"))
                moved.append(part)
                retry(os.rename, path(part, ".new"), path(part))
        except OSError:
            for part in moved:
                if os.path.exists(path(part)):
                    retry(os.rename, path(part), path(part, ".new"))
                retry(os.rename, path(part, ".old"), path(part))
            raise

    finally:
        for part in PARTS:
            for suffix in (".new", ".old"):
                # Стару копію лишаємо, якщо повернути її не вдалося
                if suffix == ".old" and not os.path.exists(path(part)):
                    continue
                try:
                    remove(path(part, suffix))
                except OSError as error:
                    logger.warning("Не вдалося прибрати старі файли: %s", error)


def apply_update(target, pid):
    """Замінює файли в target і запускає програму. Повертає код виходу."""

    source = install_dir()

    # Замінюємо лише теку, де справді стоїть програма
    if source is None or not all(
        os.path.exists(os.path.join(target, part)) for part in PARTS
    ):
        logger.error("Неправильна тека для оновлення: %s", target)
        return 1

    if not wait_for_exit(pid):
        logger.error("Стара версія не закрилася, оновлення скасовано")
        return 1

    try:
        replace_files(source, target)
    except (OSError, shutil.Error):
        logger.exception("Не вдалося встановити оновлення")
        launch(target, FAILED_FLAG)
        return 1

    logger.info("Оновлення встановлено")
    launch(target)
    return 0
