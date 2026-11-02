"""운영 대시보드 — 앱과 별도인 웹(설계 2026-10-23 5절 + 2026-10-26 시나리오 화면).

    uvicorn dashboard.app:from_env --factory --host 0.0.0.0 --port 8000   (컨테이너 안. 밖으로는 서버의 127.0.0.1:8240)

환경 변수: DASH_LOGS(기본 /logs: gateway.db · gpu-*.jsonl · scenarios/) · DASH_GATEWAY(기본 http://gateway:8000)
쓰기는 시나리오 결과 올리기(POST /api/runs)뿐이다. 서버의 127.0.0.1 에만 열고 ssh 터널로 본다.
"""
from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from dashboard import sources as src

STATIC = Path(__file__).resolve().parent / "static"
MAX_UPLOAD = 2 * 1024 * 1024
KST = timezone(timedelta(hours=9))


def _today_utc_start() -> str:
    start = datetime.now(KST).replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc).isoformat()


def create_app(logs: Path | str, gateway: str, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    logs = Path(logs)
    db, runs, stt = logs / "gateway.db", logs / "scenarios", logs / "stt"
    client = httpx.AsyncClient(base_url=gateway, transport=transport, timeout=httpx.Timeout(5, connect=2))

    @asynccontextmanager
    async def lifespan(_app):
        yield
        await client.aclose()

    app = FastAPI(title="oct3 dashboard", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    async def models() -> tuple[list[dict], dict, str | None]:
        try:
            m = (await client.get("/v1/models")).json().get("data") or []
            metrics = src.parse_metrics((await client.get("/metrics")).text)
            return [{"id": x.get("id"), "max_model_len": x.get("max_model_len")} for x in m], metrics, None
        except (httpx.HTTPError, ValueError, AttributeError) as e:
            return [], src.parse_metrics(""), f"모델 서버에 닿지 않는다: {e}"

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/models")
    async def model_status():
        mlist, queue, err = await models()
        return {"models": mlist, "queue": queue, "error": err}

    @app.get("/api/overview")
    async def overview():
        # 모델 서버는 부르지 않는다(꺼져 있으면 시간 초과까지 화면 전체가 늦어진다). 모델은 /api/models 로 따로
        today = _today_utc_start()
        recs = src.read_monitor(logs, limit=1)
        # 개요 수치는 LLM 만(STT · 임베딩은 «호출과 토큰»에서 종류별로)
        all_tokens = src.token_usage(db, "all", kind="llm")
        today_tokens = src.token_usage(db, "all", since=today, kind="llm")
        return {"tokens": all_tokens[0] if all_tokens else {"calls": 0, "prompt": 0, "completion": 0, "total": 0},
                "tokens_today": today_tokens[0] if today_tokens else {"calls": 0, "prompt": 0, "completion": 0, "total": 0},
                "latency": src.latency(db), "latency_today": src.latency(db, since=today),
                "gpu": recs[-1]["gpus"] if recs else [], "monitor_ts": recs[-1]["ts"] if recs else None,
                "oct3": recs[-1]["oct3"] if recs else {}, "runs": src.list_runs(runs)[:5]}

    @app.get("/api/tokens")
    async def tokens(group: str = "all", since: str | None = None, kind: str | None = None):
        try:
            return src.token_usage(db, group, since, kind or None)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/top")
    async def top(n: int = 10):
        return src.top_calls(db, max(1, min(n, 50)))

    @app.get("/api/calls")
    async def call_list(limit: int = 50, offset: int = 0, account: str | None = None, role: str | None = None,
                        task: str | None = None, status: str | None = None, kind: str | None = None,
                        conversation: str | None = None):
        try:
            return src.calls(db, limit, offset, account, role, task, status, kind or None, conversation)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/turns")
    async def turn_list(limit: int = 50, offset: int = 0, account: str | None = None, result: str | None = None,
                        client: str | None = None):
        return src.turns(db, limit, offset, account, result, client)

    @app.get("/api/conversations/{conversation_id}")
    async def conversation_detail(conversation_id: str):
        return src.conversation(db, conversation_id)

    @app.get("/api/stt-usage")
    async def stt_usage():
        return src.stt_usage(db)

    @app.get("/api/requests")
    async def request_list(limit: int = 200, errors: bool = False):
        return src.read_requests(logs, max(1, min(limit, 1000)), errors)

    @app.get("/api/system")
    async def system(hours: int = 48):
        since = (datetime.now(KST) - timedelta(hours=max(1, min(hours, 24 * 31)))).isoformat()
        return {"records": src.read_monitor(logs, since=since)}

    @app.get("/api/runs")
    async def run_list():
        return src.list_runs(runs)

    @app.get("/api/runs/{name}")
    async def run_detail(name: str):
        try:
            return src.load_run(runs, name)
        except ValueError as e:
            raise HTTPException(404, str(e)) from e

    @app.post("/api/runs", status_code=201)
    async def run_upload(request: Request):
        body = await request.body()
        if len(body) > MAX_UPLOAD:
            raise HTTPException(413, "결과가 너무 크다(2MB 까지)")
        try:
            name = src.save_result(runs, json.loads(body))
        except (ValueError, TypeError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"file": name}

    @app.get("/api/stt")
    async def stt_list():
        return src.list_stt(stt)

    @app.get("/api/stt/{name}")
    async def stt_detail(name: str):
        try:
            return src.load_run(stt, name)
        except ValueError as e:
            raise HTTPException(404, str(e)) from e

    @app.post("/api/stt", status_code=201)
    async def stt_upload(request: Request):
        body = await request.body()
        if len(body) > MAX_UPLOAD:
            raise HTTPException(413, "결과가 너무 크다(2MB 까지)")
        try:
            name = src.save_stt(stt, json.loads(body))
        except (ValueError, TypeError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"file": name}

    return app


def from_env() -> FastAPI:
    return create_app(os.environ.get("DASH_LOGS", "/logs"), os.environ.get("DASH_GATEWAY", "http://gateway:8000"))
