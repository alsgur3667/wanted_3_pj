"""잠금을 풀 때 Windows 의 «다른 프로세스가 파일을 사용 중»(WinError 32)을 견딘다(11/12).

다른 스레드가 잠금 파일을 읽는 순간 지우면 PermissionError 가 났다. 잠금이 남아(주인 프로세스는 살아 있으므로)
다른 쪽이 10초 기다린 뒤 RunLocked 로 끝나, 대기열에 넣은 항목을 잃었다(test_동시에_고쳐도_항목을_잃지_않는다 가 가끔 실패).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_host.jobs import integration
from agent_host.jobs.integration import hold_lock


def flaky(monkeypatch, name: str, target: Path, times: int) -> list[int]:
    """target 에 대한 Path.<name> 을 앞의 times 번만 WinError 32 처럼 실패시킨다"""
    original = getattr(Path, name)
    calls = [0]

    def wrapped(self, *a, **k):
        if self == target and calls[0] < times:
            calls[0] += 1
            raise PermissionError(32, "다른 프로세스가 파일을 사용 중이기 때문에 프로세스가 액세스 할 수 없습니다")
        return original(self, *a, **k)

    monkeypatch.setattr(Path, name, wrapped)
    return calls


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(integration, "RELEASE_WAITS", (0.001, 0.001, 0.001, 0.001), raising=False)


def test_풀_때_지우기가_잠깐_막혀도_다시_해서_잠금을_지운다(tmp_path, monkeypatch):
    lock = tmp_path / "q.json.lock"
    with hold_lock(lock, "바쁨"):
        calls = flaky(monkeypatch, "unlink", lock, 2)
    assert calls[0] == 2 and not lock.exists()


def test_풀_때_읽기가_잠깐_막혀도_내_잠금인지_다시_보고_지운다(tmp_path, monkeypatch):
    lock = tmp_path / "q.json.lock"
    with hold_lock(lock, "바쁨"):
        calls = flaky(monkeypatch, "read_text", lock, 2)
    assert calls[0] == 2 and not lock.exists()


def test_남의_잠금은_지우지_않는다(tmp_path):
    lock = tmp_path / "q.json.lock"
    with hold_lock(lock, "바쁨"):
        lock.write_text('{"pid": 1, "token": "남의 것"}', encoding="utf-8")
    assert lock.exists()
