"""게이트웨이 — vLLM 앞에서 OpenAI 호환 API를 그대로 중계하고, 모델 호출을 한 줄씩 기록한다.

    uvicorn gateway.app:from_env --factory --host 0.0.0.0 --port 8000   (컨테이너 안. 밖으로는 서버의 127.0.0.1:8210)

환경 변수: GATEWAY_UPSTREAM(기본 http://llm:8000) · GATEWAY_DB(기본 /logs/gateway.db) ·
GATEWAY_STORE_BODY(1이면 프롬프트 · 응답 앞부분을 남김, 기본 1) · GATEWAY_HEAD_CHARS(기본 500) · GATEWAY_KEEP_DAYS(기본 30)

누가 부른 호출인지는 호스트가 붙이는 헤더로 안다: X-Agency-Client · Account · Role · Task · Conversation. 없으면 «모름».
기록은 대시보드(server/dashboard)가 읽는다. 표: calls(설계 4절).

지킬 것(10/23 검토): 기록이 실패해도 모델 호출은 그대로 간다. 기록은 이벤트 루프 밖(스레드)에서 쓴다.
스트리밍이 어디서 끊기든 기록 한 줄 · 업스트림 응답 닫기는 꼭 한 번(StreamCall.finish). DB 파일은 600 권한.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote

import anyio
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

log = logging.getLogger("oct3.gateway")
UNKNOWN = "모름"
WHO = {"client": "x-agency-client", "account": "x-agency-account", "role": "x-agency-role",
       "task": "x-agency-task", "conversation": "x-agency-conversation"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, client TEXT, account TEXT, role TEXT, task TEXT,
  conversation TEXT, path TEXT, model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER, ttft_ms INTEGER,
  total_ms INTEGER, status TEXT, error TEXT, prompt_head TEXT, reply_head TEXT, uid TEXT, audio_sec REAL);
CREATE INDEX IF NOT EXISTS calls_ts ON calls(ts);
CREATE TABLE IF NOT EXISTS turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE, ts TEXT NOT NULL, client TEXT, conversation TEXT,
  account TEXT, role TEXT, title TEXT, text TEXT, flow TEXT, intent TEXT, confidence REAL, missing TEXT, node TEXT,
  prompt_version TEXT, tools TEXT, llm_calls INTEGER, result TEXT, error TEXT, ms INTEGER);
CREATE INDEX IF NOT EXISTS turns_ts ON turns(ts);
CREATE INDEX IF NOT EXISTS turns_conversation ON turns(conversation);
"""
# 경로 기록(#188): 호스트(로컬 · 서버)가 턴마다 한 줄을 POST /turns 로 보낸다. missing · tools 는 JSON 글로 둔다
TURN_COLUMNS = ("uid", "ts", "client", "conversation", "account", "role", "title", "text", "flow", "intent",
                "confidence", "missing", "node", "prompt_version", "tools", "llm_calls", "result", "error", "ms")
# 호스트가 OpenAI 로 바로 부른 호출(POST /log)은 호스트가 만든 uid 로 한 번만 넣는다. 게이트웨이를 거친 줄은 uid 가 비어 있다
UID_INDEX = "CREATE UNIQUE INDEX IF NOT EXISTS calls_uid ON calls(uid) WHERE uid IS NOT NULL"
LOG_LIMIT = 500   # POST /log · /turns 한 번에 받는 기록 수
# 기록에 남으면 안 되는 꼴: GitHub · Slack · OpenAI · AWS 키, Bearer, JSON 의 "password": "…", password= · api_key= 뒤의 값
SECRET = re.compile(
    r"(ghp_|gho_|github_pat_)[A-Za-z0-9_]{10,}|xox[abprs]-[A-Za-z0-9-]{6,}|xapp-[A-Za-z0-9-]{6,}"
    r"|sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|(?i:bearer)\s+[A-Za-z0-9._-]{12,}"
    r"|\"(?i:password|passwd|pwd|token|secret|api[_-]?key)\"\s*:\s*\"[^\"]*\""
    r"|(?i:(password|passwd|pwd|token|secret|api[_-]?key)\s*[=:]\s*)\S+")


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
    audio_sec: float | None = None   # STT 호출만(#187): 받아쓴 조각의 길이(초). 토큰이 없는 모델이라 이것으로 사용량을 본다

    @classmethod
    def empty(cls, **kw) -> "CallInfo":
        return cls(**kw)


