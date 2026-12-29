# Історія заряду: як він змінювався за останній місяць.
#
# На пристрій — один файл: %LOCALAPPDATA%\Bluetooth Battery\history\<адреса>.json
# У файлі відрізки часу, коли пристрій був підключений, а програма працювала:
#   [{"points": [[час, заряд], ...], "end": час}, ...]
# points — моменти, коли заряд змінився; end — коли його бачили востаннє.
#
# Чи пристрій заряджається, він сам не повідомляє: про це судимо за тим,
# що заряд росте.

import json
import logging
import os
from dataclasses import dataclass
from urllib.parse import quote

logger = logging.getLogger(__name__)

FILE_SUFFIX = ".json"
TEMPORARY_SUFFIX = FILE_SUFFIX + ".tmp"

HOUR = 3600
KEEP_S = 30 * 24 * HOUR

# Довша перерва між опитуваннями: пристрій чи комп'ютер були вимкнені
MAX_GAP_S = 120
# Як часто зберігати час, поки заряд не змінюється
SAVE_INTERVAL_S = 300

# Менший ріст — неточність вимірювання, а не заряджання
CHARGE_RISE = 3
# На скільки має впасти заряд, щоб вважати заряджання закінченим
CHARGE_END_DROP = 2
# Заряд ріс так недавно, що пристрій, мабуть, ще заряджається
CHARGING_NOW_S = 20 * 60

# Пристрої, що показують заряд грубіше (100–75–50%), історії не мають
MAX_STEP = 10
COARSE_STEP = 25

# Звичайну витрату рахуємо окремо для кожних 20% заряду: останні
# відсотки часто зникають швидше
BAND = 20
BANDS = 100 // BAND
USUAL_MIN_DROP = 10
USUAL_MIN_TIME_S = 2 * HOUR
BAND_MIN_DROP = 5
BAND_MIN_TIME_S = HOUR // 2
# Відрізок не може відрізнятися від середнього більше ніж у стільки разів
BAND_LIMIT = 4


@dataclass
class Charge:
    """Одне заряджання."""

    start: float
    end: float
    low: int
    high: int
    # Заряд виріс, поки ми пристрою не бачили: точний час невідомий
    unseen: bool


