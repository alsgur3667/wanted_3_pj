"""자동화 화면용 계산: 진행 화면 · 끝난 뒤 · 기록 탭이 쓸 값을 기록에서 만든다. 기록을 고치지 않는다.

실행기 기록 읽기는 `jobs.reading` 을 그대로 쓰고, 화면 규칙만 여기서 더한다.
- 진행 화면에는 그 실행의 이슈만 보인다. 지난 실행의 끝난 이슈를 섞지 않는다(11/08 «내가 볼 것 43»).
- 통합 브랜치에 합친 이슈는 «끝남» 열이다. 사람이 볼 것은 포기 · 막힘 · 건너뜀뿐이다(시안 «진행 중» · «끝난 뒤»).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from agent_host.jobs import reading, screens
from agent_host.jobs.direction import Direction, list_directions

SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
MINE = ("waiting", "blocked", "skipped")
MERGE_FILE = "merge.json"
SEEN_FILE = "pr_seen.json"     # GitHub 에서 읽은 PR 상태(병합 · 닫힘). 앱 밖에서 병합한 PR 을 확인으로 남기지 않는다
SETTLED = ("MERGED", "CLOSED")
MISJUDGED_FILE = "misjudged.jsonl"
MARKABLE = ("review_fix", "qa_code", "qa_test", "qa_unknown")     # 리뷰 지적과 판정 줄만 오판으로 표시한다
QA_KINDS = ("qa_code", "qa_test", "qa_unknown")
BLOCKED = ("needs_info", "blocked")     # 막힘(사람이 정보를 줘야 이어 간다)


# ---------- 읽기 도우미 ----------

def read_json(path: Path) -> dict | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def read_lines(path: Path) -> list[dict]:
    """줄바꿈으로 끝난 줄만 읽는다. 쓰는 도중의 마지막 줄은 다음에 받는다."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return []
    end = data.rfind(b"\n")
    rows = []
    for line in (data[:end].decode("utf-8", errors="replace").split("\n") if end >= 0 else []):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def read_run(home: Path, run_id: str) -> dict | None:
    if not isinstance(run_id, str) or not SAFE_ID.match(run_id):
        return None
    return read_json(Path(home) / "runs" / run_id / "run.json")


def job_folder(home: Path, job_id: str) -> Path | None:
    if not isinstance(job_id, str) or not SAFE_ID.match(job_id):
        return None
    folder = Path(home) / job_id
    return folder if folder.is_dir() else None


def direction_of(home: Path, run: dict) -> Direction | None:
    ref = run.get("direction")
    if not isinstance(ref, dict) or not isinstance(ref.get("id"), str) or not SAFE_ID.match(ref["id"]):
        return None
    try:
        return Direction.load(home, ref["id"])
    except (OSError, ValueError, KeyError):
        return None


def _parse(at: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(at))
    except ValueError:
        return None


# ---------- 진행 화면 ----------

def run_view(home: Path, run_id: str) -> dict | None:
    """실행 상세. 그 실행이 맡은 이슈만 두고, 합친 이슈는 «끝남»으로 옮긴다."""
    detail = reading.run_detail(home, run_id)
    run = read_run(home, run_id)
    if detail is None or run is None:
        return None
    own = set((run.get("jobs") or {}).values())
    integration = run.get("integration") if isinstance(run.get("integration"), dict) else {}
    merged = set(integration.get("merged") or [])
    issues = []
    for row in detail["issues"]:
        if row.get("job") is not None and row["job"] not in own:     # 지난 실행의 확인 대기다
            continue
        if row.get("status") == "done":
            row = {**row, "state": "done"}
        issues.append({**row, "merged": row["number"] in merged})
    return {**detail, "issues": issues, "direction": run.get("direction")}


def counts_of(issues: list[dict]) -> dict:
    return {"merged": sum(i["state"] == "done" for i in issues), "gave_up": sum(i["state"] == "waiting" for i in issues),
            "blocked": sum(i["state"] == "blocked" for i in issues), "skipped": sum(i["state"] == "skipped" for i in issues)}


