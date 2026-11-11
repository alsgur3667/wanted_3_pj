"""호스트가 대기열 실행기를 띄우고 되살린다(11/11 설계 2-4 «실행기가 죽으면» · «프로세스»)."""

from __future__ import annotations

import json
import os
import time

import pytest

from agent_host.jobs.queue_launcher import ensure_runner, revive_all, runner_alive
from agent_host.jobs.records import _process_started
from agent_host.jobs.repo_queue import add_bundle, add_direction, pause_direction, read_queue, runner_launch_path, runner_path, take_next

S, R = "me/repo", "C:/repo"
M = {"designer": "opus"}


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


def alive_runner(home):
    runner_path(home, S).parent.mkdir(parents=True, exist_ok=True)
    runner_path(home, S).write_text(json.dumps({"pid": os.getpid(), "pid_started": _process_started(os.getpid()), "beat_at": time.time()}),
                                    encoding="utf-8")


def test_대기가_있고_실행기가_없으면_띄운다(home):
    spawn = Spawn()
    add_bundle(home, S, R, [iss(68)], M, 1)
    assert runner_alive(home, S) == "dead"
    assert ensure_runner(home, S, R, spawn=spawn) is True and spawn.calls == [(S, R)]
    assert json.loads(runner_launch_path(home, S).read_text(encoding="utf-8"))["pid"] == 4242


def test_실행기가_살아_있으면_또_띄우지_않는다(home):
    spawn = Spawn()
    add_bundle(home, S, R, [iss(68)], M, 1)
    alive_runner(home)
    assert runner_alive(home, S) == "running"
    assert ensure_runner(home, S, R, spawn=spawn) is False and spawn.calls == []


def test_조용한_실행기도_살아_있는_것으로_친다(home):
    add_bundle(home, S, R, [iss(68)], M, 1)
    alive_runner(home)
    data = json.loads(runner_path(home, S).read_text(encoding="utf-8"))
    runner_path(home, S).write_text(json.dumps({**data, "beat_at": time.time() - 3600}), encoding="utf-8")
    assert runner_alive(home, S) == "silent" and ensure_runner(home, S, R, spawn=Spawn()) is False


def test_죽은_실행기의_도는_항목을_되돌리고_다시_띄운다(home):
    spawn = Spawn()
    add_bundle(home, S, R, [iss(68)], M, 1)
    take_next(home, S)
    assert revive_all(home, spawn=spawn) == [S]
    assert read_queue(home, S)[0]["state"] == "waiting" and spawn.calls == [(S, R)]


def test_결정_대기만_있으면_띄우지_않는다(home):
    spawn = Spawn()
    add_direction(home, S, R, "d1")
    pause_direction(home, S, "d1")
    assert revive_all(home, spawn=spawn) == [] and spawn.calls == []
    assert ensure_runner(home, S, R, spawn=spawn) is False
