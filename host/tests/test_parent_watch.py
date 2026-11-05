"""앱이 띄운 호스트: 앱이 사라지면 끝나고, 기록은 파일로 남긴다."""

from __future__ import annotations

import os
import subprocess
import sys
import threading

from agent_host.parent_watch import parent_alive, parent_pid_from_env, redirect_output, watch_parent


def test_부모가_사라지면_한_번_부른다():
    gone = threading.Event()
    calls = []

    def on_gone():
        calls.append(1)
        gone.set()

    answers = iter([True, True, False])
    thread = watch_parent(123, on_gone, alive=lambda pid: next(answers), every=0.01)
    assert gone.wait(2)
    thread.join(2)
    assert calls == [1] and not thread.is_alive()


def test_부모가_살아_있으면_부르지_않는다():
    calls = []
    watch_parent(123, lambda: calls.append(1), alive=lambda pid: True, every=0.01)
    threading.Event().wait(0.1)
    assert calls == []


def test_실제_프로세스로_살아_있는지_본다():
    assert parent_alive(os.getpid()) is True
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    assert parent_alive(child.pid) is False


def test_부모_번호는_환경_변수에서_읽고_잘못되면_None이다():
    assert parent_pid_from_env({"AGENT_HOST_PARENT_PID": "42"}) == 42
    assert parent_pid_from_env({}) is None
    assert parent_pid_from_env({"AGENT_HOST_PARENT_PID": "abc"}) is None
    assert parent_pid_from_env({"AGENT_HOST_PARENT_PID": "0"}) is None


def test_기록을_파일로_보내고_이전_파일을_옮긴다(tmp_path, monkeypatch):
    path = tmp_path / "logs" / "host.log"
    path.parent.mkdir()
    path.write_text("이전", encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)     # pythonw 에는 표준 출력이 없다
    handle = redirect_output(path)
    print("새 기록")
    print("오류", file=sys.stderr)
    handle.flush()
    assert path.with_name("host.log.1").read_text(encoding="utf-8") == "이전"
    text = path.read_text(encoding="utf-8")
    assert "새 기록" in text and "오류" in text
    handle.close()
