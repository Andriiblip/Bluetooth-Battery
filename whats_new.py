# Вікно «Що нового»: один раз після оновлення показує зміни нової версії.

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea

from qfluentwidgets import MessageBoxBase

from updates import APP_VERSION, parse_version

# Перед новим випуском додати сюди зміни під тим самим номером, що й
# APP_VERSION в updates.py. Кожен рядок — окремий пункт у вікні
CHANGES = {
    "1.4.0": (
        "Додано сповіщення про оновлення",
    ),
    "1.3.0": (
        "Додано вікно змін після оновлення",
    ),
}

# Версії до цієї включно ще не запам'ятовували свій номер
FIRST_KNOWN_VERSION = "1.1.0"

SEEN_VERSION_KEY = "seen_version"

TEXT_WIDTH = 400

# Скільки висоти вікна програми займає все, крім списку змін
# (заголовок, кнопки й відступи)
OTHER_HEIGHT = 210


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
    changes = CHANGES.get(APP_VERSION)

    if not changes:
        return "Список змін є на сторінці випуску на GitHub."

    return "\n\n".join(f"•  {change}" for change in changes)


class WhatsNewDialog(MessageBoxBase):
    """Список змін. Задовгий для вікна програми список прокручується."""

    def __init__(self, colors, parent):
        super().__init__(parent)

        title = QLabel(f"Що нового у версії {APP_VERSION}")
        title.setStyleSheet(
            f"color: {colors['text']}; font-size: 20px; font-weight: 600;"
        )

        self.changes = QLabel(changes_text())
        self.changes.setTextFormat(Qt.TextFormat.PlainText)
        self.changes.setWordWrap(True)
        self.changes.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.changes.setStyleSheet(
            f"color: {colors['text']}; font-size: 14px; background: transparent;"
        )

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.scroll.viewport().setStyleSheet("background: transparent;")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFixedWidth(TEXT_WIDTH)
        self.scroll.setWidget(self.changes)

        self.viewLayout.addWidget(title)
        self.viewLayout.addWidget(self.scroll)

        self.yesButton.setText("Зрозуміло")
        self.cancelButton.setText("Відкрити на GitHub")

        self.fit_height()

    def fit_height(self):

        # Місце праворуч лишаємо смузі прокрутки
        self.changes.ensurePolished()
        text_height = self.changes.heightForWidth(TEXT_WIDTH - 20)
        room = self.window().height() - OTHER_HEIGHT

        self.scroll.setFixedHeight(max(60, min(text_height + 4, room)))

    def eventFilter(self, obj, event):

        if event.type() == QEvent.Type.Resize and obj is self.window():
            self.fit_height()

        return super().eventFilter(obj, event)