class Recorder:
    """SQLite 한 파일(WAL). 쓰기마다 새로 연결하고 잠금 하나로 줄 세운다. 대시보드가 읽어도 쓰기가 막히지 않는다."""

    def __init__(self, db_path: Path | str, keep_days: int = 30, head_chars: int = 500, store_body: bool = True):
        self.db_path, self.keep_days, self.head_chars, self.store_body = Path(db_path), keep_days, head_chars, store_body
        self._lock = threading.Lock()
        self._writes = 0
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self._connect() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)
            have = {r[1] for r in con.execute("PRAGMA table_info(calls)")}
            for col, kind in (("uid", "TEXT"), ("audio_sec", "REAL")):   # 10/29 · 11/02 전에 만든 DB
                if col not in have:
                    con.execute(f"ALTER TABLE calls ADD COLUMN {col} {kind}")
            con.execute(UID_INDEX)
        try:   # 공용 서버: 프롬프트 앞부분이 들어 있으니 우리 계정만 읽게
            os.chmod(self.db_path, 0o600)
        except OSError:
            pass

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=5)
        con.execute("PRAGMA busy_timeout=5000")
        return con

    def _clean(self, row: dict) -> dict:
        if self.store_body:
            row["prompt_head"] = mask(row.get("prompt_head") or "", self.head_chars)
            row["reply_head"] = mask(row.get("reply_head") or "", self.head_chars)
        else:
            row["prompt_head"] = row["reply_head"] = ""
        row["error"] = mask(row.get("error") or "", 300)   # 오류 본문이 입력을 되울릴 수 있다
        return row

    def write(self, info: CallInfo, ts: str | None = None) -> None:
        row = self._clean(asdict(info))
        row["ts"] = ts or datetime.now(timezone.utc).isoformat()
        cols = ", ".join(row)
        with self._lock, self._connect() as con:
            con.execute(f"INSERT INTO calls ({cols}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
        self._count_write()

    def write_many(self, rows: list[dict]) -> tuple[int, int]:
        """호스트가 보낸 기록(uid · ts 필수). 같은 uid 는 건너뛴다. 돌려주는 값: (새로 넣음, 건너뜀)."""
        names = [f for f in CallInfo.__dataclass_fields__] + ["ts", "uid"]
        added = 0
        with self._lock, self._connect() as con:
            for raw in rows:
                row = self._clean({k: raw.get(k) for k in names})
                for k in WHO:
                    row[k] = row[k] or UNKNOWN
                cur = con.execute(f"INSERT OR IGNORE INTO calls ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                                  list(row.values()))
                added += cur.rowcount
        self._count_write(len(rows))
        return added, len(rows) - added

    def _count_write(self, n: int = 1) -> None:
        before, self._writes = self._writes, self._writes + n
        if before // 200 != self._writes // 200:
            self.prune()

    def write_turns(self, rows: list[dict]) -> tuple[int, int]:
        """호스트가 보낸 경로 기록(uid · ts 필수). 같은 uid 는 건너뛴다. 사람 말 · 도구 값과 결과는 키 모양을 가린다."""
        added = 0
        with self._lock, self._connect() as con:
            for raw in rows:
                row = {k: raw.get(k) for k in TURN_COLUMNS}
                # 값마다 먼저 가린다(JSON 글로 바꾼 뒤에는 따옴표가 \" 로 바뀌어 가림 규칙에 걸리지 않는다)
                tools = [{k: mask(v, self.head_chars) if isinstance(v, str) else v for k, v in t.items()}
                         for t in row["tools"] or [] if isinstance(t, dict)]
                row["tools"] = json.dumps(tools, ensure_ascii=False)
                row["missing"] = json.dumps([str(x) for x in row["missing"] or []], ensure_ascii=False)
                row["text"] = mask(str(row["text"] or ""), self.head_chars)
                row["error"] = mask(str(row["error"] or ""), 300)
                row["account"] = row["account"] or UNKNOWN
                cur = con.execute(f"INSERT OR IGNORE INTO turns ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                                  list(row.values()))
                added += cur.rowcount
        self._count_write(len(rows))
        return added, len(rows) - added

    def prune(self) -> None:
        cut = (datetime.now(timezone.utc) - timedelta(days=self.keep_days)).isoformat()
        with self._lock, self._connect() as con:
            con.execute("DELETE FROM calls WHERE ts < ?", (cut,))
            con.execute("DELETE FROM turns WHERE ts < ?", (cut,))


async def record(rec: Recorder, info: CallInfo) -> None:
    """이벤트 루프를 막지 않게 스레드에서 쓰고, 실패해도 호출은 그대로 둔다(로그만)."""
    try:
        await asyncio.to_thread(rec.write, info)
    except Exception as e:   # noqa: BLE001 — 기록은 부가 기능이다
        log.warning("호출 기록 실패: %s", e)


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _content(m: dict) -> str:
    c = m.get("content")
    if isinstance(c, list):
        return " ".join(p.get("text", "[이미지]") if isinstance(p, dict) else str(p) for p in c)
    return str(c or "")


def _prompt_text(body: dict) -> str:
    """기록용 프롬프트: 보낸 메시지의 마지막 것(없으면 prompt). 도구 결과면 «[도구 결과 이름]»을 앞에 붙인다(#188).
    이미지 등은 [이미지]로. 호스트 call_log.prompt_text 와 같은 규칙이다."""
    msgs = [m for m in body.get("messages") or [] if isinstance(m, dict)]
    if not msgs:
        return str(body.get("prompt") or "")
    last = msgs[-1]
    if last.get("role") != "tool":
        return _content(last)
    name = next(((c.get("function") or {}).get("name") for m in msgs for c in m.get("tool_calls") or []
                 if isinstance(c, dict) and c.get("id") == last.get("tool_call_id")), None)
    return f"[도구 결과 {name}] {_content(last)}" if name else f"[도구 결과] {_content(last)}"


def _reply_text(text: str, calls: list[tuple[str, str]]) -> str:
    """기록용 답: 답 글. 글 없이 도구만 불렀으면 «[도구 호출] 이름(넘긴 값)»(#188, 호스트 call_log.reply_text 와 같다)."""
    if text or not calls:
        return text
    return " · ".join(f"[도구 호출] {name}({args})" for name, args in calls)


class StreamCall:
    """스트리밍 호출 하나. relay 가 흘리며 모으고, finish 가 기록 한 줄 · 업스트림 닫기를 정확히 한 번 한다.
    finish 는 relay 의 끝(정상 · 끊김)과 응답 뒤 작업(BackgroundTask) 양쪽에서 불린다 — 응답이 시작되기도 전에
    끊기면 relay 가 한 번도 돌지 않기 때문이다."""

    def __init__(self, rec: Recorder, info: CallInfo, resp, started: float):
        self.rec, self.info, self.resp, self.started = rec, info, resp, started
        self.reply: list[str] = []
        self.calls: dict[int, list[str]] = {}   # 도구 호출 조각(index → [이름, 넘긴 값])
        self.completed = False
        self.done = False

    def _parse(self, event: bytes) -> None:
        info = self.info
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
                    info.ttft_ms = _ms(self.started) if self.started else 0   # 글이든 도구 호출이든 첫 응답
                if piece:
                    self.reply.append(piece)
                for tc in delta.get("tool_calls") or []:
                    if not isinstance(tc, dict):
                        continue
                    slot = self.calls.setdefault(tc.get("index", 0), ["", ""])
                    fn = tc.get("function") or {}
                    slot[0] += fn.get("name") or ""
                    slot[1] += fn.get("arguments") or ""
            usage = obj.get("usage")
            if usage:
                info.prompt_tokens = usage.get("prompt_tokens")
                info.completion_tokens = usage.get("completion_tokens")

    async def relay(self, chunks):
        buf = b""
        try:
            async for chunk in chunks:
                buf += chunk
                while b"\n\n" in buf:
                    event, buf = buf.split(b"\n\n", 1)
                    self._parse(event)
                yield chunk
            self.completed = True
        finally:
            await self.finish()

    async def finish(self) -> None:
        if self.done:
            return
        self.done = True
        info = self.info
        if not self.completed and info.status == "ok":
            info.status = "끊김"
        info.total_ms = _ms(self.started) if self.started else 0
        info.reply_head = _reply_text("".join(self.reply), [tuple(self.calls[i]) for i in sorted(self.calls)])
        with anyio.CancelScope(shield=True):   # 끊김으로 취소된 중이라도 기록 · 닫기는 끝낸다
            await record(self.rec, info)
            if self.resp is not None:
                try:
                    await self.resp.aclose()
                except Exception as e:   # noqa: BLE001
                    log.warning("업스트림 응답 닫기 실패: %s", e)


async def relay(chunks, rec: Recorder, info: CallInfo, started: float):
    """StreamCall 없이 흘리기(시험 · 다른 쓰임용). 끝나든 끊기든 한 줄 남긴다."""
    async for chunk in StreamCall(rec, info, None, started).relay(chunks):
        yield chunk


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

    @app.post("/log")
    async def log_calls(request: Request):
        """호스트가 남긴 호출 기록을 받는다(OpenAI 로 바로 부른 LLM · STT · 임베딩). uids: 새로 넣었거나 이미 있던 uid(호스트가 대기 파일에서 지운다)."""
        try:
            rows = json.loads(await request.body() or b"[]")
        except ValueError:
            return JSONResponse({"error": "JSON 배열이 아니다"}, status_code=422)
        if not isinstance(rows, list) or not all(isinstance(r, dict) and r.get("uid") and r.get("ts") for r in rows):
            return JSONResponse({"error": "기록마다 uid · ts 가 있어야 한다"}, status_code=422)
        if len(rows) > LOG_LIMIT:
            return JSONResponse({"error": f"한 번에 {LOG_LIMIT}개까지"}, status_code=413)
        added, skipped = await asyncio.to_thread(rec.write_many, rows)
        return {"added": added, "skipped": skipped, "uids": [str(r["uid"]) for r in rows]}

    @app.post("/turns")
    async def log_turns(request: Request):
        """호스트(로컬 · 서버)가 보낸 경로 기록(#188). 받는 규칙은 /log 와 같다(uid 로 한 번만, 500개까지)."""
        try:
            rows = json.loads(await request.body() or b"[]")
        except ValueError:
            return JSONResponse({"error": "JSON 배열이 아니다"}, status_code=422)
        if not isinstance(rows, list) or not all(isinstance(r, dict) and r.get("uid") and r.get("ts") for r in rows):
            return JSONResponse({"error": "기록마다 uid · ts 가 있어야 한다"}, status_code=422)
        if len(rows) > LOG_LIMIT:
            return JSONResponse({"error": f"한 번에 {LOG_LIMIT}개까지"}, status_code=413)
        added, skipped = await asyncio.to_thread(rec.write_turns, rows)
        return {"added": added, "skipped": skipped, "uids": [str(r["uid"]) for r in rows]}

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
        if not isinstance(body, dict):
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
                if not isinstance(out, dict):
                    out = {}
                usage = out.get("usage") or {}
                info.prompt_tokens, info.completion_tokens = usage.get("prompt_tokens"), usage.get("completion_tokens")
                choices = out.get("choices") or [{}]
                msg = (choices[0] or {}).get("message") or {}
                info.reply_head = _reply_text(str(msg.get("content") or ""),
                                              [((c.get("function") or {}).get("name") or "", (c.get("function") or {}).get("arguments") or "")
                                               for c in msg.get("tool_calls") or [] if isinstance(c, dict)])
                if r.status_code >= 400:
                    info.status, info.error = f"http_{r.status_code}", r.text[:300]
                await record(rec, info)
                return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))
            up = client.build_request("POST", f"/v1/{path}", content=raw, headers=headers)
            resp = await client.send(up, stream=True)
        except httpx.HTTPError as e:
            info.status, info.error, info.total_ms = "upstream_down", str(e)[:300], _ms(started)
            await record(rec, info)
            return JSONResponse({"error": f"모델 서버에 닿지 않는다: {e}"}, status_code=502)

        if resp.status_code >= 400:
            info.status = f"http_{resp.status_code}"
        call = StreamCall(rec, info, resp, started)

        async def once(data: bytes):
            yield data

        # 이미 다 읽힌 응답(시험용 가짜 · 일부 프록시)은 한 번에 흘린다
        chunks = once(resp.content) if resp.is_stream_consumed else resp.aiter_raw()
        return StreamingResponse(call.relay(chunks), status_code=resp.status_code,
                                 media_type=resp.headers.get("content-type", "text/event-stream"),
                                 background=BackgroundTask(call.finish))

    return app


def from_env() -> FastAPI:
    """uvicorn --factory 가 부른다(가져오기만 할 때는 DB를 만들지 않게)."""
    return create_app(os.environ.get("GATEWAY_DB", "/logs/gateway.db"),
                      os.environ.get("GATEWAY_UPSTREAM", "http://llm:8000"),
                      store_body=os.environ.get("GATEWAY_STORE_BODY", "1") == "1",
                      head_chars=int(os.environ.get("GATEWAY_HEAD_CHARS", "500")),
                      keep_days=int(os.environ.get("GATEWAY_KEEP_DAYS", "30")))
