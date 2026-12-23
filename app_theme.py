# Кольори інтерфейсу та заряду батареї для світлої й темної тем.
# Значення взяті з палітри Windows 11 (Fluent Design).

THEMES = {
    "dark": {
        # Суцільний фон вікна, коли прозорість (Mica) недоступна, наприклад у Windows 10
        "background": "#202020",
        # Фон спливного віконця трею та меню
        "popup": "#2C2C2C",
        "popup_footer": "#202020",
        "text": "#FFFFFF",
        "secondary": "#C5C5C5",
        "border": "#3D3D3D",
        # Напівпрозорі шари поверх Mica (рядки QSS)
        "card": "rgba(255, 255, 255, 0.05)",
        "card_border": "rgba(255, 255, 255, 0.07)",
        "icon_bg": "rgba(255, 255, 255, 0.08)",
        "hover": "rgba(255, 255, 255, 0.06)",
        "bar_bg": "rgba(255, 255, 255, 0.14)",
        # Ті самі шари як кольори для малювання (QColor)
        "bar_bg_rgba": (255, 255, 255, 36),
        "hover_rgba": (255, 255, 255, 15),
        "accent": "#4CC2FF",
        "accent_text": "#000000",
        "connected": "#6CCB5F",
        "warning": "#FCE100",
        # Повзунок: кружок, його обідок і незаповнена доріжка
        "slider_handle": "#454545",
        "slider_border": (0, 0, 0, 90),
        "slider_groove": (255, 255, 255, 115),
    },
    "light": {
        "background": "#F3F3F3",
        "popup": "#F9F9F9",
        "popup_footer": "#EEEEEE",
        "text": "#1A1A1A",
        "secondary": "#5C5C5C",
        "border": "#E0E0E0",
        "card": "rgba(255, 255, 255, 0.72)",
        "card_border": "rgba(0, 0, 0, 0.06)",
        "icon_bg": "rgba(0, 0, 0, 0.05)",
        "hover": "rgba(0, 0, 0, 0.04)",
        "bar_bg": "rgba(0, 0, 0, 0.12)",
        "bar_bg_rgba": (0, 0, 0, 31),
        "hover_rgba": (0, 0, 0, 10),
        "accent": "#005FB8",
        "accent_text": "#FFFFFF",
        "connected": "#0F7B0F",
        "warning": "#9D5D00",
        # Повзунок: кружок, його обідок і незаповнена доріжка
        "slider_handle": "#FFFFFF",
        "slider_border": (0, 0, 0, 40),
        "slider_groove": (0, 0, 0, 100),
    },
    "copper": {
        # Колір міді: на ньому білий текст лишається читабельним
        "background": "#8A4A25",
        "popup": "#8A4A25",
        "popup_footer": "#743D1E",
        "text": "#FFFFFF",
        "secondary": "#F9E6D6",
        "border": "#B5774D",
        "card": "rgba(255, 255, 255, 0.08)",
        "card_border": "rgba(255, 235, 215, 0.16)",
        "icon_bg": "rgba(255, 235, 215, 0.18)",
        "hover": "rgba(255, 235, 215, 0.12)",
        "bar_bg": "rgba(255, 240, 225, 0.25)",
        "bar_bg_rgba": (255, 240, 225, 64),
        "hover_rgba": (255, 235, 215, 31),
        "accent": "#FFDDBB",
        "accent_text": "#2A1408",
        "connected": "#C2FFE0",
        "warning": "#FFF0B8",
        # Повзунок: кружок, його обідок і незаповнена доріжка
        "slider_handle": "#5E2F16",
        "slider_border": (255, 221, 187, 110),
        "slider_groove": (255, 240, 225, 110),
    },
}

# Прозорість фону вікна у відсотках, поки користувач не змінив її в налаштуваннях.
# 0 — суцільний фон теми, 100 — фону немає зовсім.
DEFAULT_TRANSPARENCY = 30

# Головний акцентний колір Windows 11 (кнопки, перемикачі, виділення в меню)
ACCENT_COLOR = "#0078D4"

# Базовий акцент для кожної теми. У темному режимі бібліотека сама робить
# кнопки світлішими, тож мідний акцент задано трохи насиченішим:
# на кнопках вийде світла мідь #FFDDBB з темним текстом
THEME_ACCENTS = {
    "dark": ACCENT_COLOR,
    "light": ACCENT_COLOR,
    "copper": "#FFD6AE",
}

# Колір заряду за рівнем для кожної теми.
# Береться перший рядок, де заряд не менший за поріг.
BATTERY_LEVELS = [
    # поріг, темна, світла, мідна
    (50, "#6CCB5F", "#0F7B0F", "#C2FFE0"),   # добрий заряд — зелений
    (20, "#FCE100", "#9D5D00", "#FFF0B8"),   # низький — бурштиновий
    (0, "#FF99A4", "#C42B1C", "#FFD6D2"),    # критичний — червоний
]

# Номер стовпця в BATTERY_LEVELS для кожної теми
_LEVEL_COLUMN = {"dark": 1, "light": 2, "copper": 3}

# Позначка біля низького заряду й помилок оновлення
WARNING_SIGN = "\u26A0\uFE0F"

# Нижче цього порогу цифри в треї теж стають червоними
CRITICAL_LEVEL = 20

BATTERY_COLOR_UNKNOWN = {
    "dark": "#9D9D9D",
    "light": "#5C5C5C",
    "copper": "#F9E6D6",
}


def battery_color(battery, theme="dark"):
    """Колір заряду.

    theme: ключ теми ("dark", "light", "copper") або True/False
    для світлої/темної (так його передає значок у треї).
    """

    if theme is True:
        theme = "light"
    elif not theme:
        theme = "dark"

    if battery is None:
        return BATTERY_COLOR_UNKNOWN.get(theme, BATTERY_COLOR_UNKNOWN["dark"])

    column = _LEVEL_COLUMN.get(theme, 1)

    for row in BATTERY_LEVELS:
        if battery >= row[0]:
            return row[column]

    return BATTERY_LEVELS[-1][column]
