# «Що нового»: один раз після оновлення показує зміни нової версії.

from translation.language import current_language, tr
from updates.updates import APP_VERSION, parse_version

# Перед новим випуском додати сюди зміни під тим самим номером, що й
# APP_VERSION в updates.py. Кожен рядок — окремий пункт у списку.
# Те саме англійською — у CHANGES_EN нижче
CHANGES = {
    "1.7.4": (
        "Якщо пристрій на донглі заснув або вимкнений, біля його заряду з'являється місяць: у вікні, на панелі задач і в треї",
        "У віконці з трею за низького заряду написано «Зарядіть»",
        "Якщо заряд не вдалося оновити, видно, за який час показано дані",
        "Дві миші з майже однаковим зарядом тепер видно окремо",
        "Програма використовує менше пам'яті та рідше звертається до колонок і телефонів",
    ),
    "1.7.3": (
        "Після перемикання з панелі задач значки в треї одразу стоять у правильному порядку",
        "Якщо Windows не знає заряду Bluetooth-миші чи клавіатури, програма питає сам пристрій",
        "Пошкоджені дані прогнозу більше не зупиняють оновлення списку пристроїв",
    ),
    "1.7.2": (
        "Після нового сполучення програма сама прибирає старий запис того самого пристрою",
        "У пошуку більше немає зайвих записів: пристроїв, яких немає поруч, і вже підключеної миші",
        "Якщо Windows не бачить Bluetooth-адаптера, програма прямо про це повідомляє",
    ),
    "1.7.1": (
        "Повернуто світлу тему, кремова теж лишилася",
        "Подвійний клік по значку програми знову відкриває велике вікно",
        "Якщо частину пристроїв не вдалося оновити, решта однаково показує свіжий заряд, а ті, що не оновилися, стають сірими",
    ),
    "1.7.0": (
        "Пристрої можна переставляти перетягуванням і в малому вікні програми",
        "Порядок пристроїв, який ви задали вручну, одразу діє на панелі задач, у системному треї та у віджеті",
        "Кнопка «Підключити» тепер може й сполучити пристрій, якщо він ще не сполучений або давно не підключався",
        "PIN-код для підключення пристрою можна ввести просто у програмі",
        "Налаштування більше не злітають після оновлення програми",
    ),
    "1.6.1": (
        "У вікні програми з'явилася кнопка закриття, яка лишається на місці під час прокручування",
        "Вікно програми більше не закривається, коли з'являється або зникає будь-яке сповіщення",
        "Після двох швидких кліків по значку велике вікно програми більше не блимає",
    ),
    "1.6.0": (
        "Заряд пристроїв видно просто на панелі задач (Windows 11)",
        "Bluetooth можна вмикати й вимикати у програмі",
        "Пристрої можна відключати й підключати знову, а у списку видно всі пристрої, сполучені з Windows",
        "Для кожного пристрою можна задати свою назву, сповіщення та місце показу",
        "З'явилися прогноз часу роботи та історія заряду з графіком (потребує часу для калібрування, на деяких пристроях, які передають дані некоректно, може бути похибка)",
        "Програма показує заряд бездротових мишей, клавіатур і навушників, підключених через донгл (експериментально)",
    ),
    "1.5.3": (
        "Під час підключення й видалення пристрою видно, що дія ще триває",
        "Повідомлення про успішне підключення більше не зникає завчасно",
        "У пошуку пристрої з однаковими назвами легше розрізнити за адресою",
        "Якщо автозапуск не вдалося змінити, програма про це повідомляє",
        "Під час керування клавіатурою видно, який елемент вибрано",
    ),
    "1.5.2": (
        "Додано англійську мову: її можна вибрати в налаштуваннях",
        "Пристрій із найнижчим зарядом автоматично стає першим у списку",
        "Порядок пристроїв можна вибрати: за зарядом або вручну",
        "Світлу тему замінено на кремову",
        "Виправлено положення знака оновлення",
    ),
    "1.5.1": (
        "Значки пристроїв у треї впорядковано за зарядом: найнижчий зліва",
        "Повторний запуск відкриває вікно програми, а не ще одну копію",
        "Старий запис пристрою більше не з'являється, поки пристрій підключений",
        "Програма швидше запускається, займає менше місця й пам'яті",
    ),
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

# Для тих, хто вибрав англійську. Якщо версії тут немає, вікно запропонує
# подивитися зміни на GitHub
CHANGES_EN = {
    "1.7.4": (
        "If a device connected via a dongle is asleep or turned off, a moon appears with its battery level: in the window, on the taskbar, and in the system tray",
        "The tray window displays \"Charge now\" when the battery is low",
        "If the battery level could not be updated, you can see what time the data is from",
        "Two mice with nearly identical battery levels are now displayed separately",
        "The app uses less memory and contacts speakers and phones less often",
    ),
    "1.7.3": (
        "After switching from the taskbar, the icons in the system tray immediately appear in the correct order",
        "If Windows does not know the battery level of a Bluetooth mouse or keyboard, the program queries the device itself",
        "Corrupted forecast data no longer prevents the device list from updating",
    ),
    "1.7.2": (
        "After a new pairing, the app automatically removes the old entry for that same device",
        "The search results no longer include unnecessary entries: devices that aren't nearby and a mouse that's already connected",
        "If Windows does not detect a Bluetooth adapter, the app will notify you directly",
    ),
    "1.7.1": (
        "The light theme has been restored, and the cream theme is still available",
        "Double-clicking the app icon reopens the large window",
        "If some devices could not be updated, the rest still show the current battery level, while those that were not updated turn gray",
    ),
    "1.7.0": (
        "Devices can be rearranged by dragging and dropping, even in the app's small window",
        "The order of devices that you set manually takes effect immediately in the taskbar, the system tray, and the widget",
        "The 'Connect' button can now also pair the device if it is not yet paired or has not been connected for a long time",
        "You can enter the PIN code to connect the device directly in the app",
        "Settings no longer get reset after updating the app",
    ),
    "1.6.1": (
        "A close button has appeared in the app window and remains in place when scrolling",
        "The program window no longer closes when a notification appears or disappears",
        "After two quick clicks on the icon, the large app window no longer flickers",
    ),
    "1.6.0": (
        "Device battery levels are visible right on the taskbar (Windows 11)",
        "You can turn Bluetooth on and off in the app",
        "Devices can be disconnected and reconnected, and the list shows all devices paired with Windows",
        "For each device, you can set a custom name, notifications, and display location",
        "Battery life forecast and charge history with a chart are now available (calibration takes some time; on some devices that transmit data incorrectly, there may be an error)",
        "The app displays the battery levels of wireless mice, keyboards, and headphones connected via a dongle (experimental)",
    ),
        "1.5.3": (
        "When connecting or removing a device, you can see that the action is still in progress",
        "The message about a successful connection no longer disappears prematurely",
        "When searching for devices with identical names, it's easier to distinguish them by their address",
        "If the startup settings can't be changed, the program will notify you",
        "When using the keyboard, you can see which item is selected",
    ),
    "1.5.2": (
        "English language support has been added: you can select it in the settings",
        "The device with the lowest battery level automatically moves to the top of the list",
        "You can sort the devices by battery level or manually",
        "The light theme has been replaced with a cream theme",
        "The position of the update icon has been corrected",
    ),
    "1.5.1": (
        "Tray icons are sorted by charge: the lowest is on the left",
        "Starting the app again opens its window instead of a second copy",
        "An old record of a device no longer appears while the device is connected",
        "The app starts faster and takes up less space and memory",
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
    changes = (
        CHANGES_EN if current_language() == "en" else CHANGES
    ).get(APP_VERSION)

    if not changes:
        return tr("Список змін є на сторінці випуску на GitHub.")

    return "\n\n".join(f"•  {change}" for change in changes)
