"""자동화 작업 API. 기록을 읽어 내주고, 사람의 동작(승인 병합 · 다시 시도 · 오판 표시)을 받는다. 실행 상태를 고치지 않는다.

서버 호스트에는 붙이지 않는다. 기록은 이 PC 의 것이고 프롬프트 본문이 들어 있다.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from agent_host import automation_actions as actions
from agent_host import automation_assign as assign
from agent_host import automation_clone as clone
from agent_host import automation_repo_state as repo_state
from agent_host import automation_hold as hold
from agent_host import automation_home
from agent_host import automation_directions as directions
from agent_host import automation_view as view
from agent_host.jobs import queue_launcher, reading

VIEW_KEY = "automation_view"
DEFAULT_VIEW = "a"
METHOD_KEY = "automation_merge_method:"     # 저장소마다 마지막 병합 방식
DEFAULT_METHOD = "merge"
LAYOUT_KEY = "office_layout"
DEFAULT_LAYOUT = "a"
MOTION_KEY = "office_motion"     # 사무실 연출 재생 · 일시정지(11/11)


class ViewBody(BaseModel):
    view: Literal["a", "b", "ab"]


class JudgeBody(BaseModel):
    decision: str


class MergeBody(BaseModel):
    method: Literal["merge", "squash"]
    commit: str = Field(min_length=1, max_length=64)
    owner_ok: bool = False


class RetryBody(BaseModel):
    note: str = Field(min_length=1, max_length=4000)
    attempts: Literal[1, 3, 5] = 3


class MisjudgedBody(BaseModel):
    note: str = Field("", max_length=2000)


class LayoutBody(BaseModel):
    layout: Literal["a", "b"]


class MotionBody(BaseModel):
    motion: Literal["on", "off"]


def _found(value):
    if value is None:
        raise HTTPException(404, "기록이 없다")
    return value


async def _act(fn, *args):
    try:
        return await run_in_threadpool(fn, *args)
    except actions.ActionRefused as e:
        raise HTTPException(e.status, e.detail) from None


def create_automation_router(home: Callable[[], Path], store, launch=None, alive=None, me=None, gh=None, spawn_queue=None,
                             issue_gh=None, clone_gh=None, trash=None, revive_on_start: bool = False) -> APIRouter:
    """revive_on_start 는 실제 호스트 진입점만 켠다. 시험이 앱을 만들 때 실제 실행기를 띄우지 않게 한다(11/11 최종 검토)."""
    router = APIRouter(prefix="/automation")
    change = directions.attach(router, home, store, launch, alive, me, spawn_queue)
    unlabel = assign.attach_assign(router, home, store, issue_gh, spawn_queue)
    hold.attach_hold(router, home, spawn_queue, unlabel)     # 앱을 완전히 종료할 때 멈추고, 다음에 이어서 하기(11/13)
    clone.attach_clone(router, store, clone_gh)     # GitHub 에서 가져오기(11/12)
    repo_state.attach_repo_state(router, home, store, trash)     # 목록에서 뺄 때 폴더도 지울지(11/12)
    if revive_on_start:
        try:     # 앱 · 호스트를 꺼 둔 사이 죽은 대기열 실행기를 다시 띄운다(11/11 설계 2-4)
            if launch is None:
                directions.migrate_directions(home())
            queue_launcher.revive_all(home(), spawn_queue)
        except OSError:
            pass
    gh = gh or actions.GhPr()

    def method_of(repo: str) -> str:
        return store.get_config(METHOD_KEY + repo) or DEFAULT_METHOD

    def remember(repo: str, method: str) -> None:
        store.set_config(METHOD_KEY + repo, method)

    @router.get("/summary")
    async def summary():
        return await run_in_threadpool(view.summary, home())

    def pr_state(url: str) -> str | None:
        return gh.pr_view(url).get("state")

    def read_home(refresh: bool = False) -> dict:
        try:     # 홈을 읽을 때 죽은 대기열 실행기를 다시 띄운다(11/11 설계 2-4)
            queue_launcher.revive_all(home(), spawn_queue)
        except OSError:
            pass
        # 할 일을 GitHub 실제 상태(열린 PR · «ai:확인대기» 이슈)와 맞춘다. refresh 면 기억을 버리고 다시 읽는다(11/13)
        return automation_home.home_view(home(), pr_state, github=getattr(gh, "repo_state", None), refresh=refresh)

    @router.get("/home")
    async def get_home(refresh: bool = False):
        return await run_in_threadpool(read_home, refresh)

    @router.get("/runs")
    async def runs(limit: int = 20):
        return await run_in_threadpool(reading.list_runs, home(), limit)

    @router.get("/history")
    async def history(repo: str | None = None, days: int | None = None):
        return await run_in_threadpool(lambda: view.history(home(), repo or None, days))

    @router.get("/runs/{run_id}")
    async def run(run_id: str):
        return _found(await run_in_threadpool(view.run_view, home(), run_id))

    @router.get("/runs/{run_id}/report")
    async def report(run_id: str):
        return {"text": _found(await run_in_threadpool(reading.report_text, home(), run_id))}

    @router.get("/runs/{run_id}/review")
    async def review(run_id: str):
        found = _found(await run_in_threadpool(view.review, home(), run_id))
        return {**found, "method": method_of(found.get("repo") or "")}

    @router.get("/runs/{run_id}/pr")
    async def pr(run_id: str):
        return await _act(actions.pr_state, home(), run_id, gh)

    @router.post("/runs/{run_id}/merge")
    async def merge(run_id: str, body: MergeBody):
        return await _act(actions.merge, home(), run_id, body.method, body.commit, body.owner_ok, gh, remember)

    @router.get("/jobs/{job_id}")
    async def job(job_id: str):
        return _found(await run_in_threadpool(reading.job_detail, home(), job_id))

    @router.get("/jobs/{job_id}/tools")
    async def tools(job_id: str, after: int = 0):
        return _found(await run_in_threadpool(reading.tools_after, home(), job_id, after))

    @router.get("/jobs/{job_id}/problems")
    async def problems(job_id: str):
        return _found(await run_in_threadpool(view.problem_rows, home(), job_id))

    @router.post("/jobs/{job_id}/problems/{n}/misjudged")
    async def misjudged(job_id: str, n: int, body: MisjudgedBody):
        return await _act(actions.mark_misjudged, home(), job_id, n, body.note.strip())

    @router.post("/jobs/{job_id}/retry")
    async def retry(job_id: str, body: RetryBody):
        note = body.note.strip()
        if not note:
            raise HTTPException(422, "요청을 적는다")
        return await _act(actions.retry, home(), job_id, note, body.attempts, change)

    @router.get("/jobs/{job_id}/shots/{attempt}")
    async def shots(job_id: str, attempt: int):
        return _found(await run_in_threadpool(view.shots, home(), job_id, attempt))

    @router.get("/jobs/{job_id}/shots/{attempt}/{name}")
    async def shot(job_id: str, attempt: int, name: str):
        path, media = _found(await run_in_threadpool(view.shot_file, home(), job_id, attempt, name))
        return FileResponse(path, media_type=media)

    @router.get("/jobs/{job_id}/judge")
    async def judge(job_id: str):
        return _found(await run_in_threadpool(view.judge, home(), job_id))

    @router.post("/jobs/{job_id}/judge")
    async def judge_decide(job_id: str, body: JudgeBody):
        return await _act(actions.judge_decide, home(), job_id, body.decision, gh)

    @router.get("/jobs/{job_id}/images/{kind}/{name}")
    async def judge_image(job_id: str, kind: Literal["ref", "shot", "before"], name: str):
        path, media = _found(await run_in_threadpool(view.job_image, home(), job_id, kind, name))
        return FileResponse(path, media_type=media)

    @router.get("/jobs/{job_id}/calls/{call}/{kind}")
    async def call(job_id: str, call: int, kind: Literal["prompt", "transcript"]):
        return _found(await run_in_threadpool(reading.call_text, home(), job_id, call, kind))

    @router.get("/view")
    async def get_view():
        return {"view": store.get_config(VIEW_KEY) or DEFAULT_VIEW}

    @router.put("/view")
    async def put_view(body: ViewBody):
        store.set_config(VIEW_KEY, body.view)
        return {"view": body.view}

    @router.get("/office-layout")
    async def get_layout():
        return {"layout": store.get_config(LAYOUT_KEY) or DEFAULT_LAYOUT}

    @router.put("/office-layout")
    async def put_layout(body: LayoutBody):
        store.set_config(LAYOUT_KEY, body.layout)
        return {"layout": body.layout}

    @router.get("/office-motion")
    async def get_motion():
        return {"motion": store.get_config(MOTION_KEY) or "on"}

    @router.put("/office-motion")
    async def put_motion(body: MotionBody):
        store.set_config(MOTION_KEY, body.motion)
        return {"motion": body.motion}

    return router
