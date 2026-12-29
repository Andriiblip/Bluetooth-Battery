# Чи припав клік на сповіщення: Windows або іншої програми.
#
# Такий клік не має закривати віконце програми (див. tray_popup.py).

import ctypes
import os

from ctypes import wintypes

user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")

user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetClassNameW.argtypes = [
    wintypes.HWND, wintypes.LPWSTR, ctypes.c_int
]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowRect.argtypes = [
    wintypes.HWND, ctypes.POINTER(wintypes.RECT)
]
user32.GetWindowThreadProcessId.argtypes = [
    wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
]
kernel32.OpenProcess.argtypes = [
    wintypes.DWORD, wintypes.BOOL, wintypes.DWORD
]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

GA_ROOT = 2
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# Сповіщення й центр сповіщень Windows
NOTIFICATION_PROCESS = "shellexperiencehost.exe"

# Панель задач і список прихованих значків теж поверх усіх вікон
TASKBAR_CLASSES = {
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
}

# Більше вікно — це вже не сповіщення (у фізичних пікселях)
MAX_WIDTH, MAX_HEIGHT = 1000, 700


def _process_name(process_id):

    process = kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, process_id
    )

    if not process:
        return ""

    try:
        name = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(name))

        if not kernel32.QueryFullProcessImageNameW(
            process, 0, name, ctypes.byref(size)
        ):
            return ""

        return os.path.basename(name.value).lower()

    finally:
        kernel32.CloseHandle(process)


def is_notification(window):
    """Чи це вікно зі сповіщенням."""

    if not window:
        return False

    process = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(process))

    if process.value == os.getpid():
        return False

    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(window, name, len(name))

    if name.value in TASKBAR_CLASSES:
        return False

    if _process_name(process.value) == NOTIFICATION_PROCESS:
        return True

    # Telegram, наприклад, малює сповіщення сам: невелике вікно поверх
    # усіх, якого немає на панелі задач
    style = user32.GetWindowLongW(window, GWL_EXSTYLE)

    if not (
        style & WS_EX_TOPMOST
        and style & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
    ):
        return False

    rect = wintypes.RECT()
    user32.GetWindowRect(window, ctypes.byref(rect))

    return (
        rect.right - rect.left <= MAX_WIDTH
        and rect.bottom - rect.top <= MAX_HEIGHT
    )


def notification_under_cursor():

    point = wintypes.POINT()

    if not user32.GetCursorPos(ctypes.byref(point)):
        return False

    return is_notification(
        user32.GetAncestor(user32.WindowFromPoint(point), GA_ROOT)
    )
