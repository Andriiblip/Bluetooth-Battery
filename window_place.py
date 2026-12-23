# Де й якого розміру відкрити вікно програми.
#
# Усі розміри логічні: масштаб Windows (125%, 150%...) Qt уже врахував.
# Наприклад, екран 1920×1080 з масштабом 150% тут має розмір 1280×720.

from PySide6.QtCore import QRect, QSize

# Розмір вікна під час першого запуску, якщо екран дозволяє
DEFAULT_SIZE = QSize(1100, 750)

# Найменший відступ від країв екрана під час першого запуску
DEFAULT_MARGIN = 24


def _area(rect):
    return rect.width() * rect.height() if rect.isValid() else 0


def screen_for(rect, areas):
    """Номер екрана, на якому лежить більша частина вікна, або None."""

    overlaps = [_area(rect.intersected(area)) for area in areas]
    best = max(overlaps, default=0)

    return overlaps.index(best) if best > 0 else None


def fit_into(rect, area, minimum):
    """Зменшує й зсуває вікно рівно настільки, щоб воно вмістилося в area."""

    width = max(minimum.width(), min(rect.width(), area.width()))
    height = max(minimum.height(), min(rect.height(), area.height()))

    # Якщо екран менший за найменше вікно, видно має бути лівий верхній кут
    x = max(area.left(), min(rect.x(), area.left() + area.width() - width))
    y = max(area.top(), min(rect.y(), area.top() + area.height() - height))

    return QRect(x, y, width, height)


def centered(size, area, minimum):
    """Вікно посередині екрана."""

    rect = QRect(0, 0, size.width(), size.height())
    rect.moveCenter(area.center())

    return fit_into(rect, area, minimum)


def default_place(area, minimum):
    """Місце для першого запуску: посередині, з відступом від країв."""

    size = DEFAULT_SIZE.boundedTo(QSize(
        area.width() - 2 * DEFAULT_MARGIN,
        area.height() - 2 * DEFAULT_MARGIN
    ))
    return centered(size, area, minimum)


def choose_place(saved, areas, minimum):
    """Прямокутник вікна.

    saved: збережений прямокутник або None.
    areas: вільні області екранів без панелі задач, перший екран — основний.
    minimum: найменший розмір вікна.
    """

    if not isinstance(saved, QRect) or not saved.isValid():
        return default_place(areas[0], minimum)

    index = screen_for(saved, areas)

    if index is None:
        # Монітор, на якому було вікно, відключено
        return centered(saved.size(), areas[0], minimum)

    return fit_into(saved, areas[index], minimum)
