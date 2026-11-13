"""자동화 홈 네 칸(11/11 설계 2-2 · 6절 «내가 할 일»)."""

from __future__ import annotations

import json

import pytest

from agent_host import automation_home
from agent_host.automation_home import home_view
from agent_host.automation_view import summary
from agent_host.jobs.direction import Direction
from agent_host.jobs.repo_queue import add_bundle, add_direction, pause_direction

from test_automation_review import PR, _job, _run, home  # noqa: F401 — 고정물을 같이 쓴다

SETTINGS = {"mode": "confirm", "approve": "first", "pr_unit": "chunk", "parallel": 1, "models": {}}


@pytest.fixture(autouse=True)
def fresh_cache():
    automation_home.PR_CACHE.clear()


class PrState:
    def __init__(self, state="OPEN"):
        self.state, self.calls = state, []

    def __call__(self, url):
        self.calls.append(url)
        return self.state


def waiting_direction(home, tmp_path):
    d = Direction.create(home, tmp_path, "me/repo", "성운을 사실적으로", SETTINGS, [], "me")
    d.wait_for("switch", {"chunk": 1, "reason": "두 번 실패했다", "ask": "어떻게 할까요"})
    return d


def test_할_일은_병합_판단_방향_세_종류다(home, tmp_path):
    waiting_direction(home, tmp_path)
    got = home_view(home, PrState())
    kinds = [t["kind"] for t in got["todo"]]
    assert sorted(kinds) == ["direction", "judge", "merge"]
    merge = next(t for t in got["todo"] if t["kind"] == "merge")
    assert merge["run"] == "r2" and merge["repo"] == "me/repo" and merge["main_conflict"] is False
    judge = next(t for t in got["todo"] if t["kind"] == "judge")
    assert judge["job"] == "job-8" and "#8" in judge["title"]
    assert next(t for t in got["todo"] if t["kind"] == "direction")["reason"] == "두 번 실패했다"


def test_막힘과_건너뜀은_할_일이_아니다(tmp_path, monkeypatch):
    folder = tmp_path / "only-blocked"
    monkeypatch.setenv("AGENT_JOBS_DIR", str(folder))
    _run(folder, "r9", jobs={"3": "job-3"}, titles={"3": "막힘"})
    _job(folder, "job-3", "needs_info")
    assert home_view(folder, PrState())["todo"] == [] and summary(folder)["review"] is False


def test_결정한_포기_작업은_빠진다(home):
    (home / "job-8" / "judge.jsonl").write_text(json.dumps({"decision": "drop"}) + "\n", encoding="utf-8")
    assert "judge" not in [t["kind"] for t in home_view(home, PrState())["todo"]]


def test_이미_병합한_PR은_할_일에서_빠진다(home):
    assert "merge" not in [t["kind"] for t in home_view(home, PrState("MERGED"))["todo"]]


def test_PR_상태는_10분_기억한다(home):
    pr = PrState()
    home_view(home, pr, now=1000.0)
    home_view(home, pr, now=1000.0 + 599)
    assert pr.calls == [PR]
    home_view(home, pr, now=1000.0 + 601)
    assert pr.calls == [PR, PR]


def test_PR_상태를_못_읽으면_열린_것으로_본다(home):
    def broken(url):
        raise RuntimeError("gh 실패")
    assert "merge" in [t["kind"] for t in home_view(home, broken)["todo"]]


def test_main과_충돌한_PR은_표시한다(home):
    run = home / "runs" / "r2" / "run.json"
    data = json.loads(run.read_text(encoding="utf-8"))
    data["integration"]["main_conflict"] = True
    run.write_text(json.dumps(data), encoding="utf-8")
    merge = next(t for t in home_view(home, PrState())["todo"] if t["kind"] == "merge")
    assert merge["main_conflict"] is True


def test_대기열은_차례대로_결정_대기는_뒤에(home, tmp_path):
    d = waiting_direction(home, tmp_path)
    add_direction(home, "me/repo", str(tmp_path), d.id)
    pause_direction(home, "me/repo", d.id)
    add_bundle(home, "me/repo", str(tmp_path), [{"number": 68, "title": "t", "body_hash": "h"}], {}, 1)
    add_bundle(home, "me/repo", str(tmp_path), [{"number": 69, "title": "t", "body_hash": "h"}], {}, 1)
    q = home_view(home, PrState())["queue"]
    assert [(r["kind"], r["state"], r["ahead"]) for r in q] == [("bundle", "waiting", 0), ("bundle", "waiting", 1), ("direction", "decision", None)]
    assert q[0]["issues"] == [68] and q[2]["title"] == "성운을 사실적으로"


def test_최근_끝난_것은_세_개까지(home):
    for i in range(5):
        _run(home, f"r3{i}", started_at=f"2026-11-07T1{i}:00:00")
    recent = home_view(home, PrState())["recent"]
    assert len(recent) == 3 and recent[0]["run"] == "r34" and set(recent[0]) >= {"run", "repo", "at", "counts", "merged"}


def test_요약의_확인은_할_일이_있을_때만_켠다(home):
    assert summary(home)["review"] is True


def test_홈_경로는_네_칸과_멈춘_작업을_돌려준다(home, tmp_path):
    from test_automation_review import FakeGh, _client
    got = _client(tmp_path, gh=FakeGh()).get("/automation/home", headers={"X-Agent-Host": "1"}).json()
    assert set(got) == {"todo", "running", "queue", "recent", "held"} and any(t["kind"] == "merge" for t in got["todo"])


def test_같은_이슈의_포기_판단은_가장_최근_것_하나만(home):
    _run(home, "r3", started_at="2026-11-07T10:00:00", jobs={"8": "job-8b"}, titles={"8": "별"})
    _job(home, "job-8b", "gave_up", attempts=3)
    judges = [t for t in home_view(home, PrState())["todo"] if t["kind"] == "judge"]
    assert [(t["title"], t["job"]) for t in judges] == [("#8 별", "job-8b")]


def test_멈춘_방향은_할_일에서_빠진다(home, tmp_path):
    d = waiting_direction(home, tmp_path)
    d.set_status("stopped", "사람이 멈췄다")
    assert "direction" not in [t["kind"] for t in home_view(home, PrState())["todo"]]



def test_차례를_얻기_전인_묶음도_지금_도는_것에_보인다(home, tmp_path):
    from agent_host.jobs.repo_queue import runner_path, take_next
    add_bundle(home, "me/repo", str(tmp_path), [{"number": 68, "title": "t", "body_hash": "h"}], {}, 1)
    take_next(home, "me/repo")
    runner_path(home, "me/repo").write_text(json.dumps({"waiting_for": "다른 실행"}), encoding="utf-8")
    rows = [r for r in home_view(home, PrState())["running"] if r.get("entry")]
    assert len(rows) == 1 and rows[0]["phase"] == "waiting_lock" and rows[0]["issues"] == 1 and rows[0]["kind"] == "bundle"


def test_멈춘_묶음은_대기열에_이유와_함께_보인다(home, tmp_path):
    from agent_host.jobs.repo_queue import put_back, take_next
    a = add_bundle(home, "me/repo", str(tmp_path), [{"number": 68, "title": "t", "body_hash": "h"}], {}, 1)
    for _ in range(3):
        take_next(home, "me/repo")
        put_back(home, "me/repo", a["id"], failed="gh 로그인 풀림")
    q = home_view(home, PrState())["queue"]
    assert q[0]["state"] == "failed" and q[0]["error"] == "gh 로그인 풀림"
