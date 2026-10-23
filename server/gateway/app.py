"""게이트웨이 — vLLM 앞에서 OpenAI 호환 API를 그대로 중계하고, 모델 호출을 한 줄씩 기록한다.

    uvicorn gateway.app:from_env --factory --host 0.0.0.0 --port 8000   (컨테이너 안. 밖으로는 서버의 127.0.0.1:8210)

환경 변수: GATEWAY_UPSTREAM(기본 http://llm:8000) · GATEWAY_DB(기본 /logs/gateway.db) ·
GATEWAY_STORE_BODY(1이면 프롬프트 · 응답 앞부분을 남김, 기본 1) · GATEWAY_HEAD_CHARS(기본 500) · GATEWAY_KEEP_DAYS(기본 30)

누가 부른 호출인지는 호스트가 붙이는 헤더로 안다: X-Agency-Client · Account · Role · Task · Conversation. 없으면 «모름».
기록은 대시보드(server/dashboard)가 읽는다. 표: calls(설계 4절).
"""
from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
import re
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

UNKNOWN = "모름"
WHO = {"client": "x-agency-client", "account": "x-agency-account", "role": "x-agency-role",
       "task": "x-agency-task", "conversation": "x-agency-conversation"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, client TEXT, account TEXT, role TEXT, task TEXT,
  conversation TEXT, path TEXT, model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER, ttft_ms INTEGER,
  total_ms INTEGER, status TEXT, error TEXT, prompt_head TEXT, reply_head TEXT);
