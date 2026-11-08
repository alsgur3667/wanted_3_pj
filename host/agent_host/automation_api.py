"""자동화 작업 읽기 API. 기록을 읽어 내주기만 한다. 실행 상태를 고치지 않는다.

서버 호스트에는 붙이지 않는다. 기록은 이 PC 의 것이고 프롬프트 본문이 들어 있다.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from agent_host import automation_directions as directions
from agent_host.jobs import reading

VIEW_KEY = "automation_view"
DEFAULT_VIEW = "a"
LAYOUT_KEY = "office_layout"
DEFAULT_LAYOUT = "a"


class ViewBody(BaseModel):
    view: Literal["a", "b", "ab"]


class LayoutBody(BaseModel):
    layout: Literal["a", "b"]


def _found(value):
    if value is None:
        raise HTTPException(404, "기록이 없다")
    return value


def create_automation_router(home: Callable[[], Path], store, launch=None, alive=None, me=None) -> APIRouter:
    router = APIRouter(prefix="/automation")
    directions.attach(router, home, store, launch, alive, me)

    @router.get("/summary")
    async def summary():
        return await run_in_threadpool(reading.summary, home())

    @router.get("/runs")
    async def runs(limit: int = 20):
        return await run_in_threadpool(reading.list_runs, home(), limit)

    @router.get("/runs/{run_id}")
    async def run(run_id: str):
        return _found(await run_in_threadpool(reading.run_detail, home(), run_id))

    @router.get("/runs/{run_id}/report")
    async def report(run_id: str):
        return {"text": _found(await run_in_threadpool(reading.report_text, home(), run_id))}

    @router.get("/jobs/{job_id}")
    async def job(job_id: str):
        return _found(await run_in_threadpool(reading.job_detail, home(), job_id))

    @router.get("/jobs/{job_id}/tools")
    async def tools(job_id: str, after: int = 0):
        return _found(await run_in_threadpool(reading.tools_after, home(), job_id, after))

    @router.get("/jobs/{job_id}/problems")
    async def problems(job_id: str):
        return _found(await run_in_threadpool(reading.problems, home(), job_id))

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

    return router
