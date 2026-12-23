# Кольори інтерфейсу та заряду батареї для темної, світлої й мідної тем.
# Картки й віконце трею непрозорі, тож текст читається за будь-якої
# прозорості вікна: вона діє лише на фон.

THEMES = {
    "dark": {
        # Фон вікна
        "background": "#15171C",
        # Картки, віконце трею та меню
        "card": "#22252D",
        "popup": "#22252D",
        "popup_footer": "#15171C",
        "text": "#F5F6FA",
        "secondary": "#B9BECB",
        "border": "#3B404C",
        "hover": "#30343F",
        # Заливка рядка, коли дані застарілі, і доріжка повзунка
        "bar_bg": "#3B404C",
        "accent": "#9DB8FF",
        "accent_text": "#000000",
        "connected": "#5CD08A",
    },
    "light": {
        # Фон вікна
        "background": "#EEF0F4",
        # Картки, віконце трею та меню
        "card": "#FFFFFF",
        "popup": "#FFFFFF",
        "popup_footer": "#EEF0F4",
        "text": "#1A1D26",
        "secondary": "#505666",
        "border": "#CDD2DC",
        "hover": "#E6E9EF",
        # Заливка рядка, коли дані застарілі, і доріжка повзунка
        "bar_bg": "#D8DCE4",
        "accent": "#2F4FC4",
        "accent_text": "#FFFFFF",
        "connected": "#08783F",
    },
    "copper": {
        # Фон вікна
        "background": "#2B1A12",
        # Картки, віконце трею та меню
        "card": "#40281B",
        "popup": "#40281B",
        "popup_footer": "#2B1A12",
        "text": "#FFF6EE",
        "secondary": "#E0C4AF",
        "border": "#6B4632",
        "hover": "#573827",
        # Заливка рядка, коли дані застарілі, і доріжка повзунка
        "bar_bg": "#6B4632",
        "accent": "#FFBE8F",
        "accent_text": "#000000",
        "connected": "#8ADDA6",
    },
}

# Прозорість фону вікна у відсотках, поки користувач не змінив її в налаштуваннях.
# 0 — суцільний фон теми, 100 — фону немає зовсім.
DEFAULT_TRANSPARENCY = 30

# Базовий акцент для кожної теми (кнопки, перемикачі). У темному режимі
# бібліотека сама робить його світлішим: на кнопках вийде "accent" теми
THEME_ACCENTS = {
    "dark": "#8AAAFF",
    "light": "#2F4FC4",
    "copper": "#FFB27A",
}

# Колір заряду за рівнем для кожної теми.
# Береться перший рядок, де заряд не менший за поріг.
BATTERY_LEVELS = [
    # поріг, темна, світла, мідна
    (50, "#5CD08A", "#08783F", "#8ADDA6"),   # добрий заряд — зелений
    (20, "#FFBC4A", "#8C5600", "#FFD166"),   # низький — бурштиновий
    (0, "#FF8578", "#C0271C", "#FF9C8F"),    # критичний — червоний
]

# Заливка рядка-батареї для тих самих рівнів: приглушений відтінок,
# на якому добре читається текст
BATTERY_FILLS = [
    # поріг, темна, світла, мідна
    (50, "#1F4A34", "#CDEBD8", "#2F5A3E"),
    (20, "#574016", "#FBE3B5", "#6B4A14"),
    (0, "#5E2A2A", "#FAD4CF", "#73302A"),
]

# Номер стовпця в BATTERY_LEVELS і BATTERY_FILLS для кожної теми
_LEVEL_COLUMN = {"dark": 1, "light": 2, "copper": 3}

# Нижче цього порогу заряд критичний: пристрій пора зарядити
CRITICAL_LEVEL = 20

BATTERY_COLOR_UNKNOWN = {
    "dark": "#B9BECB",
    "light": "#505666",
    "copper": "#E0C4AF",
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

    return _level_value(BATTERY_LEVELS, battery, theme)


def battery_fill(battery, theme):
    """Колір заливки рядка-батареї (theme — ключ теми)."""

    return _level_value(BATTERY_FILLS, battery, theme)


def _level_value(levels, battery, theme):

    column = _LEVEL_COLUMN.get(theme, 1)

    for row in levels:
        if battery >= row[0]:
            return row[column]

    return levels[-1][column]
