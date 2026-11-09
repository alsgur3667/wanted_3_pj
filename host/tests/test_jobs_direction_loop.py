"""방향 반복: 계획 · 승인 · 덩어리 · 전환(11/08 설계 «사용자 흐름» · «방향 전환»). 가짜 총괄과 가짜 덩어리 실행으로 시험한다."""

from __future__ import annotations

import pytest

from agent_host.jobs.chief import Plan, PlanFailed
from agent_host.jobs.direction import Direction
from agent_host.jobs.direction_loop import ChunkResult, Deps, apply_approval, apply_choice, apply_pr_unit, apply_replan, step

BODY = "## 만들 것\nx\n\n## 확인 방법\ny"


def iss(key, title=None, retry_of=None):
    return {"key": key, "title": title or f"이슈 {key}", "body": BODY, "after": []}


def first_plan(n_chunks=3, unit="chunk"):
    return Plan("이해", [{"title": f"덩어리 {i}", "goal": "g", "done_when": "d"} for i in range(1, n_chunks + 1)], [iss("a"), iss("b")], unit, "이유", "", None)


class FakeChief:
    def __init__(self, first=None, nexts=(), plan_error=None):
        self.first, self.nexts, self.plan_error = first or first_plan(), list(nexts), plan_error
        self.calls, self.reports, self.cards = [], 0, []

    def plan(self, direction, open_issues):
        self.calls.append("plan")
        if self.plan_error:
            raise self.plan_error
        return self.first

    def next_chunk(self, direction, review_notes):
        self.calls.append(("next", review_notes))
        if self.nexts:
            return self.nexts.pop(0)
        n = len([c for c in direction.data["chunks"] if c.get("result")]) + 1
        return Plan("", [], [iss(f"k{n}a")], None, "", "", None)

    def switch_card(self, direction, failed):
        self.cards.append(failed)
        return {"reason": "다시 쓴 이슈도 실패", "evidence": str([f["number"] for f in failed]), "proposal": "범위를 줄인다"}

    def report(self, direction):
        self.reports += 1
        return "보고"


class World:
    """가짜 GitHub 번호와 덩어리 결과."""

    def __init__(self, outcomes=None):
        self.next_number, self.runs, self.published, self.retired, self.closed_end = 100, [], [], [], 0
        self.outcomes = outcomes or {}     # 덩어리 번호 → {key: "merged"|"gave_up"|...} 또는 "limit"

    def publish(self, direction):
        def run(chunk):
            rows = direction.issues_of(chunk)
            for r in rows:
                if not r.get("number") and r.get("state") != "dropped":
                    self.next_number += 1
                    r.update(number=self.next_number, state="ready")
            direction.save()
            self.published.append([r["title"] for r in rows])
            return [r for r in rows if r.get("number")]
        return run

    def run_chunk(self, direction):
        def run(chunk, start):
            self.runs.append((chunk, start))
            plan = self.outcomes.get(chunk, {})
            if plan == "limit":
                self.outcomes[chunk] = {}
                return ChunkResult([], [], [], [], "auto/x", "tip0", None, "", 1_900_000_000, "")
            merged, gave_up = [], []
            for r in direction.issues_of(chunk):
                if r.get("number"):
                    (gave_up if plan.get(r["key"]) == "gave_up" else merged).append(r["number"])
            if plan.get("_empty"):
                merged = []
            tip = f"tip{chunk}" if merged else (start.start_commit or "main0")
            url = f"https://x/pull/{chunk}" if (merged and start.open_pr) else None
            return ChunkResult(merged, gave_up, [], [], start.branch or f"auto/r{chunk}", tip, url, "리뷰: O 키 안내 없음", None, "")
        return run

    def deps(self, direction, chief):
        return Deps(chief=chief, publish=self.publish(direction), run_chunk=self.run_chunk(direction), open_issues=lambda: [], clock=lambda: 0.0,
                    retire=lambda old, new: self.retired.append((old, new)), close_end=self._close_end)

    def _close_end(self):
        self.closed_end += 1
        return "https://x/pull/end"


def make(tmp_path, mode="direct", approve="first", pr_unit="chunk"):
    return Direction.create(tmp_path / "home", tmp_path / "repo", "me/repo", "방향", {"mode": mode, "approve": approve, "pr_unit": pr_unit, "parallel": 2, "models": {}},
                            [], "me")


def drive(d, deps, limit=40):
    seen = []
    for _ in range(limit):
        r = step(d, deps)
        seen.append(r)
        if r != "continue":
            return r, seen
    raise AssertionError("끝나지 않았다")


