# Безпечна робота з фоновими потоками.
#
# QThread не можна видаляти, поки він працює: Qt тоді аварійно завершує
# програму. Тому тут зберігаються посилання на всі запущені потоки, а перед
# виходом програма просить їх зупинитися й чекає на них.

import asyncio
import logging
import os
import time

logger = logging.getLogger(__name__)

# Скільки чекати на потоки під час виходу (секунди)
STOP_TIMEOUT_S = 15

_running = set()


def start_thread(thread):
    """Запускає потік і тримає посилання на нього, доки він не завершиться."""

    _running.add(thread)
    thread.finished.connect(lambda: _release(thread))
    thread.start()


def _release(thread):

    # Сигнал finished приходить трохи раніше, ніж потік зупиняється остаточно
    thread.wait()

    _running.discard(thread)
    thread.deleteLater()


def stop_all_threads(timeout=STOP_TIMEOUT_S):
    """Просить потоки зупинитися й чекає. True, якщо всі завершилися."""

    threads = list(_running)

    for thread in threads:
        thread.requestInterruption()

    deadline = time.monotonic() + timeout

    # Чекаємо на всі, навіть якщо один із них не вклався в час
    results = [
        thread.wait(max(0, int((deadline - time.monotonic()) * 1000)))
        for thread in threads
    ]
    return all(results)


def finish_process(code):
    """Завершує процес після виходу з циклу подій. Повертає код виходу."""

    if not stop_all_threads():
        # Потік завис усередині Windows. Звичайний вихід видалив би його
        # на ходу й спричинив збій, тож завершуємо процес одразу
        logger.warning("Фоновий потік не зупинився вчасно, завершуємо примусово")
        logging.shutdown()
        os._exit(code)

    return code


async def run_interruptible(thread, work):
    """Виконує корутину й скасовує її, якщо потік попросили зупинитися.

    Тоді виникає asyncio.CancelledError.
    """

    task = asyncio.ensure_future(work)

    while True:
        done, _pending = await asyncio.wait({task}, timeout=0.2)

        if done:
            return task.result()

        if thread.isInterruptionRequested():
            task.cancel()
            return await task
