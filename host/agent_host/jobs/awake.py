"""실행 동안 시스템 절전을 막는다. 화면 꺼짐은 막지 않는다. 프로세스가 끝나면 Windows 가 자동으로 푼다(11/06 · 11/08 설계)."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from typing import Iterator

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def _set_state(flags: int) -> int:
    import ctypes
    return ctypes.windll.kernel32.SetThreadExecutionState(flags)


@contextmanager
def keep_awake() -> Iterator[None]:
    if sys.platform != "win32":
        yield
        return
    _set_state(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    try:
        yield
    finally:
        _set_state(ES_CONTINUOUS)
