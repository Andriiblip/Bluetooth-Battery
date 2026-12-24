# Версія Windows: від неї залежать прозорість вікна і значок біля годинника.

import sys

# Windows 11 називає себе версією 10.0, відрізняється лише номер збірки
WINDOWS_11_BUILD = 22000


def is_windows_11():
    """True у Windows 11 і новіших, False у Windows 10."""

    return sys.getwindowsversion().build >= WINDOWS_11_BUILD
