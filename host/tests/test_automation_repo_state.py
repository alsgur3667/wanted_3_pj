"""목록에서 뺄 때 폴더도 지울지(11/12): git 상태 확인 · 휴지통 보내기 API. 실제 git 저장소로 시험한다."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from agent_host import automation_repo_state as state
from agent_host.api import create_app
from agent_host.jobs.repo_queue import add_bundle
from agent_host.llm import FakeLLM

HOST = os.path.join(os.path.dirname(__file__), "..")
H = {"X-Agent-Host": "1"}


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """origin 은 GitHub 주소(저장소 이름을 읽으려고), backup 은 실제로 push 하는 빈 저장소"""
    bare = tmp_path / "backup.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    work = tmp_path / "work"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    git(work, "remote", "add", "origin", "https://github.com/me/work.git")
    git(work, "remote", "add", "backup", str(bare))
    (work / "a.txt").write_text("a", encoding="utf-8")
    git(work, "add", ".")
    git(work, "commit", "-q", "-m", "a")
    git(work, "push", "-q", "backup", "main")
    return work


class Trash:
    def __init__(self):
        self.sent = []

    def __call__(self, path):
        self.sent.append(path)
        shutil.rmtree(path, onerror=lambda f, p, e: (os.chmod(p, 0o700), f(p)))     # .git 안 파일은 읽기 전용이다


@pytest.fixture
def trash():
    return Trash()


@pytest.fixture
def client(tmp_path, repo, trash, monkeypatch):
    monkeypatch.setenv("AGENT_JOBS_DIR", str(tmp_path / "jobs"))
    c = TestClient(create_app(HOST, FakeLLM([]), tmp_path / "t.db", automation_me=lambda: "me", automation_trash=trash), base_url="http://127.0.0.1")
    assert c.post("/automation/repos", json={"path": str(repo)}, headers=H).status_code == 200
    return c


def look(client, path):
    return client.get("/automation/repos/state", params={"path": str(path)}, headers=H)


def test_깨끗한_저장소는_휴지통으로_보내고_목록에서_뺀다(client, repo, trash):
    got = look(client, repo).json()
    assert got["clean"] is True and got["blocked"] is None and got["dirty_count"] == 0 and got["unpushed"] == [] and got["stash"] == 0
    r = client.post("/automation/repos/trash", json={"path": str(repo)}, headers=H)
    assert r.status_code == 200 and r.json() == {"repos": []}
    assert trash.sent == [str(repo)] and not repo.exists()


def test_커밋하지_않은_변경이_있으면_알리고_지우지_않는다(client, repo, trash):
    (repo / "a.txt").write_text("바뀜", encoding="utf-8")
    (repo / "새 파일.txt").write_text("n", encoding="utf-8")
    got = look(client, repo).json()
    assert got["clean"] is False and got["dirty_count"] == 2
    assert any("새 파일.txt" in line for line in got["dirty"]), "한글 파일 이름이 그대로 보인다"
    r = client.post("/automation/repos/trash", json={"path": str(repo)}, headers=H)
    assert r.status_code == 409 and trash.sent == [] and repo.exists()


def test_올리지_않은_커밋은_브랜치별로_센다(client, repo, trash):
    git(repo, "switch", "-q", "-c", "feat/x")
    (repo / "b.txt").write_text("b", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "b")
    got = look(client, repo).json()
    assert got["unpushed"] == [{"branch": "feat/x", "count": 1}] and got["clean"] is False
    assert client.post("/automation/repos/trash", json={"path": str(repo)}, headers=H).status_code == 409


def test_stash_도_남은_변경으로_센다(client, repo):
    (repo / "a.txt").write_text("임시", encoding="utf-8")
    git(repo, "stash", "-q")
    got = look(client, repo).json()
    assert got["stash"] == 1 and got["dirty_count"] == 0 and got["clean"] is False


def test_호스트가_도는_폴더나_그_상위는_지우지_않는다(client, repo, trash, monkeypatch):
    monkeypatch.setattr(state, "HOST_ROOT", repo / "host")
    got = look(client, repo).json()
    assert got["blocked"] and "호스트" in got["blocked"] and got["clean"] is False
    assert client.post("/automation/repos/trash", json={"path": str(repo)}, headers=H).status_code == 409
    assert trash.sent == []


def test_대기열에_있는_저장소는_지우지_않는다(client, repo, tmp_path):
    add_bundle(tmp_path / "jobs", "me/work", str(repo), [{"number": 1, "title": "t", "body_hash": "h"}], {}, 1)
    got = look(client, repo).json()
    assert got["blocked"] and "대기열" in got["blocked"]


def test_git_저장소가_아니게_되면_지우지_않는다(client, repo):
    shutil.rmtree(repo / ".git", onerror=lambda f, p, e: (os.chmod(p, 0o700), f(p)))
    got = look(client, repo).json()
    assert got["blocked"] and "git 저장소" in got["blocked"]


def test_목록에_없는_경로는_404(client, tmp_path):
    assert look(client, tmp_path / "nope").status_code == 404
    assert client.post("/automation/repos/trash", json={"path": str(tmp_path / "nope")}, headers=H).status_code == 404


@pytest.mark.skipif(os.environ.get("AGENT_TEST_TRASH") != "1", reason="실제 휴지통에 시험 폴더가 쌓이므로 AGENT_TEST_TRASH=1 일 때만 돈다")
def test_휴지통_보내기는_윈도우_휴지통을_쓴다(tmp_path):
    folder = tmp_path / "버릴 폴더"
    (folder / "sub").mkdir(parents=True)
    (folder / "sub" / "x.txt").write_text("x", encoding="utf-8")
    state.send_to_trash(str(folder))
    assert not folder.exists()
