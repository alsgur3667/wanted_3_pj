"""로컬 정리 요약(계획 2026-10-23 작업 14) — 로컬 호스트의 경로 기록 · 정리 기록을 숫자로만 모은다.

서버로 가는 것은 이 요약뿐이다: 턴 수 · 결과 · 노드 · 직원 도구별 호출 · 승인 / 거절 · 오류 종류 · 응답 시간 · 정리한 파일 수.
사용자의 말 · 오류 문장 · 파일 이름 · 경로는 담지 않는다. 서버는 validate_summary 로 정해진 모양만 받는다.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

VERSION = 1
_KEY = re.compile(r"^[a-z][a-z0-9_.\-]{0,59}$")          # 노드 · 직원 도구 이름. 경로 · 한글 파일 이름은 못 지나간다
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T[0-9:.+\-Z]{8,32}$")
_TOOL_FIELDS = ("calls", "approved", "denied", "failed")
_ERROR_KINDS = (("connection", ("connect", "refused", "연결")), ("timeout", ("timeout", "timed out", "시간 초과")),
                ("auth", ("401", "403", "권한", "token", "토큰")), ("model", ("model", "모델")))


def _when(text: str) -> datetime:
    at = datetime.fromisoformat(text)
    return at.astimezone() if at.tzinfo is None else at       # 정리 기록은 PC 시각(시간대 없음)


def _error_kind(message: str | None) -> str:
    low = (message or "").lower()
    return next((kind for kind, words in _ERROR_KINDS if any(w in low for w in words)), "other")


def _percentile(values: list[int], q: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return int(ordered[min(len(ordered) - 1, int(q * (len(ordered) - 1) + 0.5))])


def _bump(counter: dict, key: str, by: int = 1) -> None:
    counter[key] = counter.get(key, 0) + by


def build_summary(trace_rows: list[dict], batches: list[dict], since: str, until: str | None = None) -> dict:
    """경로 기록(한 턴 한 줄)과 정리 기록(한 번 정리에 한 줄) 중 since 이후만 센다."""
    start = _when(since)
    end = _when(until) if until else datetime.now(timezone.utc)
    turns = [r for r in trace_rows if r.get("ts") and start <= _when(r["ts"]) <= end]
    results, nodes, tools, errors, ms = {}, {}, {}, {}, []
    for r in turns:
        _bump(results, str(r.get("result") or "ok"))
        _bump(nodes, str(r.get("node") or "legacy"))
        ms.append(int(r.get("ms") or 0))
        if r.get("result") == "error":
            _bump(errors, _error_kind(r.get("error")))
        for t in r.get("tools") or []:
            row = tools.setdefault(str(t.get("name")), dict.fromkeys(_TOOL_FIELDS, 0))
            row["calls"] += 1
            row["approved"] += t.get("approval") is True and t.get("ok") is not False
            row["denied"] += t.get("approval") is False
            row["failed"] += t.get("ok") is False
    done = [b for b in batches if b.get("at") and start <= _when(b["at"]) <= end]
    return {"version": VERSION, "since": start.isoformat(), "until": end.isoformat(timespec="seconds"),
            "turns": len(turns), "results": results, "nodes": nodes,
            "tools": {k: v for k, v in tools.items() if _KEY.match(k)}, "errors": errors,
            "ms": {"p50": _percentile(ms, 0.5), "p95": _percentile(ms, 0.95)},
            "organize": {"batches": len(done), "files": sum(len(b.get("moves") or []) for b in done)}}


def _count(value, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 10_000_000:
        raise ValueError(f"{where}: 0 이상의 정수여야 한다")
    return value


def _counts(value, where: str) -> dict:
    if not isinstance(value, dict) or len(value) > 100:
        raise ValueError(f"{where}: 이름 → 숫자 묶음이어야 한다")
    for k, v in value.items():
        if not isinstance(k, str) or not _KEY.match(k):
            raise ValueError(f"{where}: 이름 모양이 아니다({str(k)[:20]!r})")
        _count(v, f"{where}.{k}")
    return value


def validate_summary(data) -> dict:
    """서버 호스트가 받을 때 확인한다. 정해진 칸 · 이름 모양 · 숫자만 통과한다(글 · 경로가 섞이면 ValueError)."""
    allowed = {"version", "since", "until", "turns", "results", "nodes", "tools", "errors", "ms", "organize"}
    if not isinstance(data, dict) or set(data) != allowed:
        raise ValueError(f"칸은 {sorted(allowed)} 이어야 한다")
    if data["version"] != VERSION:
        raise ValueError("모르는 요약 판")
    for k in ("since", "until"):
        if not isinstance(data[k], str) or not _ISO.match(data[k]):
            raise ValueError(f"{k}: ISO 시각이어야 한다")
    _count(data["turns"], "turns")
    for k in ("results", "nodes", "errors"):
        _counts(data[k], k)
    if not isinstance(data["tools"], dict) or len(data["tools"]) > 100:
        raise ValueError("tools: 묶음이어야 한다")
    for name, row in data["tools"].items():
        if not isinstance(name, str) or not _KEY.match(name) or not isinstance(row, dict) or set(row) != set(_TOOL_FIELDS):
            raise ValueError(f"tools: {str(name)[:20]!r} 모양이 아니다")
        for f in _TOOL_FIELDS:
            _count(row[f], f"tools.{name}.{f}")
    for k, fields in (("ms", ("p50", "p95")), ("organize", ("batches", "files"))):
        if not isinstance(data[k], dict) or set(data[k]) != set(fields):
            raise ValueError(f"{k}: {fields} 이어야 한다")
        for f in fields:
            _count(data[k][f], f"{k}.{f}")
    return data
