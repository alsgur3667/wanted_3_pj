"""이슈 맡기기 · 대기열 API(11/11 설계 2-3 · 2-5)."""

from __future__ import annotations

import json
import os
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from agent_host.api import create_app
from agent_host.jobs.direction import body_hash
from agent_host.jobs.records import _process_started
from agent_host.jobs.repo_queue import add_bundle, hold_path, read_queue, runner_path, take_next
from agent_host.llm import FakeLLM

HOST = os.path.join(os.path.dirname(__file__), "..")
H = {"X-Agent-Host": "1"}
S = "me/repo"


class Gh:
    def __init__(self):
        self.issues = {n: {"number": n, "title": f"이슈 {n}", "body": f"본문 {n}", "labels": [], "updatedAt": f"2026-11-1{n % 10}T00:00:00Z"}
                       for n in (61, 68, 69, 70)}
        self.issues[61]["labels"] = ["ai:승인"]
        self.calls = []

    def list_issues(self, repo):
        return list(self.issues.values())

    def issue(self, repo, number):
        return self.issues[number]

    def issue_preview(self, repo, number):
        if number not in self.issues:
            raise RuntimeError(f"no issue {number}")
        i = self.issues[number]
        return {**i, "author": "me", "url": f"https://github.com/{repo}/issues/{number}", "comments": 2}

    def create_issue(self, repo, title, body, labels):
        n = max(self.issues) + 1
        self.issues[n] = {"number": n, "title": title, "body": body, "labels": list(labels), "updatedAt": "2026-11-11T00:00:00Z"}
        return n

    def set_labels(self, repo, number, add=(), remove=()):
        self.calls.append(("labels", number, tuple(add), tuple(remove)))


class Spawn:
    def __init__(self):
        self.calls = []

    def __call__(self, home, slug, repo):
        self.calls.append(slug)
        return 4242


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "jobs"
    monkeypatch.setenv("AGENT_JOBS_DIR", str(folder))
    return folder


@pytest.fixture
def gitrepo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=r, check=True)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/me/repo.git"], cwd=r, check=True)
    return r


@pytest.fixture
def world(tmp_path, home, gitrepo):
    gh, spawn = Gh(), Spawn()
    c = TestClient(create_app(HOST, FakeLLM([]), tmp_path / "t.db", automation_me=lambda: "me", automation_spawn_queue=spawn,
                              automation_issue_gh=gh), base_url="http://127.0.0.1")
    assert c.post("/automation/repos", json={"path": str(gitrepo)}, headers=H).status_code == 200
    return {"c": c, "gh": gh, "spawn": spawn, "home": home, "repo": str(gitrepo)}


def assign(w, numbers, parallel=1):
    return w["c"].post("/automation/assign", json={"repo": w["repo"], "issues": numbers, "models": {"worker": "sonnet"}, "parallel": parallel}, headers=H)


def alive_runner(home):
    runner_path(home, S).parent.mkdir(parents=True, exist_ok=True)
    runner_path(home, S).write_text(json.dumps({"pid": os.getpid(), "pid_started": _process_started(os.getpid()), "beat_at": time.time()}),
                                    encoding="utf-8")


def test_이슈에_표시를_붙인다(world):
    add_bundle(world["home"], S, world["repo"], [{"number": 69, "title": "t", "body_hash": "h"}], {}, 1)
    rows = world["c"].get("/automation/issues", params={"repo": world["repo"]}, headers=H).json()
    by = {r["number"]: r for r in rows}
    assert by[61]["tags"] == ["approved"] and by[69]["tags"] == ["queued"] and by[68]["tags"] == []
    assert [r["number"] for r in rows][0] == 69     # 최근 갱신 순


def test_등록하지_않은_저장소는_거절한다(world, tmp_path):
    assert world["c"].get("/automation/issues", params={"repo": str(tmp_path)}, headers=H).status_code == 422


def test_새_이슈를_만든다(world):
    r = world["c"].post("/automation/issues", json={"repo": world["repo"], "title": "제목", "body": "내용"}, headers=H)
    assert r.json() == {"number": 71, "title": "제목"}
    assert world["c"].post("/automation/issues", json={"repo": world["repo"], "title": "", "body": ""}, headers=H).status_code == 422