def summary(home: Path) -> dict:
    """사이드바 · 홈 카드. «확인할 이슈»는 최근 실행의 포기 · 막힘 · 건너뜀이다."""
    base = reading.summary(home)
    counts = {"merged": 0, "gave_up": 0, "blocked": 0, "skipped": 0}
    waiting, review = 0, False
    latest = base.get("latest")
    shown = run_view(home, latest) if latest else None
    if shown:
        counts = counts_of(shown["issues"])
        waiting = sum(i["state"] in MINE for i in shown["issues"])
        target = review_target(home, latest)
        seen = (target or {}).get("seen") or {}
        pending = bool(target and target["pr"] and not target["merge"] and seen.get("state") not in SETTLED)
        review = not shown["alive"] and (waiting > 0 or pending)
    return {**base, "waiting": waiting, "counts": counts, "review": review}


# ---------- 끝난 뒤 ----------

def review_target(home: Path, run_id: str) -> dict | None:
    """main 으로 보낼 PR 과 그 범위. 방향을 끝에 PR 하나로 모으면 방향 전체, 아니면 이 실행 하나다."""
    run = read_run(home, run_id)
    if run is None:
        return None
    d = direction_of(home, run)
    if d is not None:
        chunks = d.data.get("chunks") or []
        mine = next((c for c in chunks if c.get("run_id") == run_id), {})
        if d.data.get("end_pr") or d.data.get("pr_unit_now") == "end":
            done = [c for c in chunks if c.get("result")]
            last = done[-1] if done else {}
            return {"pr": d.data.get("end_pr"), "branch": d.data.get("end_branch") or last.get("branch") or f"auto/dir-{d.id}", "tip": last.get("tip"),
                    "runs": [c["run_id"] for c in chunks if c.get("run_id")], "merge_path": d.dir / MERGE_FILE,
                    "merge": read_json(d.dir / MERGE_FILE), "seen": read_json(d.dir / SEEN_FILE), "direction": d}
        path = Path(home) / "runs" / run_id / MERGE_FILE
        return {"pr": mine.get("pr_url"), "branch": mine.get("branch"), "tip": mine.get("tip"), "runs": [run_id], "merge_path": path,
                "merge": read_json(path), "seen": read_json(path.parent / SEEN_FILE), "direction": d}
    integration = run.get("integration") if isinstance(run.get("integration"), dict) else {}
    path = Path(home) / "runs" / run_id / MERGE_FILE
    return {"pr": integration.get("pr"), "branch": integration.get("branch"), "tip": None, "runs": [run_id], "merge_path": path,
            "merge": read_json(path), "seen": read_json(path.parent / SEEN_FILE), "direction": None}


def _last_failure(home: Path, job: str | None) -> str:
    folder = job_folder(home, job) if job else None
    if folder is None:
        return ""
    for row in reversed(read_lines(folder / "progress.jsonl")):
        if row.get("ok") is False and row.get("note"):
            return str(row["note"])[:300]
    return ""


def review(home: Path, run_id: str) -> dict | None:
    shown = run_view(home, run_id)
    target = review_target(home, run_id)
    if shown is None or target is None:
        return None
    by_number: dict[int, dict] = {}
    for rid in target["runs"]:
        part = shown if rid == run_id else run_view(home, rid)
        for row in (part or {}).get("issues", []):
            by_number[row["number"]] = {**row, "run": rid}     # 뒤 덩어리가 같은 이슈를 다시 했으면 뒤 것을 보인다
    issues = sorted(by_number.values(), key=lambda r: r["number"])
    for row in issues:
        problems = read_lines(Path(home) / row["job"] / "problems.jsonl") if row.get("job") and job_folder(home, row["job"]) else []
        row["problems"] = len(problems)
        if row["state"] in ("waiting", "blocked") and not row.get("reason"):
            row["reason"] = _last_failure(home, row.get("job"))
    run = read_run(home, run_id) or {}
    integration = run.get("integration") if isinstance(run.get("integration"), dict) else {}
    d = target["direction"]
    chunks = _chunk_rows(home, d, run_id) if d is not None else []
    return {"run": run_id, "repo": shown.get("repo"), "status": shown.get("status"), "alive": shown.get("alive"), "started_at": shown.get("started_at"),
            "ended_at": shown.get("ended_at"), "branch": target["branch"], "pr": target["pr"], "tip": target["tip"], "issues": issues,
            "counts": counts_of(issues), "merge": target["merge"], "owner": (shown.get("repo") or "").split("/")[0],
            "final_failed": integration.get("final_failed") or [], "main_conflict": bool(integration.get("main_conflict")),
            "review_note": integration.get("review") or "", "report": reading.report_text(home, run_id), "chunks": chunks,
            "direction": None if d is None else {"id": d.id, "text": d.data.get("text", ""), "status": d.data.get("status"), "report": d.data.get("report"),
                                                 "merged": sum(len(c["merged"]) for c in chunks)}}


