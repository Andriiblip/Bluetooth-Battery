# Сторінка "Історія заряду": графік за добу або тиждень, витрата, прогноз
# і останнє заряджання. Відкривається з меню «⋯» на сторінці «Пристрої».
#
# HistoryPageMixin підмішується в BluetoothMonitor (window.py).
# Самі дані збирає battery_history.py.

import time
from datetime import datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import FluentIcon, TransparentToolButton
from qfluentwidgets.common.font import getFont

from interface.app_theme import CHARGE_NOW_LEVEL, battery_color
from interface.device_icons import asleep_label, detect_device_type
from battery.battery_forecast import duration_text
from translation.language import keep_translated, tr
from pages.page_devices import address_key, make_scroll_page, page_header
from interface.widgets import ElidedLabel, KeyboardFocus, PillButton

HOUR = 3600
DAY = 24 * HOUR

NO_VALUE = "—"

# Менша перерва на графіку (у пікселях) непомітна: лінію не розриваємо
MIN_GAP_PX = 3

DAY_NAMES = ("пн", "вт", "ср", "чт", "пт", "сб", "нд")


def day_name(moment):
    return tr(DAY_NAMES[moment.weekday()])


def when_text(timestamp, now, today=True):
    """«сьогодні, 21:40», «вчора, 21:40» або «23.12, 21:40».

    today=False: сьогоднішній час — без слова «сьогодні».
    """

    moment = datetime.fromtimestamp(timestamp)
    days = (datetime.fromtimestamp(now).date() - moment.date()).days
    clock = moment.strftime("%H:%M")

    if days == 0:
        return tr("сьогодні, {time}", time=clock) if today else clock

    if days == 1:
        return tr("вчора, {time}", time=clock)

    return moment.strftime("%d.%m, %H:%M")


def rate_text(rate):
    """Витрата словами. rate — відсотків за секунду."""

    hourly = rate * HOUR

    if hourly >= 1:
        return tr("≈ {count}% за годину", count=round(hourly))

    daily = rate * DAY

    if daily >= 1:
        return tr("≈ {count}% за день", count=round(daily))

    return tr("менше 1% за день")


def draw_bolt(painter, x, y, color):
    """Блискавка з центром у точці (x, y)."""

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawPolygon(QPolygonF([
        QPointF(x + 1.5, y - 6), QPointF(x - 4, y + 1), QPointF(x - 0.5, y + 1),
        QPointF(x - 1.5, y + 6), QPointF(x + 4, y - 1), QPointF(x + 0.5, y - 1),
    ]))


