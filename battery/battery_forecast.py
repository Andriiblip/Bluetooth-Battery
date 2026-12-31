# Прогноз часу роботи: скільки ще протримається пристрій.
#
# Заряд знижується сходинками, тож міряємо час між двома зниженнями.
# Рахуємо лише час, коли пристрій підключений, а програма працює.
# Дані лежать у QSettings: forecasts/<адреса пристрою>.
#
# Витрату від останнього заряджання порівнюємо зі звичайною
# за минулі дні (див. battery_history.py).

import json
import math
import time
from dataclasses import asdict, dataclass
from urllib.parse import quote

from translation.language import current_language, tr

SETTINGS_GROUP = "forecasts"

# Довша перерва між опитуваннями: пристрій чи комп'ютер були вимкнені
MAX_GAP_S = 120
# Поки знизилося менше, прогноз був би вгадуванням
MIN_DROP = 2
MIN_TIME_S = 600
# Старіші дані поступово втрачають вагу: важить, як пристроєм
# користуються останнім часом
RECENT_DROP = 30
# Як часто зберігати час, поки заряд не змінюється
SAVE_INTERVAL_S = 300
# Наскільки час має вийти за межу, щоб напис змінився: «6 год» і «7 год»
# не мають миготіти
TEXT_MARGIN = 0.05
# Після стількох відсотків теперішня витрата важить стільки ж, як звичайна
TRUST_DROP = 10

HOUR = 3600
DAY = 24 * HOUR


@dataclass
class Discharge:
    """Як розряджається один пристрій від останнього заряджання."""

    level: int = 0
    # На скільки відсотків знизився заряд і за який час
    drop: int = 0
    time: float = 0.0
    # Розмір останньої сходинки й час після неї
    step: int = 1
    since: float = 0.0
    # Чи бачили ми, коли саме почався теперішній рівень
    edge: bool = False

    def is_valid(self):
        """Чи всі значення є числами: дані в реєстрі могли пошкодитися."""

        return all(
            isinstance(value, (int, float)) and math.isfinite(value)
            for value in asdict(self).values()
        )

    def add(self, level, seconds):
        """level: новий заряд. seconds: скільки пристрій працював після
        попереднього виклику, або None, якщо ми цього не бачили.

        True, якщо рівень змінився.
        """

        # Зріст на 1% буває й без заряджання: пристрої міряють неточно
        if level > self.level + 1 or level == 100:
            changed = level != self.level
            self.__init__(level=level)
            return changed

        if seconds is not None:
            self.since += seconds

        if level >= self.level:
            return False

        if self.edge and seconds is not None:
            self.drop += self.level - level
            self.time += self.since

            if self.drop > RECENT_DROP:
                self.time *= RECENT_DROP / self.drop
                self.drop = RECENT_DROP

        self.step = self.level - level
        self.level = level
        self.since = 0.0
        self.edge = seconds is not None

        return True

    def rate(self):
        """Відсотків за секунду, або None, якщо даних замало."""

        if self.drop < MIN_DROP or self.time < MIN_TIME_S or self.level == 100:
            return None

        # Теперішня сходинка вже довша за звичайну: розряджається повільніше
        return min(
            self.drop / self.time,
            (self.drop + self.step) / (self.time + self.since)
        )

    def remaining(self):
        """Скільки секунд роботи лишилося, або None, якщо даних замало."""

        rate = self.rate()

        return None if rate is None else max(0.0, self.level / rate - self.since)


