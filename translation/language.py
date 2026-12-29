# Мова програми.
#
# Усі тексти в коді написані українською й проходять через tr(). Англійський
# переклад лежить в english.py: ключ — той самий український текст.
# Новий текст у програмі: загорнути в tr() і додати переклад в english.py.

from PySide6.QtCore import QLocale

from translation.english import ENGLISH

LANGUAGE_KEY = "language"

# Код мови -> її назва (назви мов не перекладаємо)
LANGUAGES = {
    "uk": "Українська",
    "en": "English",
}
DEFAULT_LANGUAGE = "uk"

_current = DEFAULT_LANGUAGE

# Дії, що задають постійні написи: повторюємо їх після зміни мови
_updates = []


def load_language(settings, first_run):
    """Вмикає збережену мову, а під час першого запуску вибирає її."""

    global _current

    saved = settings.value(LANGUAGE_KEY)

    if saved not in LANGUAGES:
        # Хто вже користувався програмою, бачив її українською
        saved = system_language() if first_run else DEFAULT_LANGUAGE
        settings.setValue(LANGUAGE_KEY, saved)

    _current = saved


def system_language():
    """Українська, якщо нею працює Windows, інакше англійська."""

    languages = QLocale.system().uiLanguages()

    return "uk" if languages and languages[0].startswith("uk") else "en"


def set_language(settings, code):
    """Зберігає мову й одразу оновлює постійні написи."""

    global _current

    _current = code
    settings.setValue(LANGUAGE_KEY, code)

    for update in _updates:
        update()


def keep_translated(update):
    """Задає напис зараз і після кожної зміни мови.

    Лише для віджетів, які живуть до закриття програми. Рядки списків
    після зміни мови створюються заново (див. apply_language у window.py).
    """

    _updates.append(update)
    update()


def current_language():
    return _current


def tr(text, /, **values):
    """Текст поточною мовою. values підставляються замість {назва}."""

    if _current == "en":
        text = ENGLISH.get(text, text)

    return text.format(**values) if values else text