def _chunk_rows(home: Path, d: Direction, run_id: str) -> list[dict]:
    """방향의 덩어리마다 결과 한 줄. 11/09 실시험 3: 기록에서 방향을 열면 마지막 덩어리의 이슈만 보여 앞 덩어리의 PR · 포기를 찾을 수 없었다."""
    rows = []
    for c in d.data.get("chunks") or []:
        result = c.get("result") if isinstance(c.get("result"), dict) else None
        rid = c.get("run_id")
        merge = read_json(Path(home) / "runs" / rid / MERGE_FILE) if rid else None
        rows.append({"n": c.get("n"), "title": c.get("title", ""), "run": rid, "current": bool(rid) and rid == run_id,
                     "state": "ran" if result else ("running" if rid else "left"), "pr": c.get("pr_url") or (result or {}).get("pr_url"),
                     "merged": list((result or {}).get("merged") or []), "gave_up": list((result or {}).get("gave_up") or []),
                     "blocked": list((result or {}).get("blocked") or []),
                     "skipped": [s.get("number") if isinstance(s, dict) else s for s in (result or {}).get("skipped") or []],
                     "merged_to_main": bool(merge)})
    return rows


# ---------- 기록 탭 ----------

def _result(status: str | None, alive: bool, merge: dict | None, pr: str | None, merged: int, tried: int, integration: dict) -> tuple[str, bool]:
    """결과 칸의 글과, 사람이 먼저 봐야 할 나쁜 결과인지."""
    if merge:
        return "병합함", False
    if alive:
        return "진행 중", False
    if status == "crashed":
        return "비정상 종료", True
    if integration.get("error"):
        return f"통합 오류: {str(integration['error'])[:80]}", True
    if integration.get("final_failed"):
        return "최종 시험 실패", True
    if integration.get("main_conflict"):
        return "main 과 충돌", True
    if pr:
        return "PR 병합 대기", False
    if status == "stopped":
        return "멈춤", False
    if tried and not merged:
        return "합친 이슈 없음", True
    return "끝남", False


def _in_range(at: object, now: datetime, days: int | None) -> bool:
    if days is None:
        return True
    t = _parse(at)
    return t is not None and t >= now - timedelta(days=days)


def _step_models(calls: list[dict]) -> dict[str, str]:
    found: dict[str, str] = {}
    for c in calls:
        if c.get("step") and c.get("requested"):
            found[c["step"]] = c["requested"]
    return found