class HistoryChart(KeyboardFocus, QWidget):
    """Графік заряду. Курсор або стрілки ← і → показують заряд у цю мить."""

    HEIGHT = 228

    LEFT = 44
    RIGHT_MARGIN = 12
    TOP = 40
    BOTTOM = 168
    STRIP_Y = 176
    TIMES_Y = 186
    LEGEND_Y = 204

    def __init__(self, parent=None):

        super().__init__(parent)

        self.setFixedHeight(self.HEIGHT)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._history = None
        self._head = ""
        self._span = DAY
        self._now = 0.0
        self._colors = None
        self._theme = "dark"
        # Час, на який показує курсор, або None
        self._cursor = None

    def set_colors(self, colors, theme):
        self._colors = colors
        self._theme = theme
        self.update()

    def set_data(self, history, head, span, now):

        if span != self._span:
            self._cursor = None

        self._history = history
        self._head = head
        self._span = span
        self._now = now

        if self._cursor is not None and self._cursor < now - span:
            self._cursor = None

        self._describe()
        self.update()

    # -------------------------
    # Курсор
    # -------------------------

    def reset_cursor(self):
        self._set_cursor(None)

    def _set_cursor(self, moment):

        if moment is not None:
            moment = min(max(moment, self._now - self._span), self._now)

        if moment != self._cursor:
            self._cursor = moment
            self._describe()
            self.update()

    def _describe(self):
        # Те саме, що вгорі графіка, — для екранного диктора
        self.setAccessibleDescription(self.head_text())

    def _has_line(self):
        return self._history is not None and self._history.has_changes()

    def head_text(self):

        if self._cursor is None or not self._has_line():
            return self._head

        moment = datetime.fromtimestamp(self._cursor)
        level = self._level_at(self._cursor)

        return (
            f"{day_name(moment)}, {moment:%H:%M} · "
            + (tr("немає даних") if level is None else f"{level}%")
        )

    def _level_at(self, moment):

        for session in reversed(self._history.sessions):

            if session["points"][0][0] <= moment:

                if moment > session["end"]:
                    return None

                return next(
                    level for start, level in reversed(session["points"])
                    if start <= moment
                )

        return None

    def mouseMoveEvent(self, event):

        x = event.position().x()

        if self.LEFT <= x <= self._right():
            self._set_cursor(
                self._now - self._span * (self._right() - x)
                / (self._right() - self.LEFT)
            )
        else:
            self._set_cursor(None)

    def leaveEvent(self, event):
        self._set_cursor(None)
        super().leaveEvent(event)

    def focusOutEvent(self, event):
        self._set_cursor(None)
        super().focusOutEvent(event)

    def keyPressEvent(self, event):

        step = self._span / 96
        cursor = self._now if self._cursor is None else self._cursor

        moment = {
            Qt.Key.Key_Left: cursor - step,
            Qt.Key.Key_Right: cursor + step,
            Qt.Key.Key_PageUp: cursor - 8 * step,
            Qt.Key.Key_PageDown: cursor + 8 * step,
            Qt.Key.Key_Home: self._now - self._span,
            Qt.Key.Key_End: self._now,
        }.get(event.key())

        if moment is None or not self._has_line():
            super().keyPressEvent(event)
        else:
            self._set_cursor(moment)

    # -------------------------
    # Малювання
    # -------------------------

    def _right(self):
        return self.width() - self.RIGHT_MARGIN

    def _x(self, moment):
        return self._right() - (
            (self._now - moment) * (self._right() - self.LEFT) / self._span
        )

    def _y(self, level):
        return self.BOTTOM - level * (self.BOTTOM - self.TOP) / 100

    def _text(
        self, painter, rect, text, color="secondary", size=11, bold=False,
        align=Qt.AlignmentFlag.AlignLeft
    ):
        painter.setFont(getFont(
            size, QFont.Weight.DemiBold if bold else QFont.Weight.Normal
        ))
        painter.setPen(QColor(self._colors[color]))
        painter.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter, text)

    def _dots(self):
        """Перо для пунктиру «немає даних»."""

        pen = QPen(
            QColor(self._colors["secondary"]), 2,
            Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.RoundCap
        )
        pen.setDashPattern([0.01, 2.6])

        return pen

    def paintEvent(self, event):

        if self._colors is None:
            return

        c = self._colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.setPen(
            QPen(QColor(c["accent"]), 2) if self.shows_focus()
            else Qt.PenStyle.NoPen
        )
        painter.setBrush(QColor(c["card"]))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)

        self._text(
            painter, QRectF(12, 10, self.width() - 24, 20), self.head_text(),
            "text", 13, True
        )
        self._draw_grid(painter)

        if self._has_line():
            self._draw_history(painter)
            self._draw_cursor(painter)
            self._draw_legend(painter)
            return

        area = QRectF(self.LEFT, 78, self._right() - self.LEFT, 20)
        center = Qt.AlignmentFlag.AlignHCenter
        self._text(
            painter, area, tr("Збираємо дані"), "text", 14, True, center
        )
        self._text(
            painter, area.translated(0, 22),
            tr("Графік з'явиться, коли заряд зміниться"), size=12, align=center
        )

    def _draw_grid(self, painter):

        right = Qt.AlignmentFlag.AlignRight
        grid = QPen(QColor(self._colors["border"]), 1)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        for level in (0, 50, 100):
            y = self._y(level)
            painter.setPen(grid)
            painter.drawLine(QPointF(self.LEFT, y), QPointF(self._right(), y))
            self._text(
                painter, QRectF(0, y - 8, self.LEFT - 6, 16), f"{level}%",
                align=right
            )

        for moment, text, left, width in self._time_marks():

            x = self._x(moment.timestamp())

            if x > self.LEFT:
                painter.setPen(grid)
                painter.drawLine(QPointF(x, self.TOP), QPointF(x, self.BOTTOM))

            if text:
                self._text(
                    painter, QRectF(left, self.TIMES_Y, width, 16), text,
                    align=Qt.AlignmentFlag.AlignHCenter
                )

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Нижче цієї лінії програма просить зарядити пристрій
        low = QPen(QColor(battery_color(0, self._theme)), 1.5)
        low.setDashPattern([4, 3])
        y = self._y(CHARGE_NOW_LEVEL)
        painter.setPen(low)
        painter.drawLine(QPointF(self.LEFT, y), QPointF(self._right(), y))
        self._text(
            painter, QRectF(0, y - 9, self.LEFT - 6, 16), f"{CHARGE_NOW_LEVEL}%",
            align=right
        )

    def _time_marks(self):
        """Вертикальні лінії: (час, підпис, лівий край і ширина підпису)."""

        week = self._span > DAY
        start = datetime.fromtimestamp(self._now - self._span)
        end = datetime.fromtimestamp(self._now)
        day = start.replace(hour=0, minute=0, second=0, microsecond=0)

        while day <= end:

            following = day + timedelta(days=1)

            if week:
                # Назва дня — посередині між його лініями
                left = max(self._x(day.timestamp()), self.LEFT)
                width = min(self._x(following.timestamp()), self._right()) - left
                yield day, day_name(day) if width >= 24 else "", left, width
            else:
                for hour in (0, 6, 12, 18):
                    mark = day.replace(hour=hour)
                    x = self._x(mark.timestamp())
                    if self.LEFT <= x <= self._right():
                        # Підпис не виходить за край картки
                        left = min(x - 20, self.width() - 42)
                        yield mark, f"{hour:02}:00", left, 40

            day = following

    def _draw_history(self, painter):

        c = self._colors
        area = QRectF(
            self.LEFT, self.TOP - 4, self._right() - self.LEFT + 1,
            self.TIMES_Y - self.TOP + 4
        )
        since = self._now - self._span

        painter.save()
        painter.setClipRect(area)

        fill = QColor(c["accent"])
        fill.setAlpha(40)
        line = QPen(
            QColor(c["accent"]), 2, Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
        )

        # (час, заряд) кінця попереднього відрізка
        previous = None

        for session in self._history.sessions:

            points = session["points"]

            if session["end"] >= since:

                steps = QPolygonF()
                first = QPointF(self._x(points[0][0]), self._y(points[0][1]))

                if previous is not None:
                    before = QPointF(self._x(previous[0]), self._y(previous[1]))
                    if first.x() - before.x() < MIN_GAP_PX:
                        steps.append(before)
                    else:
                        painter.setPen(self._dots())
                        painter.drawLine(before, first)

                level = None

                for moment, value in points:
                    x = self._x(moment)
                    if level is not None:
                        steps.append(QPointF(x, self._y(level)))
                    steps.append(QPointF(x, self._y(value)))
                    level = value

                steps.append(QPointF(self._x(session["end"]), self._y(level)))

                under = QPainterPath(QPointF(steps[0].x(), self.BOTTOM))
                for index in range(steps.size()):
                    under.lineTo(steps[index])
                under.lineTo(steps[steps.size() - 1].x(), self.BOTTOM)
                painter.fillPath(under, fill)

                painter.setPen(line)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPolyline(steps)

            previous = (session["end"], points[-1][1])

        for charge in self._history.charges():

            if charge.end < since:
                continue

            left = self._x(charge.start)
            width = max(4.0, self._x(charge.end) - left)

            if charge.unseen:
                # Заряджали десь у цей час: точніше невідомо
                painter.setPen(QPen(QColor(c["connected"]), 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(c["connected"]))

            painter.drawRoundedRect(QRectF(left, self.STRIP_Y, width, 4), 2, 2)

            # Біля правого краю блискавка стає ліворуч від смужки
            bolt = left + width + 8
            if bolt + 4 > self._right():
                bolt = max(left, self.LEFT) - 8
            draw_bolt(painter, bolt, self.STRIP_Y + 2, c["connected"])

        painter.restore()

    def _draw_cursor(self, painter):

        if self._cursor is None:
            return

        c = self._colors
        x = self._x(self._cursor)

        painter.setPen(QPen(QColor(c["secondary"]), 1))
        painter.drawLine(QPointF(x, self.TOP), QPointF(x, self.BOTTOM))

        level = self._level_at(self._cursor)

        if level is not None:
            painter.setPen(QPen(QColor(c["card"]), 2))
            painter.setBrush(QColor(c["accent"]))
            painter.drawEllipse(QPointF(x, self._y(level)), 5, 5)

    def _draw_legend(self, painter):

        y = self.LEGEND_Y

        draw_bolt(painter, self.LEFT + 6, y + 8, self._colors["connected"])
        self._text(
            painter, QRectF(self.LEFT + 16, y, 90, 16), tr("заряджали"), size=12
        )
        painter.setPen(self._dots())
        painter.drawLine(
            QPointF(self.LEFT + 106, y + 8), QPointF(self.LEFT + 126, y + 8)
        )
        self._text(
            painter, QRectF(self.LEFT + 133, y, 120, 16), tr("немає даних"),
            size=12
        )


class HistoryCard(QFrame):
    """Картка під графіком: назва, значення й пояснення."""

    def __init__(self, title):
        """title — функція, що повертає назву поточною мовою."""

        super().__init__()

        self.setObjectName("settingRow")
        self.setFixedHeight(72)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 5, 12, 5)
        layout.setSpacing(0)

        self.title = ElidedLabel()
        self.value = ElidedLabel()
        self.hint = ElidedLabel()

        self.title.setFont(getFont(12))
        self.value.setFont(getFont(18, QFont.Weight.DemiBold))
        self.hint.setFont(getFont(12))

        for label in (self.title, self.value, self.hint):
            layout.addWidget(label)

        keep_translated(lambda: self.title.setText(title()))

    def set_text(self, value, hint):

        self.value.setText(value)
        self.hint.setText(hint)

        # Довгий текст видно повністю в підказці
        self.setToolTip(f"{value}\n{hint}" if value != NO_VALUE else "")

    def set_colors(self, colors):
        self.title.set_color(colors["secondary"])
        self.value.set_color(colors["text"])
        self.hint.set_color(colors["secondary"])


