# Кольори інтерфейсу та заряду батареї для темної, світлої, кремової й мідної тем.

THEMES = {
    "dark": {
        # Фон вікна
        "background": "#15171C",
        # Картки, віконце трею та меню
        "card": "#22252D",
        "popup": "#22252D",
        "text": "#F5F6FA",
        "secondary": "#B9BECB",
        "border": "#3B404C",
        "hover": "#30343F",
        # Заливка рядка, коли дані застарілі, і доріжка повзунка
        "bar_bg": "#3B404C",
        "accent": "#9DB8FF",
        # Знак і кнопка «є нова версія»: не схожі на кольори заряду
        "notice": "#9DB8FF",
        "connected": "#5CD08A",
    },
    "cream": {
        # Фон вікна
        "background": "#E8DCC0",
        # Картки, віконце трею та меню
        "card": "#F6EDD8",
        "popup": "#F6EDD8",
        "text": "#211C16",
        "secondary": "#554936",
        "border": "#CBB993",
        "hover": "#DDCFAF",
        # Заливка рядка, коли дані застарілі, і доріжка повзунка
        "bar_bg": "#D3C4A1",
        "accent": "#28477A",
        "notice": "#28477A",
        "connected": "#2A6B35",
        # Звичайна кнопка: у бібліотеки вона холодно-біла
        "button": "#F0E5CC",
        "button_border": "#7D6B4C",
    },
    # Ці ж кольори мають значки в треї на світлій панелі задач Windows
    "light": {
        # Фон вікна
        "background": "#EEF0F4",
        # Картки, віконце трею та меню
        "card": "#FFFFFF",
        "popup": "#FFFFFF",
        "text": "#1A1D26",
        "secondary": "#505666",
        "border": "#CDD2DC",
        "hover": "#E6E9EF",
        # Заливка рядка, коли дані застарілі, і доріжка повзунка
        "bar_bg": "#D8DCE4",
        "accent": "#2F4FC4",
        "notice": "#2F4FC4",
        "connected": "#08783F",
        # Звичайна кнопка
        "button": "#F7F8FA",
        "button_border": "#7A8194",
    },
    "copper": {
        # Фон вікна
        "background": "#2B1A12",
        # Картки, віконце трею та меню
        "card": "#40281B",
        "popup": "#40281B",
        "text": "#FFF6EE",
        "secondary": "#E0C4AF",
        "border": "#6B4632",
        "hover": "#573827",
        # Заливка рядка, коли дані застарілі, і доріжка повзунка
        "bar_bg": "#6B4632",
        "accent": "#FFBE8F",
        "notice": "#FFF6EE",
        "connected": "#8ADDA6",
    },
}

# Теми, що працюють у світлому режимі бібліотеки
LIGHT_THEMES = ("light", "cream")

# Базовий акцент для кожної теми (кнопки, перемикачі). У темному режимі
# бібліотека сама робить його світлішим: на кнопках вийде "accent" теми
THEME_ACCENTS = {
    "dark": "#8AAAFF",
    "light": "#2F4FC4",
    "cream": "#28477A",
    "copper": "#FFB27A",
}

# Колір заряду за рівнем для кожної теми.
# Береться перший рядок, де заряд не менший за поріг.
BATTERY_LEVELS = [
    # поріг, темна, світла, мідна, кремова
    (50, "#5CD08A", "#08783F", "#8ADDA6", "#2A6B35"),   # добрий заряд — зелений
    (20, "#FFBC4A", "#8C5600", "#FFD166", "#855200"),   # низький — бурштиновий
    (0, "#FF8578", "#C0271C", "#FF9C8F", "#A8231A"),    # критичний — червоний
]

# Заливка рядка-батареї для тих самих рівнів: приглушений відтінок,
# на якому добре читається текст
BATTERY_FILLS = [
    # поріг, темна, світла, мідна, кремова
    (50, "#1F4A34", "#CDEBD8", "#2F5A3E", "#CBDDAF"),
    (20, "#574016", "#FBE3B5", "#6B4A14", "#F0CC7E"),
    (0, "#5E2A2A", "#FAD4CF", "#73302A", "#F2C0AC"),
]

# Номер стовпця в BATTERY_LEVELS і BATTERY_FILLS для кожної теми
_LEVEL_COLUMN = {"dark": 1, "light": 2, "copper": 3, "cream": 4}

# Нижче цього порогу заряд критичний: пристрій пора зарядити
CRITICAL_LEVEL = 20
# За такого заряду й нижчого радимо «Зарядіть»
CHARGE_NOW_LEVEL = 15


def battery_color(battery, theme="dark"):
    """Колір заряду.

    theme: ключ теми ("dark", "light", "cream", "copper") або True/False
    для світлої/темної (так його передає значок у треї).
    """

    if theme is True:
        theme = "light"
    elif not theme:
        theme = "dark"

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
