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


@pytest.fixture(autouse=True)
def 작업_기록_폴더를_격리한다(tmp_path_factory, monkeypatch):
    """자동화 작업 기록(jobs_home)을 임시 폴더로 돌린다. 11/11 최종 검토: 실제 기록 폴더에 대기 항목이 있으면
    create_app 을 만드는 시험이 실제 대기열 실행기(Claude · GitHub 를 실제로 부름)를 띄울 수 있었다.
    시험이 따로 정하면(monkeypatch.setenv) 그 값이 이긴다."""
    monkeypatch.setenv("AGENT_JOBS_DIR", str(tmp_path_factory.mktemp("jobs")))


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def 홈이_기억한_GitHub_상태를_비운다():
    """홈 «내가 할 일» 은 PR · 저장소별 GitHub 상태를 10분 기억한다(모듈 전역). 앞 시험이 기억한 가짜 상태가
    뒤 시험 파일로 넘어가지 않게 시험마다 비운다(11/13)."""
    from agent_host import automation_home

    automation_home.PR_CACHE.clear()
    automation_home.GH_CACHE.clear()
    yield