def history(home: Path, repo: str | None = None, days: int | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    home = Path(home)
    folder = home / "runs"
    names = sorted((p.name for p in folder.iterdir() if p.is_dir()), reverse=True) if folder.is_dir() else []
    repos: set[str] = set()
    picked: list[tuple[str, dict]] = []
    for name in names:
        run = read_run(home, name)
        if not run:
            continue
        if run.get("repo"):
            repos.add(run["repo"])
        if (repo is None or run.get("repo") == repo) and _in_range(run.get("started_at"), now, days):
            picked.append((name, run))

    totals = {"merged": 0, "tried": 0, "first_try": 0, "false_done": 0}
    issue_secs, issue_tokens = [], []
    per_run: dict[str, dict] = {}
    jobs_seen: list[str] = []
    for name, run in picked:
        metrics = read_json(home / "runs" / name / "metrics.json") or {}
        integration = run.get("integration") if isinstance(run.get("integration"), dict) else {}
        fast = _counts_from_metrics(home, name, run, metrics)
        if fast is None:
            shown = run_view(home, name) or {"issues": [], "alive": False}
            counts = counts_of(shown["issues"])
            tried = sum(1 for i in shown["issues"] if i.get("job"))
        else:
            shown = {"alive": False}
            counts, tried = fast
        tokens = [((m.get("tokens") or {}).get("input") or 0) + ((m.get("tokens") or {}).get("output") or 0)
                  for m in metrics.get("issues") or [] if m.get("tokens")]
        issue_tokens += tokens
        issue_secs += [m["sec"] for m in metrics.get("issues") or [] if isinstance(m.get("sec"), (int, float))]
        totals["merged"] += counts["merged"]
        totals["tried"] += tried
        totals["first_try"] += int(metrics.get("first_try") or 0)
        totals["false_done"] += len(integration.get("final_failed") or [])
        start, end = _parse(run.get("started_at")), _parse(run.get("ended_at"))
        sec = metrics.get("sec") if isinstance(metrics.get("sec"), (int, float)) else (int((end - start).total_seconds()) if start and end else None)
        target = review_target(home, name) or {}
        text, bad = _result(run.get("status"), bool(shown.get("alive")), target.get("merge"), target.get("pr"), counts["merged"], tried, integration)
        per_run[name] = {"kind": "run", "id": name, "open": name, "repo": run.get("repo"), "started_at": run.get("started_at"),
                         "merged": counts["merged"], "gave_up": counts["gave_up"] + counts["blocked"], "skipped": counts["skipped"], "tried": tried,
                         "sec": sec, "tokens": sum(tokens) if tokens else None, "pr": target.get("pr"), "result": text, "bad": bad,
                         "status": run.get("status"), "alive": bool(shown.get("alive")),
                         "direction": (run.get("direction") or {}).get("id") if isinstance(run.get("direction"), dict) else None}
        for job in (run.get("jobs") or {}).values():
            if job not in jobs_seen:
                jobs_seen.append(job)

    rows = [r for r in per_run.values() if r["direction"] is None]
    rows += _direction_rows(home, per_run, repo, days, now)
    rows.sort(key=lambda r: str(r.get("started_at") or ""), reverse=True)
    problems, roles = _problems_and_roles(home, jobs_seen)
    totals["human_merged"] = sum(1 for j in jobs_seen if (last_decision(home / j) or {}).get("decision") == "merge" if job_folder(home, j))
    return {"repos": sorted(repos), "rows": rows, "problems": problems, "roles": roles,
            "totals": {**totals, "avg_issue_sec": round(sum(issue_secs) / len(issue_secs)) if issue_secs else None,
                       "avg_issue_tokens": round(sum(issue_tokens) / len(issue_tokens)) if issue_tokens else None}}


def _counts_from_metrics(home: Path, run_id: str, run: dict, metrics: dict) -> tuple[dict, int] | None:
    """끝난 실행은 숫자 기록(metrics.json)과 건너뜀 사건으로 센다. 실행 상세는 실행마다 다른 실행을 모두 읽어 느리다(11/08 36개에 3.6초).
    도는 실행이나 숫자 기록이 없는 실행은 None 을 돌려주어 실행 상세로 센다."""
    issues = metrics.get("issues")
    if run.get("status") == "running" or not isinstance(issues, list):
        return None
    statuses = [m.get("status") for m in issues if isinstance(m, dict)]
    skipped = {e.get("issue") for e in read_lines(Path(home) / "runs" / run_id / "events.jsonl") if e.get("kind") == "job_skipped"}
    blocked = sum(s in BLOCKED for s in statuses)
    merged = statuses.count("done")
    return {"merged": merged, "gave_up": len(statuses) - merged - blocked, "blocked": blocked, "skipped": len(skipped)}, len(statuses)


def _direction_rows(home: Path, per_run: dict[str, dict], repo: str | None, days: int | None, now: datetime) -> list[dict]:
    rows = []
    for did in list_directions(home):
        try:
            d = Direction.load(home, did)
        except (OSError, ValueError, KeyError):
            continue
        chunks = d.data.get("chunks") or []
        runs = [c["run_id"] for c in chunks if c.get("run_id")]
        mine = [per_run[r] for r in runs if r in per_run]
        if not mine and not ((repo is None or d.data.get("slug") == repo) and _in_range(d.data.get("created_at"), now, days)):
            continue
        results = [c["result"] for c in chunks if isinstance(c.get("result"), dict)]
        merged = sum(len(r.get("merged") or []) for r in results)
        last = next((c for c in reversed(chunks) if c.get("result")), {})
        pr = d.data.get("end_pr") or last.get("pr_url")
        merge = read_json(d.dir / MERGE_FILE) or next((read_json(home / "runs" / r / MERGE_FILE) for r in reversed(runs) if (home / "runs" / r / MERGE_FILE).exists()), None)
        status = d.data.get("status")
        text, bad = _direction_result(status, merge, pr, merged, bool(results))
        secs = [r["sec"] for r in mine if r.get("sec") is not None]
        tokens = [r["tokens"] for r in mine if r.get("tokens") is not None]
        rows.append({"kind": "direction", "id": d.id, "open": runs[-1] if runs else None, "repo": d.data.get("slug"), "started_at": d.data.get("created_at"),
                     "text": (d.data.get("text") or "").strip().split("\n")[0][:120], "chunks": len(chunks),
                     "issues": sum(1 for i in d.data.get("issues") or [] if i.get("number") and i.get("state") != "dropped"),
                     "merged": merged, "gave_up": sum(len(r.get("gave_up") or []) + len(r.get("blocked") or []) for r in results),
                     "skipped": sum(len(r.get("skipped") or []) for r in results), "sec": sum(secs) if secs else None,
                     "tokens": sum(tokens) if tokens else None, "pr": pr, "result": text, "bad": bad, "status": status, "runs": runs})
    return rows


def _direction_result(status: str | None, merge: dict | None, pr: str | None, merged: int, ran: bool) -> tuple[str, bool]:
    if merge:
        return "병합함", False
    words = {"planning": "계획 중", "running": "진행 중", "waiting": "사람 확인 대기", "limit": "사용 한도 대기", "stopped": "멈춤"}
    if status in words:
        return words[status], status == "waiting"
    if pr:
        return "PR 병합 대기", False
    if ran and not merged:
        return "합친 이슈 없음", True
    return ("합침 · PR 없음" if merged else "끝남"), False


SHOT_NAME = re.compile(r"^[\w.-]+\.(?:png|jpg|jpeg|webp|gif)$")
SHOT_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}


