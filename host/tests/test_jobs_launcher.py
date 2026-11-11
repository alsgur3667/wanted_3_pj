"""호스트가 실행기를 고정 사본으로 분리해 띄운다(11/08 설계 «실행기 프로세스»)."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time

import pytest

from agent_host.jobs import launcher
from agent_host.jobs.direction import Direction


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def src(tmp_path):
    root = tmp_path / "src"
    (root / "host" / "agent_host").mkdir(parents=True)
    (root / "host" / "agent_host" / "__init__.py").write_text("", encoding="utf-8")
    (root / "host" / "agent_host" / "x.py").write_text("V = 1\n", encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "p")
    git(root, "config", "user.email", "p@example.invalid")
    git(root, "add", ".")
    git(root, "commit", "-qm", "a")
    return root


def make(tmp_path):
    return Direction.create(tmp_path / "jobs", tmp_path / "repo", "me/repo", "방향", {"mode": "direct", "approve": "first", "pr_unit": "chunk", "parallel": 2,
                                                                                    "models": {}}, [], "me")


def test_snapshot_extracts_commit(src, tmp_path):
    path, commit = launcher.runner_snapshot(src / "host", tmp_path / "runner")
    assert commit == git(src, "rev-parse", "HEAD")
    assert path == tmp_path / "runner" / commit / "host"
    assert (path / "agent_host" / "x.py").read_text(encoding="utf-8") == "V = 1\n"


def test_snapshot_reuses_existing(src, tmp_path, monkeypatch):
    launcher.runner_snapshot(src / "host", tmp_path / "runner")
    monkeypatch.setattr(launcher, "_extract", lambda *a: (_ for _ in ()).throw(AssertionError("다시 풀었다")))
    path, _ = launcher.runner_snapshot(src / "host", tmp_path / "runner")
    assert path.exists()


def test_snapshot_dirty_falls_back(src, tmp_path):
    (src / "host" / "agent_host" / "x.py").write_text("V = 2\n", encoding="utf-8")
    path, commit = launcher.runner_snapshot(src / "host", tmp_path / "runner")
    assert path == src / "host" and commit == "dirty"


def test_launch_detached_flags_and_records_pid(src, tmp_path, monkeypatch):
    d = make(tmp_path)
    seen = {}

    class P:
        pid = 4242

    def popen(cmd, **kw):
        seen.update(cmd=cmd, **kw)
        return P()
    monkeypatch.setattr(launcher, "_popen", popen)
    pid = launcher.launch(d, sys.executable, tmp_path / "runner", src / "host")
    assert pid == 4242
    assert seen["cmd"][-3:] == ["agent_host.jobs", "direction", d.id][-3:] and seen["cmd"][1:3] == ["-m", "agent_host.jobs"]
    if sys.platform == "win32":
        # 11/11: DETACHED_PROCESS 는 CREATE_NO_WINDOW 를 무시하게 만든다. venv python 이 띄운 진짜 파이썬에 새 콘솔 창이 열렸다(사용자 확인 · 실험 3회).
        # 숨긴 콘솔 하나를 따로 주고(CREATE_NO_WINDOW), 새 프로세스 묶음으로 띄운다
        assert seen["creationflags"] & launcher.CREATE_NO_WINDOW and seen["creationflags"] & launcher.CREATE_NEW_PROCESS_GROUP
        assert not seen["creationflags"] & launcher.DETACHED_PROCESS
    info = launcher.read_launch(d)
    assert info["pid"] == 4242 and info["runner_commit"] == git(src, "rev-parse", "HEAD")
    assert seen["env"]["AGENT_JOBS_DIR"] == str(tmp_path / "jobs")


def test_launch_does_not_write_direction_json(src, tmp_path, monkeypatch):
    d = make(tmp_path)
    before = (d.dir / "direction.json").read_bytes()
    monkeypatch.setattr(launcher, "_popen", lambda cmd, **kw: type("P", (), {"pid": 7})())
    launcher.launch(d, sys.executable, tmp_path / "runner", src / "host")
    assert (d.dir / "direction.json").read_bytes() == before


def test_launch_dirty_marks_launch_info(src, tmp_path, monkeypatch):
    d = make(tmp_path)
    (src / "host" / "agent_host" / "x.py").write_text("V = 3\n", encoding="utf-8")
    monkeypatch.setattr(launcher, "_popen", lambda cmd, **kw: type("P", (), {"pid": 1})())
    launcher.launch(d, sys.executable, tmp_path / "runner", src / "host")
    assert launcher.read_launch(d)["dirty"] is True


def test_alive_states(tmp_path):
    from agent_host.jobs.records import _process_started
    d = make(tmp_path)
    assert launcher.alive(d) == "dead"
    d.data.update(pid=os.getpid(), pid_started=_process_started(os.getpid()), beat_at=time.time())
    assert launcher.alive(d) == "running"
    d.data["beat_at"] = time.time() - 120
    assert launcher.alive(d) == "silent"


def test_alive_rejects_reused_pid(tmp_path):
    d = make(tmp_path)
    d.data.update(pid=os.getpid(), pid_started=12345, beat_at=time.time())
    assert launcher.alive(d) == "dead"


def test_alive_grace_after_launch(tmp_path):
    from agent_host.jobs.records import _process_started
    d = make(tmp_path)
    launcher._write_launch(d, {"pid": os.getpid(), "pid_started": _process_started(os.getpid()), "launched_at": time.time()})
    assert launcher.alive(d) == "running"


def test_kill_skips_reused_pid(tmp_path, monkeypatch):
    d = make(tmp_path)
    d.data.update(pid=os.getpid(), pid_started=12345)
    calls = []
    monkeypatch.setattr(launcher.subprocess, "run", lambda *a, **k: calls.append(a))
    launcher.kill(d)
    assert calls == []


def test_snapshot_concurrent_extract(src, tmp_path):
    import threading
    out, errors = [], []

    def go():
        try:
            out.append(launcher.runner_snapshot(src / "host", tmp_path / "runner"))
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    threads = [threading.Thread(target=go) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and len({str(p) for p, _ in out}) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 프로세스 분리")
def test_launched_runner_survives_parent(tmp_path):
    marker = tmp_path / "child.pid"
    child = f"import os, time; open(r'{marker}', 'w').write(str(os.getpid())); time.sleep(20)"
    parent = textwrap.dedent(f"""
        import sys
        sys.path.insert(0, r'{os.getcwd()}')
        from agent_host.jobs.launcher import spawn_detached
        spawn_detached([sys.executable, '-c', {child!r}], r'{tmp_path}', dict(__import__('os').environ), r'{tmp_path / 'log.txt'}')
    """)
    subprocess.run([sys.executable, "-c", parent], check=True, timeout=60)
    for _ in range(100):
        if marker.exists() and marker.read_text():
            break
        time.sleep(0.1)
    pid = int(marker.read_text())
    from agent_host.jobs.records import _pid_alive
    try:
        assert _pid_alive(pid)
    finally:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 프로세스 트리")
def test_launched_runner_survives_parent_tree_kill(tmp_path):
    """11/08 실제 시험: 앱이 사라지면 호스트는 taskkill /T 로 자기 트리를 끝낸다(parent_watch.end_this_process). 실행기는 살아 있어야 한다."""
    marker = tmp_path / "child.pid"
    child = f"import os, time; open(r'{marker}', 'w').write(str(os.getpid())); time.sleep(30)"
    parent = textwrap.dedent(f"""
        import os, subprocess, sys, time
        sys.path.insert(0, r'{os.getcwd()}')
        from agent_host.jobs.launcher import spawn_detached
        spawn_detached([sys.executable, '-c', {child!r}], r'{tmp_path}', dict(os.environ), r'{tmp_path / 'log.txt'}')
        for _ in range(100):
            if os.path.exists(r'{marker}') and open(r'{marker}').read():
                break
            time.sleep(0.1)
        subprocess.run(['taskkill', '/PID', str(os.getpid()), '/T', '/F'], capture_output=True)
        time.sleep(5)
    """)
    subprocess.run([sys.executable, "-c", parent], timeout=60)
    pid = int(marker.read_text())
    time.sleep(0.5)
    from agent_host.jobs.records import _pid_alive
    try:
        assert _pid_alive(pid)
    finally:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
