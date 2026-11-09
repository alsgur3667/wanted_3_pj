"""방향 맡기기 API(11/08 설계 «API»). 기록을 만들고 바꾼 뒤 실행기를 띄우기만 한다. 실행 상태는 실행기가 쓴다.

실행기가 살아 있을 때는 승인 · 선택 · 다시 계획을 받지 않는다(409). 그때 바꾼 기록을 실행기가 덮어쓰기 때문이다.
멈춤과 PR 단위 변경은 실행기가 읽는 별도 파일로 전한다.
"""

from __future__ import annotations

import json
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from agent_host.jobs import launcher
from agent_host.jobs.direction import Direction, list_directions
from agent_host.jobs.direction_loop import STOP_FILE, apply_approval, apply_choice, apply_pr_unit, apply_replan

REPOS_KEY = "automation_repos"
MAX_REPOS = 10
ROLES = ["chief", "designer", "acceptance", "worker", "judge"]
MODELS = ["opus", "sonnet", "haiku"]
BUNDLES = {
    "권장": {"chief": "opus", "designer": "opus", "acceptance": "opus", "worker": "sonnet", "judge": "opus"},
    "아끼기": {"chief": "sonnet", "designer": "sonnet", "acceptance": "sonnet", "worker": "haiku", "judge": "sonnet"},
    "모두 큰 모델": {r: "opus" for r in ROLES},
}
HOST_DIR = Path(__file__).resolve().parent.parent


class RepoBody(BaseModel):
    path: str


class Settings(BaseModel):
    mode: Literal["confirm", "direct"]
    approve: Literal["first", "each"] = "first"
    pr_unit: Literal["chunk", "end", "chief"] = "chief"
    parallel: int = Field(2, ge=1, le=3)
    models: dict[str, Literal["opus", "sonnet", "haiku"]] = {}


class StartBody(BaseModel):
    repo_path: str
    text: str = Field(min_length=1, max_length=4000)
    settings: Settings
    refs: list[str] = []


class IssueBody(BaseModel):
    key: str
    title: str = Field(min_length=1)
    body: str
    after: list[str] = []


class ApproveBody(BaseModel):
    chunk: int
    issues: list[IssueBody]


class NoteBody(BaseModel):
    note: str = ""


class ChoiceBody(BaseModel):
    choice: Literal["alternative", "retry", "end"]
    note: str = ""


class UnitBody(BaseModel):
    unit: Literal["chunk", "end"]


class StopBody(BaseModel):
    when: Literal["after_step", "now"]


def _slug(path: Path) -> str | None:
    from agent_host.jobs.__main__ import repo_slug     # 무거운 모듈이라 쓸 때만 읽는다
    return repo_slug(path) if path.is_dir() else None


def _me() -> str:
    from agent_host.jobs.queue import GhCli
    return GhCli().me()