def test_direct_runs_all_chunks_to_done(tmp_path):
    d, chief, w = make(tmp_path), FakeChief(), World()
    result, _ = drive(d, w.deps(d, chief))
    assert result == "done"
    assert [r[0] for r in w.runs] == [1, 2, 3]
    assert chief.reports == 1 and d.data["status"] == "done" and d.data["report"] == "보고"


def test_confirm_first_waits_once(tmp_path):
    d, chief, w = make(tmp_path, mode="confirm"), FakeChief(), World()
    deps = w.deps(d, chief)
    assert drive(d, deps)[0] == "wait"
    assert d.data["wait"]["kind"] == "approval" and d.data["wait"]["chunk"] == 1 and w.published == []
    apply_approval(d, 1, [dict(i) for i in d.issues_of(1)], "me")
    assert drive(d, deps)[0] == "done"
    assert len(w.runs) == 3


def test_confirm_each_waits_every_chunk(tmp_path):
    d, chief, w = make(tmp_path, mode="confirm", approve="each"), FakeChief(), World()
    deps = w.deps(d, chief)
    waits = 0
    for _ in range(5):
        r, _ = drive(d, deps)
        if r != "wait":
            break
        waits += 1
        c = d.data["wait"]["chunk"]
        apply_approval(d, c, [dict(i) for i in d.issues_of(c)], "me")
    assert waits == 3 and d.data["status"] == "done"


def test_approve_uses_edited_issues(tmp_path):
    d, chief, w = make(tmp_path, mode="confirm"), FakeChief(), World()
    deps = w.deps(d, chief)
    drive(d, deps)
    edited = [dict(i) for i in d.issues_of(1)]
    edited[0]["title"] = "고친 제목"
    apply_approval(d, 1, edited[:1], "me")     # b 는 뺐다
    drive(d, deps)
    assert w.published[0] == ["고친 제목"]
    assert d.data["approved"][0]["by"] == "me"


def test_chunk_unit_starts_from_previous_tip_with_preface(tmp_path):
    d, chief, w = make(tmp_path), FakeChief(), World()
    drive(d, w.deps(d, chief))
    (_, s1), (_, s2) = w.runs[0], w.runs[1]
    assert s1.start_commit is None and s1.open_pr and s1.preface == ""
    assert s2.start_commit == "tip1" and "https://x/pull/1" in s2.preface and "merge" in s2.preface


def test_end_unit_reuses_branch_and_opens_pr_once(tmp_path):
    d, chief, w = make(tmp_path, pr_unit="end"), FakeChief(), World()
    drive(d, w.deps(d, chief))
    assert {s.branch for _, s in w.runs} == {f"auto/dir-{d.id}"}
    assert not any(s.open_pr for _, s in w.runs)
    assert w.closed_end == 1 and d.data["end_pr"] == "https://x/pull/end"


def test_chief_pr_unit_uses_recommendation(tmp_path):
    d, chief, w = make(tmp_path, pr_unit="chief"), FakeChief(first=first_plan(unit="end")), World()
    drive(d, w.deps(d, chief))
    assert d.data["pr_unit_now"] == "end" and w.closed_end == 1


def test_retry_of_failing_again_switches(tmp_path):
    retry = Plan("", [], [{**iss("r"), "after": []}], None, "", "", None, retry_of={"r": 101})
    d, chief, w = make(tmp_path), FakeChief(nexts=[retry]), World(outcomes={1: {"a": "gave_up"}, 2: {"r": "gave_up"}})
    result, _ = drive(d, w.deps(d, chief))
    assert result == "wait" and d.data["wait"]["kind"] == "switch"
    assert d.data["wait"]["proposal"] == "범위를 줄인다"
    assert w.retired == [(101, 103)]
    assert [r[0] for r in w.runs] == [1, 2]


def test_empty_chunk_twice_switches(tmp_path):
    d, chief, w = make(tmp_path), FakeChief(), World(outcomes={1: {"_empty": True}, 2: {"_empty": True}})
    result, _ = drive(d, w.deps(d, chief))
    assert result == "wait" and d.data["wait"]["kind"] == "switch"
    (_, s1), (_, s2) = w.runs
    assert s2.start_commit == s1.start_commit or s2.start_commit == "main0"


def test_next_chunk_switch_from_chief(tmp_path):
    sw = Plan("", [], [], None, "", "", {"reason": "답이 없다", "evidence": "e", "proposal": "p"})
    d, chief, w = make(tmp_path), FakeChief(nexts=[sw]), World()
    assert drive(d, w.deps(d, chief))[0] == "wait"
    assert d.data["wait"]["kind"] == "switch" and d.data["wait"]["reason"] == "답이 없다"


