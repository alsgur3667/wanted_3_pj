"""방향 기록(11/08 설계 «방향과 덩어리»)."""

from __future__ import annotations

import json
import os
import threading

import pytest

from agent_host.jobs import direction as dmod
from agent_host.jobs.direction import FORMAT, Direction, DirectionLocked, direction_dir

SETTINGS = {"mode": "direct", "approve": "first", "pr_unit": "chunk", "parallel": 2, "models": {}}


def make(tmp_path, refs=()):
    return Direction.create(tmp_path / "home", tmp_path / "repo", "me/repo", "성운을 사실적으로", SETTINGS, list(refs), "me")


def test_create_writes_format_and_settings(tmp_path):
    ref = tmp_path / "office.js"
    ref.write_text("// ref", encoding="utf-8")
    d = make(tmp_path, [ref])
    loaded = Direction.load(tmp_path / "home", d.id)
    assert loaded.data["format"] == FORMAT == 1
    assert loaded.data["status"] == "planning"
    assert loaded.data["settings"] == SETTINGS
    assert loaded.dir == direction_dir(tmp_path / "home", d.id)
    assert (d.dir / "refs" / "office.js").read_text(encoding="utf-8") == "// ref"


def test_save_is_atomic(tmp_path, monkeypatch):
    d = make(tmp_path)
    d.data["text"] = "바뀐 글"

    def broken(*a, **k):
        raise OSError("쓰기 실패")
    monkeypatch.setattr(dmod.os, "replace", broken)
    with pytest.raises(OSError):
        d.save()
    monkeypatch.undo()
    assert Direction.load(tmp_path / "home", d.id).data["text"] == "성운을 사실적으로"
    assert not [p for p in d.dir.iterdir() if p.name.endswith(".tmp")]


def test_event_lines_survive_threads(tmp_path):
    d = make(tmp_path)
    before = len((d.dir / "events.jsonl").read_text(encoding="utf-8").splitlines())

    def many():
        for i in range(50):
            d.event("tick", note=str(i))
    threads = [threading.Thread(target=many) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lines = (d.dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) - before == 400
    assert all(json.loads(x)["kind"] for x in lines)


def test_lock_rejects_second_holder(tmp_path):
    d = make(tmp_path)
    with d.lock():
        with pytest.raises(DirectionLocked):
            with Direction.load(tmp_path / "home", d.id).lock():
                pass
    with d.lock():     # 풀린 뒤에는 다시 잡힌다
        pass


def test_load_rejects_other_format(tmp_path):
    d = make(tmp_path)
    d.data["format"] = 2
    d.save()
    with pytest.raises(ValueError, match="기록 형식이 다르다"):
        Direction.load(tmp_path / "home", d.id)


def test_wait_notice_and_status(tmp_path):
    d = make(tmp_path)
    d.wait_for("approval", {"chunk": 1})
    assert d.data["status"] == "waiting" and d.data["wait"] == {"kind": "approval", "chunk": 1}
    d.clear_wait()
    assert d.data["wait"] is None
    d.notice("#3 본문이 바뀌어 건너뜀")
    d.set_status("running")
    again = Direction.load(tmp_path / "home", d.id)
    assert again.data["status"] == "running"
    assert again.data["notices"][-1]["text"] == "#3 본문이 바뀌어 건너뜀"
    assert os.path.exists(d.dir / "direction.json")
