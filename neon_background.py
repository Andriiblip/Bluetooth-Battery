# Фон тем «Неон» і «Мідна»: чорне тло зі світними хвилями.
# Форма хвиль спільна для обох тем, різниться лише колірна палітра.
# Хвилі малюються програмно, окремих картинок для програми не потрібно.

import math

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

# Крива хвиль задана в пікселях макета, а область контенту макета
# (x, y, ширина, висота) потрібна, щоб перерахувати точки під будь-який розмір вікна
MOCKUP_CONTENT = (107, 72, 1429, 943)

# Кожна стрічка: верхня крива (з яскравою лінією) і глибина заливки під нею (в пікселях
# макета). taper: де заливка звужується до нуля ("both", "left", "right" або "none").
# glow: яскравість лінії (1.0 = найяскравіша), fade: [початок, кінець] згасання лінії
RIBBONS = [
    {   # тонка стрічка над основними, ліворуч знизу праворуч догори
        "top": [(190, 757), (520, 690), (900, 612), (1150, 572), (1350, 482),
                (1536, 410)],
        "depth": 70, "taper": "left", "glow": 0.5, "fade": (0.0, 0.0),
    },
    {   # основна яскрава хвиля
        "top": [(250, 890), (494, 804), (700, 776), (900, 818), (1070, 762),
                (1262, 646), (1454, 530), (1536, 505)],
        "depth": 115, "taper": "left", "glow": 1.0, "fade": (0.0, 0.0),
    },
    {   # нижня хвиля
        "top": [(302, 929), (494, 844), (700, 872), (878, 917), (1070, 878),
                (1326, 742), (1536, 662)],
        "depth": 95, "taper": "left", "glow": 0.75, "fade": (0.0, 0.0),
    },
    {   # хвиля вгорі праворуч (ближча до заголовка)
        "top": [(790, 246), (1006, 180), (1134, 117), (1250, 72)],
        "depth": 60, "taper": "both", "glow": 0.8, "fade": (0.0, 0.05),
    },
    {   # хвиля вгорі праворуч (до краю вікна)
        "top": [(1090, 246), (1262, 173), (1390, 126), (1536, 112)],
        "depth": 95, "taper": "left", "glow": 0.95, "fade": (0.0, 0.0),
    },
]

# Колірні палітри хвиль за назвою теми. Форма хвиль (RIBBONS) та сама,
# міняються лише кольори лінії, заливки й м'якого сяйва на фоні.
PALETTES = {
    "neon": {
        "background": "#000000",
        "line": "#14B4FF",        # основний колір світної лінії
        "line_core": "#B8EEFF",   # світла «серцевина» лінії
        "fill": "#0A5BD0",        # заливка стрічок
        "glow": [
            (1300, 170, 420, "#0B3F8F", 0.55),
            (1100, 720, 620, "#06306E", 0.50),
            (700, 900, 520, "#042552", 0.40),
            (950, 930, 460, "#0A4FA0", 0.30),
            (450, 640, 380, "#03204A", 0.30),
        ],
    },
    "copper": {
        "background": "#170F09",
        "line": "#E8872E",        # тепла мідно-помаранчева лінія
        "line_core": "#FFDCA0",   # світла «серцевина» лінії
        "fill": "#8A4318",        # мідна заливка стрічок
        "glow": [
            (1300, 170, 420, "#5A2A0C", 0.55),
            (1100, 720, 620, "#431D08", 0.50),
            (700, 900, 520, "#331505", 0.40),
            (950, 930, 460, "#55280D", 0.30),
            (450, 640, 380, "#2A1206", 0.30),
        ],
    },
    "light": {
        # Світла тема: ті самі стрічки, але як м'які пастельні смуги
        # без яскравої лінії сяйва (glow_line вимкнено) і без додаткового
        # фонового сяйва (glow порожній)
        "background": "#EEF2F1",
        "line": "#FFFFFF",
        "line_core": "#FFFFFF",
        "fill": "#8FBBA8",        # приглушена шавлієво-зелена заливка стрічок
        "glow": [],
        "glow_line": False,
        "fill_alpha": 0.38,
    },
}


def smooth_path(points):
    """Плавна крива через точки (Catmull-Rom, переведена в криві Безьє)."""

    path = QPainterPath(QPointF(*points[0]))

    for i in range(len(points) - 1):
        p0 = QPointF(*points[max(i - 1, 0)])
        p1 = QPointF(*points[i])
        p2 = QPointF(*points[i + 1])
        p3 = QPointF(*points[min(i + 2, len(points) - 1)])

        c1 = p1 + (p2 - p0) / 6
        c2 = p2 - (p3 - p1) / 6

        path.cubicTo(c1, c2, p2)

    return path


def reverse_points(points):
    return list(reversed(points))


