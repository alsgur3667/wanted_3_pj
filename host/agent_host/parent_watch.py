"""앱이 띄운 호스트의 뒷정리: 앱이 사라지면 호스트도 끝나고, 창이 없으니 기록은 파일로 남긴다.

앱이 비정상 종료해도 호스트와 CLI 자식이 남지 않게 호스트가 부모를 직접 살핀다.
`run_host.bat` 으로 켠 호스트에는 AGENT_HOST_PARENT_PID 가 없어 감시하지 않는다.
설계: docs/superpowers/specs/2026-11-05-one-click-local-cli-design.md 7-3
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TextIO


def parent_alive(pid: int) -> bool:
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    import ctypes

    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        ok = kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
        return bool(ok) and code.value == 259           # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


def parent_pid_from_env(env: Mapping[str, str]) -> int | None:
    try:
        pid = int(env.get("AGENT_HOST_PARENT_PID") or 0)
    except ValueError:
        return None
    return pid if pid > 0 else None


def watch_parent(pid: int, on_gone: Callable[[], None], alive=parent_alive, every: float = 2.0) -> threading.Thread:
    def loop() -> None:
        while alive(pid):
            time.sleep(every)
        on_gone()

    thread = threading.Thread(target=loop, name="parent-watch", daemon=True)
    thread.start()
    return thread


def end_this_process() -> None:
    """자신과 자식(CLI · 터널)을 함께 끝낸다."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(os.getpid()), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    os._exit(0)


def redirect_output(path: Path) -> TextIO:
    """표준 출력 · 오류를 파일로 보낸다(pythonw 에는 없다). 이전 기록은 .1 로 옮겨 실패 이유를 잃지 않는다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            path.replace(path.with_name(path.name + ".1"))
        except PermissionError:
            pass     # 다른 호스트가 이 파일을 쥐고 있다(WinError 32). 꺼지지 않고 이어 쓴다(11/13)
    handle = path.open("a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = handle
    return handle
