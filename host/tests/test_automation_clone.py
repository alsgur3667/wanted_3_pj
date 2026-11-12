"""GitHub 에서 가져오기(clone) API(11/12)."""

from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient

from agent_host.api import create_app
from agent_host.llm import FakeLLM

HOST = os.path.join(os.path.dirname(__file__), "..")
H = {"X-Agent-Host": "1"}


class Gh:
    """gh 를 흉내 낸다. clone 은 폴더를 만들고, fail 에 든 저장소는 실패한다."""

    def __init__(self):
        self.repos = [
            {"slug": "me/small", "private": True, "updated_at": "2026-11-12T01:00:00Z", "size_kb": 120},
            {"slug": "team/app", "private": False, "updated_at": "2026-11-10T01:00:00Z", "size_kb": 52000},
        ]
        self.fail: set[str] = set()
        self.list_error: str | None = None
        self.cloned: list[tuple[str, str]] = []
        self.gate = None     # 주면 진행 줄을 낸 뒤 열릴 때까지 기다린다(받는 중 상태를 보려고)

    def list_repos(self):
        if self.list_error:
            raise RuntimeError(self.list_error)
        return list(self.repos)

    def clone(self, slug, dest, on_progress=None):
        self.cloned.append((slug, dest))
        if on_progress:
            on_progress("remote: Counting objects: 100% (10/10), done.")
            on_progress("Receiving objects:  45% (123/273), 1.20 MiB | 2.00 MiB/s")
        if self.gate is not None:
            self.gate.wait(5)
        if slug in self.fail:
            raise RuntimeError("gh 실패: repository not found")
        os.makedirs(os.path.join(dest, ".git"))


@pytest.fixture
def gh():
    return Gh()


@pytest.fixture
def client(tmp_path, gh, monkeypatch):
    monkeypatch.setenv("AGENT_JOBS_DIR", str(tmp_path / "jobs"))
    return TestClient(create_app(HOST, FakeLLM([]), tmp_path / "t.db", automation_me=lambda: "me", automation_clone_gh=gh),
                      base_url="http://127.0.0.1")


def wait_done(client, job_id):
    for _ in range(100):
        got = client.get(f"/automation/clones/{job_id}", headers=H).json()
        if got["state"] != "running":
            return got
        time.sleep(0.02)
    raise AssertionError("받기가 끝나지 않았다")


def test_기본_위치는_처음엔_없고_있는_폴더만_정한다(client, tmp_path):
    assert client.get("/automation/clone-root", headers=H).json() == {"root": None}
    assert client.put("/automation/clone-root", json={"root": str(tmp_path / "없음")}, headers=H).status_code == 422
    assert client.put("/automation/clone-root", json={"root": str(tmp_path)}, headers=H).json() == {"root": str(tmp_path)}
    assert client.get("/automation/clone-root", headers=H).json() == {"root": str(tmp_path)}


def test_저장소_목록을_gh_로_읽는다(client, gh):
    got = client.get("/automation/github/repos", headers=H)
    assert got.status_code == 200 and [r["slug"] for r in got.json()["repos"]] == ["me/small", "team/app"]
    gh.list_error = "gh 실패: authentication required"
    bad = client.get("/automation/github/repos", headers=H)
    assert bad.status_code == 502 and "authentication required" in bad.json()["detail"]


def test_받으면_목록에_넣고_기본_위치는_체크했을_때만_바꾼다(client, gh, tmp_path):
    base = tmp_path / "base"
    other = tmp_path / "other"
    base.mkdir()
    other.mkdir()
    client.put("/automation/clone-root", json={"root": str(base)}, headers=H)
    r = client.post("/automation/clones", json={"slug": "me/small", "dest": str(other / "small"), "remember_root": False}, headers=H)
    assert r.status_code == 200 and r.json()["state"] == "running"
    done = wait_done(client, r.json()["id"])
    assert done["state"] == "done" and done["repo"] == {"path": str(other / "small"), "slug": "me/small"}
    assert client.get("/automation/options", headers=H).json()["repos"][0]["path"] == str(other / "small")
    assert client.get("/automation/clone-root", headers=H).json() == {"root": str(base)}, "체크하지 않으면 기본 위치는 그대로"
    r2 = client.post("/automation/clones", json={"slug": "team/app", "dest": str(other / "app"), "remember_root": True}, headers=H)
    wait_done(client, r2.json()["id"])
    assert client.get("/automation/clone-root", headers=H).json() == {"root": str(other)}


def test_같은_이름의_폴더가_있으면_받지_않는다(client, gh, tmp_path):
    (tmp_path / "small").mkdir()
    r = client.post("/automation/clones", json={"slug": "me/small", "dest": str(tmp_path / "small"), "remember_root": False}, headers=H)
    assert r.status_code == 409 and "이미" in r.json()["detail"]
    assert gh.cloned == []


def test_받을_위치의_상위_폴더가_없거나_이름이_틀리면_거절한다(client, gh, tmp_path):
    assert client.post("/automation/clones", json={"slug": "me/small", "dest": str(tmp_path / "없음" / "small"), "remember_root": False},
                       headers=H).status_code == 422
    assert client.post("/automation/clones", json={"slug": "../x", "dest": str(tmp_path / "x"), "remember_root": False}, headers=H).status_code == 422
    assert gh.cloned == []


def test_받기가_실패하면_이유를_남기고_목록에_넣지_않는다(client, gh, tmp_path):
    gh.fail.add("me/small")
    r = client.post("/automation/clones", json={"slug": "me/small", "dest": str(tmp_path / "small"), "remember_root": False}, headers=H)
    done = wait_done(client, r.json()["id"])
    assert done["state"] == "failed" and "repository not found" in done["error"]
    assert client.get("/automation/options", headers=H).json()["repos"] == []


def test_git_진행_줄을_단계와_퍼센트로_읽는다():
    from agent_host.automation_clone import parse_progress
    assert parse_progress("Receiving objects:  45% (123/273), 1.20 MiB | 2.00 MiB/s") == {
        "phase": "receiving", "percent": 45, "current": 123, "total": 273, "size": "1.20 MiB"}
    assert parse_progress("remote: Compressing objects:  12% (3/25)") == {"phase": "compressing", "percent": 12, "current": 3, "total": 25, "size": None}
    assert parse_progress("Resolving deltas: 100% (40/40), done.")["phase"] == "resolving"
    assert parse_progress("Updating files:  70% (7/10)")["phase"] == "checkout"
    assert parse_progress("Cloning into 'x'...") is None


def test_받는_중에는_지금_단계와_퍼센트를_돌려준다(client, gh, tmp_path):
    import threading
    gh.gate = threading.Event()
    r = client.post("/automation/clones", json={"slug": "me/small", "dest": str(tmp_path / "small"), "remember_root": False}, headers=H)
    got = None
    for _ in range(100):
        got = client.get(f"/automation/clones/{r.json()['id']}", headers=H).json()
        if got.get("progress"):
            break
        time.sleep(0.02)
    assert got["state"] == "running" and got["progress"]["phase"] == "receiving" and got["progress"]["percent"] == 45
    gh.gate.set()
    assert wait_done(client, r.json()["id"])["state"] == "done"


def test_없는_받기_번호는_404(client):
    assert client.get("/automation/clones/nope", headers=H).status_code == 404
