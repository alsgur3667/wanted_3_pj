"""호스트가 저장소별 대기열 실행기를 띄우고, 죽은 실행기를 되살린다(11/11 설계 2-4).

실행기는 방향 실행기와 같이 호스트 코드 커밋의 고정 사본에서, 호스트와 떨어진 프로세스로 돈다.
호스트는 띄울 때의 기록(<이름>.runner-launch.json)만 쓰고, 실행기는 살아 있음 기록(<이름>.runner.json)만 쓴다.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from agent_host.jobs import launcher
from agent_host.jobs.records import _process_started, replace_file
from agent_host.jobs.repo_queue import all_queues, hold_path, put_back, read_queue, runner_launch_path, runner_log_path, runner_path

HOST_DIR = Path(__file__).resolve().parent.parent.parent
Spawn = Callable[[Path, str, str], int]
_guard = threading.Lock()     # 같은 호스트의 두 요청이 함께 띄우지 않게 한다. 다른 프로세스끼리는 실행기 잠금이 막는다


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def runner_alive(home: Path, slug: str, now: float | None = None) -> Literal["running", "silent", "dead"]:
    """launcher.alive 와 같은 기준. 실행기 자신의 기록을 먼저 보고, 없으면 띄운 직후의 기록을 본다."""
    now = now or time.time()
    own, info = _read(runner_path(home, slug)), _read(runner_launch_path(home, slug))
    if launcher._same_process(own.get("pid"), own.get("pid_started")):
        return "running" if now - (own.get("beat_at") or 0) <= launcher.SILENT_SEC else "silent"
    if launcher._same_process(info.get("pid"), info.get("pid_started")):
        newest = max(info.get("launched_at") or 0, own.get("beat_at") or 0)
        return "running" if now - newest <= max(launcher.LAUNCH_GRACE_SEC, launcher.SILENT_SEC) else "silent"
    return "dead"


def default_spawn(home: Path, slug: str, repo: str) -> int:
    path, commit = launcher.runner_snapshot(HOST_DIR, launcher.default_base())
    env = {**os.environ, "AGENT_JOBS_DIR": str(home), "PYTHONPATH": str(path), "PYTHONUTF8": "1"}
    log = runner_log_path(home, slug)
    log.parent.mkdir(parents=True, exist_ok=True)
    return launcher.spawn_detached([sys.executable, "-m", "agent_host.jobs", "queue", "--repo", str(repo), "--github", slug], path, env, log)


def _write_launch(home: Path, slug: str, pid: int) -> None:
    path = runner_launch_path(home, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    temp.write_text(json.dumps({"pid": pid, "pid_started": _process_started(pid), "launched_at": time.time()}), encoding="utf-8")
    replace_file(temp, path)


def ensure_runner(home: Path, slug: str, repo: str, spawn: Spawn | None = None) -> bool:
    """차례를 기다리는 항목이 있고 실행기가 죽어 있으면 띄운다. 띄웠으면 참. 앱을 끄면서 멈춘 대기열(hold)은 띄우지 않는다."""
    with _guard:
        if hold_path(home, slug).exists():
            return False
        if not any(r["state"] == "waiting" for r in read_queue(home, slug)):
            return False
        if runner_alive(home, slug) != "dead":
            return False
        pid = (spawn or default_spawn)(Path(home), slug, str(repo))
        _write_launch(home, slug, pid)
        return True


def revive_all(home: Path, spawn: Spawn | None = None) -> list[str]:
    """호스트가 켜질 때와 홈을 읽을 때 부른다. 실행기가 죽었는데 «도는 중» 인 항목은 맨 앞 «대기» 로 되돌리고 다시 띄운다."""
    revived = []
    for slug, rows in all_queues(home).items():
        if not rows or runner_alive(home, slug) != "dead":
            continue
        for row in rows:
            if row["state"] == "running":
                put_back(home, slug, row["id"])
        if ensure_runner(home, slug, rows[0]["repo"], spawn):
            revived.append(slug)
    return revived


def kill_runner(home: Path, slug: str) -> None:
    """실행기 프로세스 트리를 끝낸다. 기록한 시작 시각과 같은 프로세스만 죽인다."""
    for info in (_read(runner_launch_path(home, slug)), _read(runner_path(home, slug))):
        if launcher._same_process(info.get("pid"), info.get("pid_started")):
            subprocess.run(["taskkill", "/PID", str(info["pid"]), "/T", "/F"], capture_output=True,
                           creationflags=launcher.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
