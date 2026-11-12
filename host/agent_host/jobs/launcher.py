"""호스트가 방향 실행기를 분리된 프로세스로 띄운다(11/08 설계 «실행기 프로세스»).

실행기는 호스트 코드 커밋의 고정 사본에서 돈다. 실행 중에 대상 저장소(실행기 자신이 든 저장소일 수 있다)가 바뀌어도
실행기 코드는 바뀌지 않는다. 호스트와 앱을 꺼도 실행기는 계속된다. 부모 감시를 붙이지 않는다.
"""

from __future__ import annotations

import io
import json
import os
import secrets
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Literal

from agent_host.jobs.direction import Direction
from agent_host.jobs.records import _pid_alive, _process_started, replace_file

LAUNCH_FILE = "launch.json"     # 호스트만 쓴다. direction.json 은 실행기만 쓴다(11/08 검토)
LAUNCH_GRACE_SEC = 60

DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
SILENT_SEC = 60

# 중간 프로세스: 실행기를 띄우고 그 pid 를 알린 뒤 바로 끝난다. 실행기의 부모가 사라지므로
# 앱이 사라질 때 호스트가 부르는 `taskkill /PID 호스트 /T` 가 실행기에 닿지 않는다(11/08 실제 시험).
# 작업 개체(job object)에서도 빠져나오기를 시도하고, 그것이 막힌 환경이면 플래그 없이 띄운다.
_TRAMPOLINE = r"""
import json, subprocess, sys
a = json.loads(sys.stdin.buffer.read().decode("utf-8"))
log = open(a["log"], "ab")
kw = dict(cwd=a["cwd"], env=a["env"], stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, close_fds=True)
p = None
for flags in (a["flags"] | 0x01000000, a["flags"]):
    try:
        p = subprocess.Popen(a["cmd"], creationflags=flags, **kw)
        break
    except OSError:
        continue
if p is None:
    p = subprocess.Popen(a["cmd"], creationflags=a["flags"], **kw)
sys.stdout.write(str(p.pid))
"""


class _Spawned:
    def __init__(self, pid: int):
        self.pid = pid


def _detach(cmd: list[str], cwd: str, env: dict, log: str, creationflags: int) -> _Spawned:
    if sys.platform != "win32":
        with open(log, "ab") as out:
            return _Spawned(subprocess.Popen(cmd, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                             close_fds=True, start_new_session=True).pid)
    args = json.dumps({"cmd": cmd, "cwd": cwd, "env": env, "log": log, "flags": creationflags}, ensure_ascii=False).encode("utf-8")
    done = subprocess.run([sys.executable, "-I", "-c", _TRAMPOLINE], input=args, capture_output=True, timeout=60,
                          creationflags=CREATE_NO_WINDOW | CREATE_BREAKAWAY_FROM_JOB if _can_breakaway() else CREATE_NO_WINDOW)
    if done.returncode != 0 or not done.stdout.strip().isdigit():
        raise RuntimeError(f"실행기를 띄우지 못했다: {done.stderr.decode('utf-8', 'replace')[-300:]}")
    return _Spawned(int(done.stdout.strip()))


def _can_breakaway() -> bool:
    """작업 개체 밖으로 나가는 플래그가 허용되는지 한 번 시험한다."""
    try:
        subprocess.run([sys.executable, "-c", "pass"], capture_output=True, timeout=30, creationflags=CREATE_NO_WINDOW | CREATE_BREAKAWAY_FROM_JOB)
        return True
    except OSError:
        return False


_popen = _detach     # 시험에서 바꿔 끼운다


def default_base() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AgentHost" / "runner"


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, encoding="utf-8", errors="replace",
                          creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0)