def test_한가하면_맡기자마자_시작한다(world):
    r = assign(world, [68])
    assert r.status_code == 200 and r.json()["started"] is True and r.json()["ahead"] == []
    assert world["spawn"].calls == [S] and ("labels", 68, ("ai:승인",), ()) in world["gh"].calls
    row = read_queue(world["home"], S)[0]
    assert row["id"] == r.json()["entry"] and row["issues"] == [{"number": 68, "title": "이슈 68", "body_hash": body_hash("본문 68")}]
    assert row["models"] == {"worker": "sonnet"}


def test_앱을_끄면서_멈춘_대기열에_맡기면_돌지_않고_알린다(world):
    hold_path(world["home"], S).parent.mkdir(parents=True, exist_ok=True)
    hold_path(world["home"], S).write_text('{"slug": "me/repo", "reason": "app_exit", "entries": [], "issues": []}', encoding="utf-8")
    r = assign(world, [68])
    assert r.json()["started"] is False and r.json()["held"] is True and world["spawn"].calls == []


def test_바쁘면_대기열에_넣는다(world):
    assign(world, [68])
    take_next(world["home"], S)
    alive_runner(world["home"])
    r = assign(world, [69, 70], parallel=2)
    assert r.json()["started"] is False and r.json()["ahead"] == [{"kind": "bundle", "title": "", "issues": 1, "state": "running"}]


def test_대기열에_있는_이슈를_또_맡기면_409(world):
    assign(world, [68])
    assert assign(world, [68, 69]).status_code == 409
    assert len(read_queue(world["home"], S)) == 1


def test_빈_맡기기는_거절한다(world):
    assert assign(world, []).status_code == 422
    assert assign(world, [68], parallel=4).status_code == 422


def test_대기열을_저장소별로_보여_준다(world):
    assign(world, [68])
    got = world["c"].get("/automation/queue", headers=H).json()
    assert got[S]["entries"][0]["issues"][0]["number"] == 68 and got[S]["runner"] in ("running", "silent", "dead")


def test_시작한_묶음은_빼지_못한다(world):
    eid = assign(world, [68]).json()["entry"]
    take_next(world["home"], S)
    assert world["c"].delete(f"/automation/queue/me--repo/{eid}", headers=H).status_code == 409


def test_뺀_묶음의_승인_라벨을_뗀다(world):
    alive_runner(world["home"])
    eid = assign(world, [68, 69]).json()["entry"]
    r = world["c"].delete(f"/automation/queue/me--repo/{eid}", headers=H)
    assert r.status_code == 200 and read_queue(world["home"], S) == []
    assert ("labels", 68, (), ("ai:승인",)) in world["gh"].calls and ("labels", 69, (), ("ai:승인",)) in world["gh"].calls


def test_병합하지_않은_통합_PR에_있는_이슈를_표시한다(world):
    run = world["home"] / "runs" / "20261111-100000-aaaa"
    run.mkdir(parents=True)
    (run / "run.json").write_text(json.dumps({"id": run.name, "repo": S, "status": "done", "started_at": "2026-11-11T10:00:00", "jobs": {},
                                              "integration": {"pr": "https://github.com/me/repo/pull/86", "merged": [70]}}), encoding="utf-8")
    by = {r["number"]: r for r in world["c"].get("/automation/issues", params={"repo": world["repo"]}, headers=H).json()}
    assert by[70]["tags"] == ["in_pr:86"]



# ---------- 이슈 미리보기(11/11: 제목만으로 내용을 알기 어려운 이슈를 맡기기 전에 본다) ----------

def test_이슈_하나의_본문을_미리_본다(world):
    r = world["c"].get("/automation/issues/68", params={"repo": world["repo"]}, headers=H)
    assert r.status_code == 200
    got = r.json()
    assert got["number"] == 68 and got["title"] == "이슈 68" and got["body"] == "본문 68"
    assert got["url"] == "https://github.com/me/repo/issues/68" and got["comments"] == 2 and got["author"] == "me"
    assert got["updated_at"] == "2026-11-18T00:00:00Z"


def test_없는_이슈는_이유를_보인다(world):
    r = world["c"].get("/automation/issues/999", params={"repo": world["repo"]}, headers=H)
    assert r.status_code == 502 and "999" in r.json()["detail"]


def test_등록하지_않은_저장소의_이슈는_읽지_않는다(world, tmp_path):
    r = world["c"].get("/automation/issues/68", params={"repo": str(tmp_path / "other")}, headers=H)
    assert r.status_code == 422
