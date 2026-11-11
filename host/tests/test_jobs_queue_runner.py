"""저장소별 대기열 실행기(11/11 설계 2-4 «대기열 실행기»)."""

from __future__ import annotations

import contextlib
import threading
import time

import pytest

import agent_host.jobs.__main__ as cli
from agent_host.jobs.direction import Direction
from agent_host.jobs.integration import hold_lock, run_lock
from agent_host.jobs.repo_queue import add_bundle, add_direction, read_queue, runner_lock_path, runner_path

from test_jobs_direction_cli import fake_deps, make

S = "me/repo"
M = {"designer": "opus", "worker": "sonnet", "judge": "opus"}


def iss(n):
    return {"number": n, "title": f"이슈 {n}", "body_hash": f"h{n}"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "jobs"
    monkeypatch.setenv("AGENT_JOBS_DIR", str(h))
    monkeypatch.setattr(cli, "GhCli", lambda: type("G", (), {"me": lambda self: "me"})())
    monkeypatch.setattr(cli, "repo_slug", lambda path: S)
    monkeypatch.setattr(cli, "keep_awake", contextlib.nullcontext)
    monkeypatch.setattr(cli, "HEARTBEAT_SEC", 0.05)
    monkeypatch.setattr(cli, "LOCK_WAIT_SEC", 0.05)
    return h


class Ran:
    """가짜 밤 실행 · 방향 걸음. 돈 차례를 남긴다."""

    def __init__(self, monkeypatch, night=None, direction="done"):
        self.order, self.night_args = [], []
        self.night = night or (lambda entry_issues: (0, {"done": [{"number": i["number"]} for i in entry_issues]}))
        monkeypatch.setattr(cli, "_night_locked", self._night)
        monkeypatch.setattr(cli, "run_direction_until_pause", self._direction)
        self.direction = direction

    def _direction(self, d, home):
        self.order.append(d.id)
        if self.direction == "wait":     # 실제 방향 걸음처럼 기록에 기다림을 남긴다
            d.wait_for("approval", {"chunk": 1})
        return self.direction

    def _night(self, a, models, gh, home, slug, after, chosen=None, owner=None):
        self.order.append(owner)
        self.night_args.append((a, models, chosen))
        return self.night(chosen)


def test_묶음을_차례대로_돌고_비면_끝난다(home, monkeypatch, tmp_path):
    ran = Ran(monkeypatch)
    a = add_bundle(home, S, str(tmp_path), [iss(68)], M, 1)
    b = add_bundle(home, S, str(tmp_path), [iss(69), iss(70)], M, 2)
    assert cli.main(["queue", "--repo", str(tmp_path), "--github", S]) == 0
    assert ran.order == [f"q-{a['id']}", f"q-{b['id']}"] and read_queue(home, S) == []
    args, models, chosen = ran.night_args[1]
    assert args.publish is True and args.parallel == 2 and models.worker == "sonnet" and [c["number"] for c in chosen] == [69, 70]
    assert chosen[0]["body_hash"] == "h69"


def test_방향이_결정을_기다리면_다음_묶음이_돈다(home, monkeypatch, tmp_path):
    ran = Ran(monkeypatch, direction="wait")
    d = make(home)
    add_direction(home, S, str(tmp_path), d.id)
    b = add_bundle(home, S, str(tmp_path), [iss(69)], M, 1)
    assert cli.main(["queue", "--repo", str(tmp_path), "--github", S]) == 0
    assert ran.order == [d.id, f"q-{b['id']}"]
    rows = read_queue(home, S)
    assert len(rows) == 1 and rows[0]["state"] == "decision" and rows[0]["direction"] == d.id


def test_한도에_걸리면_끝나지_않은_이슈만_맨_앞으로_되돌린다(home, monkeypatch, tmp_path):
    calls = []

    def night(issues):
        calls.append([i["number"] for i in issues])
        if len(calls) == 1:
            return cli.EXIT_LIMIT, {"done": [{"number": 68}], "limit_reset_at": time.time()}
        return 0, {"done": [{"number": i["number"]} for i in issues]}
    Ran(monkeypatch, night=night)
    add_bundle(home, S, str(tmp_path), [iss(68), iss(69)], M, 1)
    assert cli.main(["queue", "--repo", str(tmp_path), "--github", S]) == 0
    assert calls == [[68, 69], [69]] and read_queue(home, S) == []


def test_실행기는_저장소마다_하나만_돈다(home, monkeypatch, tmp_path):
    ran = Ran(monkeypatch)
    add_bundle(home, S, str(tmp_path), [iss(68)], M, 1)
    with hold_lock(runner_lock_path(home, S), "다른 실행기"):
        assert cli.main(["queue", "--repo", str(tmp_path), "--github", S]) == 0
    assert ran.order == [] and read_queue(home, S)[0]["state"] == "waiting"


def test_다른_실행이_잠금을_쥐면_기다렸다_돈다(home, monkeypatch, tmp_path):
    ran = Ran(monkeypatch)
    add_bundle(home, S, str(tmp_path), [iss(68)], M, 1)
    held, release = threading.Event(), threading.Event()

    def other():
        with run_lock(home, S):
            held.set()
            release.wait(5)
    t = threading.Thread(target=other)
    t.start()
    held.wait(5)
    threading.Timer(0.3, release.set).start()
    seen = []
    monkeypatch.setattr(cli, "_write_runner", lambda home, slug, info: seen.append(info.get("waiting_for")))
    assert cli.main(["queue", "--repo", str(tmp_path), "--github", S]) == 0
    t.join()
    assert len(ran.order) == 1 and "다른 실행" in seen


def test_항목이_터지면_되돌리고_1로_끝난다(home, monkeypatch, tmp_path):
    def night(issues):
        raise RuntimeError("터짐")
    Ran(monkeypatch, night=night)
    add_bundle(home, S, str(tmp_path), [iss(68)], M, 1)
    assert cli.main(["queue", "--repo", str(tmp_path), "--github", S]) == 1
    assert read_queue(home, S)[0]["state"] == "waiting"


def test_실행기는_살아_있음을_남긴다(home, monkeypatch, tmp_path):
    Ran(monkeypatch)
    add_bundle(home, S, str(tmp_path), [iss(68)], M, 1)
    cli.main(["queue", "--repo", str(tmp_path), "--github", S])
    assert runner_path(home, S).exists()


def test_방향을_멈춘_뒤에는_pid를_비운다(home, monkeypatch):
    fake_deps(monkeypatch)
    d = make(home, mode="confirm")
    assert cli.run_direction_until_pause(d, home) == "wait"
    data = Direction.load(home, d.id).data
    assert data["pid"] is None and data["wait"]["kind"] == "approval"


def test_멈춘_밤_실행은_남은_이슈를_되돌려_다시_돈다(home, monkeypatch, tmp_path):
    calls = []

    def night(issues):
        calls.append([i["number"] for i in issues])
        if len(calls) == 1:     # 연속 실패로 멈춤: #68 은 합쳤고 #69 는 시작하지 못했다
            return 0, {"done": [{"number": 68}], "left": [69], "stopped": "연속 실패"}
        return 0, {"done": [{"number": i["number"]} for i in issues]}
    Ran(monkeypatch, night=night)
    add_bundle(home, S, str(tmp_path), [iss(68), iss(69)], M, 1)
    assert cli.main(["queue", "--repo", str(tmp_path), "--github", S]) == 0
    assert calls == [[68, 69], [69]] and read_queue(home, S) == []


def test_계속_터지는_항목은_세_번_뒤_멈춘다(home, monkeypatch, tmp_path):
    calls = []

    def night(issues):
        calls.append(1)
        raise RuntimeError("gh 로그인 풀림")
    Ran(monkeypatch, night=night)
    add_bundle(home, S, str(tmp_path), [iss(68)], M, 1)
    codes = [cli.main(["queue", "--repo", str(tmp_path), "--github", S]) for _ in range(4)]
    assert codes == [1, 1, 1, 0] and len(calls) == 3
    row = read_queue(home, S)[0]
    assert row["state"] == "failed" and "gh 로그인 풀림" in row["error"]


def test_결정이_그사이_들어오면_방향을_결정_대기로_두지_않는다(home, monkeypatch, tmp_path):
    d = make(home)
    add_direction(home, S, str(tmp_path), d.id)
    outcomes = ["wait", "done"]
    seen = []

    def fake(dd, h):
        seen.append(dd.id)
        return outcomes.pop(0)     # 기록에는 wait 가 없다: 실행기가 pid 를 비운 사이 사람이 결정했다
    monkeypatch.setattr(cli, "run_direction_until_pause", fake)
    monkeypatch.setattr(cli, "_night_locked", lambda *a, **k: (0, {}))
    assert cli.main(["queue", "--repo", str(tmp_path), "--github", S]) == 0
    assert seen == [d.id, d.id] and read_queue(home, S) == []
