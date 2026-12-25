# Вибирає код для системи, у якій запущено програму.
#
# Решта програми робить «import system» і викликає, наприклад,
# system.show_toast(): однакові назви є в windows.py і linux.py.
# Bluetooth винесено в system/bluetooth.py, бо він завантажується довше.

import sys

if sys.platform == "win32":
    from system.windows import *  # noqa: F401,F403
else:
    from system.linux import *  # noqa: F401,F403
