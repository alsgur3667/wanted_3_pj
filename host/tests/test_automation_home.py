"""자동화 홈 네 칸(11/11 설계 2-2 · 6절 «내가 할 일»)."""

from __future__ import annotations

import json

import pytest

from agent_host import automation_home
from agent_host.automation_home import home_view
from agent_host.automation_view import summary
from agent_host.jobs.direction import Direction
from agent_host.jobs.repo_queue import add_bundle, add_direction, pause_direction

from test_automation_review import PR, _job, _lines, _run, home  # noqa: F401 — 고정물을 같이 쓴다

SETTINGS = {"mode": "confirm", "approve": "first", "pr_unit": "chunk", "parallel": 1, "models": {}}


@pytest.fixture(autouse=True)
def fresh_cache():
    automation_home.PR_CACHE.clear()
    automation_home.GH_CACHE.clear()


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
    assert set(got) == {"todo", "running", "queue", "recent", "held", "hidden", "checked"} and any(t["kind"] == "merge" for t in got["todo"])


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



# ---------- GitHub 실제 상태와 맞추기(11/13 계획 2026-11-13-home-todo-github) ----------

class Github:
    """저장소 하나의 열린 PR 과 «ai:확인대기» 열린 이슈"""
    def __init__(self, prs=(PR,), pending=((8, "별"),), fail=False):
        self.prs, self.pending, self.fail, self.calls = list(prs), list(pending), fail, []

    def __call__(self, slug):
        self.calls.append(slug)
        if self.fail:
            raise RuntimeError("gh 실패: 로그인이 필요하다")
        return {"open_prs": self.prs, "pending": [{"number": n, "title": t} for n, t in self.pending]}


def kinds(got):
    return sorted(t["kind"] for t in got["todo"])


def test_GitHub_에서_정리된_포기_작업은_빼고_이유를_남긴다(home):
    got = home_view(home, PrState(), github=Github(pending=()))
    assert kinds(got) == ["merge"]
    assert {"kind": "judge", "repo": "me/repo", "title": "#8 별", "reason": "GitHub 에서 이미 정리됐어요"} in got["hidden"]


def test_방향이_거둬들인_이슈는_판단하지_않는다(home, tmp_path):
    d = Direction.create(home, tmp_path, "me/repo", "성운", SETTINGS, [], "me")
    d.data["issues"] = [{"key": "a", "chunk": 1, "title": "별", "number": 8, "state": "retired", "after": []}]
    d.save()
    got = home_view(home, PrState(), github=Github())
    assert "judge" not in kinds(got)
    assert {"kind": "judge", "repo": "me/repo", "title": "#8 별", "reason": "방향이 거둬들였어요"} in got["hidden"]


def test_GitHub_열린_PR_목록에_없으면_병합_승인을_빼고_PR_마다_따로_읽지_않는다(home):
    pr = PrState()
    got = home_view(home, pr, github=Github(prs=()))
    assert "merge" not in kinds(got) and pr.calls == []
    assert any(h["kind"] == "merge" and h["reason"] == "PR 이 닫혔거나 병합됐어요" for h in got["hidden"])


def test_판단할_기록이_없는_확인대기_이슈는_확인_필요로_보인다(home):
    got = home_view(home, PrState(), github=Github(pending=((8, "별"), (69, "scene.js 시험"))))
    assert kinds(got) == ["judge", "merge", "pending"]
    item = next(t for t in got["todo"] if t["kind"] == "pending")
    assert item["title"] == "#69 scene.js 시험" and item["url"] == "https://github.com/me/repo/issues/69"


def test_오래된_실행의_남은_일도_보인다(tmp_path, monkeypatch):
    folder = tmp_path / "many"
    monkeypatch.setenv("AGENT_JOBS_DIR", str(folder))
    _run(folder, "r00", started_at="2026-11-01T09:00:00", jobs={"3": "job-3"}, titles={"3": "오래된 포기"})
    _job(folder, "job-3", "gave_up")
    for i in range(1, 15):
        _run(folder, f"r{i:02d}", started_at=f"2026-11-02T{i:02d}:00:00")
    got = home_view(folder, PrState(), github=Github(prs=(), pending=((3, "오래된 포기"),)))
    assert [t["title"] for t in got["todo"] if t["kind"] == "judge"] == ["#3 오래된 포기"]


def test_GitHub_를_못_읽으면_기록대로_보이고_오류를_알린다(home):
    got = home_view(home, PrState(), github=Github(fail=True))
    assert kinds(got) == ["judge", "merge"]
    assert "gh 실패" in got["checked"]["repos"]["me/repo"] and got["hidden"] == []


def test_GitHub_상태는_10분_기억하고_새로_읽기면_다시_읽는다(home):
    g = Github()
    home_view(home, PrState(), now=1000.0, github=g)
    home_view(home, PrState(), now=1500.0, github=g)
    assert g.calls == ["me/repo"]
    got = home_view(home, PrState(), now=1500.0, github=g, refresh=True)
    assert g.calls == ["me/repo", "me/repo"] and got["checked"]["repos"]["me/repo"] == "ok"


def test_사이드바는_GitHub_를_부르지_않고_기억한_상태만_쓴다(home):
    g = Github(pending=())
    home_view(home, PrState(), github=g)
    assert "judge" not in [t["kind"] for t in automation_home.todo_of(home)] and g.calls == ["me/repo"]


def test_기록이_아는_이슈는_라벨이_남아_있어도_확인_필요로_보이지_않는다(home):
    """«ai:확인대기» 는 끝나서 PR 에 들어간 이슈에도 붙는다. 그런 이슈는 «병합 승인» 이 대신한다(11/13 실제 데이터)."""
    got = home_view(home, PrState(), github=Github(pending=((7, "성운"), (8, "별"), (5, "지난 일"))))
    assert "pending" not in kinds(got)
