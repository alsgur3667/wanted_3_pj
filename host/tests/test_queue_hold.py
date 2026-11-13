"""앱을 완전히 종료하면 자동화 작업을 멈추고, 다음에 이어서 하거나 처음부터 다시 한다(11/13 계획 «멈춘 작업과 다음 실행»)."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.sqlite import SqliteSaver

from agent_host import automation_hold as hold
from agent_host.api import create_app
from agent_host.jobs.queue_launcher import ensure_runner, revive_all
from agent_host.jobs.records import _process_started
from agent_host.jobs.repo_queue import add_bundle, hold_path, read_queue, runner_log_path, runner_path, take_next
from agent_host.llm import FakeLLM

S, R = "me/repo", "C:/repo"
M = {"designer": "opus"}
CUT = [{"number": 1, "title": "이슈 1", "job": "issue-1-x", "now": "구현하는 중"}]


def iss(n):
    return {"number": n, "title": f"이슈 {n}", "body_hash": f"h{n}"}


class Spawn:
    def __init__(self):
        self.calls = []

    def __call__(self, home, slug, repo):
        self.calls.append((slug, repo))
        return 4242


@pytest.fixture
def home(tmp_path):
    return tmp_path / "jobs"


def pause(home, cut=CUT, kills=None):
    kills = [] if kills is None else kills
    return hold.pause_all(home, "app_exit", kill=lambda h, s: kills.append(s), interrupted=lambda h, s: list(cut), now=1000.0)


def running_bundle(home):
    a = add_bundle(home, S, R, [iss(1)], M, 1)
    b = add_bundle(home, S, R, [iss(2)], M, 1)
    take_next(home, S)
    return a, b


def test_돌던_것이_없으면_멈춤_표시를_만들지_않는다(home):
    add_bundle(home, S, R, [iss(1)], M, 1)
    kills = []
    assert pause(home, cut=[], kills=kills) == []
    assert not hold_path(home, S).exists() and kills == []


def test_도는_항목을_맨_앞_대기로_되돌리고_멈춤_표시와_기록을_남긴다(home):
    a, b = running_bundle(home)
    kills = []
    assert pause(home, kills=kills) == [S] and kills == [S]
    rows = read_queue(home, S)
    assert [r["id"] for r in rows] == [a["id"], b["id"]] and all(r["state"] == "waiting" for r in rows)
    h = hold.read_hold(home, S)
    assert h["reason"] == "app_exit" and h["at"] == 1000.0 and h["entries"] == [a["id"]] and h["issues"] == CUT
    assert "앱 완전 종료로 멈춤" in runner_log_path(home, S).read_text(encoding="utf-8")


def test_실행기만_살아_있어도_끝내고_멈춤_표시를_남긴다(home):
    add_bundle(home, S, R, [iss(1)], M, 1)
    runner_path(home, S).write_text(json.dumps({"pid": os.getpid(), "pid_started": _process_started(os.getpid()), "beat_at": time.time()}),
                                    encoding="utf-8")
    kills = []
    assert pause(home, cut=[], kills=kills) == [S] and kills == [S]
    assert hold.read_hold(home, S)["entries"] == []


def test_멈춤_표시가_있으면_실행기를_다시_띄우지_않는다(home):
    running_bundle(home)
    pause(home)
    spawn = Spawn()
    assert ensure_runner(home, S, R, spawn=spawn) is False
    assert revive_all(home, spawn) == [] and spawn.calls == []


def test_이어서_하기는_표시를_지우고_실행기를_띄운다(home):
    running_bundle(home)
    pause(home)
    spawn, resets = Spawn(), []
    assert hold.release(home, S, fresh=False, spawn=spawn, reset=lambda *a: resets.append(a)) is True
    assert hold.read_hold(home, S) is None and spawn.calls == [(S, R)] and resets == []
    assert "이어서 하기" in runner_log_path(home, S).read_text(encoding="utf-8")


def test_처음부터_다시는_끊긴_작업을_지운_뒤_띄운다(home):
    running_bundle(home)
    pause(home)
    spawn, resets = Spawn(), []
    assert hold.release(home, S, fresh=True, spawn=spawn, reset=lambda *a: resets.append(a)) is True
    assert resets == [(home, R, "issue-1-x")] and spawn.calls == [(S, R)]
    assert "처음부터 다시" in runner_log_path(home, S).read_text(encoding="utf-8")


def test_멈춤_표시가_없으면_이어서_하기는_아무것도_하지_않는다(home):
    add_bundle(home, S, R, [iss(1)], M, 1)
    spawn = Spawn()
    assert hold.release(home, S, fresh=False, spawn=spawn) is False and spawn.calls == []


def test_빼기는_끊긴_항목만_빼고_남은_대기는_멈춘_채로_둔다(home):
    a, b = running_bundle(home)
    pause(home)
    removed = []
    hold.discard(home, S, on_bundle=removed.append)
    assert [r["id"] for r in read_queue(home, S)] == [b["id"]] and [r["id"] for r in removed] == [a["id"]]
    h = hold.read_hold(home, S)
    assert h["entries"] == [] and h["issues"] == []


def test_빼기로_대기열이_비면_멈춤_표시도_지운다(home):
    add_bundle(home, S, R, [iss(1)], M, 1)
    take_next(home, S)
    pause(home)
    hold.discard(home, S, on_bundle=lambda row: None)
    assert read_queue(home, S) == [] and hold.read_hold(home, S) is None


def test_홈에_보일_멈춘_작업(home):
    running_bundle(home)
    pause(home)
    assert hold.held_view(home) == [{"repo": S, "reason": "app_exit", "at": 1000.0, "issues": CUT, "interrupted": 1, "waiting": 2}]


def test_대기열이_비어_버린_멈춤_표시는_보이지_않는다(home):
    running_bundle(home)
    pause(home)
    for r in read_queue(home, S):
        from agent_host.jobs.repo_queue import finish
        finish(home, S, r["id"])
    assert hold.held_view(home) == []


def test_작업을_처음으로_돌린다_체크포인트와_작업_폴더를_지우고_기록은_옆에_둔다(tmp_path):
    home, job = tmp_path / "jobs", "issue-1-x"
    (home / job).mkdir(parents=True)
    (home / job / "progress.jsonl").write_text("{}\n", encoding="utf-8")
    (tmp_path / "job-work" / job / "tree").mkdir(parents=True)
    conn = sqlite3.connect(home / "checkpoints.db")
    saver = SqliteSaver(conn)
    saver.setup()
    saver.put({"configurable": {"thread_id": job, "checkpoint_ns": ""}}, empty_checkpoint(), {}, {})
    conn.close()
    hold.reset_job(home, tmp_path / "not-a-repo", job)
    conn = sqlite3.connect(home / "checkpoints.db")
    assert SqliteSaver(conn).get_tuple({"configurable": {"thread_id": job}}) is None
    conn.close()
    assert not (tmp_path / "job-work" / job).exists() and not (home / job).exists()
    kept = [p for p in home.iterdir() if p.name.startswith(f"{job}.reset-")]
    assert len(kept) == 1 and (kept[0] / "progress.jsonl").exists()


def test_API_모두_멈추기_이어서_하기(tmp_path, monkeypatch):
    home = tmp_path / "jobs"
    monkeypatch.setenv("AGENT_JOBS_DIR", str(home))
    running_bundle(home)
    spawn = Spawn()
    c = TestClient(create_app(Path(__file__).resolve().parent.parent, FakeLLM([]), tmp_path / "t.db", automation_spawn_queue=spawn),
                   base_url="http://127.0.0.1")
    h = {"X-Agent-Host": "1"}
    assert c.post("/automation/pause-all", json={"reason": "app_exit"}, headers=h).json() == {"paused": [S]}
    assert c.get("/automation/home", headers=h).json()["held"][0]["repo"] == S
    assert spawn.calls == []     # 홈을 읽어도 되살리지 않는다
    assert c.post("/automation/queues/release", json={"slug": S, "fresh": False}, headers=h).json() == {"started": True}
    assert spawn.calls == [(S, R)] and c.get("/automation/home", headers=h).json()["held"] == []


# ---------- 최종 검토(11/13) ----------

def test_대기열_파일이_없어도_멈춤_표시를_대기열로_읽지_않는다(home):
    running_bundle(home)
    pause(home)
    from agent_host.jobs.repo_queue import all_queues, queue_path
    queue_path(home, S).unlink()
    assert all_queues(home) == {}
    assert hold.held_view(home) == [] and revive_all(home, Spawn()) == []


def test_이어서_하기_전에_살아_있는_실행기는_먼저_끝낸다(home):
    running_bundle(home)
    pause(home)
    runner_path(home, S).write_text(json.dumps({"pid": os.getpid(), "pid_started": _process_started(os.getpid()), "beat_at": time.time()}),
                                    encoding="utf-8")
    order = []
    hold.release(home, S, fresh=True, spawn=Spawn(), reset=lambda *a: order.append("reset"), kill=lambda h, s: order.append("kill"))
    assert order == ["kill", "reset"]


def test_처음부터_다시를_두_번_눌러도_한_번만_지운다(home):
    import threading
    running_bundle(home)
    pause(home)
    resets, started = [], []

    def slow_reset(*a):
        resets.append(a)
        time.sleep(0.2)

    threads = [threading.Thread(target=lambda: started.append(hold.release(home, S, fresh=True, spawn=Spawn(), reset=slow_reset))) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(resets) == 1 and sorted(started) == [False, True]


def test_멈춘_뒤에도_도는_항목을_다시_읽어_표시에_적는다(home):
    a = add_bundle(home, S, R, [iss(1)], M, 1)
    b = add_bundle(home, S, R, [iss(2)], M, 1)
    take_next(home, S)

    def kill_after_runner_moved_on(h, s):     # 실행기가 끝나기 직전 a 를 마치고 b 를 맡았다
        from agent_host.jobs.repo_queue import finish
        finish(h, s, a["id"])
        take_next(h, s)

    hold.pause_all(home, "app_exit", kill=kill_after_runner_moved_on, interrupted=lambda h, s: [], now=1.0)
    assert hold.read_hold(home, S)["entries"] == [b["id"]]
    assert [r["state"] for r in read_queue(home, S)] == ["waiting"]


def test_작업을_처음으로_돌릴_때_비공개_기록도_옆으로_옮긴다(tmp_path):
    home, job = tmp_path / "jobs", "issue-1-x"
    (home / ".job-private" / job).mkdir(parents=True)
    (home / ".job-private" / job / "usage.jsonl").write_text("{}\n", encoding="utf-8")
    hold.reset_job(home, tmp_path / "not-a-repo", job)
    assert not (home / ".job-private" / job).exists()
    assert any(p.name.startswith(f"{job}.reset-") for p in (home / ".job-private").iterdir())


def test_API_저장소_이름이_아니면_거절한다(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_JOBS_DIR", str(tmp_path / "jobs"))
    c = TestClient(create_app(Path(__file__).resolve().parent.parent, FakeLLM([]), tmp_path / "t.db"), base_url="http://127.0.0.1")
    r = c.post("/automation/queues/release", json={"slug": "../../x", "fresh": False}, headers={"X-Agent-Host": "1"})
    assert r.status_code == 422
