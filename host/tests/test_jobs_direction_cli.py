"""방향 실행기 명령(11/08 설계 «실행기 프로세스»)."""

from __future__ import annotations

import json

import pytest

import agent_host.jobs.__main__ as cli
from agent_host.jobs import awake
from agent_host.jobs.direction import Direction
from agent_host.jobs.direction_loop import ChunkResult, Deps

from test_jobs_direction_loop import FakeChief, World


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "jobs"
    monkeypatch.setenv("AGENT_JOBS_DIR", str(h))
    monkeypatch.setattr(cli, "GhCli", lambda: type("G", (), {"me": lambda self: "me"})())
    monkeypatch.setattr(cli, "HEARTBEAT_SEC", 0.05)
    return h


def make(home, mode="direct"):
    return Direction.create(home, home.parent / "repo", "me/repo", "방향", {"mode": mode, "approve": "first", "pr_unit": "chunk", "parallel": 2, "models": {}}, [], "me")


def fake_deps(monkeypatch, world=None, chief=None):
    world = world or World()
    chief = chief or FakeChief()
    monkeypatch.setattr(cli, "make_direction_deps", lambda d, home, gh, models: world.deps(d, chief))
    return world


def test_direction_command_runs_until_wait(home, monkeypatch):
    d = make(home, mode="confirm")
    fake_deps(monkeypatch)
    assert cli.main(["direction", d.id]) == 0
    again = Direction.load(home, d.id)
    assert again.data["status"] == "waiting" and again.data["wait"]["kind"] == "approval"
    assert again.data["runner_commit"]


def test_direction_command_runs_to_done(home, monkeypatch):
    d = make(home)
    world = fake_deps(monkeypatch)
    assert cli.main(["direction", d.id]) == 0
    assert Direction.load(home, d.id).data["status"] == "done" and len(world.runs) == 3


def test_멈춘_방향을_이어_가면_계획하는_동안에도_진행_중으로_보인다(home, monkeypatch):
    """11/09 실시험 3: 이어 가기 뒤 총괄이 다음 덩어리를 계획하는 몇 분 동안 상태가 «멈춤»으로 남았다."""
    d = make(home)
    d.data["status"] = "stopped"
    d.save()
    seen = []

    class Watching(FakeChief):
        def plan(self, direction, open_issues):
            seen.append(Direction.load(home, d.id).data["status"])
            return super().plan(direction, open_issues)
    fake_deps(monkeypatch, chief=Watching())
    assert cli.main(["direction", d.id]) == 0
    assert seen == ["running"]


def test_second_runner_exits_without_writing(home, monkeypatch):
    d = make(home)
    fake_deps(monkeypatch)
    before = (d.dir / "events.jsonl").read_text(encoding="utf-8")
    with d.lock():
        assert cli.main(["direction", d.id]) == 2
    assert (d.dir / "events.jsonl").read_text(encoding="utf-8") == before


def test_limit_sleeps_and_resumes(home, monkeypatch):
    d = make(home)
    world = fake_deps(monkeypatch, World(outcomes={1: "limit"}))
    slept = []
    monkeypatch.setattr(cli, "_sleep_until", lambda d, until: slept.append(until))
    assert cli.main(["direction", d.id]) == 0
    assert slept == [1_900_000_000] and [r[0] for r in world.runs] == [1, 1, 2, 3]


def test_crash_marks_failed_with_notice(home, monkeypatch):
    d = make(home)
    world = World()

    def boom(direction, chief):
        deps = world.deps(direction, chief)
        deps.run_chunk = lambda c, s: (_ for _ in ()).throw(RuntimeError("디스크 가득"))
        return deps
    monkeypatch.setattr(cli, "make_direction_deps", lambda dd, h, gh, m: boom(dd, FakeChief()))
    assert cli.main(["direction", d.id]) == 1
    again = Direction.load(home, d.id)
    assert again.data["status"] == "failed" and "디스크 가득" in again.data["notices"][-1]["text"]


def test_keep_awake_calls_api(monkeypatch):
    calls = []
    monkeypatch.setattr(awake, "_set_state", lambda flags: calls.append(flags) or 1)
    monkeypatch.setattr(awake.sys, "platform", "win32")
    with awake.keep_awake():
        assert calls == [awake.ES_CONTINUOUS | awake.ES_SYSTEM_REQUIRED]
    assert calls[-1] == awake.ES_CONTINUOUS


