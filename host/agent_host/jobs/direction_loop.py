"""방향 반복: 기록 상태를 보고 다음 한 가지를 한다(11/08 설계 «사용자 흐름» · «방향과 덩어리» · «방향 전환»).

`step` 은 동작 앞뒤로 기록을 저장한다. 어디서 끊겨도 `step` 을 다시 부르면 이어진다.
사람을 기다릴 때는 "wait" 을 돌려주고, 실행기는 끝난다. 사람의 선택은 API 가 `apply_*` 로 기록에 쓴다.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Literal

from agent_host.jobs.chief import MAX_CHUNKS, PlanFailed
from agent_host.jobs.direction import Direction
from agent_host.jobs.records import _now

Outcome = Literal["continue", "wait", "done", "limit", "stopped"]
STOP_FILE, PR_UNIT_FILE = "stop", "pr_unit_next"
FAILED_STATES = ("gave_up", "blocked")


@dataclass
class ChunkStart:
    start_commit: str | None
    branch: str | None
    open_pr: bool
    preface: str


@dataclass
class ChunkResult:
    merged: list[int]
    gave_up: list[int]
    blocked: list[int]
    skipped: list[dict]
    branch: str
    tip: str
    pr_url: str | None
    review: str
    limit_reset_at: int | None
    stopped: str
    reasons: dict = field(default_factory=dict)     # 이슈 번호 → 포기 · 막힘 이유


@dataclass
class Deps:
    chief: object
    publish: Callable[[int], list[dict]]
    run_chunk: Callable[[int, ChunkStart], ChunkResult]
    open_issues: Callable[[], list[dict]]
    clock: Callable[[], float] = time.time
    retire: Callable[[int, int], None] = lambda old, new: None
    close_end: Callable[[], str | None] = lambda: None


# ---------- 도우미 ----------

def _rows(plan_issues: list[dict], chunk: int, retry_of: dict | None = None) -> list[dict]:
    return [{"key": i["key"], "chunk": chunk, "title": i["title"], "body": i["body"], "after": list(i.get("after") or []), "number": None,
             "body_hash": None, "retry_of": (retry_of or {}).get(i["key"]), "state": "planned"} for i in plan_issues]


def _needs_approval(d: Direction, c: int) -> bool:
    s = d.data["settings"]
    if s.get("mode") != "confirm":
        return False
    if s.get("approve") != "each" and c != 1:
        return False
    return not any(a["chunk"] == c for a in d.data["approved"])


def _end_branch(d: Direction) -> str:
    return d.data.get("end_branch") or f"auto/dir-{d.id}"


def _previous(d: Direction, c: int) -> dict | None:
    done = [x for x in d.data["chunks"] if x["n"] < c and x.get("result")]
    return done[-1] if done else None


def _start_for(d: Direction, c: int) -> ChunkStart:
    prev = _previous(d, c)
    if d.data["pr_unit_now"] == "end":
        start = d.data.get("end_start")
        return ChunkStart(start, _end_branch(d), False, "")
    preface = ""
    if prev and prev.get("pr_url"):
        preface = (f"> 이 PR 은 앞 덩어리 PR {prev['pr_url']} 위에서 이어 만들었다. **앞 PR 을 먼저 병합하세요.** "
                   "squash 가 아니라 merge 방식으로 병합해야 이 PR 에 충돌이 생기지 않는다.")
    return ChunkStart(prev["tip"] if prev else None, None, True, preface)


def _apply_pr_unit_file(d: Direction, deps: Deps, c: int) -> None:
    path = d.dir / PR_UNIT_FILE
    if not path.exists():
        return
    new = path.read_text(encoding="utf-8").strip()
    path.unlink(missing_ok=True)
    now = d.data["pr_unit_now"]
    if new not in ("chunk", "end") or new == now:
        return
    prev = _previous(d, c)
    if now == "end" and new == "chunk":
        if prev and prev["result"].get("merged_total"):
            d.data["end_pr"] = deps.close_end()     # 쌓인 방향 브랜치로 PR 을 먼저 연다
    elif now == "chunk" and new == "end":
        d.data["end_branch"] = f"auto/dir-{d.id}-{c}"
        d.data["end_start"] = prev["tip"] if prev else None
        d.data["end_pr"] = None
    d.data["pr_unit_now"] = new
    d.save()
    d.event("pr_unit", note=f"{now} → {new}", chunk=c)


_CAP_CHOICES = ("제안대로 계속: 덧붙인 글대로 남은 일을 줄여 상한 안에서 다시 계획합니다\n"
                "같은 일 다시: 포기한 이슈를 다시 쓰게 합니다(상한 때문에 또 멈출 수 있습니다)\n"
                "여기서 끝내기: 남은 차이는 보고에 남기고 마무리합니다")


def _left_issues(d: Direction) -> list[dict]:
    """카드에 붙일 포기 · 막힘 이슈(«#번호 짧은 이름»), 최근 5개."""
    return [{"number": r["number"], "name": str(r.get("title") or "")[:24]} for r in d.data.get("issues") or []
            if r.get("number") and r.get("state") in FAILED_STATES][-5:]


def _wait_switch(d: Direction, c: int, card: dict) -> Outcome:
    d.wait_for("switch", {**card, "chunk": c})
    return "wait"


def _finish(d: Direction, deps: Deps) -> Outcome:
    if d.data["pr_unit_now"] == "end" and not d.data.get("end_pr") and any(x.get("result", {}) and x["result"].get("merged") for x in d.data["chunks"]):
        d.data["end_pr"] = deps.close_end()
        d.save()
    d.set_phase("reporting")
    d.data["report"] = deps.chief.report(d)
    d.data["ending"] = False
    d.save()
    d.set_status("done")
    return "done"


# ---------- 한 걸음 ----------

def step(d: Direction, deps: Deps) -> Outcome:
    stop = d.dir / STOP_FILE
    if stop.exists():
        stop.unlink(missing_ok=True)
        d.set_status("stopped", "사람이 멈췄다")
        return "stopped"
    if d.data["wait"]:
        return "wait"
    if d.data["status"] == "done":
        return "done"
    if d.data.get("ending"):
        return _finish(d, deps)
    if not d.data["chunks"] or d.data.get("replan_first"):
        return _plan_first(d, deps)
    c = d.data["current"]
    ch = d.chunk(c)
    if _needs_approval(d, c):
        d.wait_for("approval", {"chunk": c})
        return "wait"
    if any(not r.get("number") and r["state"] == "planned" for r in d.issues_of(c)):
        deps.publish(c)
        for r in d.issues_of(c):
            if r.get("retry_of") and r.get("number") and not r.get("retired_done"):
                deps.retire(r["retry_of"], r["number"])
                r["retired_done"] = True
        d.save()
        return "continue"
    if ch.get("result") is None:
        return _run(d, deps, c, ch)
    return _after(d, deps, c, ch)


def _plan_first(d: Direction, deps: Deps) -> Outcome:
    d.set_phase("planning")
    try:
        plan = deps.chief.plan(d, deps.open_issues())
    except PlanFailed as e:
        d.wait_for("failed", {"chunk": 1, "reason": f"총괄의 계획이 검사를 통과하지 못했다: {e}"})
        return "wait"
    unit = d.data["settings"].get("pr_unit")
    d.data.update(understood=plan.understood, pr_reason=plan.pr_reason, plan_notes=plan.notes, replan=None, replan_first=False, current=1,
                  empty_streak=0, pr_unit_now=(plan.pr_unit or "chunk") if unit == "chief" else unit)
    d.data["chunks"] = [{"n": i + 1, **c, "result": None} for i, c in enumerate(plan.chunks)]
    d.data["issues"] = [r for r in d.data["issues"] if r.get("number")] + _rows(plan.issues, 1)
    if d.data["settings"].get("mode") != "confirm":
        d.data["approved"].append({"chunk": 1, "at": _now(), "by": d.data["started_by"], "how": "direct"})
    d.data["status"] = "running"
    d.save()
    d.event("planned", note=f"덩어리 {len(plan.chunks)}개, 첫 덩어리 이슈 {len(plan.issues)}개", chunk=1)
    return "continue"


def _run(d: Direction, deps: Deps, c: int, ch: dict) -> Outcome:
    _apply_pr_unit_file(d, deps, c)
    start = _start_for(d, c)
    ch["start"] = asdict(start)
    d.data["status"] = "running"
    d.save()
    d.event("chunk_start", chunk=c)
    d.set_phase("issues")
    result = deps.run_chunk(c, start)
    if result.limit_reset_at:
        d.data["limit_reset_at"] = result.limit_reset_at
        d.save()
        d.set_status("limit", f"한도가 풀리는 시각 {result.limit_reset_at}")
        return "limit"
    if result.stopped:
        (d.dir / STOP_FILE).unlink(missing_ok=True)
        d.notice(f"덩어리 {c} 를 멈췄다: {result.stopped[:200]}")
        d.set_status("stopped", result.stopped[:200])
        return "stopped"
    merged_before = (_previous(d, c) or {}).get("result", {}).get("merged_total", 0) if d.data["pr_unit_now"] == "end" else 0
    ch.update(result={**asdict(result), "merged_total": merged_before + len(result.merged)}, tip=result.tip, pr_url=result.pr_url, branch=result.branch)
    by_number = {r["number"]: r for r in d.issues_of(c) if r.get("number")}
    for n in result.merged:
        if n in by_number:
            by_number[n]["state"] = "merged"
    for key in ("gave_up", "blocked"):
        for n in getattr(result, key):
            if n in by_number:
                by_number[n].update(state=key, reason=result.reasons.get(n, ""))
    for s in result.skipped:
        if s.get("number") in by_number:
            by_number[s["number"]].update(state="skipped", reason=s.get("reason", ""))
    d.data["limit_reset_at"] = None
    d.save()
    d.event("chunk_end", note=f"합침 {len(result.merged)} · 포기 {len(result.gave_up)} · 막힘 {len(result.blocked)}", chunk=c)
    return "continue"


def _after(d: Direction, deps: Deps, c: int, ch: dict) -> Outcome:
    res = ch["result"]
    d.set_phase("planning")
    rows = d.issues_of(c)
    if not ch.get("switch_handled"):
        failed_retries = [r for r in rows if r.get("retry_of") and r["state"] in FAILED_STATES]
        if failed_retries:     # 다시 쓴 이슈도 실패했다(전환 조건 2)
            card = deps.chief.switch_card(d, [{"number": r["number"], "title": r["title"], "reason": r.get("reason", "")} for r in failed_retries])
            return _wait_switch(d, c, card)
        if not ch.get("counted"):
            d.data["empty_streak"] = 0 if res["merged"] else d.data.get("empty_streak", 0) + 1
            ch["counted"] = True
            d.save()
        if d.data["empty_streak"] >= 2:
            failed = [{"number": r.get("number"), "title": r["title"], "reason": r.get("reason", "")} for x in d.data["chunks"] if x["n"] in (c - 1, c)
                      for r in d.issues_of(x["n"]) if r["state"] in (*FAILED_STATES, "skipped")]
            card = deps.chief.switch_card(d, failed)
            card["reason"] = f"두 덩어리 연속으로 합친 이슈가 없다. {card['reason']}"
            return _wait_switch(d, c, card)
    remaining = [x for x in d.data["chunks"] if x["n"] > c]
    unseen = [r for r in d.data["issues"] if r["state"] in FAILED_STATES and not r.get("seen_by_chief") and not r.get("retry_of")]
    if not remaining and not unseen and not d.data.get("choice_pending"):     # 사람이 대안 · 재시도를 골랐으면 끝내지 않고 다시 계획한다(11/08 실제 시험)
        return _finish(d, deps)
    if c + 1 > MAX_CHUNKS:
        return _wait_switch(d, c, {"ask": f"묶음을 {MAX_CHUNKS}개까지만 쓰기로 해서 더 계획할 수 없습니다. 여기서 끝낼지 정해 주세요",
                                   "reason": f"묶음 {c}개를 모두 썼는데 포기 · 막힘 이슈가 남았습니다.", "evidence": "",
                                   "proposal": _CAP_CHOICES, "issues": _left_issues(d)})
    try:
        plan = deps.chief.next_chunk(d, res.get("review") or "")
    except PlanFailed as e:
        d.wait_for("failed", {"chunk": c + 1, "reason": f"다음 덩어리 계획이 검사를 통과하지 못했다: {e}"})
        return "wait"
    for r in unseen:
        r["seen_by_chief"] = True
    d.data["choice_pending"] = False
    if plan.switch:
        d.save()
        return _wait_switch(d, c, plan.switch)
    if plan.chunks:     # 총괄은 남은 덩어리를 늘 다시 쓴다. 첫 덩어리가 이번 이슈의 덩어리다(11/09)
        before = [{k: x.get(k) for k in ("title", "goal", "done_when")} for x in d.data["chunks"] if x["n"] > c]
        d.data["chunks"] = [x for x in d.data["chunks"] if x["n"] <= c] + [{"n": c + 1 + i, **x, "result": None} for i, x in enumerate(plan.chunks)]
        if plan.chunks != before:
            d.event("chunks_changed", note=plan.changes[:300], chunk=c)
    if not any(x["n"] == c + 1 for x in d.data["chunks"]):
        d.data["chunks"].append({"n": c + 1, "title": "남은 실패 다시 하기", "goal": "포기 · 막힘 이슈를 다른 방식으로 다시 한다", "done_when": "다시 쓴 이슈를 합친다",
                                 "result": None})
    if len(d.data["chunks"]) > MAX_CHUNKS:
        d.save()
        return _wait_switch(d, c, {"ask": f"총괄이 묶음을 {len(d.data['chunks'])}개로 늘리려 합니다. 상한 {MAX_CHUNKS}개 안에서 어떻게 할지 정해 주세요",
                                   "reason": f"총괄이 덩어리를 {len(d.data['chunks'])}개로 늘렸다. 상한은 {MAX_CHUNKS}개다", "evidence": plan.changes,
                                   "proposal": _CAP_CHOICES, "issues": _left_issues(d)})
    d.data["issues"] += _rows(plan.issues, c + 1, plan.retry_of)
    d.data["current"] = c + 1
    d.save()
    d.event("next_planned", note=f"이슈 {len(plan.issues)}개", chunk=c + 1)
    return "continue"


# ---------- API 가 부르는 기록 변경 ----------

def apply_approval(d: Direction, chunk: int, issues: list[dict], by: str) -> None:
    wait = d.data["wait"] or {}
    if wait.get("kind") != "approval" or wait.get("chunk") != chunk:
        raise ValueError("승인을 기다리는 덩어리가 아니다")
    keys = {i["key"] for i in issues}
    published = [r for r in d.issues_of(chunk) if r.get("number")]
    kept = [r for r in d.data["issues"] if r["chunk"] != chunk] + published
    edited = []
    for i in issues:
        old = next((r for r in d.issues_of(chunk) if r["key"] == i["key"]), {})
        if old.get("number"):
            continue
        edited.append({**old, "key": i["key"], "chunk": chunk, "title": i["title"], "body": i["body"],
                       "after": [a for a in (i.get("after") or []) if a in keys], "number": None, "body_hash": None,
                       "retry_of": old.get("retry_of"), "state": "planned"})
    d.data["issues"] = kept + edited
    d.data["approved"].append({"chunk": chunk, "at": _now(), "by": by, "how": "app"})
    d.data["wait"] = None
    d.data["status"] = "running"
    d.save()
    d.event("approved", note=f"이슈 {len(edited)}개", chunk=chunk)


def apply_replan(d: Direction, note: str) -> None:
    wait = d.data["wait"] or {}
    if wait.get("kind") not in ("approval", "failed"):
        raise ValueError("다시 계획할 수 있는 때가 아니다")
    chunk = wait.get("chunk") or 1
    d.data["issues"] = [r for r in d.data["issues"] if r["chunk"] != chunk or r.get("number")]
    if chunk == 1 and not any(r.get("number") for r in d.data["issues"]):
        d.data["replan"] = note
        d.data["replan_first"] = True
    else:
        d.data["added"].append({"at": _now(), "text": f"다시 계획 요청(덩어리 {chunk}): {note}"})
        prev = chunk - 1
        # 덩어리 목록은 그대로 둔다. 총괄이 남은 덩어리(이 덩어리 포함)를 늘 다시 쓴다.
        # 11/09 실시험 3: 여기서 이 덩어리를 지워 «캐릭터 선택과 카드» 목표가 총괄에게 보이지 않게 됐다
        d.data["current"] = prev
        for x in d.data["chunks"]:
            if x["n"] == prev:
                x["switch_handled"] = True
    d.data["wait"] = None
    d.data["status"] = "running"
    d.save()
    d.event("replan", note=note[:200], chunk=chunk)


def apply_choice(d: Direction, choice: Literal["alternative", "retry", "end"], note: str) -> None:
    wait = d.data["wait"] or {}
    if wait.get("kind") not in ("switch", "failed"):
        raise ValueError("방향 전환을 기다리는 때가 아니다")
    c = wait.get("chunk") or d.data.get("current") or 1
    if choice == "alternative":
        text = f"사람이 승인한 변경: {wait.get('proposal', '')}" + (f" — {note}" if note else "")
        d.data["added"].append({"at": _now(), "text": text})
    elif choice == "retry":
        d.data["added"].append({"at": _now(), "text": f"같은 방향으로 다시 시도: {note}"})
    if choice in ("alternative", "retry"):
        d.data["choice_pending"] = True
        d.data["choice_kind"] = choice
    elif choice == "end":
        d.data["ending"] = True
    else:
        raise ValueError(f"모르는 선택: {choice}")
    d.data["empty_streak"] = 0
    for x in d.data["chunks"]:
        if x["n"] == c:
            x["switch_handled"] = True
    if wait.get("kind") == "failed" and not d.data["chunks"]:
        d.data["replan_first"] = choice != "end"
    d.data["wait"] = None
    d.data["status"] = "running"
    d.data["switch_count"] = d.data.get("switch_count", 0) + 1
    d.save()
    d.event("choice", note=f"{choice} {note[:150]}", chunk=c)


def apply_pr_unit(d: Direction, unit: str) -> None:
    if unit not in ("chunk", "end"):
        raise ValueError("PR 단위는 chunk 또는 end 다")
    (d.dir / PR_UNIT_FILE).write_text(unit, encoding="utf-8")
    d.event("pr_unit_requested", note=unit)