def _shot_dir(home: Path, job_id: str, attempt: int) -> Path | None:
    folder = job_folder(home, job_id)
    if folder is None or not isinstance(attempt, int) or attempt < 0:
        return None
    return folder / "shots" / f"a{attempt}"


def shots(home: Path, job_id: str, attempt: int) -> dict | None:
    """화면 대조 단계가 그 시도에 찍은 그림 이름과 판정 글(실행기 `look` 단계)."""
    folder = _shot_dir(home, job_id, attempt)
    if folder is None:
        return None
    files = sorted(p.name for p in folder.iterdir() if p.is_file() and SHOT_NAME.match(p.name)) if folder.is_dir() else []
    try:
        verdict = (folder.parent.parent / f"look-a{attempt}.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        verdict = None
    return {"attempt": attempt, "files": files, "verdict": verdict}


def shot_file(home: Path, job_id: str, attempt: int, name: str) -> tuple[Path, str] | None:
    """그림 파일 하나. 이름 규칙에 맞고 그 시도 폴더 바로 안에 있는 그림만 내준다."""
    folder = _shot_dir(home, job_id, attempt)
    if folder is None or not isinstance(name, str) or not SHOT_NAME.match(name):
        return None
    path = (folder / name).resolve()
    if path.parent != folder.resolve() or not path.is_file():
        return None
    return path, SHOT_TYPES[name.rsplit(".", 1)[1].lower()]


def problem_rows(home: Path, job_id: str) -> list[dict] | None:
    """문제 기록에 사람이 남긴 오판 표시를 붙인다. 문제 기록 자체는 고치지 않는다."""
    rows = reading.problems(home, job_id)
    if rows is None:
        return None
    folder = job_folder(home, job_id)
    marks = {m.get("problem"): m for m in read_lines(folder / MISJUDGED_FILE)} if folder else {}
    out = []
    for n, row in enumerate(rows):
        mark = marks.get(n)
        out.append({**row, "n": n, **({"misjudged": True, "misjudged_note": mark.get("note") or "", "misjudged_at": mark.get("at")} if mark else {})})
    return out


def _problems_and_roles(home: Path, jobs: list[str]) -> tuple[list[dict], list[dict]]:
    kinds: dict[str, int] = {}
    roles: dict[tuple[str, str], dict] = {}

    def role(step: str, model: str) -> dict:
        return roles.setdefault((step, model), {"step": step, "model": model, "calls": 0, "sec": 0.0,
                                                "flags": 0 if step == "review" else None,
                                                "misjudged": 0 if step in ("review", "acceptance", "arbitrate") else None})

    for job in jobs:
        folder = job_folder(home, job)
        if folder is None:
            continue
        calls = read_lines(folder / "calls.jsonl")
        for c in calls:
            if c.get("step") and c.get("requested"):
                row = role(c["step"], c["requested"])
                row["calls"] += 1
                row["sec"] += float(c.get("sec") or 0)
        models = _step_models(calls)
        for p in problem_rows(home, job) or []:
            kind = p.get("kind") or ""
            kinds[kind] = kinds.get(kind, 0) + 1
            if kind == "review_fix" and models.get("review"):
                row = role("review", models["review"])
                row["flags"] += 1
                row["misjudged"] += 1 if p.get("misjudged") else 0
            elif kind in QA_KINDS:
                if p.get("misjudged") and models.get("arbitrate"):
                    role("arbitrate", models["arbitrate"])["misjudged"] += 1
                elif kind == "qa_test" and not p.get("misjudged") and models.get("acceptance"):     # 판정이 시험 쪽이 틀렸다고 봤다
                    role("acceptance", models["acceptance"])["misjudged"] += 1
    ranked = sorted(kinds.items(), key=lambda kv: -kv[1])
    out = [{**r, "avg_sec": round(r["sec"] / r["calls"]) if r["calls"] else None, "sec": round(r["sec"])} for r in roles.values()]
    return [{"kind": k, "count": n} for k, n in ranked], out


# ---------- 사람 판단(11/09 설계 «사람 판단 화면») ----------

JUDGE_FILE = "judge.jsonl"
JUDGE_STEPS = {"implement": "구현", "test": "프로젝트 시험", "review": "리뷰", "look": "화면 대조", "qa": "인수 시험", "arbitrate": "판정", "integrate": "합치기"}
NOT_YET = "방향이 끝난 뒤에 합칠 수 있어요"


def run_of_job(home: Path, job_id: str) -> tuple[str | None, dict | None, int | None]:
    """작업을 맡은 실행 · 그 실행 기록 · 이슈 번호. 최근 실행부터 찾는다."""
    folder = Path(home) / "runs"
    for path in sorted((p for p in folder.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True) if folder.is_dir() else []:
        run = read_run(home, path.name)
        for number, job in ((run or {}).get("jobs") or {}).items():
            if job == job_id:
                return path.name, run, int(number)
    return None, None, None


def _image_names(folder: Path | None) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.is_file() and SHOT_NAME.match(p.name)) if folder and folder.is_dir() else []


def _last_shot_dir(job: Path) -> tuple[int | None, Path | None]:
    found = [(int(p.name[1:]), p) for p in (job / "shots").glob("a*") if p.is_dir() and p.name[1:].isdigit() and _image_names(p)]
    return max(found, default=(None, None), key=lambda x: x[0])


def _before_dir(job: Path) -> Path | None:
    return next((p for p in sorted((job / "shots").glob("before-*")) if _image_names(p)), None)


def _refs_dir(home: Path, run: dict | None) -> Path | None:
    d = direction_of(home, run or {})
    return d.dir / "refs" if d is not None else None


def _judge_reasons(rows: list[dict]) -> list[dict]:
    """단계마다 마지막 실패 하나. 첫 줄이 같은 이유는 한 번만(뒤 것)."""
    last: dict[str, dict] = {}
    for r in rows:
        if r.get("ok") is False and r.get("step") in JUDGE_STEPS and r.get("note"):
            last[r["step"]] = r
    out, heads = [], set()
    for r in sorted(last.values(), key=lambda r: str(r.get("at"))):
        head = str(r["note"]).strip().split("\n")[0]
        if head in heads:
            continue
        heads.add(head)
        out.append({"step": r["step"], "label": JUDGE_STEPS[r["step"]], "attempt": r.get("attempt"), "note": str(r["note"])[:2000]})
    return out


def _changed_files(meta: dict) -> list[str]:
    import subprocess
    repo, base, branch = meta.get("repo"), meta.get("base_main"), meta.get("branch")
    if not (repo and base and branch) or not Path(repo).is_dir():
        return []
    try:
        done = subprocess.run(["git", "-C", repo, "diff", "--name-only", f"{base}...{branch}"], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    return [x for x in done.stdout.splitlines() if x.strip()][:200] if done.returncode == 0 else []


def last_decision(job: Path) -> dict | None:
    rows = read_lines(job / JUDGE_FILE)
    return rows[-1] if rows else None


def judge(home: Path, job_id: str) -> dict | None:
    """포기 작업을 사람이 판단할 자료: 원본 · 촬영 · 이슈 전 그림, 단계별 마지막 이유, 바뀐 파일, 비교 링크, 지금 결정할 수 있는지."""
    job = job_folder(home, job_id)
    if job is None:
        return None
    run_id, run, number = run_of_job(home, job_id)
    meta = read_json(job / "meta.json") or {}
    branch = meta.get("branch") or f"job/{job_id}"
    d = direction_of(home, run or {})
    issue = next((i for i in (d.data.get("issues") or []) if i.get("number") == number), None) if d is not None and number is not None else None
    spec = screens.parse_screen_spec((issue or {}).get("body") or "")
    attempt, shot_dir = _last_shot_dir(job)
    target_info = review_target(home, run_id) if run_id else None
    seen = (target_info or {}).get("seen") or {}
    # 최종 검토 1: 합친 이슈가 없는 묶음은 통합 브랜치를 올리지 않아 PR 도 없다. 그럴 때는 main 으로 보낸다
    open_pr = (target_info or {}).get("pr") and not (target_info or {}).get("merge") and seen.get("state") not in SETTLED
    target = ((target_info or {}).get("branch") or "main") if open_pr else "main"
    repo = (run or {}).get("repo") or ""
    rows = read_lines(job / "progress.jsonl")
    submits = [r.get("note") for r in rows if r.get("step") == "submit"]
    decision = last_decision(job)
    shown = run_view(home, run_id) if run_id else None
    # 최종 검토 3: 멈춘 방향은 «이어 가기»로 같은 브랜치를 다시 쓴다. 끝난 방향만 결정할 수 있다
    busy = bool((shown or {}).get("alive")) or (d is not None and d.data.get("status") != "done")
    why_not = "이미 결정했어요" if decision else (NOT_YET if busy else "")
    key = (issue or {}).get("key")
    skipped = [i["number"] for i in (d.data.get("issues") or []) if d is not None and key and key in (i.get("after") or []) and i.get("state") == "skipped" and i.get("number")] if d is not None else []
    return {"job": job_id, "number": number, "title": (issue or {}).get("title") or ((run or {}).get("titles") or {}).get(str(number), ""),
            "status": submits[-1] if submits else None, "run": run_id, "branch": branch, "target": target,
            "compare_url": f"https://github.com/{repo}/compare/{target}...{branch}" if repo else None,
            "refs": list(spec.refs) if spec else [], "attempt": attempt, "shots": _image_names(shot_dir), "before": _image_names(_before_dir(job)),
            "reasons": _judge_reasons(rows), "files": _changed_files(meta), "decision": decision, "can_decide": not why_not, "why_not": why_not,
            "skipped_after": skipped}


def job_image(home: Path, job_id: str, kind: str, name: str) -> tuple[Path, str] | None:
    """판단 화면 그림 하나. 이름 규칙에 맞고 그 폴더 바로 안의 파일만 내준다."""
    job = job_folder(home, job_id)
    if job is None or not isinstance(name, str) or not SHOT_NAME.match(name):
        return None
    if kind == "shot":
        folder = _last_shot_dir(job)[1]
    elif kind == "before":
        folder = _before_dir(job)
    elif kind == "ref":
        folder = _refs_dir(home, run_of_job(home, job_id)[1])
    else:
        return None
    if folder is None:
        return None
    path = (folder / name).resolve()
    if path.parent != folder.resolve() or not path.is_file():
        return None
    return path, SHOT_TYPES[name.rsplit(".", 1)[1].lower()]
