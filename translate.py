
from pathlib import Path
from datetime import datetime
import shutil

# Шлях до файлу програми
project_dir = Path(__file__).parent
window_file = project_dir / "window.py"

if not window_file.exists():
    print("Помилка: файл window.py не знайдено!")
    input("Натисни Enter для виходу...")
    raise SystemExit

# Резервна копія
backup_file = project_dir / (
    f"window_backup_{datetime.now():%Y%m%d_%H%M%S}.py"
)

shutil.copy2(window_file, backup_file)

# Читаємо код
code = window_file.read_text(encoding="utf-8")

# Переклад написів інтерфейсу
translations = {
    '"Bluetooth Device Monitor"': '"Монітор Bluetooth-пристроїв"',
    '"Configure application preferences"': '"Налаштуйте параметри програми"',
    '"Startup"': '"Автозапуск"',
    '"Launch at Windows startup"': '"Запускати разом із Windows"',
    '"Automatically launch the monitor when Windows starts."':
        '"Автоматично запускати програму під час запуску Windows."',

    '"Bluetooth Devices"': '"Bluetooth-пристрої"',
    '"Monitor your connected Bluetooth devices"':
        '"Стежте за підключеними Bluetooth-пристроями"',
    '"Connected devices"': '"Підключений пристрій"',
    '"Checking..."': '"Перевірка..."',
    '"Not found"': '"Не знайдено"',
    '"PG Superfight not detected"':
        '"Пристрій PG Superfight не виявлено"',
    '"Connected"': '"Підключено"',
    '"Disconnected"': '"Відключено"',
    '"Battery level"': '"Рівень заряду"',
    '"Waiting for device..."': '"Очікування пристрою..."',
    '"Last update: Waiting..."': '"Останнє оновлення: очікування..."',
    '"Last update: "': '"Останнє оновлення: "',
    '"Loading devices..."': '"Завантаження пристроїв..."',
    '"Updating devices..."': '"Оновлення пристроїв..."',
    '"Windows devices: "': '"Пристроїв у Windows: "',
    '"Bluetooth LE device"': '"Пристрій Bluetooth LE"',

    '"Test notification"': '"Перевірити сповіщення"',
    '"Notification settings"': '"Налаштування сповіщень"',

    '"Bluetooth Scanner"': '"Пошук Bluetooth-пристроїв"',
    '"Discover nearby Bluetooth Low Energy devices"':
        '"Пошук пристроїв Bluetooth поблизу"',
    '"Ready to scan"': '"Готовий до пошуку"',
    '"Scan devices"': '"Знайти пристрої"',
    '"Device name"': '"Назва пристрою"',
    '"Bluetooth address"': '"Bluetooth-адреса"',
    '"Signal (RSSI)"': '"Рівень сигналу (RSSI)"',
    '"Scanning..."': '"Виконується пошук..."',
    'f"Found: {self.table.rowCount()} devices"':
        'f"Знайдено: {self.table.rowCount()} пристроїв"',
    '"No devices found"': '"Пристроїв не знайдено"',
    '"Unknown address"': '"Невідома адреса"',
    '"Unknown device"': '"Невідомий пристрій"',
    '"Unknown"': '"Невідомо"',

    'f"Windows error: {error}"': 'f"Помилка Windows: {error}"',
    'f"Error: {error}"': 'f"Помилка: {error}"',
    '"Settings will be available in a future update."':
        '"Ця функція з’явиться в наступному оновленні."',

    '"PG Superfight: залишилося 50% заряду."':
        '"PG Superfight: залишилося 50% заряду."',
    '"PG Superfight: залишилося 20% заряду."':
        '"PG Superfight: залишилося 20% заряду."',
    '"PG Superfight: залишилося 10% заряду!"':
        '"PG Superfight: залишилося 10% заряду!"',
}

# Виконуємо заміни
for old, new in translations.items():
    code = code.replace(old, new)

# Зберігаємо результат
window_file.write_text(code, encoding="utf-8")

print("Переклад завершено!")
print(f"Резервна копія: {backup_file.name}")
print("Файл window.py успішно оновлено.")

input("Натисни Enter для виходу...")