@dataclass
class Usual:
    """Звичайна витрата пристрою."""

    # Відсотків за секунду
    rate: float
    # Скільки секунд триває один відсоток на кожному відрізку
    percent_time: list

    def remaining(self, level):
        """Скільки секунд зазвичай працює пристрій із таким зарядом."""

        return sum(
            self.percent_time[(percent - 1) // BAND]
            for percent in range(1, level + 1)
        )


class DeviceHistory:
    """Історія одного пристрою."""

    def __init__(self, sessions=None):

        self.sessions = sessions or []
        # Чи триває останній відрізок
        self.open = False
        self.changed()

    def changed(self):
        self._charges = None
        self._usual = None

    def add(self, level, now):
        """Свіжий заряд. True, якщо він змінився або почався новий відрізок."""

        self._drop_future(now)

        last = self.sessions[-1] if self.sessions else None

        if not self.open or last is None or now - last["end"] > MAX_GAP_S:
            self._drop_old(now)
            self.sessions.append({"points": [[now, level]], "end": now})
            self.open = True
            self.changed()
            return True

        last["end"] = now

        if last["points"][-1][1] == level:
            return False

        last["points"].append([now, level])
        self.changed()

        return True

    def _drop_future(self, now):
        """Годинник комп'ютера перевели назад: пізніших записів бути не може."""

        if not self.sessions or self.sessions[-1]["end"] <= now:
            return

        kept = []

        for session in self.sessions:
            points = [point for point in session["points"] if point[0] <= now]
            if points:
                kept.append({"points": points, "end": min(session["end"], now)})

        self.sessions = kept
        self.open = False
        self.changed()

    def _drop_old(self, now):
        self.sessions = [
            session for session in self.sessions if session["end"] > now - KEEP_S
        ]

    def level(self):
        return self.sessions[-1]["points"][-1][1] if self.sessions else None

    def last_seen(self):
        return self.sessions[-1]["end"] if self.sessions else None

    def _levels(self):
        return [level for session in self.sessions for _, level in session["points"]]

    def has_changes(self):
        return len(set(self._levels())) > 1

    def is_fine(self):
        """Чи показує пристрій заряд досить дрібними кроками."""

        levels = sorted(set(self._levels()))

        if all(level % COARSE_STEP == 0 for level in levels):
            return False

        steps = [b - a for a, b in zip(levels, levels[1:])]

        return not steps or min(steps) <= MAX_STEP

    # -------------------------
    # Заряджання
    # -------------------------

    def _flat(self):
        """Усі точки поспіль: (час, заряд, кінець попереднього відрізка).

        Третє значення є лише в першої точки відрізка: перед нею перерва.
        """

        points = []
        previous = None

        for session in self.sessions:
            for index, (moment, level) in enumerate(session["points"]):
                points.append((moment, level, previous if index == 0 else None))
            previous = session["end"]

        return points

    def _find_charges(self):
        """Заряджання й номери точок, що до них належать."""

        points = self._flat()
        found = []
        low = high = None

        for index, (_, level, _) in enumerate(points):

            if high is None:
                if low is None or level <= points[low][1]:
                    low = index
                elif level - points[low][1] >= CHARGE_RISE:
                    high = index
                continue

            if level >= points[high][1]:
                # Рівно стільки ж — уже не ріст
                if level > points[high][1]:
                    high = index
            elif points[high][1] - level >= CHARGE_END_DROP:
                found.append((low, high))
                low, high = index, None

        if high is not None:
            found.append((low, high))

        charges = []

        for low, high in found:

            # Де заряд виріс найбільше: на очах чи за час перерви
            top = max(
                range(low + 1, high + 1),
                key=lambda index: points[index][1] - points[index - 1][1]
            )
            first = points[low + 1]
            unseen = points[top][2] is not None and (
                2 * (points[top][1] - points[top - 1][1])
                >= points[high][1] - points[low][1]
            )

            charges.append(Charge(
                # Перший ріст — після перерви: почали десь під час неї
                first[2] if first[2] is not None else first[0],
                points[high][0], points[low][1], points[high][1], unseen
            ))

        return charges, found

    def charges(self):

        if self._charges is None:
            self._charges = self._find_charges()

        return self._charges[0]

    def is_charging(self):
        """Чи схоже, що пристрій заряджається просто зараз."""

        charges = self.charges()

        if not self.open or not charges or self.level() == 100:
            return False

        points = self.sessions[-1]["points"]

        # Після перерви заряд уже більший: заряджання, мабуть, позаду
        return (
            len(points) > 1
            and points[-1][1] > points[-2][1]
            and charges[-1].end == points[-1][0]
            and self.last_seen() - points[-1][0] < CHARGING_NOW_S
        )

    # -------------------------
    # Звичайна витрата
    # -------------------------

    def usual(self):
        """Usual або None, якщо даних замало."""

        if self._usual is None:
            # Список, щоб запам'ятати й відповідь «даних замало»
            self._usual = [self._count_usual()]

        return self._usual[0]

    def _count_usual(self):

        self.charges()
        charging = {
            index
            for low, high in self._charges[1]
            for index in range(low, high + 1)
        }

        times = [0.0] * BANDS
        drops = [0] * BANDS
        index = -1

        for session in self.sessions:

            points = session["points"]

            for place, (moment, level) in enumerate(points):

                index += 1

                # Під час заряджання й одразу після нього (можливо, ще на
                # зарядці) пристрій витрачає не так, як звичайно
                if index in charging or level in (0, 100):
                    continue

                if place + 1 < len(points):
                    end, after = points[place + 1]
                else:
                    end, after = session["end"], level

                if after < level:
                    for percent in range(after + 1, level + 1):
                        times[(percent - 1) // BAND] += (end - moment) / (level - after)
                        drops[(percent - 1) // BAND] += 1
                else:
                    # Невеликий ріст — коливання: такий спад лічити двічі не можна
                    times[(level - 1) // BAND] += end - moment
                    drops[(level - 1) // BAND] -= after - level

        total_time, total_drop = sum(times), sum(drops)

        if total_drop < USUAL_MIN_DROP or total_time < USUAL_MIN_TIME_S:
            return None

        average = total_time / total_drop

        return Usual(1 / average, [
            min(max(time / drop, average / BAND_LIMIT), average * BAND_LIMIT)
            if drop >= BAND_MIN_DROP and time >= BAND_MIN_TIME_S else average
            for time, drop in zip(times, drops)
        ])


class BatteryHistory:
    """Історії всіх пристроїв. key — адреса пристрою (див. address_key)."""

    def __init__(self, folder):

        self._folder = folder
        self._devices = {}
        self._saved = {}

    def update(self, levels, now, unknown=()):
        """levels: ключ -> заряд підключених пристроїв.

        unknown: кого не вдалося опитати. Відрізок не закриваємо: якщо перерва
        затягнеться, це помітить DeviceHistory.add.
        """

        for key, device in self._devices.items():
            if device.open and key not in levels and key not in unknown:
                device.open = False
                self._save(key, now)

        for key, level in levels.items():
            if (
                self.device(key).add(level, now)
                or abs(now - self._saved.get(key, 0)) > SAVE_INTERVAL_S
            ):
                self._save(key, now)

    def device(self, key):

        if key not in self._devices:
            self._devices[key] = DeviceHistory(self._load(key))

        return self._devices[key]

    def save(self, now):
        for key, device in self._devices.items():
            if device.open:
                self._save(key, now)

    def forget(self, key):
        self._devices.pop(key, None)
        self._saved.pop(key, None)
        self._remove(self._path(key))

    def clear(self):
        """Стирає історію всіх пристроїв. False, якщо якийсь файл лишився."""

        self._devices.clear()
        self._saved.clear()

        try:
            names = os.listdir(self._folder)
        except FileNotFoundError:
            return True
        except OSError:
            logger.exception("Не вдалося прочитати теку історії заряду")
            return False

        return all([
            self._remove(os.path.join(self._folder, name))
            for name in names if name.endswith((FILE_SUFFIX, TEMPORARY_SUFFIX))
        ])

    # -------------------------
    # Файли
    # -------------------------

    def _path(self, key):
        return os.path.join(self._folder, quote(key, safe="") + FILE_SUFFIX)

    def _load(self, key):

        try:
            with open(self._path(key), encoding="utf-8") as file:
                return checked_sessions(json.load(file))
        except FileNotFoundError:
            return []
        except (OSError, ValueError, TypeError, KeyError):
            logger.exception("Історію заряду не прочитано, починаємо нову")
            return []

    def _save(self, key, now):

        self._saved[key] = now
        path = self._path(key)
        temporary = os.path.splitext(path)[0] + TEMPORARY_SUFFIX

        try:
            os.makedirs(self._folder, exist_ok=True)

            # Спершу поруч: якщо комп'ютер вимкнеться, стара історія вціліє
            with open(temporary, "w", encoding="utf-8") as file:
                json.dump(
                    [
                        {
                            "points": [
                                [round(moment), level]
                                for moment, level in session["points"]
                            ],
                            "end": round(session["end"]),
                        }
                        for session in self._devices[key].sessions
                    ],
                    file, separators=(",", ":")
                )

            os.replace(temporary, path)

        except OSError:
            logger.exception("Не вдалося зберегти історію заряду")

    @staticmethod
    def _remove(path):

        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError:
            logger.exception("Не вдалося стерти історію заряду")
            return False

        return True


def checked_sessions(data):
    """Відрізки з файлу. ValueError, якщо файл пошкоджено."""

    sessions = []
    previous = 0.0

    for item in data:

        points = []

        for moment, level in item["points"]:

            moment, level = float(moment), int(level)

            if not (previous <= moment and 0 <= level <= 100):
                raise ValueError("хибна точка")

            points.append([moment, level])
            previous = moment

        end = float(item["end"])

        # Зворотна умова відсіює й NaN
        if not points or not previous <= end < float("inf"):
            raise ValueError("хибний відрізок")

        sessions.append({"points": points, "end": end})
        previous = end

    return sessions
