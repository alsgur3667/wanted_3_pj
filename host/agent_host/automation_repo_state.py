"""목록에서 뺄 때 폴더도 지울지(11/12).

앱이 «목록에서 빼기» 를 누르면 먼저 그 폴더의 git 상태를 본다: 커밋하지 않은 변경(새 파일 포함),
원격에 올리지 않은 커밋(브랜치별), stash. 남은 것이 없을 때만 폴더를 윈도우 휴지통으로 보낼 수 있다.
상태와 상관없이 지우지 않는 폴더(호스트가 도는 폴더와 그 상위, 작업이 돌거나 대기 중인 저장소 등)는 blocked 로 알린다.
지우기 직전에 상태를 다시 본다. 앱이 본 뒤에 바뀌었을 수 있다.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from agent_host import automation_directions as directions

# 이 호스트가 도는 저장소(…/host/agent_host/automation_repo_state.py 의 세 칸 위)
HOST_ROOT = Path(__file__).resolve().parents[2]
SHOW_LINES = 20


class PathBody(BaseModel):
    path: str


def send_to_trash(path: str) -> None:
    """폴더를 윈도우 휴지통으로 보낸다(되살릴 수 있게). 윈도우가 아니면 지우지 않는다."""
    import ctypes
    import sys
    from ctypes import wintypes

    if sys.platform != "win32":
        raise RuntimeError("휴지통 보내기는 윈도우에서만 한다")

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]

    fo_delete, silent, no_confirm, allow_undo, no_error_ui = 3, 0x4, 0x10, 0x40, 0x400
    op = SHFILEOPSTRUCTW(None, fo_delete, str(Path(path).resolve()) + "\0", None, silent | no_confirm | allow_undo | no_error_ui, False, None, None)
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if rc != 0 or op.fAnyOperationsAborted or Path(path).exists():
        raise RuntimeError(f"휴지통으로 보내지 못했다(코드 {rc})")


def _git(path: Path, *args: str) -> str:
    from agent_host.jobs.proc import run_cmd

    done = run_cmd(["git", "-c", "core.quotepath=false", "-C", str(path), *args], timeout=60)
    if done.rc != 0:
        raise RuntimeError(f"git {' '.join(args)} 실패: {(done.err or '')[:200]}")
    return done.out


def git_leftovers(path: Path) -> dict:
    """커밋하지 않은 변경 · 올리지 않은 커밋(브랜치별) · stash 수"""
    dirty = [line for line in _git(path, "status", "--porcelain").splitlines() if line.strip()]
    unpushed = []
    for branch in _git(path, "for-each-ref", "--format=%(refname:short)", "refs/heads").split():
        n = int(_git(path, "rev-list", "--count", branch, "--not", "--remotes").strip() or 0)
        if n:
            unpushed.append({"branch": branch, "count": n})
    stash = len([line for line in _git(path, "stash", "list").splitlines() if line.strip()])
    return {"dirty": dirty[:SHOW_LINES], "dirty_count": len(dirty), "unpushed": unpushed, "stash": stash}


def blocked_reason(path: Path, slug: str, home: Path) -> str | None:
    """상태와 상관없이 지우지 않는 폴더면 그 이유"""
    from agent_host.jobs.queue_launcher import runner_alive
    from agent_host.jobs.repo_queue import read_queue

    if not path.is_dir():
        return "폴더가 이미 없다"
    real = path.resolve()
    if real == Path(real.anchor) or real == Path.home().resolve():
        return "드라이브 맨 위나 사용자 폴더는 지우지 않는다"
    if HOST_ROOT == real or HOST_ROOT.is_relative_to(real):
        return "이 호스트가 돌고 있는 폴더(또는 그 상위)라 지우지 않는다"
    if not (path / ".git").exists():
        return "git 저장소 폴더가 아니라 지우지 않는다"
    if read_queue(home, slug) or runner_alive(home, slug) != "dead":
        return "자동화 작업이 돌거나 대기열에 있는 저장소라 지우지 않는다"
    return None


def repo_state(path: Path, slug: str, home: Path) -> dict:
    blocked = blocked_reason(path, slug, home)
    left = {"dirty": [], "dirty_count": 0, "unpushed": [], "stash": 0}
    if path.is_dir() and (path / ".git").exists():
        try:
            left = git_leftovers(path)
        except RuntimeError as e:
            blocked = blocked or f"git 상태를 읽지 못했다: {e}"
    clean = blocked is None and left["dirty_count"] == 0 and not left["unpushed"] and left["stash"] == 0
    return {"path": str(path), "slug": slug, "exists": path.is_dir(), **left, "blocked": blocked, "clean": clean}


def attach_repo_state(router: APIRouter, home: Callable[[], Path], store, trash: Callable[[str], None] | None = None) -> None:
    trash = trash or send_to_trash

    def slug_of(path: str) -> str:
        found = next((r.get("slug") for r in directions.recent_repos(store) if r.get("path") == path), None)
        if not found:
            raise HTTPException(404, "목록에 없는 저장소다")
        return found

    @router.get("/repos/state")
    async def look(path: str):
        return await run_in_threadpool(repo_state, Path(path), slug_of(path), home())

    @router.post("/repos/trash")
    async def send(body: PathBody):
        slug = slug_of(body.path)
        now = await run_in_threadpool(repo_state, Path(body.path), slug, home())     # 앱이 본 뒤에 바뀌었을 수 있다
        if not now["clean"]:
            raise HTTPException(409, now["blocked"] or "커밋하지 않은 변경 · 올리지 않은 커밋 · stash 가 남아 있다")
        try:
            await run_in_threadpool(trash, body.path)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(500, f"폴더를 휴지통으로 보내지 못했다: {e}") from None
        rows = [r for r in directions.recent_repos(store) if r.get("path") != body.path]
        store.set_config(directions.REPOS_KEY, json.dumps(rows, ensure_ascii=False))
        return {"repos": rows}