def test_choice_alternative_appends_added_text(tmp_path):
    sw = Plan("", [], [], None, "", "", {"reason": "답이 없다", "evidence": "e", "proposal": "캔버스로 근사"})
    d, chief, w = make(tmp_path), FakeChief(nexts=[sw]), World()
    deps = w.deps(d, chief)
    drive(d, deps)
    apply_choice(d, "alternative", "")
    assert d.data["wait"] is None and "캔버스로 근사" in d.data["added"][-1]["text"]
    assert drive(d, deps)[0] == "done"


def test_choice_alternative_on_last_chunk_plans_again(tmp_path):
    """11/08 실제 시험: 마지막 덩어리에서 다시 쓴 이슈가 또 실패해 전환 카드가 떴다. 대안을 골랐는데 계획 없이 끝났다."""
    retry = Plan("", [], [{**iss("r"), "after": []}], None, "", "", None, retry_of={"r": 101})
    d, chief, w = make(tmp_path), FakeChief(first=first_plan(n_chunks=1), nexts=[retry]), World(outcomes={1: {"a": "gave_up"}, 2: {"r": "gave_up"}})
    deps = w.deps(d, chief)
    assert drive(d, deps)[0] == "wait" and d.data["wait"]["kind"] == "switch"
    apply_choice(d, "alternative", "")
    assert drive(d, deps)[0] == "done"
    assert [r[0] for r in w.runs] == [1, 2, 3]
    assert sum(1 for c in chief.calls if c[0] == "next") == 2


def test_choice_retry_resets_counter(tmp_path):
    d, chief, w = make(tmp_path), FakeChief(), World(outcomes={1: {"_empty": True}, 2: {"_empty": True}})
    deps = w.deps(d, chief)
    drive(d, deps)
    apply_choice(d, "retry", "작게 나눠서 다시")
    assert d.data["empty_streak"] == 0 and d.data["added"][-1]["text"].endswith("작게 나눠서 다시")
    assert drive(d, deps)[0] == "done"


def test_choice_end_reports(tmp_path):
    sw = Plan("", [], [], None, "", "", {"reason": "답이 없다", "evidence": "e", "proposal": "p"})
    d, chief, w = make(tmp_path), FakeChief(nexts=[sw]), World()
    deps = w.deps(d, chief)
    drive(d, deps)
    apply_choice(d, "end", "")
    assert drive(d, deps)[0] == "done" and chief.reports == 1


def test_pr_unit_change_applies_next_chunk(tmp_path):
    d, chief, w = make(tmp_path, pr_unit="end"), FakeChief(), World()
    deps = w.deps(d, chief)
    for _ in range(40):     # 첫 덩어리가 끝날 때까지
        step(d, deps)
        if w.runs and d.chunk(1).get("result"):
            break
    apply_pr_unit(d, "chunk")
    drive(d, deps)
    assert w.closed_end == 1                      # 쌓인 방향 브랜치로 PR 을 먼저 연다
    assert w.runs[1][1].open_pr and w.runs[1][1].branch is None


def test_limit_returns_limit_and_resumes_same_chunk(tmp_path):
    d, chief, w = make(tmp_path), FakeChief(), World(outcomes={1: "limit"})
    deps = w.deps(d, chief)
    assert drive(d, deps)[0] == "limit"
    assert d.data["status"] == "limit" and d.data["limit_reset_at"] == 1_900_000_000
    assert drive(d, deps)[0] == "done"
    assert [r[0] for r in w.runs] == [1, 1, 2, 3]


def test_plan_failed_waits_with_reason(tmp_path):
    d, chief, w = make(tmp_path), FakeChief(plan_error=PlanFailed("이슈 a 본문에 머리말이 없다")), World()
    assert drive(d, w.deps(d, chief))[0] == "wait"
    assert d.data["wait"]["kind"] == "failed" and "머리말" in d.data["wait"]["reason"]


def test_replan_redoes_first_plan(tmp_path):
    d, chief, w = make(tmp_path, mode="confirm"), FakeChief(), World()
    deps = w.deps(d, chief)
    drive(d, deps)
    apply_replan(d, "2번은 더 잘게")
    assert d.data["wait"] is None and d.data["replan"] == "2번은 더 잘게"
    drive(d, deps)
    assert chief.calls.count("plan") == 2 and d.data["wait"]["kind"] == "approval"