class BatteryForecasts:
    """Прогнози всіх пристроїв. key — адреса пристрою (див. address_key)."""

    def __init__(self, settings, history=None):

        self._settings = settings
        # Без історії прогноз рахуємо лише від останнього заряджання
        self._history = history
        self._devices = {}
        # Коли бачили пристрій підключеним і коли зберегли його дані
        self._seen = {}
        self._saved = {}
        # Що зараз написано (див. _amount)
        self._shown = {}
        # Ключ -> чи заряджається: лише для пристроїв, які самі це кажуть
        self._charging = {}

    def update(self, levels, charging=None, unknown=()):
        """Свіжі дані опитування. levels: ключ -> заряд підключених пристроїв.

        charging: ключ -> чи заряджається, якщо пристрій сам це повідомляє.
        unknown: пристрої, які цього разу не вдалося опитати.
        """

        now = time.time()
        self._charging = charging or {}

        if self._history is not None:
            self._history.update(levels, now, unknown)

        # Пристрій відключили: наступного разу час рахуємо заново
        for key in [
            key for key in self._seen if key not in levels and key not in unknown
        ]:
            del self._seen[key]
            self._save(key, now)

        for key, level in levels.items():

            device = self._device(key, level)
            gap = now - self._seen.get(key, now - MAX_GAP_S - 1)
            self._seen[key] = now

            changed = device.add(level, gap if 0 <= gap <= MAX_GAP_S else None)

            if changed or abs(now - self._saved.get(key, 0)) > SAVE_INTERVAL_S:
                self._save(key, now)

    def text(self, key):
        """«ще ≈ 6 год» або порожній рядок, коли прогнозу немає."""

        seconds = self.remaining(key)

        if seconds is None:
            self._shown.pop(key, None)
            return ""

        shown = self._shown.get(key)

        if shown not in (
            _amount(seconds * (1 - TEXT_MARGIN)), _amount(seconds * (1 + TEXT_MARGIN))
        ):
            shown = self._shown[key] = _amount(seconds)

        return _amount_text(*shown)

    def remaining(self, key):
        """Скільки секунд роботи лишилося, або None."""

        device = self._devices.get(key)

        if device is None or self.is_charging(key):
            return None

        current = device.remaining()
        usual = self._usual(key)

        if usual is None:
            return current

        # Скільки заряду вже минуло в теперішній сходинці, видно з часу
        expected = max(
            usual.remaining(device.level) - device.since,
            usual.remaining(max(0, device.level - device.step))
        )

        if not current or not expected:
            return expected if current is None else current

        # Що довше стежимо від заряджання, то більше віримо теперішній витраті
        trust = device.drop / (device.drop + TRUST_DROP)

        return 1 / (trust / current + (1 - trust) / expected)

    def rate(self, key):
        """Теперішня витрата, відсотків за секунду, або None."""

        device = self._devices.get(key)

        return None if device is None or self.is_charging(key) else device.rate()

    def is_charging(self, key):

        # Відповідь самого пристрою точніша за здогад з історії
        if key in self._charging:
            return self._charging[key]

        return self._history is not None and self._history.device(key).is_charging()

    def _usual(self, key):

        if self._history is None:
            return None

        history = self._history.device(key)

        return history.usual() if history.is_fine() else None

    def save(self):

        now = time.time()

        for key in self._devices:
            self._save(key, now)

        if self._history is not None:
            self._history.save(now)

    def forget(self, key):

        for values in (self._devices, self._seen, self._saved, self._shown):
            values.pop(key, None)

        self._settings.remove(self._path(key))

        if self._history is not None:
            self._history.forget(key)

    @staticmethod
    def _path(key):
        return f"{SETTINGS_GROUP}/{quote(key, safe='')}"

    def _device(self, key, level):

        if key not in self._devices:
            try:
                saved = json.loads(self._settings.value(self._path(key), "") or "{}")
                device = Discharge(**saved) if saved else Discharge(level=level)
                # Пошкоджені дані мають виявитися тут, а не під час показу
                if not device.is_valid():
                    raise ValueError("у збережених даних не числа")
                device.remaining()
            except (TypeError, ValueError, ArithmeticError):
                device = Discharge(level=level)

            self._devices[key] = device

        return self._devices[key]

    def _save(self, key, now):
        self._saved[key] = now
        self._settings.setValue(
            self._path(key), json.dumps(asdict(self._devices[key]))
        )


def _amount(seconds):
    """Округлений униз час: (одиниця, кількість)."""

    if seconds < HOUR:
        return "less", 0

    if seconds < 10 * HOUR:
        return "hours", int(seconds // HOUR)

    if seconds < 2 * DAY:
        return "hours", int(seconds // (5 * HOUR)) * 5

    if seconds < 14 * DAY:
        return "days", int(seconds // DAY)

    return "more", 0


def duration_text(seconds):
    """«≈ 16 год»: те саме, що в прогнозі, але без слова «ще»."""

    unit, count = _amount(seconds)

    if unit == "less":
        return tr("менше години")

    if unit == "more":
        return tr("понад 2 тижні")

    if unit == "hours":
        return tr("≈ {count} год", count=count)

    if current_language() == "uk" and count < 5:
        return tr("≈ {count} дні", count=count)

    return tr("≈ {count} днів", count=count)


def _amount_text(unit, count):

    if unit == "less":
        return tr("ще менше години")

    if unit == "more":
        return tr("ще понад 2 тижні")

    if unit == "hours":
        return tr("ще ≈ {count} год", count=count)

    if current_language() == "uk" and count < 5:
        return tr("ще ≈ {count} дні", count=count)

    return tr("ще ≈ {count} днів", count=count)