def _extract(root: Path, commit: str, rel: str, target: Path) -> None:
    done = subprocess.run(["git", "archive", "--format=tar", commit, rel], cwd=root, capture_output=True,
                          creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0)
    if done.returncode != 0:
        raise RuntimeError(f"git archive 실패: {done.stderr[:300]!r}")
    temp = target.parent / f"{target.name}.{secrets.token_hex(4)}.tmp"     # 동시에 풀어도 서로의 임시 폴더를 건드리지 않는다
    try:
        with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
            tar.extractall(temp, filter="data")
        try:
            os.replace(temp, target)
        except OSError:
            if not target.exists():     # 다른 요청이 먼저 풀었으면 그것을 쓴다
                raise
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def runner_snapshot(host_dir: Path, base: Path) -> tuple[Path, str]:
    """(실행 위치, 커밋). 고치지 않은 커밋이 아니면 호스트 폴더 그대로와 "dirty" 를 돌려준다."""
    host_dir, base = Path(host_dir), Path(base)
    top = _git(host_dir, "rev-parse", "--show-toplevel")
    commit = _git(host_dir, "rev-parse", "HEAD")
    if top.returncode or commit.returncode:
        return host_dir, "dirty"
    root, commit_id = Path(top.stdout.strip()), commit.stdout.strip()
    rel = host_dir.resolve().relative_to(root.resolve()).as_posix()
    if _git(root, "status", "--porcelain", "--", rel).stdout.strip():
        return host_dir, "dirty"
    target = base / commit_id
    path = target / rel
    if not (path / "agent_host").exists():
        base.mkdir(parents=True, exist_ok=True)
        _extract(root, commit_id, rel, target)
    return path, commit_id


def spawn_detached(cmd: list[str], cwd: str | Path, env: dict, log: str | Path) -> int:
    # DETACHED_PROCESS 를 쓰지 않는다. 그것이 있으면 CREATE_NO_WINDOW 가 무시되고, venv python.exe 가 띄우는 진짜 파이썬과
    # 손자 명령마다 Windows 가 새 콘솔 창을 연다(11/11 사용자 확인, 실험 3회). 숨긴 콘솔 하나를 따로 주면 창이 뜨지 않는다.
    # 부모(중간 프로세스)는 바로 끝나므로 호스트 · 앱을 꺼도 실행기는 계속된다.
    flags = CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW if sys.platform == "win32" else 0
    return _popen(cmd, cwd=str(cwd), env=dict(env), log=str(log), creationflags=flags).pid


def _write_launch(direction: Direction, info: dict) -> None:
    path = direction.dir / LAUNCH_FILE
    temp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    temp.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    replace_file(temp, path)


def read_launch(direction: Direction) -> dict:
    try:
        return json.loads((direction.dir / LAUNCH_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def launch(direction: Direction, python: str, base: Path, host_dir: Path) -> int:
    path, commit = runner_snapshot(host_dir, base)
    env = {**os.environ, "AGENT_JOBS_DIR": str(direction.home), "PYTHONPATH": str(path), "PYTHONUTF8": "1"}
    pid = spawn_detached([python, "-m", "agent_host.jobs", "direction", direction.id], path, env, direction.dir / "runner.log")
    _write_launch(direction, {"pid": pid, "pid_started": _process_started(pid), "launched_at": time.time(),
                              "runner_commit": commit if commit != "dirty" else None, "dirty": commit == "dirty"})
    direction.event("runner_launched", note=f"pid {pid} · {commit[:12]}")
    return pid


def _same_process(pid, started) -> bool:
    """pid 가 살아 있고, 기록한 시작 시각과 같은 프로세스다. 며칠 뒤 다른 프로그램이 같은 번호를 받았을 수 있다."""
    return bool(pid) and _pid_alive(pid) and (started is None or _process_started(pid) == started)


def alive(direction: Direction, now: float | None = None) -> Literal["running", "silent", "dead"]:
    now = now or time.time()
    d, info = direction.data, read_launch(direction)
    if _same_process(d.get("pid"), d.get("pid_started")):     # 실행기가 스스로 남긴 살아 있음 표시
        return "running" if now - (d.get("beat_at") or 0) <= SILENT_SEC else "silent"
    if _same_process(info.get("pid"), info.get("pid_started")):     # 띄운 직후 첫 표시 전, 또는 venv 실행 파일이 실제 파이썬을 띄운 경우
        newest = max(info.get("launched_at") or 0, d.get("beat_at") or 0)
        return "running" if now - newest <= max(LAUNCH_GRACE_SEC, SILENT_SEC) else "silent"
    return "dead"


def kill(direction: Direction) -> None:
    d, info = direction.data, read_launch(direction)
    for pid, started in ((info.get("pid"), info.get("pid_started")), (d.get("pid"), d.get("pid_started"))):
        if _same_process(pid, started):     # 남의 프로세스 트리는 죽이지 않는다
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                           creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0)
