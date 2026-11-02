"""대시보드 데이터 읽기 — 화면이 쓰는 JSON 을 만든다. 쓰기는 시나리오 결과 올리기(save_result)뿐이다.

읽는 것: 감시 기록(logs/gpu-*.jsonl) · 게이트웨이 호출 기록(logs/gateway.db 의 calls · turns 표) · vLLM 지표(/metrics 글) ·
시나리오 결과(logs/scenarios/*.json) · 서버 호스트 요청 기록(logs/host-requests.jsonl).
호출 종류(#189): 경로로 나눈다 — audio/transcriptions 는 STT, embeddings 는 임베딩, 그 밖은 LLM.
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
GROUPS = {"all", "day", "account", "role", "task", "model", "client", "kind"}
KIND_PATH = {"audio/transcriptions": "stt", "embeddings": "embed"}
_KIND_SQL = {"stt": "path = 'audio/transcriptions'", "embed": "path = 'embeddings'",
             "llm": "COALESCE(path, '') NOT IN ('audio/transcriptions', 'embeddings')"}
TURN_SLACK = timedelta(seconds=2)   # 턴이 끝난 뒤 조금 늦게 찍힌 호출도 그 턴에 넣는다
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


def kind_of(path: str | None) -> str:
    return KIND_PATH.get(path or "", "llm")


def _where(since: str | None = None, kind: str | None = None) -> tuple[str, tuple]:
    if kind and kind not in _KIND_SQL:
        raise ValueError(f"종류는 {sorted(_KIND_SQL)} 중 하나")
    parts, args = [], []
    if since:
        parts.append("ts >= ?")
        args.append(since)
    if kind:
        parts.append(_KIND_SQL[kind])
    return (" WHERE " + " AND ".join(parts) if parts else ""), tuple(args)


def token_usage(db: Path, group: str, since: str | None = None, kind: str | None = None) -> list[dict]:
    """토큰 사용량 묶음. group: all · day · account · role · task · model · client · kind(LLM · STT · 임베딩)."""
    if group not in GROUPS:
        raise ValueError(f"묶음은 {sorted(GROUPS)} 중 하나")
    where, args = _where(since, kind)
    rows = _rows(db, "SELECT ts, account, role, task, model, client, path, prompt_tokens p, completion_tokens c FROM calls"
                     + where, args)
    out: dict[str, dict] = {}
    for r in rows:
        key = ("전체" if group == "all" else _kst_day(r["ts"]) if group == "day" else kind_of(r["path"]) if group == "kind"
               else (r[group] or "모름"))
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
                     " FROM calls WHERE COALESCE(path, '') != 'audio/transcriptions'"   # STT 는 토큰이 없다
                     " ORDER BY total_tokens DESC LIMIT ?", (n,))


def calls(db: Path, limit: int = 50, offset: int = 0, account: str | None = None, role: str | None = None,
          task: str | None = None, status: str | None = None, kind: str | None = None,
          conversation: str | None = None) -> list[dict]:
    where, args = [], []
    for col, val in (("account", account), ("role", role), ("task", task), ("status", status), ("conversation", conversation)):
        if val:
            where.append(f"{col} = ?")
            args.append(val)
    if kind:
        _where(kind=kind)   # 모르는 종류면 ValueError
        where.append(_KIND_SQL[kind])
    sql = "SELECT * FROM calls" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?"
    return [{**r, "kind": kind_of(r.get("path"))} for r in _rows(db, sql, (*args, max(1, min(limit, 500)), max(0, offset)))]


def _pct(values: list[int], q: float) -> int | None:
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    return v[max(0, math.ceil(q * len(v)) - 1)]       # 가장 가까운 순위


def latency(db: Path, since: str | None = None, kind: str = "llm") -> dict:
    """응답 시간 · 오류율. 기본은 LLM 만(STT 조각은 초 단위라 섞으면 LLM 수치가 흐려진다, 리뷰 #190)."""
    where, args = _where(since, kind)
    rows = _rows(db, "SELECT ttft_ms, total_ms, status, completion_tokens FROM calls" + where, args)
    ok = [r for r in rows if r["status"] == "ok"]
    speeds = [r["completion_tokens"] / (r["total_ms"] / 1000) for r in ok
              if r["completion_tokens"] and r["total_ms"] and r["total_ms"] > 0]
    return {"count": len(rows), "errors": len(rows) - len(ok),
            "p50_ttft_ms": _pct([r["ttft_ms"] for r in rows], 0.5), "p95_ttft_ms": _pct([r["ttft_ms"] for r in rows], 0.95),
            "p50_total_ms": _pct([r["total_ms"] for r in rows], 0.5), "p95_total_ms": _pct([r["total_ms"] for r in rows], 0.95),
            "tokens_per_s": round(sum(speeds) / len(speeds), 1) if speeds else None}


def _when(ts: str | None) -> datetime | None:
    try:
        d = datetime.fromisoformat(ts or "")
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _turn(row: dict) -> dict:
    out = dict(row)
    for k in ("tools", "missing"):
        try:
            out[k] = json.loads(row.get(k) or "[]")
        except ValueError:
            out[k] = []
    return out


def turns(db: Path, limit: int = 50, offset: int = 0, account: str | None = None, result: str | None = None,
          client: str | None = None) -> list[dict]:
    """경로 기록(#188, 게이트웨이 turns 표) — 새 턴이 위. 로컬 · 서버 호스트 모두."""
    where, args = [], []
    for col, val in (("account", account), ("result", result), ("client", client)):
        if val:
            where.append(f"{col} = ?")
            args.append(val)
    sql = "SELECT * FROM turns" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?"
    return [_turn(r) for r in _rows(db, sql, (*args, max(1, min(limit, 500)), max(0, offset)))]


def conversation(db: Path, conversation_id: str) -> dict:
    """대화 하나: 턴(시각 순)마다 그 턴 동안의 모델 호출을 붙인다. 어느 턴에도 들지 않은 호출은 other_calls."""
    ts = [_turn(r) for r in _rows(db, "SELECT * FROM turns WHERE conversation = ? ORDER BY ts, id", (conversation_id,))]
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    cs = sorted(({**r, "kind": kind_of(r.get("path"))} for r in
                 _rows(db, "SELECT * FROM calls WHERE conversation = ?", (conversation_id,))),
                key=lambda r: _when(r["ts"]) or oldest)
    other = []
    for t in ts:
        t["calls"] = []
    for c in cs:
        at = _when(c["ts"])
        home = None
        for t in ts:
            start = _when(t["ts"])
            if at and start and start <= at <= start + timedelta(milliseconds=t.get("ms") or 0) + TURN_SLACK:
                home = t
        (home["calls"] if home else other).append(c)
    return {"conversation": conversation_id, "turns": ts, "other_calls": other}


def stt_usage(db: Path) -> list[dict]:
    """받아쓰기 사용량(#189) — 한국 날짜별 조각 수 · 오디오 길이(초) · 실패 수 · 조각 평균 처리 시간."""
    rows = _rows(db, "SELECT ts, audio_sec, status, total_ms FROM calls WHERE " + _KIND_SQL["stt"])
    out: dict[str, dict] = {}
    for r in rows:
        day = _kst_day(r["ts"])
        b = out.setdefault(day, {"day": day, "chunks": 0, "audio_sec": 0.0, "failed": 0, "_ms": []})
        b["chunks"] += 1
        b["audio_sec"] = round(b["audio_sec"] + (r["audio_sec"] or 0), 2)
        b["failed"] += r["status"] != "ok"
        if r["total_ms"] is not None:
            b["_ms"].append(r["total_ms"])
    items = sorted(out.values(), key=lambda b: b["day"])
    for b in items:
        spent = b.pop("_ms")
        b["avg_ms"] = round(sum(spent) / len(spent)) if spent else None
    return items


def read_requests(folder: Path, limit: int = 200, errors: bool = False) -> list[dict]:
    """서버 호스트 요청 기록(logs/host-requests.jsonl) — 새 요청이 위. errors 면 4xx · 5xx 만. 깨진 줄은 건너뛴다."""
    f = Path(folder) / "host-requests.jsonl"
    if not f.exists():
        return []
    out = []
    for line in reversed(f.read_text(encoding="utf-8", errors="replace").splitlines()):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or (errors and not (isinstance(r.get("status"), int) and r["status"] >= 400)):
            continue
        out.append({k: r.get(k) for k in ("ts", "account", "method", "path", "status", "ms")})
        if len(out) >= limit:
            break
    return out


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