def render_waves(width, height, dpr=1.0, palette="neon"):
    """Малює фон із хвилями. Повертає QImage розміром width x height (з урахуванням dpr)."""

    colors = PALETTES[palette]
    fill_alpha_scale = colors.get("fill_alpha", 1.0)
    draw_glow_line = colors.get("glow_line", True)

    width, height = max(1, int(width)), max(1, int(height))

    image = QImage(
        int(width * dpr), int(height * dpr),
        QImage.Format.Format_ARGB32_Premultiplied
    )
    image.setDevicePixelRatio(dpr)
    image.fill(QColor(colors["background"]))

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    cx, cy, cw, ch = MOCKUP_CONTENT

    def to_widget(points):
        return [((x - cx) / cw * width, (y - cy) / ch * height) for x, y in points]

    # М'яке сяйво за хвилями
    for (gx, gy, radius, color, alpha) in colors["glow"]:
        center = QPointF((gx - cx) / cw * width, (gy - cy) / ch * height)
        rad = radius / cw * width

        gradient = QRadialGradient(center, rad)
        start = QColor(color)
        start.setAlphaF(alpha)
        end = QColor(color)
        end.setAlphaF(0.0)
        gradient.setColorAt(0.0, start)
        gradient.setColorAt(1.0, end)

        painter.fillRect(QRectF(0, 0, width, height), QBrush(gradient))

    for ribbon in RIBBONS:

        top = to_widget(ribbon["top"])

        # Нижня межа заливки: верхня крива, зсунута вниз; на кінцях звужується
        count = len(top)
        bottom = []

        for i, (x, y) in enumerate(top):
            t = i / (count - 1)

            weight = math.sin(math.pi * t) ** 0.7
            if ribbon["taper"] == "left":
                weight = 1.0 if t > 0.5 else weight
            elif ribbon["taper"] == "right":
                weight = 1.0 if t < 0.5 else weight
            elif ribbon["taper"] == "none":
                weight = 1.0

            bottom.append((x, y + ribbon["depth"] / ch * height * weight))

        # Заливка між верхньою і нижньою межею
        shape = smooth_path(top)
        shape.connectPath(smooth_path(reverse_points(bottom)))
        shape.closeSubpath()

        bounds = shape.boundingRect()

        fill = QLinearGradient(bounds.topLeft(), bounds.bottomLeft())
        for stop, alpha in ((0.0, 0.95), (0.22, 0.50), (0.6, 0.14), (1.0, 0.0)):
            color = QColor(colors["fill"])
            color.setAlphaF(
                alpha * min(1.0, 0.35 + ribbon["glow"]) * fill_alpha_scale
            )
            fill.setColorAt(stop, color)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(fill))
        painter.drawPath(shape)

        if not draw_glow_line:
            continue

        # Світна лінія вздовж верхньої межі: багатошаровий ореол, лінія і серцевина
        line = smooth_path(top)
        span = line.boundingRect()

        def pen_for(color, alpha, thickness):
            gradient = QLinearGradient(span.left(), 0, span.right(), 0)

            fade_in, fade_out = ribbon["fade"]
            edge = QColor(color)
            edge.setAlphaF(0.0)
            body = QColor(color)
            body.setAlphaF(min(1.0, alpha * ribbon["glow"]))

            gradient.setColorAt(0.0, edge if fade_in > 0 else body)
            if fade_in > 0:
                gradient.setColorAt(fade_in, body)
            gradient.setColorAt(1.0 - fade_out, body)
            gradient.setColorAt(1.0, edge if fade_out > 0 else body)

            pen = QPen(QBrush(gradient), thickness)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            return pen

        painter.setBrush(Qt.BrushStyle.NoBrush)

        for color, alpha, thickness in (
            (colors["line"], 0.035, 30.0),
            (colors["line"], 0.05, 20.0),
            (colors["line"], 0.08, 13.0),
            (colors["line"], 0.13, 8.0),
            (colors["line"], 0.24, 4.5),
            (colors["line"], 0.70, 1.6),
            (colors["line_core"], 0.55, 0.8),
        ):
            painter.setPen(pen_for(color, alpha, thickness))
            painter.drawPath(line)

    painter.end()

    return image


class WaveCache:
    """Зберігає готові зображення фону, щоб не малювати їх щоразу."""

    def __init__(self, limit=4):
        self.limit = limit
        self.items = {}

    def get(self, width, height, dpr, palette):

        key = (int(width), int(height), round(dpr, 2), palette)

        if key not in self.items:

            if len(self.items) >= self.limit:
                self.items.pop(next(iter(self.items)))

            self.items[key] = render_waves(width, height, dpr, palette)

        return self.items[key]


WAVES = WaveCache()


class ThemedPage(QWidget):
    """Сторінка вікна. У темах з хвилями малює фон, в інших лишається прозорою."""

    def __init__(self, wave_palette, parent=None):
        super().__init__(parent)

        # Функція без аргументів: повертає назву палітри ("neon"/"copper")
        # або None/falsy, якщо хвилі зараз не потрібні
        self._wave_palette = wave_palette

        self._image = None
        self._image_palette = None

        # Під час зміни розміру показуємо старе зображення, розтягнуте,
        # а нове малюємо, коли користувач відпустить край вікна
        self._redraw = QTimer(self)
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(120)
        self._redraw.timeout.connect(self._refresh_image)

    def resizeEvent(self, event):
        super().resizeEvent(event)

        if self._image is None:
            self._refresh_image()
        else:
            self._redraw.start()

    def _refresh_image(self):

        palette = self._wave_palette()

        if palette and self.width() > 0 and self.height() > 0:
            self._image = WAVES.get(
                self.width(), self.height(), self.devicePixelRatioF(), palette
            )
            self._image_palette = palette
            self.update()

    def refresh(self):
        """Викликати після зміни теми."""

        palette = self._wave_palette()

        if palette != self._image_palette:
            self._image = None

        self.update()

    def paintEvent(self, event):

        palette = self._wave_palette()

        if not palette:
            return

        if self._image is None or self._image_palette != palette:
            self._refresh_image()

        if self._image is not None:
            painter = QPainter(self)
            painter.drawImage(self.rect(), self._image)
