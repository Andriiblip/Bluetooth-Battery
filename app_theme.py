# Кольори інтерфейсу та заряду батареї для обох тем.

THEMES = {
    "dark": {
        "background": "#151D1B",
        "card": "#202B27",
        "text": "#D9E8E1",
        "secondary": "#84968E",
        "border": "#35463F",
        "field_border": "#45584F",
        "hover": "#2B3D35",
        "selection": "#354F43",
        "accent": "#8FE3C0",
        "bar_bg": "#35443E",
        "connected": "#54C9A0",
        "warning": "#E6B84A",
    },
    "light": {
        "background": "#E8ECE9",
        "card": "#F0F2F0",
        "text": "#202824",
        "secondary": "#58665E",
        "border": "#AAB5AD",
        "field_border": "#849188",
        "hover": "#DDE4DF",
        "selection": "#C9D9CE",
        "accent": "#207A57",
        "bar_bg": "#D5DDD7",
        "connected": "#1E8A62",
        "warning": "#A87A00",
    },
}

# Яскраві кольори: темна тема і трей
BATTERY_COLORS = [
    (5, "#FF0000"),
    (10, "#F04646"),
    (25, "#FF8232"),
    (50, "#E6B84A"),
    (75, "#A0D24B"),
    (100, "#43C982"),
]

# Темніші кольори для світлої теми (світлі на світлому фоні не читаються)
BATTERY_COLORS_LIGHT = [
    (5, "#FF0000"),
    (10, "#D02F2F"),
    (25, "#D9621A"),
    (50, "#B88A10"),
    (75, "#6E9A1E"),
    (100, "#1E9B62"),
]

BATTERY_COLOR_UNKNOWN = "#84968E"
BATTERY_COLOR_UNKNOWN_LIGHT = "#58665E"


def battery_color(battery, light=False):
    table = BATTERY_COLORS_LIGHT if light else BATTERY_COLORS

    if battery is None:
        return (
            BATTERY_COLOR_UNKNOWN_LIGHT if light
            else BATTERY_COLOR_UNKNOWN
        )

    for threshold, color in table:
        if battery <= threshold:
            return color

    return table[-1][1]
