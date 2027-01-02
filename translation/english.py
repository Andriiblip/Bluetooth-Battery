# Англійський переклад: український текст -> англійський (див. language.py).
# Те, що стоїть у {дужках}, має лишитися без змін.

ENGLISH = {
    # Сторінки й меню
    "Пристрої": "Devices",
    "Налаштування": "Settings",
    "Вихід": "Exit",
    "Назад": "Back",
    "Закрити віконце": "Close the window",
    "Програма працюватиме далі": "The app will continue to run",
    "Закрити повідомлення": "Close notification",
    "Скасувати": "Cancel",
    "Повторити": "Retry",
    "Оновити": "Update",
    "Оновити список": "Refresh list",
    "Сховати віджет": "Hide widget",

    # Типи пристроїв
    "Миша": "Mouse",
    "Миша {model}": "Mouse {model}",
    "Донгл 2,4 ГГц": "2.4 GHz dongle",
    "Навушники": "Headphones",
    "Клавіатура": "Keyboard",
    "Телефон": "Phone",
    "Колонка": "Speaker",
    "Смартгодинник": "Smartwatch",
    "Геймпад": "Gamepad",
    "Bluetooth-пристрій": "Bluetooth device",
    "Пристрій": "Device",
    "Невідомий пристрій": "Unknown device",
    "Без назви": "Unnamed",
    "Невідома адреса": "Unknown address",

    # Список пристроїв
    "Підключити": "Connect",
    "Підключити {name}": "Connect {name}",
    "Дії з пристроєм": "Device actions",
    "Дії з пристроєм {name}": "Actions for {name}",
    "Додати": "Add",
    "Додати пристрій": "Add device",
    "Немає підключених пристроїв": "No connected devices",
    "Увімкніть пристрій або додайте новий": "Turn on a device or add a new one",
    "Не підключені ({count})": "Not connected ({count})",
    "Зарядіть": "Charge now",
    "Дані за {time}": "Data from {time}",
    "Дані застаріли": "Data is out of date",
    "Не оновлено": "Not updated",
    "Немає даних": "No data",
    "Спить або вимкнена": "Asleep or turned off",
    "Спить або вимкнений": "Asleep or turned off",
    "Сплять або вимкнені": "Asleep or turned off",
    "Показано останній відомий заряд": "The last known battery level is displayed",
    "Відключити пристрій": "Disconnect device",
    "Відключити": "Disconnect",
    "Відключити {name}?": "Disconnect {name}?",
    "Цей пристрій не працюватиме, доки не підключиться знову. "
    "Щоб повернути його, скористайтеся ним або натисніть «Підключити».":
        "This device won't work until it reconnects. "
        "To bring it back, use the device or click “Connect”.",
    "{name}: відключення…": "{name}: disconnecting…",
    "Забути пристрій": "Forget device",
    "Прибрати зі списку": "Remove from list",
    "{name}: підключення…": "{name}: connecting…",
    "{name}: видалення…": "{name}: deleting…",
    "{name}: прибрано зі списку.": "{name}: removed from the list.",
    "Забути {name}?": "Forget {name}?",
    "Пристрій буде видалено з Windows і з цього списку. "
    "Щоб користуватися ним знову, його треба буде підключити "
    "кнопкою «Додати пристрій» або в Параметрах Windows.":
        "The device will be removed from Windows and from this list. "
        "To use it again, connect it with the “Add device” button "
        "or in Windows Settings.",
    "Забути": "Forget",

    # Стан оновлення даних
    "Оновлення пристроїв…": "Updating devices…",
    "Оновлено о {time}": "Updated at {time}",
    "Невідома помилка": "Unknown error",
    "Не вдалося отримати дані": "Couldn't get data",
    "Не вдалося оновити. Дані за {time}": "Couldn't update. Data from {time}",
    "Windows не відповіла вчасно": "Windows didn't respond in time",

    # Трей і віджет
    "{text}\nДані за {time}": "{text}\nData from {time}",
    "{text}. Зарядіть": "{text}. Charge now",
    "{name}: немає даних": "{name}: no data",

    # Прогноз часу роботи
    "ще менше години": "less than 1 h left",
    "ще ≈ {count} год": "≈ {count} h left",
    "ще ≈ {count} дні": "≈ {count} days left",
    "ще ≈ {count} днів": "≈ {count} days left",
    "ще понад 2 тижні": "more than 2 weeks left",
    "менше години": "less than 1 h",
    "≈ {count} год": "≈ {count} h",
    "≈ {count} дні": "≈ {count} days",
    "≈ {count} днів": "≈ {count} days",
    "понад 2 тижні": "more than 2 weeks",
    "Прогноз з'явиться, коли заряд знизиться":
        "The estimate will appear when the battery level drops",
    "приблизно": "approximately",
    "Bluetooth Battery: віджет": "Bluetooth Battery: widget",
    "Bluetooth Battery: немає підключених пристроїв":
        "Bluetooth Battery: no connected devices",
    "Bluetooth Battery: підключено {devices}, заряд невідомий":
        "Bluetooth Battery: {devices} connected, charge unknown",

    # Сповіщення про заряд
    "Заряд знижується": "Battery is going down",
    "Низький заряд": "Low battery",
    "Критичний заряд": "Critical battery",
    "Майже розряджено": "Almost empty",
    "{device_name}: залишилося {battery_level}% заряду{ending}":
        "{device_name}: {battery_level}% battery left{ending}",

    # Додавання пристрою
    "Параметри Bluetooth": "Bluetooth settings",
    "Параметри Bluetooth у Windows": "Bluetooth settings in Windows",
    "Шукати": "Search",
    "Шукаємо пристрої поруч": "Searching for nearby devices",
    "Увімкніть на пристрої режим сполучення. Це триває близько 10 секунд.":
        "Turn on pairing mode on the device. This takes about 10 seconds.",
    "Не вдалося виконати пошук": "Search failed",
    "Перевірте, чи ввімкнено Bluetooth": "Check that Bluetooth is turned on",
    "Windows не бачить Bluetooth-адаптера":
        "Windows cannot detect the Bluetooth adapter",
    "Перевірте його в Диспетчері пристроїв, а USB-адаптер під'єднайте знову":
        "Check it in Device Manager and reconnect the USB adapter",
    "Пристроїв не знайдено": "No devices found",
    "Увімкніть на пристрої режим сполучення":
        "Turn on pairing mode on the device",
    "Поруч": "Nearby",
    "Уже підключені": "Already connected",
    "Немає потрібного пристрою? Увімкніть на ньому режим сполучення "
    "й натисніть «Шукати».":
        "Can't see your device? Turn on its pairing mode "
        "and click “Search”.",
    "{name}\nАдреса: {address}\nСигнал: {signal}":
        "{name}\nAddress: {address}\nSignal: {signal}",
    "невідомий": "unknown",
    "слабкий": "weak",
    "середній": "fair",
    "добрий": "good",
    "сильний": "strong",
    "{word} ({rssi} дБм)": "{word} ({rssi} dBm)",
    "Підключено": "Connected",
    "Не сполучено": "Not paired",
    "Сполучено, не підключено": "Paired, not connected",
    "Не підключено": "Not connected",
    "Сполучено": "Paired",
    "Стан невідомий": "Status unknown",
    "Підключення… Підтвердьте на пристрої, якщо попросить":
        "Connecting… Confirm on the device if asked",
    " · у списку": " · in the list",
    "Додано": "Added",
    "PIN-код: {pin}": "PIN: {pin}",
    "Введіть PIN-код": "Enter your PIN",
    "PIN-код": "PIN",
    "Щоб підключити «{name}», введіть його PIN-код.":
        "To connect “{name}”, enter its PIN.",
    "Код зазвичай указано в інструкції до пристрою. "
    "Найчастіше це 0000 або 1234.":
        "The code is usually listed in the device's user manual. "
        "Most often, it is 0000 or 1234.",
    "Введіть або підтвердьте його на пристрої":
        "Enter or confirm it on the device",
    "{message} Додано до списку.": "{message} Added to the list.",

    # Результати підключення й видалення
    "Пристрій підключено.": "Device connected.",
    "Пристрій уже підключено.": "The device is already connected.",
    "Пристрій уже сполучений з Windows.":
        "The device is already paired with Windows.",
    "Пристрій не готовий. Увімкніть на ньому режим сполучення й спробуйте ще раз.":
        "The device isn't ready. Turn on its pairing mode and try again.",
    "Не вдалося підключити пристрій.": "Couldn't connect the device.",
    "Пристрій відхилив підключення.": "The device rejected the connection.",
    "Пристрій уже підключений до іншого комп'ютера чи телефону.":
        "The device is already in use by another computer or phone.",
    "Помилка Bluetooth-адаптера.": "Bluetooth adapter error.",
    "Час на підтвердження минув. Спробуйте ще раз.":
        "Confirmation timed out. Try again.",
    "Цей пристрій потрібно підключати через Параметри Windows.":
        "This device has to be connected in Windows Settings.",
    "Не вдалося підтвердити підключення (неправильний PIN?).":
        "Couldn't confirm the connection (wrong PIN?).",
    "Windows не підтримує цей пристрій.": "Windows doesn't support this device.",
    "Пристрій не підтримує потрібний рівень захисту.":
        "The device doesn't support the required security level.",
    "Windows не дала дозволу на підключення.":
        "Windows didn't allow the connection.",
    "Пристрій надіслав некоректні дані.": "The device sent invalid data.",
    "Підключення скасовано.": "Connection canceled.",
    "Підключення вже виконується.": "Already connecting.",
    "Цей пристрій вимагає ввести PIN. Підключіть його через Параметри Windows.":
        "This device needs a PIN. Connect it in Windows Settings.",
    "Підключення відхилено.": "Connection rejected.",
    "Пристрій уже сполучений з іншим пристроєм. Скиньте його сполучення.":
        "The device is paired with another device. Reset its pairing.",
    "Пристрій видалено з Windows.": "The device was removed from Windows.",
    "Пристрій уже не сполучений з Windows.":
        "The device is no longer paired with Windows.",
    "Видалення вже виконується.": "Already removing.",
    "Windows не дала дозволу видалити пристрій.":
        "Windows didn't allow the device to be removed.",
    "Не вдалося видалити пристрій.": "Couldn't remove the device.",
    "Некоректна Bluetooth-адреса: {address}":
        "Invalid Bluetooth address: {address}",
    "Пристрій не знайдено. Переконайтеся, що він увімкнений "
    "і в режимі сполучення.":
        "Device not found. Make sure it is turned on and in pairing mode.",
    "Windows не може підключити цей пристрій звідси. "
    "Спробуйте через Параметри Windows.":
        "Windows can't connect this device from here. "
        "Try Windows Settings.",
    "Windows не змогла підключитися. Увімкніть пристрій, тримайте його "
    "поруч і спробуйте ще раз.":
        "Windows couldn't connect. Turn the device on, keep it nearby "
        "and try again.",
    "Windows не дала перезапустити аудіослужби (код {code}). "
    "Спробуйте через Параметри Windows.":
        "Windows didn't allow restarting the audio services (code {code}). "
        "Try Windows Settings.",
    "Цей пристрій підключається сам: увімкніть його або натисніть "
    "на ньому кнопку.":
        "This device connects by itself: turn it on or press a button on it.",
    "Пристрій не сполучений з Windows. Натисніть «Підключити», щоб сполучити.":
        "The device isn't paired with Windows. Click “Connect” to pair it.",
    "Поруч є кілька пристроїв із такою назвою. Виберіть потрібний "
    "за допомогою кнопки «Додати».":
        "There are several devices with this name listed nearby. "
        "Select the one you want using the “Add” button.",
    "Сполучити {name} знову?": "Pair {name} again?",
    "Якщо пристроєм давно не користувалися або його скинули, "
    "сполучіть його знову. Спершу ввімкніть на ньому режим "
    "сполучення. Windows видалить старе сполучення і створить нове.":
        "If the device hasn't been used in a while or has been reset, "
        "pair it again. First, turn on pairing mode on the device. "
        "Windows will remove the old pairing and create a new one.",
    "Сполучити": "Pair",
    "Пристрій відключено.": "The device is disconnected.",
    "Пристрій уже відключено.": "The device is already disconnected.",
    "Пристрій одразу підключився знову. "
    "Щоб він лишався відключеним, вимкніть його.":
        "The device reconnected immediately. "
        "To keep it disconnected, turn it off.",
    "Windows не дала відключити цей пристрій. Вимкніть його кнопкою на корпусі.":
        "Windows didn't allow disconnecting this device. "
        "Turn it off with the button on the device itself.",
    "Помилка Windows: {error}": "Windows error: {error}",

    # Налаштування
    "Сповіщення": "Notifications",
    "Сповіщення про низький заряд": "Low battery notifications",
    "Коли заряд опускається до порогу": "When the charge drops to a set level",
    "Сповіщати за {level}% заряду": "Notify at {level}% charge",
    "Оформлення": "Appearance",
    "Тема програми": "App theme",
    "Тема: {name}": "Theme: {name}",
    "Темна": "Dark",
    "Світла": "Light",
    "Кремова": "Cream",
    "Мідна": "Copper",
    "Мова": "Language",
    "Порядок пристроїв": "Device order",
    "Найнижчий заряд завжди вгорі": "The lowest charge is always on top",
    "Перетягуйте рядки мишею": "Drag the rows with the mouse",
    "За зарядом": "By charge",
    "Вручну": "Manual",
    "Віджет": "Widget",
    "Віджет заряду": "Battery widget",
    "Значки пристроїв поверх усіх вікон": "Device icons on top of all windows",
    "Розмір віджета": "Widget size",
    "Розмір віджета: {name}": "Widget size: {name}",
    "Розмір віджета від 0 до 100": "Widget size from 0 to 100",
    "Малий": "Small",
    "Середній": "Medium",
    "Великий": "Large",
    "Запуск": "Startup",
    "Запускати разом із Windows": "Start with Windows",
    "Не вдалося змінити автозапуск": "Unable to change the startup settings",
    "Після входу в систему": "After you sign in",

    # Оновлення програми
    "Оновлення": "Updates",
    "Версія {version}": "Version {version}",
    "Доступна версія {version}": "Version {version} is available",
    "Налаштування. Доступна версія {version}":
        "Settings. Version {version} is available",
    "Зараз встановлено {version}": "You have {version}",
    "Нові версії виходять на GitHub": "New versions come out on GitHub",
    "Перевірити": "Check",
    "Перевірити оновлення": "Check for updates",
    "Відкрити на GitHub": "Open on GitHub",
    "Перевіряємо…": "Checking…",
    "Завантажуємо…": "Downloading…",
    "Завантажуємо… {percent}%": "Downloading… {percent}%",
    "Розпаковуємо…": "Unpacking…",
    "Перезапускаємо…": "Restarting…",
    "У вас найновіша версія": "You have the latest version",
    "Немає зв'язку з GitHub": "Can't reach GitHub",
    "Випусків на GitHub не знайдено": "No releases found on GitHub",
    "Помилка GitHub, спробуйте пізніше": "GitHub error, try again later",
    "Немає доступу до диска": "Can't access the disk",
    "Не вдалося записати файл на диск": "Couldn't write the file to disk",
    "Завантаження перервалося": "The download was interrupted",
    "Архів оновлення пошкоджений": "The update archive is damaged",
    "Архів оновлення неповний": "The update archive is incomplete",
    "Не вдалося розпакувати оновлення": "Couldn't unpack the update",
    "Не вдалося запустити встановлення": "Couldn't start the installation",
    "Не вдалося встановити оновлення": "Couldn't install the update",

    # Де показувати заряд
    "Біля годинника": "Next to the clock",
    "Показувати заряд": "Show battery level",
    "Показувати заряд: {place}": "Show battery level: {place}",
    "На панелі задач": "On the taskbar",
    "У треї": "In the system tray",
    "Пристрої поруч із треєм": "Devices next to the system tray",
    "Окремий значок для кожного пристрою": "A separate icon for each device",
    "Зараз не вміщується, тому заряд у треї":
        "It doesn't fit right now, so the charge is shown in the system tray",
    "Панель задач: лише у Windows 11": "Taskbar: Windows 11 only",

    # Налаштування пристрою
    "Налаштувати пристрій": "Configure device",
    "Скинути": "Reset",
    "Назва": "Name",
    "Назва пристрою": "Device name",
    "Загальні": "General",
    "Свої": "Custom",
    "Вимкнено": "Off",
    "Загальні пороги: {levels}%": "General thresholds: {levels}%",
    "Загальні сповіщення вимкнено": "General notifications are turned off",
    "Без сповіщень для цього пристрою": "No notifications for this device",
    "Сповіщати за {levels}%": "Notify at {levels}%",
    "Сповіщати нижче 100% і за {levels}%": "Notify below 100% and at {levels}%",
    "Сповіщати, щойно стане менше 100%":
        "Notify as soon as the charge drops below 100%",
    "Вибрано порогів: {count}": "Thresholds selected: {count}",
    "Виберіть хоча б один поріг": "Select at least one threshold",
    "Сповіщень не буде, доки немає даних про заряд":
        "No notifications until battery data is available",
    "Де показувати": "Where to display",
    "На панелі задач або в треї": "On the taskbar or in the system tray",
    "Значок з'явиться, коли буде заряд":
        "The icon appears once there is battery data",
    "У віджеті": "In the widget",
    "Значок поверх усіх вікон": "Icon on top of all windows",
    "Налаштування пристрою скинуто": "Device settings have been reset",
    "Bluetooth Battery: значки пристроїв приховано":
        "Bluetooth Battery: device icons are hidden",
    "Усі пристрої приховано": "All devices are hidden",

    # Історія заряду
    "Історія заряду": "Battery history",
    "Доба": "Day",
    "Тиждень": "Week",
    "пн": "Mon",
    "вт": "Tue",
    "ср": "Wed",
    "чт": "Thu",
    "пт": "Fri",
    "сб": "Sat",
    "нд": "Sun",
    "сьогодні, {time}": "today, {time}",
    "вчора, {time}": "yesterday, {time}",
    "≈ {count}% за годину": "≈ {count}% per hour",
    "≈ {count}% за день": "≈ {count}% per day",
    "менше 1% за день": "less than 1% per day",
    "немає даних": "no data",
    "заряджали": "charged",
    "Збираємо дані": "Collecting data",
    "Графік з'явиться, коли заряд зміниться":
        "The chart will appear when the level changes",
    "Графік заряду": "Battery level chart",
    "Витрата зараз": "Current usage",
    "Прогноз": "Forecast",
    "Останнє заряджання": "Last charge",
    "Повного заряду": "A full charge",
    "Зараз {level}%": "Currently {level}%",
    "{state} · востаннє {level}%": "{state} · last seen at {level}%",
    "Востаннє {level}%, {time}": "Last seen at {level}%, {time}",
    "Не підключено · востаннє {level}%, {time}":
        "Not connected · last seen at {level}%, {time}",
    "замало даних": "not enough data",
    "не підключено": "not connected",
    "заряджається": "charging",
    "звичайно {rate}": "usually {rate}",
    "від останнього заряджання": "since the last charge",
    "за теперішньої витрати": "at current usage",
    "за звичайної витрати": "at normal usage",
    "з {low}% до {high}%": "from {low}% to {high}%",
    "зазвичай вистачає": "usually lasts",
    "Графіки пристроїв": "Device charts",
    "Зберігаються лише на цьому комп'ютері": "Stored only on this computer",
    "Очистити": "Clear",
    "Очистити історію заряду": "Clear battery history",
    "Очистити історію заряду?": "Clear the battery history?",
    "Графіки всіх пристроїв буде видалено. "
    "Прогноз якийсь час буде менш точним.":
        "The charts for all devices will be removed. "
        "The forecast will be less accurate for a while.",
    "Історію заряду очищено": "Battery history has been cleared",
    "Не вдалося очистити історію заряду": "Couldn't clear the battery history",

    # Перемикач Bluetooth
    "Увімкнено": "On",
    "Вмикаємо…": "Turning on…",
    "Вимикаємо…": "Turning off…",
    "Bluetooth вимкнено": "Bluetooth is turned off",
    "Пристрої з'являться, коли його ввімкнути":
        "Devices will appear when you turn it on",
    "Увімкнути Bluetooth": "Turn on Bluetooth",
    "Вимкнути Bluetooth?": "Turn off Bluetooth?",
    "Вимкнути": "Turn off",
    "Відключаться: {names}.": "Will be disconnected: {names}.",
    "Миша й клавіатура не працюватимуть, доки ви не ввімкнете "
    "Bluetooth знову.":
        "The mouse and keyboard won't work until you turn Bluetooth back on.",
    "Миша не працюватиме, доки ви не ввімкнете Bluetooth знову.":
        "The mouse won't work until you turn Bluetooth back on.",
    "Клавіатура не працюватиме, доки ви не ввімкнете Bluetooth знову.":
        "The keyboard won't work until you turn Bluetooth back on.",
    "Миша й клавіатура, підключені через Bluetooth, не "
    "працюватимуть, доки ви не ввімкнете його знову.":
        "A mouse and keyboard connected via Bluetooth won't work "
        "until you turn it back on.",
    "Windows не дала змінити стан Bluetooth. "
    "Спробуйте в Параметрах Windows.":
        "Windows didn't allow changing the Bluetooth state. "
        "Try Windows Settings.",

    # «Що нового» і підказка про значок
    "Програму оновлено до {version}": "Updated to {version}",
    "Що нового": "What's new",
    "Що нового у версії {version}": "What's new in version {version}",
    "Зрозуміло": "Got it",
    "Список змін є на сторінці випуску на GitHub.":
        "See the list of changes on the GitHub release page.",
    "Заряд біля годинника": "Charge next to the clock",
    "Як показати": "Show me how",
    "Показувати заряд біля годинника?": "Show the charge next to the clock?",
    "Windows 10 може сховати значок програми під стрілкою «^». "
    "Щоб заряд було видно завжди, відкрийте параметри панелі задач, "
    "перейдіть до вибору значків і ввімкніть Bluetooth Battery. "
    "Або просто перетягніть значок зі стрілки «^» до годинника.":
        "Windows 10 may hide the app icon under the “^” arrow. "
        "To always see the charge, open the taskbar settings, "
        "go to the icon selection and turn on Bluetooth Battery. "
        "Or just drag the icon from the “^” arrow to the clock.",
    "Відкрити параметри": "Open settings",
    "Не зараз": "Not now",
}