def test_direction_keeps_launcher_commit(home, monkeypatch):
    from agent_host.jobs import launcher
    d = make(home)
    launcher._write_launch(d, {"pid": 1, "runner_commit": "abc1234", "dirty": True, "launched_at": 0})
    fake_deps(monkeypatch)
    cli.main(["direction", d.id])
    again = Direction.load(home, d.id)
    assert again.data["runner_commit"] == "abc1234"
    assert any("고정 사본" in n["text"] for n in again.data["notices"])


def test_direction_runs_as_real_module(tmp_path):
    """앱은 python -m agent_host.jobs direction 으로 띄운다. 모듈 실행에서 함수가 정의되기 전에 main 이 돌면 안 된다."""
    import os
    import subprocess
    import sys
    env = {**os.environ, "AGENT_JOBS_DIR": str(tmp_path / "jobs"), "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-m", "agent_host.jobs", "direction", "없는-방향"], capture_output=True, text=True, encoding="utf-8",
                          env=env, timeout=120)
    assert done.returncode == 2, done.stderr[-800:]
    assert "이어 가지 못한다" in done.stdout


def test_chunk_issues_skip_merged_and_duplicates(home):
    d = make(home)
    d.data["issues"] = [
        {"key": "a", "chunk": 1, "title": "가", "body": "", "after": [], "number": 10, "body_hash": "h", "state": "ready"},
        {"key": "b", "chunk": 1, "title": "나", "body": "", "after": ["a"], "number": 11, "body_hash": "h", "state": "ready"},
        {"key": "c", "chunk": 1, "title": "다", "body": "", "after": [], "number": 11, "body_hash": "h", "state": "ready"},
    ]
    chosen, after = cli._chunk_issues(d, 1, merged={10})
    assert [c["number"] for c in chosen] == [11]
    assert after == {11: {10}}


def test_chief_limit_waits_instead_of_failing(home, monkeypatch):
    from agent_host.jobs.cli_worker import LimitReached
    d = make(home)

    class LimitedChief(FakeChief):
        hit = False

        def next_chunk(self, direction, review_notes):
            if not self.hit:
                self.hit = True
                raise LimitReached(1_900_000_000)
            return super().next_chunk(direction, review_notes)
    world = fake_deps(monkeypatch, chief=LimitedChief())
    slept = []
    monkeypatch.setattr(cli, "_sleep_until", lambda d, until: slept.append(until))
    assert cli.main(["direction", d.id]) == 0
    assert slept == [1_900_000_000] and Direction.load(home, d.id).data["status"] == "done" and len(world.runs) == 3


def test_limit_nap_records_reset_and_status(home, monkeypatch):
    d = make(home)
    seen = []
    monkeypatch.setattr(cli.time, "time", lambda: 1000.0)
    monkeypatch.setattr(cli, "_sleep_until", lambda dd, until: seen.append((until, Direction.load(home, d.id).data["status"], Direction.load(home, d.id).data["limit_reset_at"])))
    cli._limit_nap(d, 500)
    assert seen == [(1500.0, "limit", 1500)]
    assert d.data["status"] == "running" and d.data["limit_reset_at"] is None


def test_chunk_merged_includes_earlier_run(home):
    """11/08 실제 시험: 멈추기 전 실행에서 합친 #69 가 덩어리 결과에서 빠졌다."""
    d = make(home)
    d.data["issues"] = [{"key": k, "chunk": c, "title": k, "body": "", "after": [], "number": n, "body_hash": "h", "state": "ready"}
                        for k, c, n in (("a", 1, 69), ("b", 1, 70), ("z", 0, 50))]
    assert cli._chunk_merged(d, 1, [50, 69, 70], [70]) == [69, 70]


def test_chief_folder_has_reference_pictures(home, tmp_path):
    """11/08 실시험 3: 총괄이 원본 그림을 보지 못하고 계획했다. 총괄이 읽는 폴더에도 참고 자료를 둔다."""
    import subprocess

    def git(cwd, *a):
        return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True).stdout.strip()
    bare, repo = tmp_path / "o.git", tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "remote", "add", "origin", str(bare))
    (repo / "a.txt").write_text("a", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=p", "-c", "user.email=p@example.invalid", "commit", "-qm", "a")
    git(repo, "push", "-q", "origin", "main")
    png = tmp_path / "orig-office.png"
    png.write_bytes(b"\x89PNG")
    d = Direction.create(home, repo, "me/repo", "방향", {"mode": "direct", "approve": "first", "pr_unit": "chunk", "parallel": 2, "models": {}}, [png], "me")
    folder = cli._chief_folder(d, home, repo)
    assert (folder / ".auto-ref" / "orig-office.png").read_bytes() == b"\x89PNG"
    assert git(folder, "status", "--porcelain") == ""
