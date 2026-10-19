"""테스트 공통 설정."""

import pytest


@pytest.fixture(autouse=True)
def 기록_파일을_격리한다(tmp_path_factory, monkeypatch):
    r"""테스트가 **진짜 사용자 기록 파일에 쓰지 않게** 한다.

    `journal.py`의 기본 위치는 `%LOCALAPPDATA%\FileFlow\journal.jsonl`이다.
    테스트가 거기에 쓰면 사용자가 "되돌리기"를 눌렀을 때 테스트가 만든 임시 폴더를
    되돌리려 든다. 실제로 한 번 그렇게 됐고(기록 11줄), 그래서 이 뒷정리를 넣었다.
    """
    from fileflow.journal import JOURNAL_ENV

    path = tmp_path_factory.mktemp("journal") / "journal.jsonl"
    monkeypatch.setenv(JOURNAL_ENV, str(path))
    yield path


@pytest.fixture
def anyio_backend():
    return "asyncio"
