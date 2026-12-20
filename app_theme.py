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
        "background": "#EEF2F1",
        "card": "#FFFFFF",
        "text": "#252D35",
        "secondary": "#59636D",
        "border": "#D7E0DC",
        "field_border": "#BFCDC7",
        "hover": "#E6ECE9",
        "selection": "#D2E6DB",
        "accent": "#087A59",
        "bar_bg": "#D7DBDA",
        "connected": "#087A59",
        "warning": "#A87A00",
    },
    "neon": {
        "background": "#000000",
        "card": "#070B12",
        "text": "#FFFFFF",
        "secondary": "#A9B4C4",
        "border": "#223042",
        "field_border": "#2F5073",
        "hover": "#10243A",
        "selection": "#133257",
        "accent": "#00C2FF",
        "bar_bg": "#1B2733",
        "connected": "#60CCD5",
        "warning": "#FFB020",
    },
    "copper": {
        "background": "#1E130D",
        "card": "#23150C",
        "text": "#FFFFFF",
        "secondary": "#8C8780",
        "border": "#382418",
        "field_border": "#5A2F13",
        "hover": "#2E1B10",
        "selection": "#4A2A14",
        "accent": "#FFA94D",
        "bar_bg": "#3C3029",
        "connected": "#5ECF9D",
        "warning": "#C98A4A",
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
BATTERY_COLOR_UNKNOWN_LIGHT = "#59636D"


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
