"""기록 읽기: 호스트 API 가 화면에 줄 값을 기록 파일에서 계산한다. 실행 상태를 고치지 않는다.

실행기가 쓰는 도중에도 읽는다. 반쯤 쓴 마지막 줄은 세지 않고 다음 읽기에서 받는다.
비공개 기록(`.job-private`)과 열쇠 · 체크포인트는 어떤 경로로도 읽지 않는다.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from agent_host.jobs.records import _pid_alive, _process_started

SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
TREE_PART = re.compile(r"job-work[\\/]+[^\\/]+[\\/]+tree(?:[\\/]+|$)")
PR_LINE = re.compile(r"초안 PR: (https?://\S+)")
STEPS = ("design", "acceptance", "implement", "test", "review", "look", "qa", "integrate", "submit")
PRIVATE_STEPS = ("acceptance", "arbitrate")
PREPARING = "작업 폴더를 준비하는 중"
MERGING = "통합 브랜치에 합쳐 시험하는 중"
HIDDEN_NOW = "시험 작성 중(세부는 끝난 뒤 공개)"
LIMIT_WAIT = "사용 한도가 풀리기를 기다리는 중"
# 모델 호출이 없는 단계(시험 · 촬영)도 지금 단계로 보이게, 마지막 진행 기록 다음 단계를 짐작한다(11/09 실시험 3 #111)
_NEXT_OK = {"prepare": "design", "design": "acceptance", "acceptance": "implement", "implement": "test", "test": "review",
            "review": "look", "look": "qa", "qa": "integrate", "arbitrate": "qa", "integrate": "submit"}
_NEXT_FAIL = {"qa": "arbitrate"}
_STEP_NOW = {"test": "프로젝트 시험 돌리는 중", "look": "화면 찍고 기준 그림과 대조하는 중", "qa": "인수 시험 돌리는 중",
             "implement": "지적을 받아 고치러 가는 중", "integrate": MERGING}
CUT_CALL = "실행이 끊겨 끝나지 않은 호출"
TEXT_LIMIT = 2_000_000
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
READ_TOOLS = ("Read", "Grep", "Glob", "LS")
UNDECIDED = ("done", "gave_up", "unsafe", "submit_failed")
BLOCKED = ("needs_info",)


def _complete_lines(path: Path) -> list[str]:
    """줄바꿈으로 끝난 줄만. 없는 파일과 못 읽는 파일은 빈 목록이다."""
    try:
        data = path.read_bytes()
    except OSError:
        return []
    end = data.rfind(b"\n")
    if end < 0:
        return []
    return data[:end].decode("utf-8", errors="replace").split("\n")


def _rows(path: Path) -> list[dict]:
    rows = []
    for line in _complete_lines(path):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _job_dir(home: Path, job_id: str) -> Path | None:
    if not isinstance(job_id, str) or not SAFE_ID.match(job_id):
        return None
    folder = Path(home) / job_id
    return folder if folder.is_dir() else None


def _read_run(home: Path, run_id: str) -> dict | None:
    if not isinstance(run_id, str) or not SAFE_ID.match(run_id):
        return None
    try:
        data = json.loads((Path(home) / "runs" / run_id / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _alive(run: dict) -> bool:
    if run.get("status") != "running" or not _pid_alive(run.get("pid")):
        return False
    saved = run.get("pid_started")
    return saved is None or _process_started(run.get("pid")) == saved


def short_target(target: str) -> str:
    """작업 폴더 안 경로는 저장소 기준으로 보인다. 그 앞은 작업마다 같아 읽는 데 방해만 된다."""
    found = TREE_PART.search(target or "")
    if not found:
        return target or ""
    return target[found.end():] or "."


def describe_tool(tool: str, target: str) -> str:
    target = short_target(target)
    if tool in EDIT_TOOLS:
        return f"{target} 고치는 중"
    if tool in READ_TOOLS:
        return f"{target} 읽는 중"
    if tool == "Bash":
        return "명령 실행 중"
    return f"{tool} 쓰는 중"


def _current(spans: list[dict]) -> dict | None:
    """마지막으로 시작한 호출이 아직 안 닫혔을 때만. 호출 사이에는 없다. 그 앞의 닫히지 않은 호출은 실행이 죽어 끊긴 것이다."""
    closed = {r.get("span_id") for r in spans if r.get("kind") == "call" and r.get("event") == "end"}
    for row in reversed(spans):
        if row.get("kind") == "call" and row.get("event") == "start":
            return None if row.get("span_id") in closed else {"step": row.get("name"), "started_at": row.get("at")}
    return None


def _now(folder: Path, current: dict | None) -> str:
    if not current:
        return ""
    if current["step"] in PRIVATE_STEPS:
        return HIDDEN_NOW
    for row in reversed(_rows(folder / "tools.jsonl")):
        if row.get("event") == "start":
            return describe_tool(row.get("tool", ""), row.get("target", ""))
    return f"{current['step']} 시작하는 중"


def _state(status: str | None, decided: bool, current: dict | None, seen: bool) -> str:
    """칸반의 열: queued · running · waiting · blocked · done"""
    if decided:
        return "done"
    if status in BLOCKED:
        return "blocked"
    if status in UNDECIDED:
        return "waiting"
    return "running" if current or seen else "queued"


def _guess_current(progress: list[dict]) -> dict | None:
    """열린 모델 호출이 없을 때 마지막 진행 기록 다음 단계. 보고까지 끝났으면 없다."""
    last = progress[-1] if progress else None
    if last is None or any(r.get("step") == "submit" for r in progress):
        return None
    step = last.get("step")
    nxt = _NEXT_OK.get(step) if last.get("ok") is not False else _NEXT_FAIL.get(step, "implement")
    return {"step": nxt, "started_at": last.get("at"), "guessed": True} if nxt else None


# 끝난 작업 요약을 기록 파일의 (수정 시각, 크기)로 기억한다. 요약 읽기가 지난 작업 1,620개를 매번 다시 읽어
# 3초 걸렸다(11/11 사무실이 늦게 뜸). 도는 작업은 «지금» 글이 다른 파일에서 오므로 기억하지 않는다
_SUMMARY_CACHE: dict[str, tuple[tuple, dict]] = {}
_SUMMARY_CACHE_LIMIT = 8192


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _job_summary(folder: Path) -> dict:
    stamp = (_stamp(folder / "progress.jsonl"), _stamp(folder / "spans.jsonl"))
    hit = _SUMMARY_CACHE.get(str(folder))
    if hit is not None and hit[0] == stamp:
        return copy.deepcopy(hit[1])
    row = _job_summary_fresh(folder)
    if row["current"] is None:
        if len(_SUMMARY_CACHE) >= _SUMMARY_CACHE_LIMIT:
            _SUMMARY_CACHE.clear()
        _SUMMARY_CACHE[str(folder)] = (stamp, copy.deepcopy(row))
    return row


def _job_summary_fresh(folder: Path) -> dict:
    progress = _rows(folder / "progress.jsonl")
    current = _current(_rows(folder / "spans.jsonl"))
    guessed = None if current else _guess_current(progress)
    submits = [r.get("note") for r in progress if r.get("step") == "submit"]
    decided = any(r.get("step") == "decision" for r in progress)
    status = submits[-1] if submits else None
    # 11/09 실시험 3 #111: 시도 4 인데 시도 2 에서 지난 QA 가 칠해져 있었다. 설계 · 인수 시험(시도 0)과 지금 시도의 단계만 칠한다
    last_try = max((r.get("attempt") or 0 for r in progress), default=0)
    done_steps = list(dict.fromkeys(r.get("step") for r in progress if r.get("step") in STEPS and (r.get("ok") or r.get("step") == "submit")
                                    and ((r.get("attempt") or 0) in (0, last_try) or r.get("step") == "submit")))
    now = _now(folder, current) if current else (_STEP_NOW.get(guessed["step"], "") if guessed else "")
    current = current or guessed
    return {"status": status, "state": _state(status, decided, current, bool(progress)), "current": current, "now": now, "done_steps": done_steps,
            "attempts": max((r.get("attempt") or 0 for r in progress), default=0), "started_at": progress[0].get("at") if progress else None,
            "ended_at": progress[-1].get("at") if submits else None}


def _pr_url(folder: Path) -> str | None:
    try:
        found = PR_LINE.search((folder / "report.md").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return found.group(1) if found else None


def _with_open_calls(folder: Path) -> list[dict]:
    """끝난 호출에 도는 호출을 더한다. 호출 기록은 끝날 때 쓰이므로 도는 동안은 구간 기록에만 있다."""
    calls = _rows(folder / "calls.jsonl")
    known = {c.get("call") for c in calls}
    spans = _rows(folder / "spans.jsonl")
    closed = {r.get("span_id") for r in spans if r.get("kind") == "call" and r.get("event") == "end"}
    starts = [r.get("span_id") for r in spans if r.get("kind") == "call" and r.get("event") == "start"]
    last = starts[-1] if starts else None
    for row in spans:
        span = str(row.get("span_id") or "")
        if row.get("kind") != "call" or row.get("event") != "start" or span in closed or not span.startswith("call-") or not span[5:].isdigit():
            continue
        if int(span[5:]) not in known:
            base = {"call": int(span[5:]), "step": row.get("name"), "requested": row.get("gen_ai.request.model"), "at": row.get("at")}
            calls.append({**base, "running": True} if span == last else {**base, "running": False, "ok": False, "error": CUT_CALL})
    return calls


def job_detail(home: Path, job_id: str) -> dict | None:
    folder = _job_dir(home, job_id)
    if folder is None:
        return None
    calls = _with_open_calls(folder)
    has_tokens = any(c.get("input_tokens") is not None for c in calls)
    return {"job": job_id, **_job_summary(folder), "url": _pr_url(folder), "progress": _rows(folder / "progress.jsonl"), "calls": calls, "calls_count": len(calls),
            "turns": sum(c.get("turns") or 0 for c in calls), "model_sec": round(sum(c.get("sec") or 0 for c in calls)),
            "tokens": {"input": sum(c.get("input_tokens") or 0 for c in calls), "output": sum(c.get("output_tokens") or 0 for c in calls)} if has_tokens else None}


def tools_after(home: Path, job_id: str, after: int, limit: int = 500) -> dict | None:
    """after 번째 줄부터 limit 줄. next 를 다음 after 로 넘긴다. 깨진 줄은 건너뛰되 번호는 센다."""
    folder = _job_dir(home, job_id)
    if folder is None:
        return None
    lines = _complete_lines(folder / "tools.jsonl")
    start = max(after, 0)
    rows = []
    for line in lines[start:start + limit]:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            if row.get("target"):
                row["target"] = short_target(row["target"])
            rows.append(row)
    return {"rows": rows, "next": min(start + limit, max(len(lines), start)), "more": start + limit < len(lines)}


def problems(home: Path, job_id: str) -> list[dict] | None:
    folder = _job_dir(home, job_id)
    return None if folder is None else _rows(folder / "problems.jsonl")


def call_text(home: Path, job_id: str, call: int, kind: str, limit: int = TEXT_LIMIT) -> dict | None:
    """호출 하나의 프롬프트나 CLI 원문. 비공개 호출은 끝나서 옮겨지기 전까지 감춘다."""
    folder = _job_dir(home, job_id)
    if folder is None or kind not in ("prompt", "transcript"):
        return None
    path = folder / ("prompts" if kind == "prompt" else "transcript") / f"{int(call)}.{'txt' if kind == 'prompt' else 'jsonl'}"
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            text = f.read(limit + 1)
    except OSError:
        row = next((c for c in _with_open_calls(folder) if c.get("call") == call), None)
        if row and row.get("step") in PRIVATE_STEPS:
            return {"hidden": True, "text": "", "truncated": False}
        return None
    return {"hidden": False, "text": text[:limit], "truncated": len(text) > limit}


def _after_events(row: dict, number: int, events: list[dict], alive: bool) -> dict:
    """실행 기록으로 작업 기록의 빈틈을 메운다. 예외로 끝난 작업은 제출 줄이 없어 작업 기록만 보면 계속 도는 것처럼 보인다."""
    mine = [e for e in events if e.get("issue") == number]
    ended = next((e.get("note") for e in reversed(mine) if e.get("kind") == "job_end"), None)
    if ended and row["state"] in ("running", "queued"):
        return {**row, "state": "blocked", "status": ended, "current": None, "now": ""}
    if alive and mine and mine[-1].get("kind") == "limit_wait" and row["state"] == "running":
        return {**row, "current": None, "now": LIMIT_WAIT}
    return row


def _waiting_elsewhere(home: Path, run_id: str, have: set[str]) -> list[dict]:
    """지난 실행에 남은 확인 대기. 사이드바가 세는 수와 목록을 맞춘다. 사람이 결정하면 빠진다."""
    found = []
    seen = set(have)
    names = sorted((p.name for p in (Path(home) / "runs").iterdir() if p.is_dir() and p.name != run_id), reverse=True)
    for name in names:
        run = _read_run(home, name)
        if not run:
            continue
        for number, job in sorted((run.get("jobs") or {}).items(), key=lambda kv: int(kv[0])):
            if job in seen:
                continue
            seen.add(job)
            folder = _job_dir(home, job)
            row = _job_summary(folder) if folder else None
            if row and row["state"] == "waiting":
                found.append({"number": int(number), "job": job, "title": (run.get("titles") or {}).get(number, ""), **row, "elsewhere": True})
    return found


def run_detail(home: Path, run_id: str, elsewhere: bool = True) -> dict | None:
    """[elsewhere] 가 거짓이면 지난 실행의 확인 대기를 훑지 않는다(그 줄을 버리는 쪽이 부를 때, 11/11 요약 3초)."""
    run = _read_run(home, run_id)
    if run is None:
        return None
    issues = []
    alive = _alive(run)
    events = _rows(Path(home) / "runs" / run_id / "events.jsonl")
    titles = run.get("titles") or {}
    plan = {r["number"]: r for r in run.get("plan") or [] if isinstance(r, dict) and isinstance(r.get("number"), int)}
    integration = run.get("integration") if isinstance(run.get("integration"), dict) else None
    merging = integration.get("merging") if integration else None
    skipped = {e.get("issue"): e.get("note") or "" for e in events if e.get("kind") == "job_skipped"}
    for number, job in sorted((run.get("jobs") or {}).items(), key=lambda kv: int(kv[0])):
        folder = _job_dir(home, job)
        row = _job_summary(folder) if folder else {"status": None, "state": "queued", "current": None, "now": "", "done_steps": [], "attempts": 0, "started_at": None, "ended_at": None}
        if alive and row["state"] == "queued":     # 실행기가 맡았고 첫 호출 전이다. 기다리는 것이 아니라 작업 폴더를 만드는 중이다
            row = {**row, "state": "running", "now": PREPARING}
        row = _after_events(row, int(number), events, alive)
        if alive and merging == int(number) and row["state"] == "running":
            row = {**row, "current": {"step": "integrate", "started_at": None}, "now": MERGING}
        issues.append({"number": int(number), "job": job, "title": titles.get(number, ""), "after": (plan.get(int(number)) or {}).get("after") or [],
                       "integrating": integration is not None, **row, "elsewhere": False})
    started = {i["number"] for i in issues}
    for number, item in plan.items():
        if number not in started:
            reason = skipped.get(number)
            issues.append({"number": number, "job": None, "title": item.get("title") or "", "after": item.get("after") or [], "integrating": integration is not None, "elsewhere": False,
                           "status": None if reason is None else "skipped", "state": "queued" if reason is None else "skipped", "current": None, "now": "", "done_steps": [],
                           "attempts": 0, "started_at": None, "ended_at": None, **({} if reason is None else {"reason": reason})})
    issues.sort(key=lambda i: i["number"])
    if elsewhere:
        issues += _waiting_elsewhere(home, run_id, {i["job"] for i in issues if i["job"]})
    keep = ("id", "repo", "status", "started_at", "ended_at", "heartbeat", "models", "start_commit", "runner_commit")
    shown = None
    if integration:
        shown = {k: integration.get(k) for k in ("branch", "merging", "pr", "final_failed", "review", "main_conflict", "error")}
        shown.update(merged=integration.get("merged") or [], total=len(set(plan) | set(integration.get("merged") or [])))
    return {**{k: run.get(k) for k in keep}, "alive": alive, "issues": issues, "integration": shown, "has_report": (Path(home) / "runs" / run_id / "report.md").exists()}


def report_text(home: Path, run_id: str) -> str | None:
    if _read_run(home, run_id) is None:
        return None
    try:
        return (Path(home) / "runs" / run_id / "report.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def list_runs(home: Path, limit: int = 20) -> list[dict]:
    folder = Path(home) / "runs"
    if not folder.is_dir():
        return []
    rows = []
    for path in sorted((p for p in folder.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)[:limit]:
        run = _read_run(home, path.name)
        if run:
            rows.append({k: run.get(k) for k in ("id", "repo", "status", "started_at", "ended_at")} | {"alive": _alive(run), "issues": len(run.get("jobs") or {})})
    return rows


def summary(home: Path) -> dict:
    """사이드바 · 홈 카드. 끝난 작업 중 사람이 아직 결정하지 않은 것을 확인 대기로 센다."""
    folder = Path(home) / "runs"
    running = waiting = 0
    latest = newest = None
    if not folder.is_dir():
        return {"running": 0, "waiting": 0, "latest": None}
    names = sorted((p.name for p in folder.iterdir() if p.is_dir()), reverse=True)
    seen: set[str] = set()
    for name in names:
        run = _read_run(home, name)
        if not run:
            continue
        newest = newest or name
        if _alive(run):
            running += 1
            latest = latest or name     # 도는 실행을 먼저 보여 준다
        for job in (run.get("jobs") or {}).values():
            if job in seen:
                continue
            seen.add(job)
            job_folder = _job_dir(home, job)
            if job_folder and _job_summary(job_folder)["state"] == "waiting":
                waiting += 1
    return {"running": running, "waiting": waiting, "latest": latest or newest}
