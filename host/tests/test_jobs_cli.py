"""밤 일괄 실행 명령의 작업 실행 함수: 새 작업과 멈췄던 작업을 구분한다."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from agent_host.jobs.__main__ import make_night_runner
from agent_host.jobs.cli_worker import LimitReached, WorkerResult
from agent_host.jobs.steps import Models

ACCEPT = "```python\nfrom m import v\n\ndef test_v():\n    assert v() == 2\n```"


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()


class Worker:
    def __init__(self, limit_once=False, blocked=False):
        self.limit_once, self.blocked, self.calls = limit_once, blocked, []

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        self.calls.append(role)
        if role == "designer":
            if self.blocked:
                return WorkerResult(True, "BLOCKED: 모르겠다")
            return WorkerResult(True, ACCEPT if "인수 시험" in prompt else "계획")
        if role == "judge":
            return WorkerResult(True, "OK")
        if self.limit_once:
            self.limit_once = False
            raise LimitReached(123)
        Path(cwd, "m.py").write_text("def v():\n    return 2\n", encoding="utf-8")
        return WorkerResult(True, "고침")


@pytest.fixture
def repo(tmp_path):
    bare, repo = tmp_path / "r.git", tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "p")
    git(repo, "config", "user.email", "p@example.invalid")
    git(repo, "remote", "add", "origin", str(bare))
    (repo / "m.py").write_text("def v():\n    return 1\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "start")
    git(repo, "push", "-q", "origin", "main")
    return repo


MODELS = Models("haiku", "haiku", "haiku", "haiku")
ITEM = {"number": 5, "title": "t", "text": "t\n\n값을 2로"}


def test_새_이슈를_돌려_끝_상태를_돌려준다(repo, tmp_path):
    run = make_night_runner(repo, MODELS, tmp_path / "jobs", worker=Worker())
    assert run(ITEM) == "done"
    assert git(tmp_path / "jobs" / "issue-5" / "worktree", "branch", "--show-current") == "job/issue-5"


def test_정보_부족을_돌려준다(repo, tmp_path):
    assert make_night_runner(repo, MODELS, tmp_path / "jobs", worker=Worker(blocked=True))(ITEM) == "needs_info"


def test_한도로_멈췄던_작업은_처음부터_하지_않고_이어_간다(repo, tmp_path):
    w = Worker(limit_once=True)
    run = make_night_runner(repo, MODELS, tmp_path / "jobs", worker=w)
    with pytest.raises(LimitReached):
        run(ITEM)
    designs = w.calls.count("designer")
    assert run(ITEM) == "done"
    assert w.calls.count("designer") == designs
