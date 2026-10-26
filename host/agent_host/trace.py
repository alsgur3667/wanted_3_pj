"""경로 기록(트레이스) — 한 턴에 한 줄(JSON): 누가 · 어떤 의도 · 어느 노드 · 어떤 도구(승인 · 결과) · 결과.

설계: docs/superpowers/specs/2026-10-26-core-flow-design.md 5절. 시나리오 실행 도구(scripts/run_scenarios.py)가
«경로가 기대와 같은가»를 채점할 때, 대시보드가 경로를 보일 때 이 기록을 읽는다.
기록은 부가 기능이다. 쓰다가 실패해도 대화는 그대로 간다.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("agent_host.trace")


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
                               "_id": event.get("call_id")})
        elif kind == "approval_request":
            for t in self.tools:
                if t["_id"] == event.get("call_id"):
                    t["approval"] = True       # 승인 카드가 떴다(거절되면 아래에서 False)
        elif kind == "tool_result":
            for t in self.tools:
                if t["_id"] == event.get("call_id"):
                    t["ok"] = bool(event.get("ok"))
                    if event.get("denied"):
                        t["approval"] = False
        elif kind == "error":
            self.result, self.error = "error", str(event.get("message", ""))[:300]

    def finish(self) -> dict:
        if self.result == "ok":
            if any(t["approval"] is False for t in self.tools):
                self.result = "denied"
            elif any(t["ok"] is False for t in self.tools):
                self.result = "failed"
            elif any(t["ok"] is None for t in self.tools):
                self.result = "cut"            # 도구 결과 전에 끊김
        row = asdict(self)
        row.pop("_started")
        row["tools"] = [{k: v for k, v in t.items() if k != "_id"} for t in self.tools]
        row["ms"] = int((time.perf_counter() - self._started) * 1000)
        return row


class TraceLog:
    """JSONL 파일 하나에 한 줄씩 덧붙인다(잠금 하나)."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._lock = threading.Lock()

    def write(self, record: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False)
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def safe_write(self, record: dict) -> None:
        try:
            self.write(record)
        except Exception as e:  # noqa: BLE001 — 기록 실패가 대화를 막으면 안 된다
            log.warning("경로 기록 실패: %s", e)