def attach(router: APIRouter, home: Callable[[], Path], store, launch=None, alive=None, me=None) -> Callable[[str, Callable[[Direction], None]], dict]:
    """방향 경로를 붙이고, 기록을 바꾼 뒤 실행기를 띄우는 함수를 돌려준다(이슈 «다시 시도»가 같은 길을 쓴다)."""
    launch = launch or (lambda d: launcher.launch(d, sys.executable, launcher.default_base(), HOST_DIR))
    alive = alive or launcher.alive
    me = me or _me
    guard, locks = threading.Lock(), {}

    def lock_of(direction_id: str) -> threading.Lock:
        """확인하고 띄우는 사이에 같은 방향의 다른 요청이 끼지 않게 한다(«이어 가기» 두 번)."""
        with guard:
            return locks.setdefault(direction_id, threading.Lock())

    def recent() -> list[dict]:
        try:
            return json.loads(store.get_config(REPOS_KEY) or "[]")
        except ValueError:
            return []

    def remember(path: str, slug: str) -> None:
        rows = [{"path": path, "slug": slug}] + [r for r in recent() if r.get("path") != path]
        store.set_config(REPOS_KEY, json.dumps(rows[:MAX_REPOS], ensure_ascii=False))

    def load(direction_id: str) -> Direction:
        try:
            return Direction.load(home(), direction_id)
        except (OSError, ValueError, KeyError):
            raise HTTPException(404, "방향 기록이 없다") from None

    def idle(d: Direction) -> None:
        if alive(d) != "dead":
            raise HTTPException(409, "실행기가 돌고 있다. 멈춘 뒤 다시 한다")

    def detail(d: Direction) -> dict:
        keep = ("id", "repo", "slug", "text", "added", "settings", "status", "wait", "chunks", "issues", "notices", "pr_unit_now", "limit_reset_at",
                "beat_at", "runner_commit", "approved", "understood", "pr_reason", "plan_notes", "report", "end_pr", "created_at", "current", "refs", "phase")
        return {**{k: d.data.get(k) for k in keep}, "alive": alive(d), "stop_requested": (d.dir / STOP_FILE).exists()}

    @router.get("/options")
    async def options():
        return {"repos": recent(), "roles": ROLES, "models": MODELS, "bundles": BUNDLES}

    @router.post("/repos")
    async def add_repo(body: RepoBody):
        path = Path(body.path)
        slug = await run_in_threadpool(_slug, path)
        if not slug:
            raise HTTPException(422, "GitHub 원격(origin)을 읽지 못했다")
        remember(str(path), slug)
        return {"path": str(path), "slug": slug}

    @router.post("/directions")
    async def start(body: StartBody):
        repo = Path(body.repo_path)
        slug = await run_in_threadpool(_slug, repo)
        if not slug:
            raise HTTPException(422, "GitHub 원격(origin)을 읽지 못했다")
        refs = [Path(r) for r in body.refs]
        missing = [str(r) for r in refs if not r.exists()]
        if missing:
            raise HTTPException(422, f"참고 자료가 없다: {', '.join(missing)}")
        who = await run_in_threadpool(me)
        d = Direction.create(home(), repo, slug, body.text.strip(), body.settings.model_dump(), refs, who)
        remember(str(repo), slug)
        await run_in_threadpool(launch, d)
        return detail(Direction.load(home(), d.id))

    @router.get("/directions")
    async def listing(limit: int = 20):
        rows = []
        for did in list_directions(home())[:limit]:
            try:
                d = Direction.load(home(), did)
            except (OSError, ValueError):
                continue
            rows.append({"id": d.id, "slug": d.data["slug"], "text": d.data["text"][:200], "status": d.data["status"], "created_at": d.data.get("created_at"),
                         "chunks": len(d.data["chunks"]), "done_chunks": len([c for c in d.data["chunks"] if c.get("result")]),
                         "waiting": (d.data.get("wait") or {}).get("kind"), "alive": alive(d)})
        return rows

    @router.get("/directions/{direction_id}")
    async def one(direction_id: str):
        return detail(load(direction_id))

    def change(direction_id: str, apply: Callable[[Direction], None]) -> dict:
        with lock_of(direction_id):
            d = load(direction_id)
            idle(d)
            try:
                apply(d)
            except ValueError as e:
                raise HTTPException(409, str(e)) from None
            launch(d)
            return detail(Direction.load(home(), d.id))

    @router.post("/directions/{direction_id}/approve")
    async def approve(direction_id: str, body: ApproveBody):
        who = await run_in_threadpool(me)
        return await run_in_threadpool(change, direction_id, lambda d: apply_approval(d, body.chunk, [i.model_dump() for i in body.issues], who))

    @router.post("/directions/{direction_id}/replan")
    async def replan(direction_id: str, body: NoteBody):
        return await run_in_threadpool(change, direction_id, lambda d: apply_replan(d, body.note))

    @router.post("/directions/{direction_id}/choice")
    async def choice(direction_id: str, body: ChoiceBody):
        return await run_in_threadpool(change, direction_id, lambda d: apply_choice(d, body.choice, body.note))

    @router.post("/directions/{direction_id}/pr-unit")
    async def pr_unit(direction_id: str, body: UnitBody):
        d = load(direction_id)
        apply_pr_unit(d, body.unit)
        return detail(d)

    @router.post("/directions/{direction_id}/stop")
    async def stop(direction_id: str, body: StopBody):
        d = load(direction_id)
        (d.dir / STOP_FILE).write_text(body.when, encoding="utf-8")
        d.event("stop_requested", note=body.when)
        if body.when == "now" and alive(d) != "dead":
            await run_in_threadpool(launcher.kill, d)
            d.reload()
            d.set_status("stopped", "사람이 즉시 멈췄다")
        return detail(d)

    def resume_now(direction_id: str) -> dict:
        with lock_of(direction_id):
            d = load(direction_id)
            idle(d)
            (d.dir / STOP_FILE).unlink(missing_ok=True)
            d.event("resume_requested")
            launch(d)
            return detail(Direction.load(home(), d.id))

    @router.post("/directions/{direction_id}/resume")
    async def resume(direction_id: str):
        return await run_in_threadpool(resume_now, direction_id)

    return change
