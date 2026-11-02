"""상용 API 호출 기록 — 호스트가 OpenAI 로 바로 부를 때도 팀 서버 게이트웨이 기록(calls 표)에 남긴다.

설계: docs/superpowers/specs/2026-10-29-direct-call-log-design.md
- RecordingLLM: 모델 연결을 감싸 호출마다 게이트웨이와 같은 칸의 기록 한 줄을 만든다(uid 는 여기서 만든다)
- ServiceLog: STT · 임베딩 호출 기록(#187). 두 서버는 게이트웨이를 거치지 않으므로 호스트가 남긴다
기록이 어떤 이유로 실패해도 모델 호출과 답은 그대로 간다.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Callable
from contextvars import ContextVar, Token
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from agent_host.llm import TurnEnd

log = logging.getLogger("agent_host.call_log")
UNKNOWN = "모름"
HEAD = 500   # prompt_head · reply_head 앞 500자(게이트웨이 GATEWAY_HEAD_CHARS 기본값과 같다)
WHO = ("account", "role", "task", "conversation")
# 지금 턴의 «누가 · 직무 · 대화». 오케스트레이터가 턴을 시작할 때 정한다.
# STT · 임베딩은 이 값을 인자로 받지 않으므로 여기서 꺼낸다(asyncio.to_thread 도 이 값을 그대로 넘긴다)
call_meta: ContextVar[dict] = ContextVar("agency_call_meta", default={})


def set_call_meta(meta: dict) -> Token:
    return call_meta.set({k: meta.get(k) for k in ("account", "role", "conversation")})


def _content(m: dict) -> str:
    c = m.get("content")
    if isinstance(c, list):
        return " ".join(p.get("text", "[이미지]") if isinstance(p, dict) else str(p) for p in c)
    return str(c or "")


def prompt_text(messages: list[dict]) -> str:
    """기록용 프롬프트: 보낸 메시지의 마지막 것(#188). 도구 결과면 «[도구 결과 이름]»을 앞에 붙인다.
    도구를 부른 뒤 다시 묻는 호출도 무엇을 보냈는지 보이게 한다. 이미지 등은 [이미지](게이트웨이 _prompt_text 와 같은 규칙)."""
    msgs = [m for m in messages or [] if isinstance(m, dict)]
    if not msgs:
        return ""
    last = msgs[-1]
    if last.get("role") != "tool":
        return _content(last)
    name = next((c.get("function", {}).get("name") for m in msgs for c in m.get("tool_calls") or []
                 if isinstance(c, dict) and c.get("id") == last.get("tool_call_id")), None)
    return f"[도구 결과 {name}] {_content(last)}" if name else f"[도구 결과] {_content(last)}"


def reply_text(text: str, tool_calls) -> str:
    """기록용 답: 답 글. 글 없이 도구만 불렀으면 «[도구 호출] 이름(넘긴 값)»(#188)."""
    if text or not tool_calls:
        return text
    return " · ".join(f"[도구 호출] {c.name}({c.arguments})" for c in tool_calls)


class RecordingLLM:
    """감싼 모델의 조각을 그대로 내보내고, 끝나면(성공 · 실패 모두) sink(row) 를 한 번 부른다."""

    def __init__(self, llm, sink: Callable[[dict], None], client: str):
        self._llm, self._sink, self._client = llm, sink, client

    def __getattr__(self, name):
        return getattr(self._llm, name)

    async def stream(self, messages, tools, meta=None):
        meta = meta or {}
        row = {"uid": uuid.uuid4().hex, "ts": datetime.now(timezone.utc).isoformat(),
               "client": meta.get("client") or self._client, **{k: meta.get(k) or UNKNOWN for k in WHO},
               "path": "chat/completions", "model": str(getattr(self._llm, "model", "") or ""),
               "prompt_tokens": None, "completion_tokens": None, "ttft_ms": None, "total_ms": None,
               "status": "ok", "error": "", "prompt_head": prompt_text(messages)[:HEAD], "reply_head": ""}
        started, reply, called = time.perf_counter(), [], []
        try:
            async for part in self._llm.stream(messages, tools, meta=meta):
                if row["ttft_ms"] is None and (isinstance(part, str) and part or isinstance(part, TurnEnd)):
                    row["ttft_ms"] = _ms(started)   # 글이든 도구 호출이든 첫 응답
                if isinstance(part, str):
                    reply.append(part)
                elif isinstance(part, TurnEnd):
                    usage = part.usage or {}
                    row["prompt_tokens"], row["completion_tokens"] = usage.get("prompt_tokens"), usage.get("completion_tokens")
                    called = list(part.tool_calls or [])
                yield part
        except Exception as e:
            row["status"], row["error"] = "error", str(e)[:300]
            raise
        finally:
            row["total_ms"], row["reply_head"] = _ms(started), reply_text("".join(reply), called)[:HEAD]
            try:
                self._sink(row)
            except Exception as e:   # noqa: BLE001 — 기록은 부가 기능이다
                log.warning("호출 기록 실패: %s", e)


class ServiceLog:
    """STT · 임베딩 호출 한 번에 기록 한 줄(게이트웨이 calls 표와 같은 칸 + audio_sec). sink 는 CallLogSender.submit."""

    def __init__(self, sink: Callable[[dict], None], client: str):
        self._sink, self._client = sink, client

    def record(self, path: str, model: str, task: str, started: float, error: str = "", **fields) -> None:
        """started 는 time.perf_counter() 로 잰 시작 시각. fields: prompt_tokens · prompt_head · audio_sec."""
        total = _ms(started)
        meta = call_meta.get()
        row = {"uid": uuid.uuid4().hex,
               "ts": (datetime.now(timezone.utc) - timedelta(milliseconds=total)).isoformat(),
               "client": self._client, **{k: meta.get(k) or UNKNOWN for k in ("account", "role", "conversation")},
               "task": task, "path": path, "model": model, "prompt_tokens": None, "completion_tokens": None,
               "ttft_ms": None, "total_ms": total, "status": "error" if error else "ok", "error": error[:300],
               "prompt_head": "", "reply_head": "", "audio_sec": None, **fields}
        row["prompt_head"] = (row["prompt_head"] or "")[:HEAD]
        try:
            self._sink(row)
        except Exception as e:   # noqa: BLE001 — 기록은 부가 기능이다
            log.warning("호출 기록 실패: %s", e)


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


class CallLogSender:
    """기록을 대기 파일(jsonl)에 먼저 쌓고, 게이트웨이 POST /log 로 보낸다. 서버가 받았다고 답한 uid 만 지운다.

    - 422 · 413(게이트웨이가 형식을 거절): 그 묶음을 지운다(끝없이 다시 보내지 않게).
      그 밖의 응답(404 · 401 · 429 · 5xx)과 연결 실패: 그대로 두고 다음에 다시 보낸다 — 배포 전 게이트웨이 · 잘못된 주소에 기록을 잃지 않게
    - 쓰다가 꺼져 끊긴 줄 · 글자가 중간에 잘린 줄은 깨진 줄로 버리고, 다음 기록은 새 줄에서 시작한다
    - 깨진 줄 · keep_days 가 지난 줄은 보내지 않고 지운다
    - 대기 파일을 고치는 곳은 잠금 하나로 줄 세운다. 지울 때는 파일을 다시 읽어, 보내는 동안 새로 붙은 줄을 잃지 않는다
    """

    BATCH = 500
    REJECTED = (413, 422)   # 게이트웨이 POST /log 가 «형식이 틀렸다»로 돌려주는 응답만

    def __init__(self, url: str, outbox: Path, http: httpx.AsyncClient | None = None, keep_days: int = 30,
                 timeout: float = 5.0, endpoint: str = "/log"):
        self.url, self.outbox, self.keep_days, self.timeout = url.rstrip("/"), Path(outbox), keep_days, timeout
        self.endpoint = endpoint   # /log: 호출 기록 · /turns: 경로 기록(#188). 받는 쪽 규칙(uid 로 한 번만)은 같다
        self._http = http
        self._file_lock = threading.Lock()
        self._flush_lock: asyncio.Lock | None = None
        self._tasks: set[asyncio.Task] = set()
        self._loop: asyncio.AbstractEventLoop | None = None   # 작업 스레드(받아쓰기 · 임베딩)에서 온 기록을 넘길 루프

    def submit(self, row: dict) -> None:
        """대기 파일에 붙이고, 돌고 있는 이벤트 루프가 있으면 뒤에서 보낸다. 부르는 쪽을 기다리게 하지 않는다."""
        try:
            with self._file_lock:
                self.outbox.parent.mkdir(parents=True, exist_ok=True)
                with self.outbox.open("ab") as f:
                    if f.tell() and not self._ends_with_newline():   # 쓰다가 꺼져 줄이 끊겼으면 새 줄로 시작한다
                        f.write(b"\n")
                    f.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
        except OSError as e:
            log.warning("호출 기록 대기 파일에 쓰지 못했다: %s", e)
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # 작업 스레드: 앱의 루프를 알면 그리로 넘겨 바로 보낸다. 모르면 대기 파일에 두고 다음 주기에 보낸다
            loop = self._loop
            if loop is not None and not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(self._spawn)
                except RuntimeError:   # 루프가 닫히는 중
                    pass
            return
        self._loop = loop
        self._spawn()

    def _spawn(self) -> None:
        task = asyncio.get_running_loop().create_task(self.flush())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def pending(self) -> list[asyncio.Task]:
        return list(self._tasks)

    async def flush(self) -> int:
        """대기 파일을 500개씩 보낸다. 돌려주는 값: 서버가 받은 기록 수."""
        if self._flush_lock is None:
            self._flush_lock = asyncio.Lock()
        async with self._flush_lock:
            rows, drop = self._read()
            accepted = 0
            for i in range(0, len(rows), self.BATCH):
                batch = rows[i:i + self.BATCH]
                try:
                    r = await self._client().post(f"{self.url}{self.endpoint}", json=batch, timeout=self.timeout)
                except httpx.HTTPError as e:
                    log.info("호출 기록을 보내지 못했다(다음에 다시): %s", e)
                    break
                if r.status_code in self.REJECTED:
                    log.warning("게이트웨이가 호출 기록 %d개를 거절했다(%d): %s", len(batch), r.status_code, r.text[:200])
                    drop |= {row["uid"] for row in batch}
                    continue
                if r.status_code >= 300:
                    log.info("게이트웨이 응답 %d — 호출 기록을 남겨 두고 다음에 다시 보낸다", r.status_code)
                    break
                try:
                    got = set(r.json().get("uids") or [])
                except (ValueError, AttributeError):
                    break
                accepted += len(got)
                drop |= got
            if drop:
                self._remove(drop)
            return accepted

    async def run_forever(self, every: float = 300) -> None:
        """켤 때 한 번, 그 뒤 every 초마다 다시 보낸다. 이 루프를 기억해 작업 스레드의 기록도 바로 보낸다."""
        self._loop = asyncio.get_running_loop()
        while True:
            try:
                await self.flush()
            except Exception as e:   # noqa: BLE001 — 기록은 부가 기능이다
                log.warning("호출 기록 다시 보내기 실패: %s", e)
            await asyncio.sleep(every)

    def _ends_with_newline(self) -> bool:
        with self.outbox.open("rb") as f:
            f.seek(-1, os.SEEK_END)
            return f.read(1) == b"\n"

    def _lines(self) -> list[str]:
        """한 줄씩. 글자가 중간에 잘린 줄(쓰다가 꺼짐)이 있어도 읽기 전체가 멈추지 않게 바꿔 읽는다 — 그 줄은 깨진 줄로 버린다."""
        return self.outbox.read_bytes().decode("utf-8", errors="replace").splitlines() if self.outbox.exists() else []

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient()
        return self._http

    def _read(self) -> tuple[list[dict], set]:
        """(보낼 기록, 지울 uid · 깨진 줄 표시). 깨진 줄은 None 으로 지울 목록에 넣는다."""
        cut = datetime.now(timezone.utc) - timedelta(days=self.keep_days)
        rows, drop = [], set()
        with self._file_lock:
            lines = self._lines()
        for line in lines:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                ts = datetime.fromisoformat(row["ts"])
                if ts.tzinfo is None:   # 시간대가 없으면 UTC 로 본다(호스트는 늘 UTC 로 적는다)
                    ts = ts.replace(tzinfo=timezone.utc)
                uid = row["uid"]
            except (ValueError, KeyError, TypeError):
                drop.add(None)
                continue
            if ts < cut:
                drop.add(uid)
            else:
                rows.append(row)
        return rows, drop

    def _remove(self, drop: set) -> None:
        with self._file_lock:
            lines = self._lines()
            keep = []
            for line in lines:
                if not line.strip():
                    continue
                try:
                    uid = json.loads(line)["uid"]
                except (ValueError, KeyError, TypeError):
                    uid = None   # 깨진 줄
                if uid not in drop:
                    keep.append(line)
            tmp = self.outbox.with_suffix(".tmp")
            tmp.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
            os.replace(tmp, self.outbox)


def _log_url(env) -> str:
    url = (env.get("CALL_LOG_URL") or "").strip().rstrip("/")
    if url.endswith("/v1"):   # OPENAI_BASE_URL 처럼 /v1 을 붙여도 /log 로 간다(/v1/log 는 게이트웨이의 모델 중계로 빠진다)
        url = url[:-3]
    return url


def turn_log_from_env(env, db_path: Path) -> CallLogSender | None:
    """경로 기록(턴마다 한 줄)을 게이트웨이 POST /turns 로 보내는 쪽(#188). CALL_LOG_URL 이 없으면 None(로컬 파일만)."""
    url = _log_url(env)
    return CallLogSender(url, Path(db_path).parent / "turn-outbox.jsonl", endpoint="/turns") if url else None


def _same_place(base_url: str, log_url: str) -> bool:
    """모델 주소가 기록을 받는 게이트웨이와 같은 곳인가(/v1 · 끝의 / · localhost 표기 차이는 무시)."""
    def norm(u: str) -> str:
        u = u.strip().rstrip("/")
        return (u[:-3] if u.endswith("/v1") else u).replace("://localhost", "://127.0.0.1")
    return bool(base_url) and norm(base_url) == norm(log_url)


def call_log_from_env(env, llm, db_path: Path):
    """(모델 연결, 보내는 쪽). CALL_LOG_URL 이 있으면 보내는 쪽을 만든다(STT · 임베딩 기록도 이리로 보낸다, #187).
    모델 연결은 게이트웨이를 거치지 않을 때 감싼다 — base_url 이 없거나(OpenAI 기본), 게이트웨이가 아닌 주소일 때
    (서버 호스트는 https://api.openai.com/v1 을 적는다). 게이트웨이를 거치는 호출은 게이트웨이가 기록한다(두 번 남지 않게)."""
    sender = call_sender_from_env(env, db_path)
    return (wrap_for_log(llm, sender, env), sender) if sender else (llm, None)


def call_sender_from_env(env, db_path: Path) -> CallLogSender | None:
    """호출 기록을 게이트웨이 POST /log 로 보내는 쪽. CALL_LOG_URL 이 없으면 None."""
    url = _log_url(env)
    return CallLogSender(url, Path(db_path).parent / "call-outbox.jsonl") if url else None


def wrap_for_log(llm, sender: CallLogSender, env):
    """게이트웨이를 거치지 않는 모델 연결만 감싼다(모델 전환에서 두 벌을 따로 감싼다)."""
    if _same_place(getattr(llm, "base_url", None) or "", sender.url):
        return llm
    return RecordingLLM(llm, sender.submit, client=env.get("AGENT_HOST_CLIENT") or "local-host")


def start_background(app, sender: CallLogSender, every: float = 300) -> None:
    """앱이 켜질 때 대기 파일을 보내고, 그 뒤 every 초마다 다시 보낸다. 앱의 원래 lifespan 은 그대로 감싼다."""
    from contextlib import asynccontextmanager

    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a):
        task = asyncio.create_task(sender.run_forever(every))
        try:
            async with original(a) as state:
                yield state
        finally:
            task.cancel()

    app.router.lifespan_context = lifespan
