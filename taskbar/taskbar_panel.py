# Панель заряду на панелі задач Windows 11, поруч із треєм:
# значок пристрою, відсоток і тонка смужка заряду під ними.
# Коли панель задач збоку екрана, пристрої стоять стовпчиком над треєм.
#
# Windows 11 не має офіційного способу додати щось на панель задач. Тому вікно
# панелі робимо дочірнім вікном самої панелі задач: лише так воно не зникає
# після кліків, «Пуску» й Win+D. Якщо це не вдається або бракує місця,
# програма показує звичайні значки в треї (див. TaskbarPanel.state).
#
# Вікно створено напряму через Windows: вікно Qt, вбудоване в чуже,
# з'їжджає за край екрана. Qt лише малює картинку.

import ctypes
import threading
import time
from ctypes import wintypes

from PySide6.QtCore import QByteArray, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QPainter,
    QPen,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QToolTip

from interface.app_theme import THEMES, battery_color
from interface.desktop_widget import FONT_FAMILIES
from interface.device_icons import DEFAULT_KIND, ICON_SHAPES, moon_svg
from translation.language import tr
from taskbar.taskbar_space import taskbar_space
from core.windows_version import is_windows_11

# Розміри в логічних пікселях
SIDE_PADDING = 12
DEVICE_GAP = 14
ICON_SIZE = 18
ICON_LINE = 1.5
ICON_TEXT_GAP = 5
FONT_SIZE = 13
BAR_HEIGHT = 3
# Рамка: відступ від країв панелі задач (і коли вона збоку), заокруглення,
# непрозорість
BORDER_MARGIN = 4
COLUMN_BORDER_MARGIN = 2
BORDER_RADIUS = 8
BORDER_ALPHA, BORDER_HOVER_ALPHA = 100, 190
# Від середини панелі задач: рядок зі значком трохи вище, смужка під ним
ROW_OFFSET = -3
BAR_OFFSET = 10

# Панель задач збоку: значок, під ним відсоток і смужка
COLUMN_ICON_TEXT_GAP = 5
COLUMN_TEXT_BAR_GAP = 5
COLUMN_BAR_WIDTH = 32
COLUMN_DEVICE_GAP = 12

# Проміжок до трею й до кнопок програм
TRAY_GAP = 4
BUTTONS_GAP = 16
# Повертаємо схований пристрій, лише коли місця стало більше з запасом:
# інакше панель блимала б
SPACE_RESERVE = 24

PLACE_INTERVAL_MS = 250
SCAN_INTERVAL_S = 3
# Поки панель задач повертається, вона ще не відповідає
SCAN_RETRY_S = 0.5
# Скільки чекати на панель, перш ніж показати значки в треї
SHOW_TIMEOUT_S = 3
TOOLTIP_DELAY_MS = 400

WAITING, SHOWN, UNAVAILABLE = "waiting", "shown", "unavailable"

CLASS_NAME = "BluetoothBatteryPanel"

GWL_STYLE = -16
GW_HWNDPREV = 3
GA_PARENT = 1
WS_POPUP = 0x80000000
WS_CHILD = 0x40000000
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
CS_DBLCLKS = 0x0008
SWP_NOSIZE_NOMOVE_NOACTIVATE = 0x0013
SWP_NOACTIVATE = 0x0010
SW_HIDE, SW_SHOWNA = 0, 8
ULW_ALPHA = 2
TME_LEAVE = 2
IDC_ARROW = 32512
MA_NOACTIVATE = 3

WM_MOUSEACTIVATE = 0x0021
WM_MOUSEMOVE = 0x0200
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_MOUSELEAVE = 0x02A3

