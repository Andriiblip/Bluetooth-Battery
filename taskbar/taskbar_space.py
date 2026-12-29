# Де на панелі задач Windows 11 стоять кнопки: «Пуск», програми, віджети.
#
# Звичайного способу дізнатися це немає: кнопки малює сама Windows, а не окремі
# вікна. Тому питаємо через UI Automation — інтерфейс для екранних дикторів.

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

CLSID_AUTOMATION = "{ff48dba4-60ef-4201-aa87-54103eef594e}"
IID_AUTOMATION = "{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}"

CLSCTX_INPROC_SERVER = 1
COINIT_MULTITHREADED = 0
SCOPE_DESCENDANTS = 4
BUTTON_CONTROL_TYPE = 50000

# Номери методів у таблицях інтерфейсів (UIAutomationClient.h)
RELEASE = 2
AUTOMATION_ELEMENT_FROM_HANDLE = 6
AUTOMATION_TRUE_CONDITION = 21
ELEMENT_FIND_ALL = 6
ELEMENT_CONTROL_TYPE = 21
ELEMENT_AUTOMATION_ID = 29
ELEMENT_CLASS_NAME = 30
ELEMENT_RECTANGLE = 43
ARRAY_LENGTH = 3
ARRAY_ELEMENT = 4

WIDGETS_BUTTON = "WidgetsButton"
# З цього починаються назви класів усіх кнопок трею
TRAY_CLASS_PREFIX = "SystemTray."

ole32 = ctypes.WinDLL("ole32")
oleaut32 = ctypes.WinDLL("oleaut32")
oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]


@dataclass(frozen=True)
class TaskbarSpace:
    """Що й де стоїть уздовж панелі задач.

    Відстані у фізичних пікселях від її початку: лівого краю, а коли панель
    задач збоку екрана — верхнього.
    """

    # Ширина й висота панелі задач
    size: tuple
    # (початок, кінець, чи це кнопка віджетів Windows)
    buttons: tuple
    tray_start: int


class GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__()
        ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(self))


def _call(pointer, index, *arguments):
    """Викликає метод COM-інтерфейсу за номером. Помилка — OSError."""

    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))
    method = ctypes.WINFUNCTYPE(
        ctypes.HRESULT, ctypes.c_void_p, *(type(item) for item in arguments)
    )(table[0][index])

    return method(pointer, *arguments)


def _get(pointer, index, result, *arguments):
    """Метод, що повертає значення через останній аргумент."""

    _call(pointer, index, *arguments, ctypes.pointer(result))

    return result


def _release(pointer):

    if pointer:
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[0][RELEASE])(pointer)


def _get_text(element, index):

    text = _get(element, index, ctypes.c_void_p())

    if not text:
        return ""

    try:
        return ctypes.wstring_at(text.value)
    finally:
        oleaut32.SysFreeString(text)


def _read_space(automation, taskbar, bar):

    size = (bar.right - bar.left, bar.bottom - bar.top)
    vertical = size[1] > size[0]
    pointers = []

    def keep(pointer):
        pointers.append(pointer)
        return pointer

    try:
        root = keep(_get(
            automation, AUTOMATION_ELEMENT_FROM_HANDLE, ctypes.c_void_p(),
            wintypes.HWND(taskbar)
        ))
        condition = keep(_get(automation, AUTOMATION_TRUE_CONDITION, ctypes.c_void_p()))
        found = keep(_get(
            root, ELEMENT_FIND_ALL, ctypes.c_void_p(),
            ctypes.c_int(SCOPE_DESCENDANTS), condition
        ))

        buttons = []
        tray = []

        for index in range(_get(found, ARRAY_LENGTH, ctypes.c_int()).value):

            element = keep(_get(
                found, ARRAY_ELEMENT, ctypes.c_void_p(), ctypes.c_int(index)
            ))

            try:
                if (
                    _get(element, ELEMENT_CONTROL_TYPE, ctypes.c_int()).value
                    != BUTTON_CONTROL_TYPE
                ):
                    continue

                rect = _get(element, ELEMENT_RECTANGLE, wintypes.RECT())

                if vertical:
                    start, end = rect.top - bar.top, rect.bottom - bar.top
                else:
                    start, end = rect.left - bar.left, rect.right - bar.left

                if end <= start:
                    continue

                if _get_text(element, ELEMENT_CLASS_NAME).startswith(TRAY_CLASS_PREFIX):
                    tray.append(start)
                else:
                    buttons.append((
                        start, end,
                        _get_text(element, ELEMENT_AUTOMATION_ID) == WIDGETS_BUTTON
                    ))
            except OSError:
                # Кнопка зникла, поки ми читали: програму закрито
                continue

        # Вікно TrayNotifyWnd теж має межі, але після повороту панелі задач
        # Windows їх не оновлює, тож віримо лише самим кнопкам
        if not buttons or not tray:
            return None

        return TaskbarSpace(size, tuple(buttons), min(tray))

    finally:
        for pointer in reversed(pointers):
            _release(pointer)


def taskbar_space(taskbar):
    """TaskbarSpace або None, якщо дізнатися не вдалося.

    Викликати не в головному потоці.
    """

    bar = wintypes.RECT()

    if not ctypes.windll.user32.GetWindowRect(
        wintypes.HWND(taskbar), ctypes.byref(bar)
    ):
        return None

    started = ole32.CoInitializeEx(None, COINIT_MULTITHREADED) >= 0
    automation = ctypes.c_void_p()

    try:
        failed = ole32.CoCreateInstance(
            ctypes.byref(GUID(CLSID_AUTOMATION)), None, CLSCTX_INPROC_SERVER,
            ctypes.byref(GUID(IID_AUTOMATION)), ctypes.byref(automation)
        )
        return None if failed else _read_space(automation, taskbar, bar)

    except OSError:
        return None

    finally:
        _release(automation)
        if started:
            ole32.CoUninitialize()
