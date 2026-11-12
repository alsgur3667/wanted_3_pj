"""저장소별 작업 묶음 대기열 파일(11/11 설계 2-4)."""

from __future__ import annotations

import threading

import pytest

from agent_host.jobs.repo_queue import (add_bundle, add_direction, all_queues, finish, pause_direction, put_back, queue_path, queued_numbers,
                                        read_queue, remove_waiting_bundle, take_next)

S, R = "me/repo", "C:/repo"
M = {"designer": "opus", "worker": "sonnet", "judge": "opus"}


def iss(n):
    return {"number": n, "title": f"이슈 {n}", "body_hash": f"h{n}"}


@pytest.fixture
def home(tmp_path):
    return tmp_path / "jobs"


def test_넣은_차례대로_꺼낸다(home):
    a = add_bundle(home, S, R, [iss(68)], M, 1)
    b = add_bundle(home, S, R, [iss(69)], M, 1)
    got = take_next(home, S)
    assert got["id"] == a["id"] and got["state"] == "running"
    assert [e["state"] for e in read_queue(home, S)] == ["running", "waiting"]
    assert take_next(home, S)["id"] == b["id"]
    assert queue_path(home, S).name == "me--repo.json"


def test_결정을_마친_방향은_맨_앞에_선다(home):
    add_bundle(home, S, R, [iss(68)], M, 1)
    add_direction(home, S, R, "d1")
    pause_direction(home, S, "d1")
    add_direction(home, S, R, "d1", front=True)
    rows = read_queue(home, S)
    assert [e["kind"] for e in rows] == ["direction", "bundle"] and rows[0]["state"] == "waiting" and rows[0]["direction"] == "d1"
    assert len(rows) == 2     # 같은 방향을 두 번 넣지 않는다


def test_결정_대기만_남으면_꺼낼_것이_없다(home):
    add_direction(home, S, R, "d1")
    pause_direction(home, S, "d1")
    assert take_next(home, S) is None and read_queue(home, S)[0]["state"] == "decision"


def test_되돌린_항목은_남은_이슈로_맨_앞에(home):
    a = add_bundle(home, S, R, [iss(68), iss(69)], M, 1)
    add_bundle(home, S, R, [iss(70)], M, 1)
    take_next(home, S)
    put_back(home, S, a["id"], issues=[iss(69)])
    first = read_queue(home, S)[0]
    assert first["id"] == a["id"] and first["state"] == "waiting" and first["issues"] == [iss(69)]


def test_끝난_항목을_지운다(home):
    a = add_bundle(home, S, R, [iss(68)], M, 1)
    finish(home, S, a["id"])
    assert read_queue(home, S) == [] and all_queues(home) == {S: []}


def test_시작한_묶음과_방향은_빼지_못한다(home):
    a = add_bundle(home, S, R, [iss(68)], M, 1)
    d = add_direction(home, S, R, "d1")
    take_next(home, S)
    assert remove_waiting_bundle(home, S, a["id"]) is None
    assert remove_waiting_bundle(home, S, d["id"]) is None
    b = add_bundle(home, S, R, [iss(69)], M, 1)
    assert remove_waiting_bundle(home, S, b["id"])["id"] == b["id"]
    assert [e["id"] for e in read_queue(home, S)] == [a["id"], d["id"]]


def test_대기와_도는_이슈_번호(home):
    add_bundle(home, S, R, [iss(68)], M, 1)
    add_bundle(home, S, R, [iss(69)], M, 1)
    take_next(home, S)
    assert queued_numbers(home, S) == {68: "running", 69: "waiting"}


def test_동시에_고쳐도_항목을_잃지_않는다(home):
    threads = [threading.Thread(target=add_bundle, args=(home, S, R, [iss(n)], M, 1)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(e["issues"][0]["number"] for e in read_queue(home, S)) == list(range(8))


def test_세_번_실패하면_멈춤으로_두고_꺼내지_않는다(home):
    a = add_bundle(home, S, R, [iss(68)], M, 1)
    for i in range(3):
        take_next(home, S)
        put_back(home, S, a["id"], failed=f"터짐 {i}")
    row = read_queue(home, S)[0]
    assert row["state"] == "failed" and row["failures"] == 3 and row["error"] == "터짐 2"
    assert take_next(home, S) is None
    assert remove_waiting_bundle(home, S, a["id"])["id"] == a["id"]


def test_한도로_되돌리면_실패로_세지_않는다(home):
    a = add_bundle(home, S, R, [iss(68)], M, 1)
    take_next(home, S)
    put_back(home, S, a["id"])
    assert read_queue(home, S)[0].get("failures", 0) == 0