CREATE INDEX IF NOT EXISTS calls_ts ON calls(ts);
"""
# 기록에 남으면 안 되는 꼴: GitHub · Slack · OpenAI 토큰, Bearer, password= · token= 뒤의 값
SECRET = re.compile(r"(ghp_|gho_|github_pat_)[A-Za-z0-9_]{10,}|xox[abprs]-[A-Za-z0-9-]{6,}|sk-[A-Za-z0-9_-]{16,}"
                    r"|(?i:bearer)\s+[A-Za-z0-9._-]{12,}|(?i:(password|passwd|pwd|token|secret)\s*[=:]\s*)\S+")


def mask(text: str, limit: int) -> str:
    return SECRET.sub("[가림]", text or "")[:limit]


@dataclass
class CallInfo:
    client: str = UNKNOWN
    account: str = UNKNOWN
    role: str = UNKNOWN
    task: str = UNKNOWN
    conversation: str = UNKNOWN
    path: str = ""
    model: str = ""
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    ttft_ms: int | None = None
    total_ms: int | None = None
    status: str = "ok"
    error: str = ""
    prompt_head: str = ""
    reply_head: str = ""

    @classmethod
    def empty(cls, **kw) -> "CallInfo":
        return cls(**kw)


class Recorder:
    """SQLite 한 파일. 쓰기마다 새로 연결해 여러 요청이 동시에 와도 안전하게(잠금 하나)."""

    def __init__(self, db_path: Path | str, keep_days: int = 30, head_chars: int = 500, store_body: bool = True):
        self.db_path, self.keep_days, self.head_chars, self.store_body = Path(db_path), keep_days, head_chars, store_body
        self._lock = threading.Lock()
        self._writes = 0
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, sqlite3.connect(self.db_path) as con:
            con.executescript(SCHEMA)

    def write(self, info: CallInfo, ts: str | None = None) -> None:
        row = asdict(info)
        if self.store_body:
            row["prompt_head"] = mask(row["prompt_head"], self.head_chars)
            row["reply_head"] = mask(row["reply_head"], self.head_chars)
        else:
            row["prompt_head"] = row["reply_head"] = ""
        row["ts"] = ts or datetime.now(timezone.utc).isoformat()
        cols = ", ".join(row)
        with self._lock, sqlite3.connect(self.db_path) as con:
            con.execute(f"INSERT INTO calls ({cols}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
        self._writes += 1
        if self._writes % 200 == 0:
            self.prune()

    def prune(self) -> None:
        cut = (datetime.now(timezone.utc) - timedelta(days=self.keep_days)).isoformat()
        with self._lock, sqlite3.connect(self.db_path) as con:
            con.execute("DELETE FROM calls WHERE ts < ?", (cut,))


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _prompt_text(body: dict) -> str:
    """기록용 프롬프트: 마지막 사용자 메시지(없으면 prompt). 이미지 등은 [이미지]로."""
    msgs = body.get("messages") or []
    for m in reversed(msgs):
        if m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, list):
                return " ".join(p.get("text", "[이미지]") if isinstance(p, dict) else str(p) for p in c)
            return str(c or "")
    return str(body.get("prompt") or "")


async def relay(chunks, rec: Recorder, info: CallInfo, started: float):
    """스트리밍 응답을 그대로 흘려보내며 첫 글자 시간 · 토큰 · 응답 앞부분을 모은다. 끝나든 끊기든 한 줄 남긴다."""
    reply, buf, finished = [], b"", False
    try:
        async for chunk in chunks:
            buf += chunk
            while b"\n\n" in buf:
                event, buf = buf.split(b"\n\n", 1)
                for line in event.splitlines():
                    if not line.startswith(b"data:"):
                        continue
                    data = line[5:].strip()
                    if data == b"[DONE]":
                        continue
                    try:
                        obj = json.loads(data)
                    except ValueError:
                        continue
                    for ch in obj.get("choices") or []:
                        delta = ch.get("delta") or {}
                        piece = delta.get("content")
                        if (piece or delta.get("tool_calls")) and info.ttft_ms is None:
                            info.ttft_ms = _ms(started) if started else 0   # 글이든 도구 호출이든 첫 응답
                        if piece:
                            reply.append(piece)
                    usage = obj.get("usage")
                    if usage:
                        info.prompt_tokens = usage.get("prompt_tokens")
                        info.completion_tokens = usage.get("completion_tokens")
            yield chunk
        finished = True
    finally:
        if not finished and info.status == "ok":
            info.status = "끊김"
        info.total_ms = _ms(started) if started else 0
        info.reply_head = "".join(reply)
        rec.write(info)


def create_app(db_path: Path | str, upstream: str, transport: httpx.AsyncBaseTransport | None = None,
               store_body: bool = True, head_chars: int = 500, keep_days: int = 30) -> FastAPI:
    rec = Recorder(db_path, keep_days=keep_days, head_chars=head_chars, store_body=store_body)
    rec.prune()
    client = httpx.AsyncClient(base_url=upstream, transport=transport, timeout=httpx.Timeout(600, connect=5))
    @asynccontextmanager
    async def lifespan(_app):
        yield
        await client.aclose()

    app = FastAPI(title="oct3 gateway", lifespan=lifespan)

    def who(request: Request) -> dict:
        # 호스트는 한글 · / 를 퍼센트로 바꿔 보낸다(host/agent_host/llm.py agency_headers)
        return {k: (unquote(request.headers.get(h) or "") or UNKNOWN) for k, h in WHO.items()}

    @app.get("/health")
    async def health():
        return {"ok": True}

    @app.get("/metrics")
    async def metrics():
        try:
            r = await client.get("/metrics")
        except httpx.HTTPError as e:
            return Response(f"# upstream down: {e}\n", status_code=502, media_type="text/plain")
        return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type", "text/plain"))

    @app.get("/v1/{path:path}")
    async def get_any(path: str):
        try:
            r = await client.get(f"/v1/{path}")
        except httpx.HTTPError as e:
            return JSONResponse({"error": f"모델 서버에 닿지 않는다: {e}"}, status_code=502)
        return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))

    @app.post("/v1/{path:path}")
    async def post_any(path: str, request: Request):
        raw = await request.body()
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {}
        info = CallInfo(**who(request), path=f"/v1/{path}", model=str(body.get("model") or ""),
                        prompt_head=_prompt_text(body))
        stream = bool(body.get("stream"))
        if stream:   # 스트리밍이면 마지막 조각에 토큰 수를 달라고 한다
            body["stream_options"] = {**(body.get("stream_options") or {}), "include_usage": True}
            raw = json.dumps(body).encode()
        started = time.perf_counter()
        headers = {"content-type": "application/json"}
        if auth := request.headers.get("authorization"):
            headers["authorization"] = auth
        try:
            if not stream:
                r = await client.post(f"/v1/{path}", content=raw, headers=headers)
                info.total_ms = _ms(started)
                try:
                    out = r.json()
                except ValueError:
                    out = {}
                usage = out.get("usage") or {}
                info.prompt_tokens, info.completion_tokens = usage.get("prompt_tokens"), usage.get("completion_tokens")
                choices = out.get("choices") or [{}]
                info.reply_head = str(((choices[0] or {}).get("message") or {}).get("content") or "")
                if r.status_code >= 400:
                    info.status, info.error = f"http_{r.status_code}", r.text[:300]
                rec.write(info)
                return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))
            up = client.build_request("POST", f"/v1/{path}", content=raw, headers=headers)
            resp = await client.send(up, stream=True)
        except httpx.HTTPError as e:
            info.status, info.error, info.total_ms = "upstream_down", str(e)[:300], _ms(started)
            rec.write(info)
            return JSONResponse({"error": f"모델 서버에 닿지 않는다: {e}"}, status_code=502)

        async def once(data: bytes):
            yield data

        async def body_iter():
            # 이미 다 읽힌 응답(시험용 가짜 · 일부 프록시)은 한 번에 흘린다
            chunks = once(resp.content) if resp.is_stream_consumed else resp.aiter_raw()
            try:
                async for part in relay(chunks, rec, info, started):
                    yield part
            finally:
                await resp.aclose()

        if resp.status_code >= 400:
            info.status = f"http_{resp.status_code}"
        return StreamingResponse(body_iter(), status_code=resp.status_code,
                                 media_type=resp.headers.get("content-type", "text/event-stream"))

    return app


def from_env() -> FastAPI:
    """uvicorn --factory 가 부른다(가져오기만 할 때는 DB를 만들지 않게)."""
    return create_app(os.environ.get("GATEWAY_DB", "/logs/gateway.db"),
                      os.environ.get("GATEWAY_UPSTREAM", "http://llm:8000"),
                      store_body=os.environ.get("GATEWAY_STORE_BODY", "1") == "1",
                      head_chars=int(os.environ.get("GATEWAY_HEAD_CHARS", "500")),
                      keep_days=int(os.environ.get("GATEWAY_KEEP_DAYS", "30")))