def test_다음_계획이_실패한_뒤_다시_계획해도_남은_덩어리를_잃지_않는다(tmp_path):
    """11/09 실시험 3: 5덩어리 계획이 형식 검사에서 떨어져 «실패» 대기가 됐다. 다시 계획하면 대기 중인 덩어리가 목록에서 지워졌다."""
    seen = []

    class FailsOnce(FakeChief):
        failed = False

        def next_chunk(self, direction, review_notes):
            seen.append([c["title"] for c in direction.data["chunks"] if not c.get("result")])
            if not self.failed:
                self.failed = True
                raise PlanFailed("덩어리가 없다")
            return super().next_chunk(direction, review_notes)
    d, w = make(tmp_path), World()
    deps = w.deps(d, FailsOnce())
    assert drive(d, deps)[0] == "wait" and d.data["wait"] == {"kind": "failed", "chunk": 2, "reason": "다음 덩어리 계획이 검사를 통과하지 못했다: 덩어리가 없다"}
    apply_replan(d, "같은 방향으로 다시 계획")
    assert drive(d, deps)[0] == "done"
    assert seen[1] == ["덩어리 2", "덩어리 3"]


def test_stop_file_returns_stopped(tmp_path):
    d, chief, w = make(tmp_path), FakeChief(), World()
    (d.dir / "stop").write_text("after_step", encoding="utf-8")
    assert drive(d, w.deps(d, chief))[0] == "stopped"
    assert d.data["status"] == "stopped" and w.runs == []


@pytest.mark.parametrize("choice", ["alternative", "retry"])
def test_choice_records_kind_for_chief(tmp_path, choice):
    sw = Plan("", [], [], None, "", "", {"reason": "답이 없다", "evidence": "e", "proposal": "p"})
    d, chief, w = make(tmp_path), FakeChief(nexts=[sw]), World()
    drive(d, w.deps(d, chief))
    apply_choice(d, choice, "")
    assert d.data["choice_pending"] is True and d.data["choice_kind"] == choice


class PhaseChief(FakeChief):
    """불릴 때의 «지금 단계»를 남긴다."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.phases = []

    def plan(self, direction, open_issues):
        self.phases.append(("plan", (direction.data.get("phase") or {}).get("kind")))
        return super().plan(direction, open_issues)

    def next_chunk(self, direction, review_notes):
        self.phases.append(("next", (direction.data.get("phase") or {}).get("kind")))
        return super().next_chunk(direction, review_notes)

    def report(self, direction):
        self.phases.append(("report", (direction.data.get("phase") or {}).get("kind")))
        return super().report(direction)


def test_총괄이_계획하는_동안_지금_단계는_계획이다(tmp_path):
    """11/09 실시험 3: 총괄이 다음 덩어리를 계획하는 5~7분 동안 «지금» 탭이 비어 진행 중인지 알 수 없었다."""
    d, chief, w = make(tmp_path), PhaseChief(), World()
    drive(d, w.deps(d, chief))
    assert ("plan", "planning") in chief.phases and ("next", "planning") in chief.phases


def test_덩어리를_돌릴_때는_이슈_단계다(tmp_path):
    d, chief, w = make(tmp_path), FakeChief(), World()
    seen = []
    run = w.run_chunk(d)
    deps = w.deps(d, chief)
    deps.run_chunk = lambda c, s: (seen.append((d.data.get("phase") or {}).get("kind")), run(c, s))[1]
    drive(d, deps)
    assert seen and set(seen) == {"issues"}


def test_마무리_보고를_쓰는_동안은_보고_단계다(tmp_path):
    d, chief, w = make(tmp_path), PhaseChief(), World()
    drive(d, w.deps(d, chief))
    assert ("report", "reporting") in chief.phases


def test_기다리거나_끝나면_지금_단계를_지운다(tmp_path):
    d = make(tmp_path)
    d.set_phase("planning")
    assert d.data["phase"]["kind"] == "planning" and d.data["phase"]["at"]
    d.wait_for("switch", {"chunk": 1, "reason": "r"})
    assert d.data["phase"] is None
    d.set_phase("issues")
    d.set_status("done")
    assert d.data["phase"] is None


def test_덩어리_상한_카드는_쉬운_말이다(tmp_path, monkeypatch):
    from agent_host.jobs import direction_loop
    monkeypatch.setattr(direction_loop, "MAX_CHUNKS", 1)
    d, chief, w = make(tmp_path), FakeChief(first=first_plan(n_chunks=1)), World(outcomes={1: {"a": "gave_up"}})
    assert drive(d, w.deps(d, chief))[0] == "wait"
    card = d.data["wait"]
    assert card["ask"] == "묶음을 1개까지만 쓰기로 해서 더 계획할 수 없습니다. 여기서 끝낼지 정해 주세요"
    assert "제안대로 계속" in card["proposal"] and "여기서 끝내기" in card["proposal"]
