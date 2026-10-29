"""지시문 · 코드 규칙 값은 host/prompts/ 한 곳에 둔다(10/29 강사 피드백: 지시문이 코드와 여러 파일에 흩어져 설명 · 수정이 어렵다)."""

import json
from pathlib import Path

import pytest

from agent_host import prompts
from tests.prompt_snapshot import FIXTURE, snapshot

HOST = Path(__file__).parent.parent
ROOT = HOST / "prompts"


def test_옮기기_전과_지시문_규칙_값이_글자까지_같다():
    assert snapshot() == json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path, words", [
    ("agent_host/flow.py", ("지금 할 일:", "너는 ", "사실 규칙:", "아이폰|", "어떤 기기(휴대폰")),
    ("agent_host/orchestrator.py", ("이번 턴에는 저장 도구가 없다", '("change", "status")')),
    ("agent_host/project.py", ("당신은 ", "지금 있는 곳:")),
    ("agent_host/team.py", ("당신은 ",)),
])
def test_코드에는_지시문_글과_규칙_값이_없다(path, words):
    source = (HOST / path).read_text(encoding="utf-8")
    assert [w for w in words if w in source] == []


def test_지시문은_틀의_빈칸을_채워_읽는다():
    text = prompts.text("classify/prompt", intents="- a: b")
    assert "- a: b" in text and "$intents" not in text


def test_빈칸을_채우지_않으면_바로_알린다():
    with pytest.raises(KeyError):
        prompts.text("classify/prompt")


def test_노드_지시문의_이름과_판은_파일_머리에_있다():
    meta = prompts.meta("nodes/request/prompt")
    assert meta["name"] == "요청 정리" and meta["version"] >= 5


def test_README_목록에_모든_지시문과_규칙_파일이_있다():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    files = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file() and p.name != "README.md"]
    assert files and [f for f in files if f not in readme] == []
