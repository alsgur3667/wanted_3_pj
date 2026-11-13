"""이슈 맡기기 · 대기열 API(11/11 설계 2-3 · 2-5).

앱에서 고르거나 새로 쓴 이슈를 «맡긴 묶음» 하나로 저장소 대기열에 넣고, 대기열 실행기를 띄운다.
실행 대상은 라벨이 아니라 대기열 항목의 이슈다. ai:승인 라벨은 GitHub 에 누가 맡겼는지 남기려고 붙인다.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from agent_host import automation_directions as directions
from agent_host.jobs import queue_launcher, reading, repo_queue
from agent_host.jobs.direction import body_hash
from agent_host.jobs.queue import APPROVED

RECENT_RUNS = 10


class NewIssueBody(BaseModel):
    repo: str
    title: str = Field(min_length=1, max_length=200)
    body: str = Field("", max_length=8000)


class AssignBody(BaseModel):
    repo: str
    issues: list[int] = Field(min_length=1, max_length=20)
    models: dict[str, str] = {}
    parallel: int = Field(1, ge=1, le=3)


def _gh_call(fn: Callable, *args):
    try:
        return fn(*args)
    except RuntimeError as e:     # gh 실패: 사람에게 이유를 보인다
        raise HTTPException(502, str(e)[:300]) from None


def _in_pr(home: Path, slug: str) -> dict[int, int]:
    """최근 실행 중 병합 기록 없는 통합 PR 에 합쳐진 이슈 → PR 번호."""
    from agent_host import automation_view as view
    found: dict[int, int] = {}
    for row in reading.list_runs(home, RECENT_RUNS):
        run = view.read_run(home, row["id"]) if isinstance(row, dict) and row.get("id") else None
        if not run or run.get("repo") != slug:
            continue
        integration = run.get("integration") if isinstance(run.get("integration"), dict) else {}
        url = integration.get("pr") or ""
        if not url.rsplit("/", 1)[-1].isdigit():
            continue
        target = view.review_target(home, row["id"]) or {}
        if target.get("merge"):
            continue
        for n in integration.get("merged") or []:
            found.setdefault(int(n), int(url.rsplit("/", 1)[-1]))
    return found


def attach_assign(router: APIRouter, home: Callable[[], Path], store, gh=None, spawn=None) -> Callable[[str, dict], None]:
    """대기열에서 뺀 묶음의 승인 라벨을 떼는 함수를 돌려준다(멈춘 작업 «대기열에서 빼기» 도 쓴다)."""
    if gh is None:
        from agent_host.jobs.queue import GhCli
        gh = GhCli()

    def slug_of(repo: str) -> str:
        """앱에 등록한 저장소만 받는다(«새 방향» 과 같은 목록)."""
        try:
            known = {r.get("path"): r.get("slug") for r in json.loads(store.get_config(directions.REPOS_KEY) or "[]")}
        except ValueError:
            known = {}
        slug = known.get(repo)
        if not slug:
            raise HTTPException(422, "앱에 등록하지 않은 저장소다. «새 방향» 창에서 먼저 더한다")
        return slug

    def issues(repo: str) -> list[dict]:
        slug = slug_of(repo)
        rows = _gh_call(gh.list_issues, slug)
        queued = repo_queue.queued_numbers(home(), slug)
        in_pr = _in_pr(home(), slug)
        out = []
        for r in sorted(rows, key=lambda r: r.get("updatedAt") or "", reverse=True):
            n = r["number"]
            tags = []
            if APPROVED in (r.get("labels") or []) and n not in queued:
                tags.append("approved")
            if queued.get(n) == "waiting":
                tags.append("queued")
            if queued.get(n) == "running":
                tags.append("running")
            if n in in_pr:
                tags.append(f"in_pr:{in_pr[n]}")
            out.append({"number": n, "title": r["title"], "updated_at": r.get("updatedAt"), "tags": tags})
        return out

    def create(body: NewIssueBody) -> dict:
        slug = slug_of(body.repo)
        number = _gh_call(gh.create_issue, slug, body.title.strip(), body.body, [])
        return {"number": number, "title": body.title.strip()}

    def assign(body: AssignBody) -> dict:
        slug = slug_of(body.repo)
        numbers = list(dict.fromkeys(body.issues))
        taken = sorted(set(numbers) & set(repo_queue.queued_numbers(home(), slug)))
        if taken:
            raise HTTPException(409, f"이미 대기열에 있거나 도는 이슈다: {', '.join(f'#{n}' for n in taken)}")
        picked = []
        for n in numbers:
            now = _gh_call(gh.issue, slug, n)
            picked.append({"number": n, "title": now["title"], "body_hash": body_hash(now.get("body") or "")})
        for n in numbers:
            _gh_call(gh.set_labels, slug, n, [APPROVED], [])
        entry = repo_queue.add_bundle(home(), slug, body.repo, picked, body.models, body.parallel)
        queue_launcher.ensure_runner(home(), slug, body.repo, spawn)
        ahead = directions._ahead_of(repo_queue.read_queue(home(), slug), entry["id"])
        held = repo_queue.hold_path(home(), slug).exists()     # 앱을 끄면서 멈춘 대기열은 홈에서 «이어서 하기» 를 눌러야 돈다
        return {"started": not ahead and not held, "entry": entry["id"], "ahead": ahead, "held": held}

    def queues() -> dict:
        return {slug: {"entries": rows, "runner": queue_launcher.runner_alive(home(), slug)} for slug, rows in repo_queue.all_queues(home()).items()}

    def remove(name: str, entry_id: str) -> dict:
        slug = name.replace("--", "/", 1)
        row = repo_queue.remove_waiting_bundle(home(), slug, entry_id)
        if row is None:
            raise HTTPException(409, "이미 시작했거나 맡긴 묶음이 아니라 뺄 수 없다")
        unlabel(slug, row)
        return row

    def unlabel(slug: str, row: dict) -> None:
        for i in row["issues"]:
            try:
                gh.set_labels(slug, i["number"], [], [APPROVED])
            except RuntimeError:
                pass     # 라벨은 기록용이다. 못 떼도 대기열에서는 빠졌다

    def preview(repo: str, number: int) -> dict:
        """맡기기 전에 이슈 하나의 본문을 본다. 제목만으로 내용을 알기 어려운 이슈가 있다(11/11 사용자 요청)."""
        r = _gh_call(gh.issue_preview, slug_of(repo), number)
        return {"number": r.get("number"), "title": r.get("title") or "", "body": r.get("body") or "", "labels": r.get("labels") or [],
                "author": r.get("author"), "updated_at": r.get("updatedAt"), "url": r.get("url"), "comments": r.get("comments") or 0}

    @router.get("/issues/{number}")
    async def get_issue(number: int, repo: str):
        return await run_in_threadpool(preview, repo, number)

    @router.get("/issues")
    async def get_issues(repo: str):
        return await run_in_threadpool(issues, repo)

    @router.post("/issues")
    async def post_issue(body: NewIssueBody):
        return await run_in_threadpool(create, body)

    @router.post("/assign")
    async def post_assign(body: AssignBody):
        return await run_in_threadpool(assign, body)

    @router.get("/queue")
    async def get_queue():
        return await run_in_threadpool(queues)

    @router.delete("/queue/{name}/{entry_id}")
    async def delete_entry(name: str, entry_id: str):
        return await run_in_threadpool(remove, name, entry_id)

    return unlabel
