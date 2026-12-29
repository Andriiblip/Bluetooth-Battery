# Щоб оновлення програми не змінювало налаштувань користувача.
#
# Налаштування лежать у реєстрі Windows, і файли програми їх не зачіпають.
# Але значення, якого користувач не міняв, там немає: програма бере
# стандартне. Якщо в новій версії стандартне інше, налаштування «скинулося» б.
# Тому стандартні значення теж записуємо.

from interface.desktop_widget import DEFAULT_SIZE
from pages.page_settings import DEFAULT_THEME
from updates.updates import parse_version

# Ключ -> стандартне значення. Нове налаштування з вибором додавати й сюди
DEFAULTS = {
    "theme": DEFAULT_THEME,
    "device_sort": "charge",
    "charge_place": "taskbar",
    "widget/enabled": False,
    "widget/size": DEFAULT_SIZE,
    **{f"notifications/{level}": True for level in (50, 20, 10, 5)},
}


def keep_user_settings(settings, seen_version):
    """seen_version — версія, яку відкривали минулого разу, або None.

    Викликати до того, як програма прочитає налаштування.
    """

    # До 1.5.2 вибору порядку не було: якщо рядки перетягували, він «Вручну»
    if (
        not settings.contains("device_sort")
        and settings.value("device_order")
        and (parse_version(seen_version) or ()) < (1, 5, 2)
    ):
        settings.setValue("device_sort", "manual")

    for key, value in DEFAULTS.items():
        if not settings.contains(key):
            settings.setValue(key, value)
