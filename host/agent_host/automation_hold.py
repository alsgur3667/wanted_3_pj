"""앱을 완전히 종료할 때 자동화 작업을 멈추고, 다음에 이어서 하거나 처음부터 다시 한다(11/13 계획 «멈춘 작업과 다음 실행»).

«모두 멈추기» 는 저장소마다 대기열 실행기(와 그 아래 CLI)를 끝내고, 도는 항목을 맨 앞 «대기» 로 되돌린 뒤 멈춤 표시
(queue/<이름>.hold.json)를 남긴다. 표시가 있으면 호스트가 켜지거나 홈을 읽어도 실행기를 다시 띄우지 않는다
(queue_launcher.ensure_runner). 사람이 홈 카드에서 «이어서 하기» · «처음부터 다시» · «대기열에서 빼기» 를 고른다.
앱이 비정상으로 꺼졌을 때는 이 경로를 타지 않으므로 지금처럼 다음 실행 때 이어진다.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, field_validator

from agent_host import automation_view as view
from agent_host.jobs import launcher, queue_launcher, reading, repo_queue
from agent_host.jobs.direction import Direction
from agent_host.jobs.records import private_dir_for, replace_file

WORK_FOLDER = "job-work"     # jobs/__main__.py 와 같은 이름(작업 폴더는 기록 폴더 옆 job-work/<작업>)
RECENT_RUNS = 20
SLUG = re.compile(r"^[A-Za-z0-9-]+/(?!\.\.?$)[A-Za-z0-9_.-]+$")     # automation_clone 과 같은 저장소 이름 규칙
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
Kill = Callable[[Path, str], None]
Interrupted = Callable[[Path, str], list[dict]]
Reset = Callable[[Path, str, str], None]


def _lock_of(slug: str) -> threading.Lock:
    """카드 단추를 두 번 눌러도 한 저장소의 이어서 하기 · 빼기가 겹치지 않게 한다(11/13 최종 검토 3)."""
    with _locks_guard:
        return _locks.setdefault(slug, threading.Lock())


def read_hold(home: Path, slug: str) -> dict | None:
    try:
        data = json.loads(repo_queue.hold_path(home, slug).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_hold(home: Path, slug: str, data: dict) -> None:
    path = repo_queue.hold_path(home, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    temp.write_text(json.dumps({"slug": slug, **data}, ensure_ascii=False), encoding="utf-8")
    replace_file(temp, path)


def _log(home: Path, slug: str, text: str) -> None:
    path = repo_queue.runner_log_path(home, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(f"[{datetime.now().isoformat(timespec='seconds')}] {text}\n")


def running_issues(home: Path, slug: str) -> list[dict]:
    """그 저장소에서 지금 돌고 있는 이슈와 단계. 실행기를 끝내기 전에 읽어야 살아 있는 실행으로 보인다."""
    out = []
    for row in reading.list_runs(home, RECENT_RUNS):
        if not row.get("alive") or row.get("repo") != slug:
            continue
        for i in (view.run_view(home, row["id"]) or {}).get("issues") or []:
            if i.get("state") == "running":
                out.append({"number": i["number"], "title": i.get("title") or "", "job": i.get("job"), "now": i.get("now") or ""})
    return out


def pause_all(home: Path, reason: str, kill: Kill | None = None, interrupted: Interrupted | None = None, now: float | None = None) -> list[str]:
    """돌던 것이 있는 저장소만 멈추고 그 목록을 돌려준다. 돌던 것이 없으면 표시를 남기지 않는다(빈 카드가 뜨지 않게)."""
    home = Path(home)
    kill, interrupted = kill or queue_launcher.kill_runner, interrupted or running_issues
    paused = []
    for slug, rows in repo_queue.all_queues(home).items():
        running = [r for r in rows if r["state"] == "running"]
        if not running and queue_launcher.runner_alive(home, slug) == "dead":
            continue
        cut = interrupted(home, slug)
        data = {"reason": reason, "at": now or time.time(), "entries": [r["id"] for r in running], "issues": cut}
        _write_hold(home, slug, data)     # 끝내기 전에 남긴다. 그 사이 홈 읽기가 실행기를 되살리지 않게 한다
        kill(home, slug)
        # 읽은 뒤 끝내기 전 사이에 실행기가 다음 항목으로 넘어갔을 수 있다. 끝낸 뒤 다시 읽는다(11/13 최종 검토)
        running = [r for r in repo_queue.read_queue(home, slug) if r["state"] == "running"]
        _write_hold(home, slug, {**data, "entries": [r["id"] for r in running]})
        for r in running:
            repo_queue.put_back(home, slug, r["id"])
            if r["kind"] == "direction" and r.get("direction"):
                try:
                    Direction.load(home, r["direction"]).event("app_exit_paused", note=reason)
                except (OSError, ValueError, KeyError):
                    pass
        words = ", ".join(f"#{i['number']}({i['now']})" if i.get("now") else f"#{i['number']}" for i in cut) or "도는 이슈 없음"
        _log(home, slug, f"앱 완전 종료로 멈춤: {words}")
        paused.append(slug)
    return paused


def reset_job(home: Path, repo: Path, job_id: str) -> None:
    """작업 하나를 처음 상태로 돌린다. 체크포인트 · 작업 폴더를 지우고, 기록 폴더는 <작업>.reset-<시각> 으로 옮겨 남긴다."""
    home = Path(home)
    work = home.parent / WORK_FOLDER / job_id
    flags = launcher.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    is_repo = Path(repo).is_dir()
    if is_repo and (work / "tree").exists():
        subprocess.run(["git", "worktree", "remove", "--force", str(work / "tree")], cwd=str(repo), capture_output=True, creationflags=flags)
    shutil.rmtree(work, ignore_errors=True)
    if is_repo:
        subprocess.run(["git", "worktree", "prune"], cwd=str(repo), capture_output=True, creationflags=flags)
    db = home / "checkpoints.db"
    if db.exists():
        from langgraph.checkpoint.sqlite import SqliteSaver
        conn = sqlite3.connect(db, timeout=30)
        try:
            SqliteSaver(conn).delete_thread(job_id)
        finally:
            conn.close()
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    for folder in (home / job_id, private_dir_for(home / job_id)):     # 비공개 기록(호출 원문 · 사용량)도 옮긴다
        try:
            folder.rename(folder.with_name(f"{job_id}.reset-{stamp}"))
        except FileNotFoundError:
            pass


def release(home: Path, slug: str, fresh: bool, spawn=None, reset: Reset | None = None, kill: Kill | None = None) -> bool:
    """멈춤 표시를 지우고 실행기를 띄운다. fresh 면 끊긴 이슈를 처음 상태로 돌린 뒤 띄운다. 띄웠으면 참.
    앱을 끌 때 멈추기가 늦어 실행기가 아직 살아 있으면 먼저 끝낸다. 살아 있는 작업의 폴더를 지우지 않게 한다(11/13 최종 검토 2)."""
    home = Path(home)
    with _lock_of(slug):
        data = read_hold(home, slug)
        if data is None:
            return False
        if queue_launcher.runner_alive(home, slug) != "dead":
            (kill or queue_launcher.kill_runner)(home, slug)
        rows = repo_queue.read_queue(home, slug)
        repo = rows[0]["repo"] if rows else None
        if fresh and repo:
            for i in data.get("issues") or []:
                if i.get("job"):
                    (reset or reset_job)(home, repo, i["job"])
        repo_queue.hold_path(home, slug).unlink(missing_ok=True)
        _log(home, slug, "처음부터 다시 시작" if fresh else "이어서 하기")
        return bool(repo) and queue_launcher.ensure_runner(home, slug, repo, spawn)


def _stop_direction(home: Path, direction_id: str) -> None:
    try:
        Direction.load(home, direction_id).set_status("stopped", "앱을 끄면서 멈춘 뒤 대기열에서 뺐다")
    except (OSError, ValueError, KeyError):
        pass


def discard(home: Path, slug: str, on_bundle: Callable[[dict], None] | None = None) -> None:
    """끊긴 항목만 대기열에서 뺀다. 남은 대기는 멈춘 채로 두고, 대기열이 비면 표시도 지운다."""
    home = Path(home)
    with _lock_of(slug):
        _discard(home, slug, on_bundle)


def _discard(home: Path, slug: str, on_bundle: Callable[[dict], None] | None) -> None:
    data = read_hold(home, slug)
    if data is None:
        return
    for row in repo_queue.read_queue(home, slug):
        if row["id"] not in (data.get("entries") or []):
            continue
        repo_queue.finish(home, slug, row["id"])
        if row["kind"] == "direction" and row.get("direction"):
            _stop_direction(home, row["direction"])
        elif on_bundle:
            on_bundle(row)
    _log(home, slug, "끊긴 항목을 대기열에서 뺐다")
    if repo_queue.read_queue(home, slug):
        _write_hold(home, slug, {**data, "entries": [], "issues": []})
    else:
        repo_queue.hold_path(home, slug).unlink(missing_ok=True)


def held_view(home: Path) -> list[dict]:
    """홈 «앱을 끄면서 멈춘 작업» 카드. 대기열이 빈 저장소는 보이지 않는다."""
    out = []
    for slug, rows in repo_queue.all_queues(Path(home)).items():
        data = read_hold(home, slug)
        if data is None or not rows:
            continue
        out.append({"repo": slug, "reason": data.get("reason"), "at": data.get("at"), "issues": data.get("issues") or [],
                    "interrupted": len(data.get("entries") or []), "waiting": len(rows)})
    return out


class PauseBody(BaseModel):
    reason: str = "app_exit"


class SlugBody(BaseModel):
    slug: str
    fresh: bool = False

    @field_validator("slug")
    @classmethod
    def _repo_name(cls, v: str) -> str:     # 저장소 이름만 받는다. 경로가 queue/ 밖을 가리키지 않게 한다
        if not SLUG.match(v):
            raise ValueError("저장소 이름(계정/저장소)이 아니다")
        return v


def attach_hold(router: APIRouter, home: Callable[[], Path], spawn_queue=None, unlabel: Callable[[str, dict], None] | None = None) -> None:
    @router.post("/pause-all")
    async def pause(body: PauseBody):
        return {"paused": await run_in_threadpool(pause_all, home(), body.reason)}

    @router.post("/queues/release")
    async def release_queue(body: SlugBody):
        if read_hold(home(), body.slug) is None:
            raise HTTPException(409, "이 저장소 대기열은 멈춰 있지 않다")
        return {"started": await run_in_threadpool(release, home(), body.slug, body.fresh, spawn_queue)}

    @router.post("/queues/discard")
    async def discard_queue(body: SlugBody):
        if read_hold(home(), body.slug) is None:
            raise HTTPException(409, "이 저장소 대기열은 멈춰 있지 않다")
        await run_in_threadpool(discard, home(), body.slug, (lambda row: unlabel(body.slug, row)) if unlabel else None)
        return {"held": held_view(home())}
