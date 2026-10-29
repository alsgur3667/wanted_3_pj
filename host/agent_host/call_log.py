"""상용 API 호출 기록 — 호스트가 OpenAI 로 바로 부를 때도 팀 서버 게이트웨이 기록(calls 표)에 남긴다.

설계: docs/superpowers/specs/2026-10-29-direct-call-log-design.md
- RecordingLLM: 모델 연결을 감싸 호출마다 게이트웨이와 같은 칸의 기록 한 줄을 만든다(uid 는 여기서 만든다)
기록이 어떤 이유로 실패해도 모델 호출과 답은 그대로 간다.
"""
from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from agent_host.llm import TurnEnd

log = logging.getLogger("agent_host.call_log")
UNKNOWN = "모름"
HEAD = 500   # prompt_head · reply_head 앞 500자(게이트웨이 GATEWAY_HEAD_CHARS 기본값과 같다)
WHO = ("account", "role", "task", "conversation")


def prompt_text(messages: list[dict]) -> str:
    """기록용 프롬프트: 마지막 사용자 메시지. 이미지 등은 [이미지](게이트웨이 _prompt_text 와 같은 규칙)."""
    for m in reversed(messages or []):
        if isinstance(m, dict) and m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, list):
                return " ".join(p.get("text", "[이미지]") if isinstance(p, dict) else str(p) for p in c)
            return str(c or "")
    return ""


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
        started, reply = time.perf_counter(), []
        try:
            async for part in self._llm.stream(messages, tools, meta=meta):
                if row["ttft_ms"] is None and (isinstance(part, str) and part or isinstance(part, TurnEnd)):
                    row["ttft_ms"] = _ms(started)   # 글이든 도구 호출이든 첫 응답
                if isinstance(part, str):
                    reply.append(part)
                elif isinstance(part, TurnEnd):
                    usage = part.usage or {}
                    row["prompt_tokens"], row["completion_tokens"] = usage.get("prompt_tokens"), usage.get("completion_tokens")
                yield part
        except Exception as e:
            row["status"], row["error"] = "error", str(e)[:300]
            raise
        finally:
            row["total_ms"], row["reply_head"] = _ms(started), "".join(reply)[:HEAD]
            try:
                self._sink(row)
            except Exception as e:   # noqa: BLE001 — 기록은 부가 기능이다
                log.warning("호출 기록 실패: %s", e)


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
