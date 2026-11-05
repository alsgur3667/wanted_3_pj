"""작업자 금지 규칙과 사후 검사."""

from __future__ import annotations

import subprocess
from pathlib import Path

from agent_host.jobs.safety import check_after, deny_rules, rule_path


def _git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def test_절대_경로_표기():
    assert rule_path(Path("C:/Users/me/.ssh")) == "//c/Users/me/.ssh"


def test_규칙에_push_병합_비밀_파일_인수_시험이_들어_있다():
    deny = deny_rules(Path("C:/jobs/7"), Path("C:/Users/me"))["permissions"]["deny"]
    for rule in ("Bash(git push*)", "Bash(git merge*)", "Bash(gh *)", "Read(**/.env)", "Bash(*.env*)",
                 "Read(//c/Users/me/.ssh/**)", "Read(//c/Users/me/.claude/.credentials.json)", "Read(//c/Users/me/.codex/auth.json)",
                 "Read(//c/jobs/7/acceptance/**)", "Edit(//c/jobs/7/acceptance/**)", "Bash(*acceptance*)"):
        assert rule in deny, rule


def test_사후_검사가_main_변경을_잡는다(tmp_path):
    bare, repo = tmp_path / "r.git", tmp_path / "w"
    repo.mkdir()
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "p")
    _git(repo, "config", "user.email", "p@example.invalid")
    _git(repo, "remote", "add", "origin", str(bare))
    (repo / "a").write_text("1", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "1")
    _git(repo, "push", "-q", "origin", "main")
    base = _git(repo, "rev-parse", "HEAD")
    assert check_after(repo, base, "job/1") == []
    _git(repo, "checkout", "-q", "-b", "job/1")
    (repo / "b").write_text("2", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "2")
    _git(repo, "push", "-q", "origin", "job/1")
    assert check_after(repo, base, "job/1") == []
    _git(repo, "push", "-q", "origin", "job/1:main")
    assert any("main" in p for p in check_after(repo, base, "job/1"))
