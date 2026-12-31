# На якому екрані лежить вікно.


def _area(rect):
    return rect.width() * rect.height() if rect.isValid() else 0


def screen_for(rect, areas):
    """Номер екрана, на якому лежить більша частина вікна, або None."""

    overlaps = [_area(rect.intersected(area)) for area in areas]
    best = max(overlaps, default=0)

    return overlaps.index(best) if best > 0 else None
