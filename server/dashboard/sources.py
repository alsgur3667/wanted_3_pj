"""대시보드 데이터 읽기 — 화면이 쓰는 JSON 을 만든다. 쓰기는 시나리오 결과 올리기(save_result)뿐이다.

읽는 것: 감시 기록(logs/gpu-*.jsonl) · 게이트웨이 호출 기록(logs/gateway.db) · vLLM 지표(/metrics 글) · 시나리오 결과(logs/scenarios/*.json).
시각은 기록이 UTC(게이트웨이) · KST(감시)로 섞여 있어, 날짜 묶음은 한국 시각으로 맞춘다.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
GROUPS = {"all", "day", "account", "role", "task", "model", "client"}
_NAME = re.compile(r"^[0-9A-Za-z가-힣._-]+\.json$")
_LABEL = re.compile(r"^[0-9A-Za-z가-힣._-]{1,60}$")
_AT = re.compile(r"^[0-9-]{1,20}$")


def _rows(db: Path, sql: str, args: tuple = ()) -> list[dict]:
    db = Path(db)
    if not db.exists():
        return []
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)   # 읽기만(쓰기는 게이트웨이)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql, args)]
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()


def _kst_day(ts: str) -> str:
    try:
        return datetime.fromisoformat(ts).astimezone(KST).strftime("%Y-%m-%d")
    except ValueError:
        return ts[:10]


def token_usage(db: Path, group: str, since: str | None = None) -> list[dict]:
    """토큰 사용량 묶음. group: all · day · account · role · task · model · client."""
    if group not in GROUPS:
        raise ValueError(f"묶음은 {sorted(GROUPS)} 중 하나")
    rows = _rows(db, "SELECT ts, account, role, task, model, client, prompt_tokens p, completion_tokens c FROM calls"
                     + (" WHERE ts >= ?" if since else ""), (since,) if since else ())
    out: dict[str, dict] = {}
    for r in rows:
        key = "전체" if group == "all" else _kst_day(r["ts"]) if group == "day" else (r[group] or "모름")
        b = out.setdefault(key, {"key": key, "calls": 0, "prompt": 0, "completion": 0, "total": 0})
        p, c = r["p"] or 0, r["c"] or 0
        b["calls"] += 1
        b["prompt"] += p
        b["completion"] += c
        b["total"] += p + c
    items = list(out.values())
    return sorted(items, key=lambda b: b["key"]) if group == "day" else sorted(items, key=lambda b: -b["total"])


def top_calls(db: Path, n: int = 10) -> list[dict]:
    return _rows(db, "SELECT id, ts, account, role, task, model, prompt_tokens, completion_tokens,"
                     " COALESCE(prompt_tokens,0)+COALESCE(completion_tokens,0) AS total_tokens, total_ms, status"
                     " FROM calls ORDER BY total_tokens DESC LIMIT ?", (n,))


def calls(db: Path, limit: int = 50, offset: int = 0, account: str | None = None, role: str | None = None,
          task: str | None = None, status: str | None = None) -> list[dict]:
    where, args = [], []
    for col, val in (("account", account), ("role", role), ("task", task), ("status", status)):
        if val:
            where.append(f"{col} = ?")
            args.append(val)
    sql = "SELECT * FROM calls" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?"
    return _rows(db, sql, (*args, max(1, min(limit, 500)), max(0, offset)))


def _pct(values: list[int], q: float) -> int | None:
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    return v[max(0, math.ceil(q * len(v)) - 1)]       # 가장 가까운 순위


def latency(db: Path, since: str | None = None) -> dict:
    rows = _rows(db, "SELECT ttft_ms, total_ms, status, completion_tokens FROM calls" + (" WHERE ts >= ?" if since else ""),
                 (since,) if since else ())
    ok = [r for r in rows if r["status"] == "ok"]
    speeds = [r["completion_tokens"] / (r["total_ms"] / 1000) for r in ok
              if r["completion_tokens"] and r["total_ms"] and r["total_ms"] > 0]
    return {"count": len(rows), "errors": len(rows) - len(ok),
            "p50_ttft_ms": _pct([r["ttft_ms"] for r in rows], 0.5), "p95_ttft_ms": _pct([r["ttft_ms"] for r in rows], 0.95),
            "p50_total_ms": _pct([r["total_ms"] for r in rows], 0.5), "p95_total_ms": _pct([r["total_ms"] for r in rows], 0.95),
            "tokens_per_s": round(sum(speeds) / len(speeds), 1) if speeds else None}


def read_monitor(folder: Path, since: str | None = None, limit: int = 2000) -> list[dict]:
    """감시 기록(gpu-*.jsonl). 깨진 줄은 건너뛰고, 전력 · 온도가 없는 옛 줄은 None."""
    out = []
    for f in sorted(Path(folder).glob("gpu-*.jsonl")):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if since and r.get("ts", "") < since:
                continue
            gpus = [{"i": g.get("i"), "used": g.get("used"), "free": g.get("free"), "total": g.get("total"),
                     "util": g.get("util"), "power_w": g.get("power_w"), "temp_c": g.get("temp_c")}
                    for g in r.get("gpus") or []]
            out.append({"ts": r.get("ts"), "gpus": gpus, "procs": len(r.get("procs") or []),
                        "ram": r.get("ram") or {}, "oct3": r.get("oct3") or {}})
    return out[-limit:]


def parse_metrics(text: str) -> dict:
    """vLLM /metrics 글에서 대기 · 실행 요청 수, KV 캐시 사용률."""
    def first(name: str) -> float | None:
        m = re.search(rf"^{re.escape(name)}(?:{{[^}}]*}})?\s+([0-9.eE+-]+)\s*$", text or "", flags=re.M)
        return float(m.group(1)) if m else None
    return {"waiting": first("vllm:num_requests_waiting"), "running": first("vllm:num_requests_running"),
            "kv_cache": first("vllm:gpu_cache_usage_perc") if first("vllm:gpu_cache_usage_perc") is not None
            else first("vllm:kv_cache_usage_perc")}


def save_result(folder: Path, data: dict) -> str:
    """run_scenarios.py 결과(json)를 저장한다. 이름 · 모양이 이상하면 ValueError."""
    meta = data.get("meta") if isinstance(data, dict) else None
    if not isinstance(meta, dict) or not isinstance(data.get("summary"), dict) or not isinstance(data.get("scores"), list):
        raise ValueError("meta · summary · scores 가 있어야 한다")
    label, at = str(meta.get("label", "")), str(meta.get("at", ""))
    if not _LABEL.match(label) or ".." in label or not _AT.match(at):
        raise ValueError("label · at 이 올바르지 않다")
    name = f"{at}-{label}.json"
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return name


def list_runs(folder: Path) -> list[dict]:
    out = []
    for f in sorted(Path(folder).glob("*.json"), reverse=True):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        m, s = d.get("meta") or {}, d.get("summary") or {}
        out.append({"file": f.name, "label": m.get("label"), "at": m.get("at"), "model": m.get("model"),
                    "flow": m.get("flow"), "passed": s.get("passed"), "total": s.get("total")})
    return out


def save_stt(folder: Path, data: dict) -> str:
    """compare_stt.py 결과(json)를 저장한다. 같은 시각 이름이 있으면 -2 … 를 붙인다(덮어쓰지 않는다)."""
    meta = data.get("meta") if isinstance(data, dict) else None
    if not isinstance(meta, dict) or not isinstance(data.get("runs"), list) or not isinstance(meta.get("engines"), list):
        raise ValueError("meta(engines) · runs 가 있어야 한다")
    at = str(meta.get("at", ""))
    if not _AT.match(at):
        raise ValueError("at 이 올바르지 않다")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    name, n = f"stt-{at}.json", 1
    while (folder / name).exists():
        n += 1
        name = f"stt-{at}-{n}.json"
    (folder / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return name


def list_stt(folder: Path) -> list[dict]:
    """받아쓰기 비교 결과를 줄(엔진 × 녹음)로 편다. 새 실행이 위."""
    out = []
    for f in sorted(Path(folder).glob("stt-*.json"), reverse=True):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        m = d.get("meta") or {}
        for r in d.get("runs") or []:
            out.append({"file": f.name, "at": m.get("at"), "commit": m.get("commit"), "gpu_note": m.get("gpu_note"),
                        **{k: r.get(k) for k in ("engine", "model", "audio", "duration", "rtf", "cer", "failed", "error")}})
    return out


def load_run(folder: Path, name: str) -> dict:
    if not _NAME.match(name) or ".." in name:
        raise ValueError("결과 파일 이름이 올바르지 않다")
    path = (Path(folder) / name).resolve()
    if path.parent != Path(folder).resolve() or not path.exists():
        raise ValueError("결과 파일이 없다")
    return json.loads(path.read_text(encoding="utf-8"))
