"""자동화 홈 네 칸(11/11 설계 2-2): 내가 할 일 · 지금 도는 것 · 대기열 · 최근 끝난 것.

앱이 화면마다 따로 부르지 않고 한 번에 그린다. 사이드바 «확인» 도 같은 «내가 할 일» 을 쓴다(automation_view.summary).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

from agent_host import automation_hold, automation_view as view
from agent_host.jobs import launcher, reading, repo_queue
from agent_host.jobs.direction import Direction, list_directions

RECENT_RUNS = 10     # 병합 승인 · 포기 판단을 찾는 최근 실행 수(설계 6절)
RECENT_SHOWN = 3
PR_CACHE_SEC = 600
PR_CACHE: dict[str, tuple[float, str | None]] = {}     # PR 주소 → (읽은 시각, 상태). 홈과 사이드바가 함께 쓴다

WAIT_WORDS = {"approval": "다음 덩어리 승인을 기다려요", "switch": "방향을 어떻게 바꿀지 정해 주세요", "failed": "계획이 검사를 통과하지 못했어요"}


def _pr_open(url: str, pr_state: Callable[[str], str | None] | None, now: float) -> bool:
    """10분 안에 읽은 상태가 있으면 그것을 쓴다. pr_state 가 없으면(사이드바) 기억한 값만 본다. 못 읽으면 열린 것으로 본다."""
    seen = PR_CACHE.get(url)
    if seen and now - seen[0] < PR_CACHE_SEC:
        return seen[1] not in view.SETTLED
    if pr_state is None:
        return not (seen and seen[1] in view.SETTLED)
    try:
        state = pr_state(url)
    except Exception:  # noqa: BLE001 — GitHub 를 못 읽어도 홈은 그린다
        state = None
    PR_CACHE[url] = (now, state)
    return state not in view.SETTLED


def _directions(home: Path) -> list[Direction]:
    out = []
    for did in list_directions(home):
        try:
            out.append(Direction.load(home, did))
        except (OSError, ValueError):
            continue
    return out


def _todo(home: Path, runs: list[dict], directions: list[Direction], pr_state, now: float) -> list[dict]:
    todo: list[dict] = []
    seen_prs: set[str] = set()
    seen_issues: set[tuple] = set()     # 최근 실행부터 본다. 같은 이슈를 다시 맡아 또 포기했으면 가장 최근 것만 판단한다
    for row in runs:
        if row.get("alive"):
            continue
        rid = row["id"]
        run = view.read_run(home, rid) or {}
        integration = run.get("integration") if isinstance(run.get("integration"), dict) else {}
        target = view.review_target(home, rid) or {}
        url = target.get("pr")
        settled = ((target.get("seen") or {}).get("state")) in view.SETTLED
        if url and url not in seen_prs and not target.get("merge") and not settled:
            seen_prs.add(url)
            if _pr_open(url, pr_state, now):
                todo.append({"kind": "merge", "repo": row.get("repo"), "at": row.get("ended_at") or row.get("started_at"),
                             "title": f"PR #{url.rsplit('/', 1)[-1]}", "reason": "main 에 병합할지 정해 주세요", "run": rid,
                             "main_conflict": bool(integration.get("main_conflict"))})
        shown = view.run_view(home, rid) or {}
        for issue in shown.get("issues") or []:
            job = issue.get("job")
            if issue.get("state") != "waiting" or not job:
                continue
            folder = view.job_folder(home, job)
            if folder is None or view.last_decision(folder) or (row.get("repo"), issue["number"]) in seen_issues:
                continue
            seen_issues.add((row.get("repo"), issue["number"]))
            todo.append({"kind": "judge", "repo": row.get("repo"), "at": row.get("ended_at") or row.get("started_at"),
                         "title": f"#{issue['number']} {issue.get('title') or ''}".strip(), "reason": "포기한 작업이에요. 합칠지 버릴지 정해 주세요",
                         "run": rid, "job": job, "main_conflict": False})
    for d in directions:
        wait = d.data.get("wait")
        if not wait or d.data.get("status") in ("stopped", "failed", "done"):     # 멈춘 방향은 결정할 일이 아니다(최종 검토 5)
            continue
        todo.append({"kind": "direction", "repo": d.data.get("slug"), "at": d.data.get("created_at"), "title": (d.data.get("text") or "")[:60],
                     "reason": str(wait.get("reason") or WAIT_WORDS.get(wait.get("kind"), "결정을 기다려요")), "direction": d.id, "main_conflict": False})
    return todo


def _running(home: Path, runs: list[dict], directions: list[Direction]) -> list[dict]:
    rows, shown_dirs = [], set()
    for row in runs:
        if not row.get("alive"):
            continue
        run = view.read_run(home, row["id"]) or {}
        d = (run.get("direction") or {}).get("id") if isinstance(run.get("direction"), dict) else None
        shown_dirs.add(d)
        issues = (view.run_view(home, row["id"]) or {}).get("issues") or []
        rows.append({"repo": row.get("repo"), "kind": "direction" if d else "bundle", "issues": len(issues), "started_at": row.get("started_at"),
                     "phase": None, "counts": view.counts_of(issues), "run": row["id"], "direction": d})
    for d in directions:     # 계획 · 점검처럼 실행 기록이 없는 단계(11/09 «지금 단계»)
        if d.id in shown_dirs or launcher.alive(d) == "dead":
            continue
        rows.append({"repo": d.data.get("slug"), "kind": "direction", "issues": len(d.data.get("issues") or []), "started_at": d.data.get("created_at"),
                     "phase": (d.data.get("phase") or {}).get("kind"), "counts": None, "run": None, "direction": d.id})
    live_repos = {r["repo"] for r in rows}
    for slug, entries in repo_queue.all_queues(home).items():     # 실행 기록이 아직 없는 «도는 중» 항목(최종 검토 4)
        if slug in live_repos:
            continue
        runner = _read_json(repo_queue.runner_path(home, slug))
        for e in entries:
            if e["state"] != "running" or (e["kind"] == "direction" and e.get("direction") in shown_dirs):
                continue
            rows.append({"repo": slug, "kind": e["kind"], "issues": len(e.get("issues") or []), "started_at": e.get("started_at"),
                         "phase": "waiting_lock" if runner.get("waiting_for") else "starting", "counts": None, "run": None,
                         "direction": e.get("direction"), "entry": e["id"]})
    return rows


def _read_json(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _queue(home: Path, directions: list[Direction]) -> list[dict]:
    texts = {d.id: (d.data.get("text") or "")[:60] for d in directions}
    waiting, deciding = [], []
    for slug, entries in repo_queue.all_queues(home).items():
        ahead = 0
        for e in entries:
            row = {"repo": slug, "entry": e["id"], "kind": e["kind"], "state": e["state"], "issues": [i["number"] for i in e.get("issues") or []],
                   "title": texts.get(e.get("direction"), "") if e["kind"] == "direction" else "", "direction": e.get("direction"),
                   "error": e.get("error")}
            if e["state"] == "waiting":
                waiting.append({**row, "ahead": ahead})
                ahead += 1
            elif e["state"] in ("decision", "failed"):     # 멈춘 묶음도 이유와 함께 맨 아래에(최종 검토 2)
                deciding.append({**row, "ahead": None})
            else:
                ahead += 1     # 도는 항목은 «지금 도는 것» 칸에 보인다
    return waiting + deciding


def _recent(home: Path, runs: list[dict]) -> list[dict]:
    out = []
    for row in runs:
        if row.get("alive"):
            continue
        issues = (view.run_view(home, row["id"]) or {}).get("issues") or []
        target = view.review_target(home, row["id"]) or {}
        out.append({"run": row["id"], "repo": row.get("repo"), "at": row.get("ended_at") or row.get("started_at"), "counts": view.counts_of(issues),
                    "merged": bool(target.get("merge"))})
        if len(out) == RECENT_SHOWN:
            break
    return out


def todo_of(home: Path, pr_state: Callable[[str], str | None] | None = None, now: float | None = None) -> list[dict]:
    home = Path(home)
    return _todo(home, reading.list_runs(home, RECENT_RUNS), _directions(home), pr_state, now or time.time())


def home_view(home: Path, pr_state: Callable[[str], str | None] | None, now: float | None = None) -> dict:
    home = Path(home)
    runs = reading.list_runs(home, RECENT_RUNS)
    directions = _directions(home)
    return {"todo": _todo(home, runs, directions, pr_state, now or time.time()), "running": _running(home, runs, directions),
            "queue": _queue(home, directions), "recent": _recent(home, runs), "held": automation_hold.held_view(home)}
