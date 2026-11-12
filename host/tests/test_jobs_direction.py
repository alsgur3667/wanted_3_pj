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


# ---------- Task 3: 이슈 만들기 ----------

from agent_host.jobs.direction import body_hash, publish_chunk, retire  # noqa: E402
from agent_host.jobs.intake import Verdict  # noqa: E402
from agent_host.jobs.queue import DIRECTION  # noqa: E402

GOOD = "## 만들 것\n무엇\n\n## 확인 방법\n시험"


class Gh:
    def __init__(self, fail_on=None, authors=None):
        self.created, self.comments, self.closed, self.labels = [], [], [], []
        self.fail_on, self.authors, self.next = fail_on, authors or {}, 100

    def create_issue(self, repo, title, body, labels):
        if self.fail_on is not None and len(self.created) == self.fail_on:
            self.fail_on = None
            raise RuntimeError("gh 실패: 연결 끊김")
        self.next += 1
        self.created.append({"number": self.next, "title": title, "body": body, "labels": labels})
        return self.next

    def open_issues(self, repo):
        return [{"number": n, "title": f"열린 {n}"} for n in self.authors]

    def issue(self, repo, number):
        return {"number": number, "title": f"열린 {number}", "body": "", "labels": [], "author": self.authors.get(number, "me")}

    def comment(self, repo, number, text):
        self.comments.append((number, text))

    def ensure_labels(self, repo, names):
        pass

    def close_issue(self, repo, number):
        self.closed.append(number)

    def set_labels(self, repo, number, add=(), remove=()):
        self.labels.append((number, tuple(add), tuple(remove)))


def planned(tmp_path, keys=("a", "b")):
    d = make(tmp_path)
    d.data["chunks"] = [{"n": 1, "title": "t", "goal": "g", "done_when": "d", "result": None}]
    d.data["issues"] = [{"key": k, "chunk": 1, "title": f"이슈 {k}", "body": GOOD, "after": [], "number": None, "body_hash": None, "retry_of": None, "state": "planned"}
                        for k in keys]
    d.save()
    return d


def passing(draft, open_issues):
    return Verdict(True)


def test_publish_creates_with_label_and_hash(tmp_path):
    d, gh = planned(tmp_path), Gh()
    rows = publish_chunk(gh, d, 1, "me", passing)
    assert [r["number"] for r in rows] == [101, 102]
    assert all(c["labels"] == [DIRECTION] for c in gh.created)
    assert f"id={d.id}" in gh.created[0]["body"] and "key=a" in gh.created[0]["body"]
    again = Direction.load(tmp_path / "home", d.id)
    assert again.data["issues"][0]["body_hash"] == body_hash(gh.created[0]["body"])
    assert again.data["issues"][0]["state"] == "ready"


def test_publish_resumes_without_duplicates(tmp_path):
    d, gh = planned(tmp_path), Gh(fail_on=1)
    with pytest.raises(RuntimeError):
        publish_chunk(gh, d, 1, "me", passing)
    d2 = Direction.load(tmp_path / "home", d.id)
    publish_chunk(gh, d2, 1, "me", passing)
    assert [c["title"] for c in gh.created] == ["이슈 a", "이슈 b"]


def test_duplicate_of_mine_reuses_number(tmp_path):
    d, gh = planned(tmp_path, ("a",)), Gh(authors={7: "me"})
    rows = publish_chunk(gh, d, 1, "me", lambda draft, open_issues: Verdict(False, "중복", 7))
    assert rows[0]["number"] == 7 and gh.created == []
    assert (7, (DIRECTION,), ()) in gh.labels


def test_duplicate_of_others_is_dropped_with_notice(tmp_path):
    d, gh = planned(tmp_path, ("a",)), Gh(authors={7: "teammate"})
    rows = publish_chunk(gh, d, 1, "me", lambda draft, open_issues: Verdict(False, "중복", 7))
    assert rows == []
    assert gh.created == [] and gh.labels == [] and gh.comments == []
    assert d.data["issues"][0]["state"] == "dropped"
    assert "#7 이 이미 다룬다" in d.data["notices"][-1]["text"]


def test_retire_comments_and_closes(tmp_path):
    d, gh = planned(tmp_path, ("a",)), Gh()
    d.data["issues"][0]["number"] = 5
    retire(gh, d, "a", 9)
    assert gh.comments == [(5, "#9 으로 다시 썼다")] and gh.closed == [5]


def test_duplicate_of_number_already_in_direction_is_dropped(tmp_path):
    d, gh = planned(tmp_path), Gh(authors={101: "me"})
    verdicts = iter([Verdict(True), Verdict(False, "중복", 101)])
    rows = publish_chunk(gh, d, 1, "me", lambda draft, open_issues: next(verdicts))
    assert [r["number"] for r in rows] == [101]
    assert d.data["issues"][1]["state"] == "dropped" and gh.labels == []
    assert "#101" in d.data["notices"][-1]["text"]


def test_publish_prepares_label_before_creating(tmp_path):
    d = planned(tmp_path, ("a",))

    class Strict(Gh):
        ready = False

        def ensure_labels(self, repo, names):
            self.ready = DIRECTION in names

        def create_issue(self, repo, title, body, labels):
            if not self.ready:
                raise RuntimeError("gh 실패: could not add label: 'ai:방향' not found")
            return super().create_issue(repo, title, body, labels)
    gh = Strict()
    assert [r["number"] for r in publish_chunk(gh, d, 1, "me", passing)] == [101]