HWND = wintypes.HWND
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(
    LRESULT, HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class WNDCLASS(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT), ("proc", WNDPROC),
        ("class_extra", ctypes.c_int), ("window_extra", ctypes.c_int),
        ("instance", wintypes.HINSTANCE), ("icon", wintypes.HICON),
        ("cursor", wintypes.HANDLE), ("background", wintypes.HBRUSH),
        ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR),
    ]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("window", HWND), ("hover_time", wintypes.DWORD),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("operation", ctypes.c_ubyte), ("flags", ctypes.c_ubyte),
        ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("width", wintypes.LONG),
        ("height", wintypes.LONG), ("planes", wintypes.WORD),
        ("bits", wintypes.WORD), ("rest", wintypes.DWORD * 6),
    ]


# Власні копії бібліотек: типи аргументів не змінюються для решти програми
user32 = ctypes.WinDLL("user32")
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32")


def _declare(function, result, *arguments):
    function.restype = result
    function.argtypes = arguments


_INT = ctypes.c_int
_POINTER = ctypes.c_void_p
_declare(user32.FindWindowW, HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
_declare(user32.FindWindowExW, HWND, HWND, HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
_declare(user32.GetWindow, HWND, HWND, wintypes.UINT)
_declare(user32.GetAncestor, HWND, HWND, wintypes.UINT)
_declare(user32.SetParent, HWND, HWND, HWND)
_declare(user32.IsWindow, wintypes.BOOL, HWND)
_declare(user32.IsWindowVisible, wintypes.BOOL, HWND)
_declare(user32.DestroyWindow, wintypes.BOOL, HWND)
_declare(user32.ShowWindow, wintypes.BOOL, HWND, _INT)
_declare(user32.SetWindowTextW, wintypes.BOOL, HWND, wintypes.LPCWSTR)
_declare(user32.GetWindowRect, wintypes.BOOL, HWND, ctypes.POINTER(wintypes.RECT))
_declare(user32.SetWindowPos, wintypes.BOOL, HWND, HWND, _INT, _INT, _INT, _INT, wintypes.UINT)
_declare(user32.SetWindowLongPtrW, LRESULT, HWND, _INT, LRESULT)
_declare(user32.GetDpiForWindow, wintypes.UINT, HWND)
_declare(user32.GetWindowThreadProcessId, wintypes.DWORD, HWND, _POINTER)
_declare(user32.AttachThreadInput, wintypes.BOOL, wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
_declare(user32.LoadCursorW, wintypes.HANDLE, wintypes.HINSTANCE, _POINTER)
_declare(user32.TrackMouseEvent, wintypes.BOOL, ctypes.POINTER(TRACKMOUSEEVENT))
_declare(user32.DefWindowProcW, LRESULT, HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_declare(user32.RegisterClassW, wintypes.ATOM, ctypes.POINTER(WNDCLASS))
_declare(
    user32.CreateWindowExW, HWND, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
    wintypes.DWORD, _INT, _INT, _INT, _INT, HWND, wintypes.HMENU, wintypes.HINSTANCE, _POINTER,
)
_declare(
    user32.UpdateLayeredWindow, wintypes.BOOL, HWND, wintypes.HDC, _POINTER, _POINTER,
    wintypes.HDC, _POINTER, wintypes.DWORD, _POINTER, wintypes.DWORD,
)
_declare(kernel32.GetModuleHandleW, wintypes.HMODULE, wintypes.LPCWSTR)
_declare(kernel32.GetCurrentThreadId, wintypes.DWORD)
_declare(gdi32.CreateCompatibleDC, wintypes.HDC, wintypes.HDC)
_declare(
    gdi32.CreateDIBSection, wintypes.HBITMAP, wintypes.HDC, _POINTER, wintypes.UINT,
    ctypes.POINTER(_POINTER), wintypes.HANDLE, wintypes.DWORD,
)
_declare(gdi32.SelectObject, wintypes.HGDIOBJ, wintypes.HDC, wintypes.HGDIOBJ)
_declare(gdi32.DeleteObject, wintypes.BOOL, wintypes.HGDIOBJ)
_declare(gdi32.DeleteDC, wintypes.BOOL, wintypes.HDC)


# -------------------------
# Малювання (його використовує і зразок у «Налаштуваннях»)
# -------------------------

def panel_theme(theme, light_taskbar):
    """Ключ THEMES для тексту просто на панелі задач.

    Світла й кремова теми розраховані на світлий фон, тож на темній панелі
    задач замість них беремо темну.
    """

    if light_taskbar:
        return "light"

    return "copper" if theme == "copper" else "dark"


def panel_font(size=FONT_SIZE):

    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.DemiBold)

    return font


def cell_width(devices, scale=1):
    """Ширина одного пристрою: однакова для всіх, щоб панель не смикалася."""

    widest = "100%" if any(item["battery"] == 100 for item in devices) else "88%"
    text = QFontMetricsF(panel_font(round(FONT_SIZE * scale))).horizontalAdvance(widest)

    return (ICON_SIZE + ICON_TEXT_GAP) * scale + text


def draw_icon(painter, kind, x, y, size, line, color):

    scale = size / 24
    # Поля навколо сітки 24x24, щоб лінії не обрізалися
    pad = 3
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="{-pad} {-pad} {24 + 2 * pad} {24 + 2 * pad}" fill="none" '
        f'stroke="{color}" stroke-width="{line / scale}" '
        f'stroke-linecap="round" stroke-linejoin="round">{ICON_SHAPES[kind]}</svg>'
    )
    full = size + 2 * pad * scale

    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(
        painter, QRectF(x - pad * scale, y - pad * scale, full, full)
    )


def draw_device_icon(painter, device, x, y, size, line, color):
    """Значок пристрою, а поки він спить — місяць на тому самому місці."""

    if (
        device.get("asleep") and not device.get("stale")
        and device["battery"] is not None
    ):
        QSvgRenderer(QByteArray(moon_svg(color).encode("utf-8"))).render(
            painter, QRectF(x, y, size, size)
        )
    else:
        draw_icon(painter, device["kind"], x, y, size, line, color)


def device_colors(device, theme):
    """Кольори заряду і значка."""

    colors = THEMES[theme]
    battery = device["battery"]

    if device.get("stale") or battery is None:
        return colors["secondary"], colors["secondary"]

    # У світлої панелі задач акцентного кольору немає
    return battery_color(battery, theme), colors.get("accent", colors["secondary"])


def battery_text(device):
    return "?" if device["battery"] is None else f"{device['battery']}%"


def draw_bar(painter, x, y, width, height, battery, color, theme):

    track = QColor(THEMES[theme]["secondary"])
    track.setAlpha(77)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(track)
    bar = QRectF(x, y, width, height)
    painter.drawRoundedRect(bar, height / 2, height / 2)

    if battery:
        bar.setWidth(max(height, width * min(battery, 100) / 100))
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(bar, height / 2, height / 2)


def draw_border(painter, rect, theme, hovered=False, scale=1):
    """Рамка без заливки, сіра в усіх темах: кольорові лише значки й заряд."""

    color = QColor("#000000" if theme == "light" else "#FFFFFF")
    color.setAlpha(BORDER_HOVER_ALPHA if hovered else BORDER_ALPHA)
    painter.setPen(QPen(color, 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    # Пів пікселя: щоб лінія була чіткою
    painter.drawRoundedRect(
        rect.adjusted(0.5, 0.5, -0.5, -0.5),
        BORDER_RADIUS * scale, BORDER_RADIUS * scale
    )


def draw_device(painter, x, middle, width, device, theme, scale=1):
    """Значок, відсоток і смужка. middle: середина панелі задач по вертикалі."""

    color, icon_color = device_colors(device, theme)
    row = middle + ROW_OFFSET * scale
    size = ICON_SIZE * scale

    draw_device_icon(
        painter, device, x, row - size / 2, size, ICON_LINE * scale, icon_color
    )
    painter.setFont(panel_font(round(FONT_SIZE * scale)))
    draw_text(
        painter, x + size + ICON_TEXT_GAP * scale, row, battery_text(device), color
    )
    draw_bar(
        painter, x, middle + BAR_OFFSET * scale, width, BAR_HEIGHT * scale,
        device["battery"], color, theme
    )


def draw_column_device(painter, center, y, device, theme):
    """Те саме стовпчиком: панель задач збоку. center: її середина."""

    color, icon_color = device_colors(device, theme)

    draw_device_icon(
        painter, device, center - ICON_SIZE / 2, y, ICON_SIZE, ICON_LINE,
        icon_color
    )
    painter.setFont(panel_font())
    text_height = QFontMetricsF(painter.font()).capHeight()
    y += ICON_SIZE + COLUMN_ICON_TEXT_GAP
    draw_text(
        painter, center, y + text_height / 2, battery_text(device), color,
        centered=True
    )
    draw_bar(
        painter, center - COLUMN_BAR_WIDTH / 2,
        y + text_height + COLUMN_TEXT_BAR_GAP, COLUMN_BAR_WIDTH, BAR_HEIGHT,
        device["battery"], color, theme
    )


def cell_height():
    """Висота одного пристрою, коли панель задач збоку."""

    return round(
        ICON_SIZE + COLUMN_ICON_TEXT_GAP
        + QFontMetricsF(panel_font()).capHeight()
        + COLUMN_TEXT_BAR_GAP + BAR_HEIGHT
    )


def draw_text(painter, x, middle, text, color, centered=False):
    """Напис, вирівняний по середині цифр. x: лівий край або середина."""

    font = painter.font()
    metrics = QFontMetricsF(font)

    if centered:
        x -= metrics.horizontalAdvance(text) / 2

    painter.setPen(QColor(color))
    painter.drawText(QPointF(x, middle + metrics.capHeight() / 2), text)


def visible_count(lengths, space, shown):
    """Скільки пристроїв показати.

    lengths[n]: довжина панелі з n пристроями; space: вільне місце;
    shown: скільки показано зараз. 0 — не вміщується й один.
    """

    for count in range(len(lengths) - 1, 0, -1):
        reserve = SPACE_RESERVE if count > shown else 0
        if lengths[count] + reserve <= space:
            return count

    return 0


def free_spaces(buttons, tray_start):
    """Вільні проміжки панелі задач: (біля трею, перед програмами).

    Кожен — (початок, кінець). Другий порожній, коли програми стоять
    від самого краю, і великий, коли вони по центру.
    buttons, tray_start: див. TaskbarSpace.
    """

    apps = [(start, stop) for start, stop, widgets in buttons if not widgets]
    first = min((start for start, _stop in apps), default=0)
    last = max((stop for _start, stop in apps), default=0)
    edge, end = 0, tray_start

    # Кнопка віджетів Windows може стояти в будь-якому з проміжків
    for start, stop, widgets in buttons:
        if not widgets:
            continue
        if stop <= first:
            edge = max(edge, stop)
        elif stop > last:
            # За програмами: ближче до трею чи одразу після них
            if end - stop < start - last:
                end = start
            else:
                last = stop

    return (last, end), (edge, first)


class TaskbarPanel(QObject):

    clicked = Signal()
    double_clicked = Signal()
    # ПКМ: точка на екрані
    menu_requested = Signal(QPoint)
    # Панель з'явилася або стала недоступною
    state_changed = Signal()

    _space_found = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.state = UNAVAILABLE

        self._enabled = False
        self._window = None
        self._class_ready = False
        # Посилання на функцію тримаємо, поки живе вікно
        self._procedure = WNDPROC(self._on_message)

        self._devices = []
        self._empty_text = ""
        self._theme = "dark"
        self._hovered = False
        self._tip_index = None

        # Скільки пристроїв показано і де стоїть вікно (фізичні пікселі)
        self._count = 0
        self._placed = None
        self._scale = 1.0
        self._size = (0, 0)

        self._skip_release = False
        self._waiting_since = 0
        # Остання відповідь Windows (TaskbarSpace) і межі, які її змінюють
        self._space = None
        self._watched = None
        # Панель задач збоку екрана
        self._vertical = False
        # Панель стоїть перед програмами, а не біля трею
        self._leading = False

        self._place_timer = QTimer(self)
        self._place_timer.setInterval(PLACE_INTERVAL_MS)
        self._place_timer.timeout.connect(self.place)

        self._tip_timer = QTimer(self)
        self._tip_timer.setSingleShot(True)
        self._tip_timer.setInterval(TOOLTIP_DELAY_MS)
        self._tip_timer.timeout.connect(self._show_tooltip)

        self._scan_stop = None
        # «Панель задач змінилася, перечитай зараз»
        self._scan_now = threading.Event()
        self._space_found.connect(self._on_space)

    @staticmethod
    def supported():
        """У Windows 10 панель задач побудована інакше: там лише трей."""
        return is_windows_11()

    # -------------------------
    # Дані
    # -------------------------

    def set_enabled(self, enabled):

        enabled = enabled and self.supported()

        if enabled == self._enabled:
            return

        self._enabled = enabled

        if enabled:
            self._space = None
            self._start_waiting()
            self._scan_stop = threading.Event()
            threading.Thread(
                target=self._scan, args=(self._scan_stop,), daemon=True
            ).start()
            self._place_timer.start()
        else:
            self._scan_stop.set()
            self._scan_now.set()
            self._place_timer.stop()
            self._destroy()
            self._set_state(UNAVAILABLE)

    def set_devices(self, devices, theme, empty_text):
        """devices: [{"name", "kind", "battery", "tooltip", "stale",
        "asleep"}] зліва направо.
        theme: ключ THEMES (див. panel_theme).
        empty_text: підказка, коли показувати нічого."""

        self._empty_text = empty_text

        self._devices = devices
        self._theme = theme

        if self._enabled:
            # Дані змінилися: перемальовуємо, навіть якщо місце те саме
            self._placed = None
            self.place()

    def rect(self):
        """Де панель на екрані, у координатах Qt; порожньо, якщо її не видно."""

        rect = window_rect(self._window) if self.state == SHOWN else None

        if rect is None:
            return QRect()

        scale = QGuiApplication.primaryScreen().devicePixelRatio()

        return QRect(
            round(rect.left / scale), round(rect.top / scale),
            round((rect.right - rect.left) / scale),
            round((rect.bottom - rect.top) / scale)
        )

    # -------------------------
    # Місце
    # -------------------------

    def _scan(self, stop):
        """Окремий потік: Windows може відповідати про кнопки не одразу."""

        while not stop.is_set():
            self._scan_now.clear()
            taskbar = user32.FindWindowW("Shell_TrayWnd", None)
            space = taskbar_space(taskbar) if taskbar else None

            if stop.is_set():
                return

            try:
                self._space_found.emit(space)
            except RuntimeError:
                # Програма вже закривається
                return

            self._scan_now.wait(SCAN_INTERVAL_S if space else SCAN_RETRY_S)

    def _on_space(self, space):

        if not self._enabled:
            return

        # Один раз не вдалося прочитати: користуємося попередніми даними
        if space is not None:
            self._space = space

        self.place()

    def _start_waiting(self):
        self._waiting_since = time.monotonic()
        self._set_state(WAITING)

    def _set_state(self, state):

        if state != self.state:
            self.state = state
            self.state_changed.emit()

    def _lengths(self):
        """Довжина панелі вздовж панелі задач, коли показано 0, 1, 2… пристроїв."""

        if not self._devices:
            # Лише знак Bluetooth
            return [0, 2 * SIDE_PADDING + ICON_SIZE]

        cell, gap = self._cell()
        total = len(self._devices)
        lengths = [0]

        for count in range(1, total + 1):
            length = 2 * SIDE_PADDING + count * cell + (count - 1) * gap
            if count < total:
                length += gap + (
                    FONT_SIZE if self._vertical else self._more_width(total - count)
                )
            lengths.append(round(length))

        return lengths

    def _cell(self):
        """Довжина одного пристрою вздовж панелі задач і проміжок за ним."""

        if self._vertical:
            return cell_height(), COLUMN_DEVICE_GAP

        return cell_width(self._devices), DEVICE_GAP

    @staticmethod
    def _more_width(hidden):
        return QFontMetricsF(panel_font()).horizontalAdvance(f"+{hidden}")

    def place(self):
        """Ставить панель біля трею. Викликається часто: трей змінює ширину,
        а Провідник Windows може перезапуститися."""

        if not self._enabled:
            return

        if self._window and not user32.IsWindow(self._window):
            self._window = None

        placed = self._try_place()

        if placed:
            self._set_state(SHOWN)
            return

        if self._window:
            user32.ShowWindow(self._window, SW_HIDE)
            self._placed = None

        if self.state == SHOWN:
            # Можливо, лише на мить (Провідник перезапускається)
            self._start_waiting()
        elif time.monotonic() - self._waiting_since > SHOW_TIMEOUT_S:
            self._set_state(UNAVAILABLE)

    def _try_place(self):

        taskbar = user32.FindWindowW("Shell_TrayWnd", None)
        bar = window_rect(taskbar)

        if bar is None:
            return False

        size = (bar.right - bar.left, bar.bottom - bar.top)

        # Трей змінив ширину або панель задач переставили: перечитуємо одразу
        tray = window_rect(user32.FindWindowExW(taskbar, None, "TrayNotifyWnd", None))
        watched = (size, tray and (tray.left, tray.top, tray.right, tray.bottom))

        if watched != self._watched:
            self._watched = watched
            self._scan_now.set()

        # Відповідь ще про попереднє розташування панелі задач
        if self._space is None or self._space.size != size:
            return False

        self._vertical = size[1] > size[0]
        scale = user32.GetDpiForWindow(taskbar) / 96 or 1.0
        lengths = self._lengths()
        shown = self._count if self.state == SHOWN else 0
        gaps = free_spaces(self._space.buttons, self._space.tray_start)
        counts = [
            visible_count(
                lengths, (end - start) / scale - TRAY_GAP - BUTTONS_GAP,
                # Щоб перейти в інший проміжок, потрібен запас місця
                shown if leading == self._leading else 0
            )
            for leading, (start, end) in zip((False, True), gaps)
        ]

        # Звичне місце — біля трею. Перед програмами стаємо лише тоді,
        # коли там видно більше пристроїв
        leading = counts[1] > counts[0]
        count = counts[leading]

        if not count:
            self._count = 0
            return False

        length = round(lengths[count] * scale)
        # Відносно самої панелі задач: панель є її частиною
        if leading:
            start = gaps[1][0] + round(TRAY_GAP * scale)
        else:
            start = gaps[0][1] - round(TRAY_GAP * scale) - length

        if self._vertical:
            x, y, width, height = 0, start, size[0], length
        else:
            x, y, width, height = start, 0, length, size[1]

        placed = (taskbar, x, y, width, height, scale, count)

        if self._window and user32.GetAncestor(self._window, GA_PARENT) != taskbar:
            self._destroy()

        if not self._window and not self._create(taskbar, x, y, width, height):
            return False

        if placed != self._placed:
            self._placed = placed
            self._count = count
            self._leading = leading
            self._scale = scale
            self._size = (width, height)
            user32.SetWindowPos(
                self._window, None, x, y, width, height, SWP_NOACTIVATE
            )
            self._paint()
            user32.SetWindowTextW(self._window, self._title())
        elif user32.GetWindow(self._window, GW_HWNDPREV):
            # Windows поставила поверх щось своє
            user32.SetWindowPos(
                self._window, None, 0, 0, 0, 0, SWP_NOSIZE_NOMOVE_NOACTIVATE
            )

        user32.ShowWindow(self._window, SW_SHOWNA)

        return True

    def _title(self):
        """Назва вікна: її читає екранний диктор."""

        if not self._devices:
            return self._empty_text or "Bluetooth Battery"

        return "Bluetooth Battery: " + ", ".join(
            item["tooltip"].replace("\n", ", ") for item in self._devices
        ).replace("≈", tr("приблизно"))

    # -------------------------
    # Вікно
    # -------------------------

    def _create(self, taskbar, x, y, width, height):

        instance = kernel32.GetModuleHandleW(None)

        if not self._class_ready:
            user32.RegisterClassW(ctypes.byref(WNDCLASS(
                style=CS_DBLCLKS, proc=self._procedure, instance=instance,
                cursor=user32.LoadCursorW(None, IDC_ARROW), name=CLASS_NAME
            )))
            self._class_ready = True

        window = user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_NOACTIVATE, CLASS_NAME, "Bluetooth Battery",
            WS_POPUP, x, y, width, height, None, None, instance, None
        )

        if not window:
            return False

        user32.SetWindowLongPtrW(window, GWL_STYLE, WS_CHILD)
        user32.SetParent(window, taskbar)

        if user32.GetAncestor(window, GA_PARENT) != taskbar:
            # Панель задач зараз на вищому рівні (відкрито «Пуск»)
            # і чужих вікон не приймає: спробуємо згодом
            user32.DestroyWindow(window)
            return False

        # Windows об'єднала чергу миші й клавіатури обох вікон. Роз'єднуємо:
        # затримка в програмі не має гальмувати панель задач
        user32.AttachThreadInput(
            kernel32.GetCurrentThreadId(),
            user32.GetWindowThreadProcessId(taskbar, None), False
        )

        self._window = window
        self._placed = None
        self._hovered = False

        return True

    def _destroy(self):

        self._hide_tooltip()

        if self._window:
            user32.DestroyWindow(self._window)

        self._window = None
        self._placed = None
        self._count = 0

    def _on_message(self, window, message, wparam, lparam):

        try:
            if message == WM_MOUSEACTIVATE:
                return MA_NOACTIVATE
            self._on_mouse(window, message, lparam)
        except RuntimeError:
            # Програма вже закривається
            pass

        return user32.DefWindowProcW(window, message, wparam, lparam)

    def _on_mouse(self, window, message, lparam):

        if message == WM_MOUSEMOVE:

            if not self._hovered:
                self._hovered = True
                user32.TrackMouseEvent(ctypes.byref(TRACKMOUSEEVENT(
                    ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, window, 0
                )))
                self._paint()

            position = (lparam >> 16 if self._vertical else lparam) & 0xFFFF
            index = self._index_at(position / self._scale)

            if index != self._tip_index:
                visible = QToolTip.isVisible()
                self._tip_index = index
                self._tip_timer.start(0 if visible else TOOLTIP_DELAY_MS)

        elif message == WM_MOUSELEAVE:
            self._hovered = False
            self._hide_tooltip()
            self._paint()

        elif message == WM_LBUTTONDBLCLK:
            # Відпускання після подвійного кліку — не ще один клік
            self._skip_release = True
            self._hide_tooltip()
            self.double_clicked.emit()

        elif message == WM_LBUTTONUP:
            self._hide_tooltip()
            if self._skip_release:
                self._skip_release = False
            else:
                self.clicked.emit()

        elif message == WM_RBUTTONUP:
            self._hide_tooltip()
            self.menu_requested.emit(QCursor.pos())

    # -------------------------
    # Підказка
    # -------------------------

    def _index_at(self, position):
        """Номер пристрою під курсором; останній номер — «+N»."""

        if not self._devices:
            return 0

        cell, gap = self._cell()
        last = self._count if self._count < len(self._devices) else self._count - 1

        return max(0, min(last, int((position - SIDE_PADDING + gap / 2) // (cell + gap))))

    def _tooltip(self):

        if not self._devices:
            return self._empty_text

        if self._tip_index < self._count:
            return self._devices[self._tip_index]["tooltip"]

        return "\n".join(item["tooltip"] for item in self._devices[self._count:])

    def _show_tooltip(self):

        if not self._hovered or self._tip_index is None:
            return

        # Поруч із панеллю задач, а не поверх неї
        text = self._tooltip()
        lines = text.split("\n")
        metrics = QFontMetrics(QToolTip.font())
        panel, cursor = self.rect(), QCursor.pos()
        middle = QGuiApplication.primaryScreen().geometry().center()

        if self._vertical:
            y = cursor.y() - 24
            if panel.center().x() < middle.x():
                x = panel.right() + 8
            else:
                x = panel.left() - 24 - max(map(metrics.horizontalAdvance, lines))
        else:
            x = cursor.x() - 20
            if panel.center().y() < middle.y():
                y = panel.bottom() - 8
            else:
                y = panel.top() - 32 - metrics.lineSpacing() * len(lines)

        QToolTip.showText(QPoint(x, y), text)

    def _hide_tooltip(self):

        self._tip_timer.stop()

        if self._tip_index is not None:
            self._tip_index = None
            QToolTip.hideText()

    # -------------------------
    # Малювання
    # -------------------------

    def _draw(self, painter, width, height):

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        # Майже невидима заливка: крізь повністю прозорі місця
        # Windows пропускає кліки
        painter.fillRect(QRectF(0, 0, width, height), QColor(0, 0, 0, 1))

        area = QRectF(0, 0, width, height)
        draw_border(
            painter,
            area.adjusted(COLUMN_BORDER_MARGIN, 0, -COLUMN_BORDER_MARGIN, 0)
            if self._vertical
            else area.adjusted(0, BORDER_MARGIN, 0, -BORDER_MARGIN),
            self._theme, self._hovered
        )

        colors = THEMES[self._theme]

        if not self._devices:
            draw_icon(
                painter, DEFAULT_KIND, (width - ICON_SIZE) / 2,
                (height - ICON_SIZE) / 2, ICON_SIZE, ICON_LINE, colors["secondary"]
            )
            return

        cell, gap = self._cell()
        position = SIDE_PADDING

        for device in self._devices[:self._count]:
            if self._vertical:
                draw_column_device(
                    painter, width / 2, position, device, self._theme
                )
            else:
                draw_device(
                    painter, position, height / 2, cell, device, self._theme
                )
            position += cell + gap

        hidden = len(self._devices) - self._count

        if hidden:
            painter.setFont(panel_font())
            if self._vertical:
                draw_text(
                    painter, width / 2, position + FONT_SIZE / 2, f"+{hidden}",
                    colors["secondary"], centered=True
                )
            else:
                draw_text(
                    painter, position, height / 2 + ROW_OFFSET, f"+{hidden}",
                    colors["secondary"]
                )

    def _paint(self):
        """Малює картинку й віддає її Windows разом із прозорістю."""

        if not self._window:
            return

        width, height = self._size
        image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(self._scale)
        image.fill(0)

        painter = QPainter(image)
        self._draw(painter, width / self._scale, height / self._scale)
        painter.end()

        # Від'ємна висота: рядки згори вниз, як у QImage
        header = BITMAPINFOHEADER(
            ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32
        )
        pixels = ctypes.c_void_p()
        context = gdi32.CreateCompatibleDC(None)
        bitmap = gdi32.CreateDIBSection(
            context, ctypes.byref(header), 0, ctypes.byref(pixels), None, 0
        )

        if bitmap:
            previous = gdi32.SelectObject(context, bitmap)
            ctypes.memmove(pixels, bytes(image.constBits()), image.sizeInBytes())
            user32.UpdateLayeredWindow(
                self._window, None, None,
                ctypes.byref(wintypes.SIZE(width, height)), context,
                ctypes.byref(wintypes.POINT(0, 0)), 0,
                ctypes.byref(BLENDFUNCTION(0, 0, 255, 1)), ULW_ALPHA
            )
            gdi32.SelectObject(context, previous)
            gdi32.DeleteObject(bitmap)

        gdi32.DeleteDC(context)


def window_rect(window):
    """Прямокутник вікна у фізичних пікселях або None."""

    rect = wintypes.RECT()

    if window and user32.GetWindowRect(window, ctypes.byref(rect)):
        return rect

    return None
