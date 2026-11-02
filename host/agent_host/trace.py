"""경로 기록(트레이스) — 한 턴에 한 줄(JSON): 누가 · 어떤 의도 · 어느 노드 · 어떤 도구(승인 · 결과) · 결과.

설계: docs/superpowers/specs/2026-10-26-core-flow-design.md 5절. 시나리오 실행 도구(scripts/run_scenarios.py)가
«경로가 기대와 같은가»를 채점할 때, 대시보드가 경로를 보일 때 이 기록을 읽는다.
기록은 부가 기능이다. 쓰다가 실패해도 대화는 그대로 간다.
#188: 도구마다 넘긴 값 · 결과 앞 500자(키 모양은 가림)를 남기고, sink 가 있으면 한 줄씩 서버(게이트웨이 POST /turns)로도 보낸다.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from agent_host.jsonl_keep import JsonlFile
from agent_host.masking import mask

log = logging.getLogger("agent_host.trace")
HEAD = 500   # 넘긴 값 · 결과 · 사람 말 앞 500자(게이트웨이 GATEWAY_HEAD_CHARS 기본값과 같다)


def _head(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return mask(text, HEAD)


@dataclass
class TurnTrace:
    conversation: str
    account: str | None
    role: str | None
    title: str | None
    text: str
    flow: str = "legacy"                 # legacy(매니저 하나) · nodes(의도 분류 → 노드)
    intent: str | None = None
    confidence: float | None = None
    missing: list[str] = field(default_factory=list)
    node: str | None = None
    prompt_version: str | None = None
    tools: list[dict] = field(default_factory=list)
    llm_calls: int = 0
    result: str = "ok"                   # ok · asked · failed · denied · error · cut
    error: str | None = None
    ts: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    _started: float = field(default_factory=time.perf_counter, repr=False)

    def see(self, event: dict) -> None:
        """오케스트레이터가 내보내는 이벤트로 도구 · 승인 · 결과를 채운다."""
        kind = event.get("type")
        if kind == "tool_call":
            self.tools.append({"name": f"{event.get('agent')}.{event.get('tool')}", "approval": None, "ok": None,
                               "args_head": _head(event.get("args")), "result_head": "", "_id": event.get("call_id")})
        elif kind == "approval_request":
            for t in self.tools:
                if t["_id"] == event.get("call_id"):
                    t["approval"] = True       # 승인 카드가 떴다(거절되면 아래에서 False)
        elif kind == "tool_result":
            for t in self.tools:
                if t["_id"] == event.get("call_id"):
                    t["ok"] = bool(event.get("ok"))
                    t["result_head"] = _head(event.get("summary") or event.get("error") or "")
                    if event.get("denied"):
                        t["approval"] = False
        elif kind == "error":
            self.result, self.error = "error", str(event.get("message", ""))[:300]

    def _retried_ok(self, i: int, tool: dict) -> bool:
        """실패한 도구를 뒤에서 다시 불러 성공했나(11/02: 진행 보고가 용어 검사에 걸린 뒤 다시 불러 성공했는데 «도구 실패»로 남았다)."""
        return any(t["name"] == tool["name"] and t["ok"] is True for t in self.tools[i + 1:])

    def finish(self) -> dict:
        if self.result == "ok":
            if any(t["approval"] is False for t in self.tools):
                self.result = "denied"
            elif any(t["ok"] is False and not self._retried_ok(i, t) for i, t in enumerate(self.tools)):
                self.result = "failed"
            elif any(t["ok"] is None for t in self.tools):
                self.result = "cut"            # 도구 결과 전에 끊김
        row = asdict(self)
        row.pop("_started")
        row["tools"] = [{k: v for k, v in t.items() if k != "_id"} for t in self.tools]
        row["ms"] = int((time.perf_counter() - self._started) * 1000)
        return row


class TraceLog:
    """JSONL 파일 하나에 한 줄씩 덧붙인다(잠금 하나). 30일이 지난 줄은 지운다(#187, jsonl_keep).
    sink(#188): 같은 줄에 uid · 보낸 쪽을 붙이고 사람 말을 앞 500자 · 가림으로 줄여 넘긴다(CallLogSender.submit → POST /turns)."""

    def __init__(self, path: Path | str, sink: Callable[[dict], None] | None = None, client: str = "local-host"):
        self.path = Path(path)
        self.sink, self.client = sink, client
        self._file = JsonlFile(self.path)

    def write(self, record: dict) -> None:
        self._file.append(record)
        if self.sink is None:
            return
        try:
            self.sink({**record, "uid": uuid.uuid4().hex, "client": self.client,
                       "text": mask(str(record.get("text") or ""), HEAD)})
        except Exception as e:  # noqa: BLE001 — 서버로 못 보내도 로컬 기록 · 대화는 그대로
            log.warning("경로 기록 보내기 실패: %s", e)

    def safe_write(self, record: dict) -> None:
        try:
            self.write(record)
        except Exception as e:  # noqa: BLE001 — 기록 실패가 대화를 막으면 안 된다
            log.warning("경로 기록 실패: %s", e)