class HistoryPageMixin:
    """Усе, що стосується сторінки "Історія заряду"."""

    def init_history_page(self):

        # Ключ пристрою, чию історію показано
        self.history_device = None
        self.history_span = DAY

        back = TransparentToolButton(FluentIcon.LEFT_ARROW)
        back.setFixedSize(32, 32)
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        keep_translated(lambda: back.setToolTip(tr("Назад")))
        keep_translated(lambda: back.setAccessibleName(tr("Назад")))
        back.clicked.connect(lambda: self.switchTo(self.dashboard))

        self.history_title = ElidedLabel()
        self.history_title.setFont(getFont(18, QFont.Weight.DemiBold))

        self.history_scroll, layout = make_scroll_page(
            self.history_page,
            page_header(None, self.history_title, back=back)
        )
        layout.setSpacing(12)

        spans = QHBoxLayout()
        spans.setSpacing(8)
        group = QButtonGroup(self)

        for span, text in (
            (DAY, lambda: tr("Доба")), (7 * DAY, lambda: tr("Тиждень"))
        ):
            button = PillButton()
            keep_translated(
                lambda button=button, text=text: button.setText(text())
            )
            button.setFixedSize(120, 32)
            button.setCheckable(True)
            button.setChecked(span == self.history_span)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda _=False, span=span: self.choose_history_span(span)
            )
            group.addButton(button)
            spans.addWidget(button)

        spans.addStretch()
        layout.addLayout(spans)

        self.history_chart = HistoryChart()
        keep_translated(
            lambda: self.history_chart.setAccessibleName(tr("Графік заряду"))
        )
        layout.addWidget(self.history_chart)

        self.history_rate = HistoryCard(lambda: tr("Витрата зараз"))
        self.history_forecast = HistoryCard(lambda: tr("Прогноз"))
        self.history_charge = HistoryCard(lambda: tr("Останнє заряджання"))
        self.history_full = HistoryCard(lambda: tr("Повного заряду"))

        self.history_cards = (
            self.history_rate, self.history_forecast,
            self.history_charge, self.history_full,
        )

        cards = QGridLayout()
        cards.setSpacing(8)
        for index, card in enumerate(self.history_cards):
            cards.addWidget(card, index // 2, index % 2)
        cards.setColumnStretch(0, 1)
        cards.setColumnStretch(1, 1)
        layout.addLayout(cards)
        layout.addStretch()

    def has_history(self, key):
        """Чи показувати «Історія заряду» в меню пристрою."""

        return self.history.device(address_key(key)).is_fine()

    def open_history_page(self, key):
        """Меню «⋯» → «Історія заряду»."""

        if key not in self.card_devices:
            return

        self.history_device = key
        self.history_chart.reset_cursor()
        self.show_history()
        self.history_scroll.verticalScrollBar().setValue(0)
        self.switchTo(self.history_page)
        self.history_page.setFocus()

    def choose_history_span(self, span):
        self.history_span = span
        self.show_history()

    def show_history(self):
        """Свіжі дані на сторінці: після відкриття й кожного опитування."""

        key = self.history_device
        device = self.card_devices.get(key)

        # Пристрій міг зникнути, поки сторінка відкрита: лишаємо, що було
        if device is None:
            return

        now = time.time()
        history = self.history.device(address_key(key))
        connected = device.get("status") == "Connected"
        fresh = address_key(key) not in self.stale_keys
        kind, _label = detect_device_type(device.get("name"), device.get("kind"))
        asleep = asleep_label(device, kind) if connected else ""

        self.history_title.setText(self.shown_name(key, device))
        self.history_title.setToolTip(self.history_title.text())
        self.history_chart.set_data(
            history, self.history_head(history, connected, fresh, now, asleep),
            self.history_span, now
        )
        self.fill_history_cards(address_key(key), history, connected, now)

    def history_head(self, history, connected, fresh, now, asleep=""):

        level = history.level()

        if level is None:
            return tr("Немає даних")

        if asleep:
            return tr("{state} · востаннє {level}%", state=asleep, level=level)

        if connected and history.open and fresh:
            return tr("Зараз {level}%", level=level)

        seen = when_text(history.last_seen(), now, today=False)

        if connected:
            return tr("Востаннє {level}%, {time}", level=level, time=seen)

        return tr(
            "Не підключено · востаннє {level}%, {time}", level=level, time=seen
        )

    def fill_history_cards(self, key, history, connected, now):

        few = tr("замало даних")
        usual = history.usual()
        charging = connected and self.forecasts.is_charging(key)

        rate = self.forecasts.rate(key) if connected else None
        # Поки пристрій заряджається чи відключений, показуємо чому
        state = (
            tr("не підключено") if not connected
            else tr("заряджається") if charging
            else few
        )

        self.history_rate.set_text(
            rate_text(rate) if rate else NO_VALUE,
            tr("звичайно {rate}", rate=rate_text(usual.rate)) if usual
            else tr("від останнього заряджання") if rate
            else state
        )

        left = self.forecast_text(key) if connected else ""

        self.history_forecast.set_text(
            left or NO_VALUE,
            state if not left
            else tr("за теперішньої витрати") if rate
            else tr("за звичайної витрати")
        )

        charges = history.charges()

        if charges:
            last = charges[-1]
            self.history_charge.set_text(
                tr("заряджається") if charging
                else when_text(last.end, now),
                tr("з {low}% до {high}%", low=last.low, high=last.high)
            )
        else:
            self.history_charge.set_text(NO_VALUE, few)

        self.history_full.set_text(
            duration_text(usual.remaining(100)) if usual else NO_VALUE,
            tr("зазвичай вистачає") if usual else few
        )

    def apply_history_page_theme(self):

        c = self.theme_colors()

        self.history_title.set_color(c["text"])
        self.history_chart.set_colors(c, self.theme_key())

        for card in self.history_cards:
            card.set_colors(c)

    # -------------------------
    # «Налаштування» → «Історія заряду»
    # -------------------------

    def confirm_clear_history(self):
        self.ask(
            tr("Очистити історію заряду?"),
            tr("Графіки всіх пристроїв буде видалено. "
            "Прогноз якийсь час буде менш точним."),
            tr("Очистити"), tr("Скасувати"),
            lambda yes: self.clear_history() if yes else None
        )

    def clear_history(self):

        cleared = self.history.clear()
        self.redraw_last_devices()
        self.show_message(
            tr("Історію заряду очищено") if cleared
            else tr("Не вдалося очистити історію заряду")
        )
