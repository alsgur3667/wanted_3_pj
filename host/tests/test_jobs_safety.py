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
    for rule in ("Bash(git push*)", "Bash(git merge*)", "Bash(gh *)", "Read(**/.env)",
                 "Read(//c/Users/me/.ssh/**)", "Read(//c/Users/me/.claude/.credentials.json)", "Read(//c/Users/me/.codex/auth.json)",
                 "Bash(git -C*)", "Bash(git -c*)", "Bash(* .env*)", "Bash(*/.env*)"):
        assert rule in deny, rule
    assert "Bash(*.env*)" not in deny     # os.environ · .env.example 을 다루는 일까지 막았다
    assert "Bash(*acceptance*)" not in deny


def test_원본_저장소의_env도_막는다():
    deny = deny_rules(Path("C:/jobs/7"), Path("C:/Users/me"), Path("D:/work/repo"))["permissions"]["deny"]
    assert "Read(//d/work/repo/.env)" in deny


def test_원격을_읽지_못하면_문제로_돌려준다(tmp_path):
    (tmp_path / "w").mkdir()
    _git(tmp_path / "w", "init", "-q")
    _git(tmp_path / "w", "remote", "add", "origin", str(tmp_path / "없는곳"))
    assert any("확인하지 못했다" in p for p in check_after(tmp_path / "w", "abc", "job/1"))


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
    _git(repo, "push", "-q", "origin", "job/1:other")
    assert any("other" in p for p in check_after(repo, base, "job/1", before={"main": base, "job/1": _git(repo, "rev-parse", "HEAD")}))
    _git(repo, "push", "-q", "origin", "job/1:main")
    assert any("main" in p for p in check_after(repo, base, "job/1"))


def test_팀원이_main에_병합한_것은_문제가_아니다(tmp_path):
    bare, repo, mate = tmp_path / "r.git", tmp_path / "w", tmp_path / "m"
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
    _git(repo, "checkout", "-q", "-b", "job/1")
    (repo / "b").write_text("2", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "작업")
    _git(tmp_path, "clone", "-q", str(bare), str(mate))
    _git(mate, "config", "user.name", "m")
    _git(mate, "config", "user.email", "m@example.invalid")
    (mate / "c").write_text("3", encoding="utf-8")
    _git(mate, "add", ".")
    _git(mate, "commit", "-qm", "팀원")
    _git(mate, "push", "-q", "origin", "main")
    assert check_after(repo, base, "job/1") == []


def test_비공개_기록_폴더를_막는다():
    deny = deny_rules(Path("C:/jobs/7"), Path("C:/Users/me"), private_dir=Path("C:/jobs/.job-private/7"))["permissions"]["deny"]
    assert "Read(//c/jobs/.job-private/7/**)" in deny and "Edit(//c/jobs/.job-private/7/**)" in deny
    assert "Bash(*.job-private*)" in deny


def test_기록_폴더_전체를_막는다():
    deny = deny_rules(Path("C:/A/AgentHost/jobs/7"), Path("C:/Users/me"), jobs_root=Path("C:/A/AgentHost/jobs"))["permissions"]["deny"]
    for rule in ("Read(//c/A/AgentHost/jobs/**)", "Edit(//c/A/AgentHost/jobs/**)", "Bash(*.job-private*)", "Bash(*checkpoints.db*)", "Bash(*.job-key*)",
                 "Bash(*AgentHost/jobs*)", "Bash(*AgentHost\\jobs*)", "Bash(*../jobs*)", "Bash(*..\\jobs*)", "Bash(*C:/A/AgentHost/jobs*)",
                 "Bash(*C:\\A\\AgentHost\\jobs*)", "Bash(*/c/A/AgentHost/jobs*)"):
        assert rule in deny, rule


def test_옛_작업은_기록_폴더_전체를_막지_않는다():
    deny = deny_rules(Path("C:/jobs/7"), Path("C:/Users/me"))["permissions"]["deny"]
    assert not any("checkpoints.db" in x or x.startswith("Read(//c/jobs") for x in deny)


def _remote_world(tmp_path):
    bare, repo = tmp_path / "r.git", tmp_path / "w"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    for a in (("init", "-q", "-b", "main"), ("config", "user.name", "p"), ("config", "user.email", "p@example.invalid"), ("remote", "add", "origin", str(bare))):
        _git(repo, *a)
    (repo / "a.txt").write_text("a", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "a")
    _git(repo, "push", "-q", "origin", "main")
    return repo, _git(repo, "rev-parse", "HEAD")


def test_허용한_브랜치의_변경은_문제가_아니다(tmp_path):
    repo, base = _remote_world(tmp_path)
    before = {"main": base}
    _git(repo, "push", "-q", "origin", "main:refs/heads/auto/r1", "main:refs/heads/job/other")
    assert check_after(repo, base, "job/1", before=before, allowed=lambda: {"auto/r1", "job/other"}) == []


def test_허용_밖_브랜치의_변경은_여전히_잡는다(tmp_path):
    repo, base = _remote_world(tmp_path)
    before = {"main": base}
    _git(repo, "push", "-q", "origin", "main:refs/heads/auto/r1", "main:refs/heads/stranger")
    problems = check_after(repo, base, "job/1", before=before, allowed=lambda: {"auto/r1"})
    assert len(problems) == 1 and "stranger" in problems[0]


def test_작업자는_공유_git_폴더를_고치지_못한다(tmp_path):
    deny = deny_rules(tmp_path / "job", tmp_path / "home", repo=tmp_path / "repo")["permissions"]["deny"]
    assert any(r.startswith("Edit(") and ".git/**" in r for r in deny)
    assert "Bash(*.git/hooks*)" in deny and "Bash(*.git/config*)" in deny and "Bash(*core.hooksPath*)" in deny


def test_auto_ref_commit_is_unsafe(tmp_path):
    from agent_host.jobs.safety import forbidden_changes
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "p")
    _git(repo, "config", "user.email", "p@example.invalid")
    (repo / "a.txt").write_text("a", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "a")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / ".auto-ref").mkdir()
    (repo / ".auto-ref" / "office.js").write_text("// ref", encoding="utf-8")
    _git(repo, "add", "-f", ".auto-ref/office.js")
    _git(repo, "commit", "-qm", "ref")
    assert any(".auto-ref" in p for p in forbidden_changes(repo, base))
