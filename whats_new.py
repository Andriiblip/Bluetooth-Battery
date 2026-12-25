# «Що нового»: один раз після оновлення показує зміни нової версії.

from updates import APP_VERSION, parse_version

# Перед новим випуском додати сюди зміни під тим самим номером, що й
# APP_VERSION в updates.py. Кожен рядок — окремий пункт у списку
CHANGES = {
    "1.5.0": (
        "Програма тепер повністю працює у віконці трею, усі основні функції збережено",
        "Прибрано прозорість вікна",
        "Розмір віджета можна змінити: три готові розміри й повзунок",
        "Пристрої можна міняти місцями перетягуванням",
        "Оновлено значок у треї: колір показує рівень заряду",
        "У меню трею (права кнопка миші) додано «Налаштування»",
    ),
    "1.4.0": (
        "Додано сповіщення про оновлення",
    ),
    "1.3.0": (
        "Додано вікно змін після оновлення",
    ),
}

# Версії до цієї включно ще не запам'ятовували свій номер
FIRST_KNOWN_VERSION = "1.1.0"

SEEN_VERSION_KEY = "seen_version"

def was_updated(settings):
    """Чи відкрито новішу версію, ніж минулого разу.

    Викликати до того, як програма збереже інші налаштування: за порожніми
    налаштуваннями видно, що її запущено вперше.
    """

    current = parse_version(APP_VERSION)
    seen = settings.value(SEEN_VERSION_KEY)

    if seen is None and settings.allKeys():
        seen = FIRST_KNOWN_VERSION

    if seen is not None and (parse_version(seen) or ()) < current:
        return True

    # Перший запуск, та сама версія або повернення до старішої
    mark_seen(settings)
    return False


def mark_seen(settings):
    settings.setValue(SEEN_VERSION_KEY, APP_VERSION)


def changes_text():
    changes = CHANGES.get(APP_VERSION)

    if not changes:
        return "Список змін є на сторінці випуску на GitHub."

    return "\n\n".join(f"•  {change}" for change in changes)
