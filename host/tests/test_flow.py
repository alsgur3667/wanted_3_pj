"""핵심 흐름: 의도 분류 · 빠진 정보 판단 · 노드 정의. 가짜 LLM으로 서버 없이 돈다."""

from __future__ import annotations

import pytest

from agent_host.flow import (FIELDS, INTENTS, NODES, QUESTIONS, Route, allowed, already_asked, ask_missing,
                             check_missing, classify, parse_missing, parse_route)
from agent_host.llm import FakeLLM, LLMError, TurnEnd

pytestmark = pytest.mark.anyio


# ---------- 의도 분류 ----------

def test_의도는_정확히_일곱_가지():
    assert set(INTENTS) == {"request", "status", "change", "report", "files", "chat", "unclear"}


def test_정상_JSON():
    assert parse_route('{"intent": "request", "reason": "금액 오류"}') == Route("request", "금액 오류")


def test_코드블록과_앞뒤_설명도_읽는다():
    assert parse_route('답:\n```json\n{"intent":"status","reason":"x"}\n```\n끝').intent == "status"


def test_형식_오류는_unclear():
    assert parse_route("모르겠어요").intent == "unclear"
    assert parse_route('{"intent": ').intent == "unclear"


def test_표에_없는_이름은_unclear():
    assert parse_route('{"intent":"bug","reason":"r"}').intent == "unclear"


async def test_분류는_도구_없이_한_번_부르고_말한_사람을_알려_준다():
    llm = FakeLLM([TurnEnd('{"intent":"change","reason":"결정 변경"}', [])])
    route = await classify(llm, "쿠폰 여러 장 같이 쓰게 해 주세요", "지수(비개발자 · 기획)")
    assert route == Route("change", "결정 변경")
    messages, tools = llm.calls[0]
    assert tools == []
    assert "change" in messages[0]["content"] and "request" in messages[0]["content"]
    assert "지수(비개발자 · 기획)" in messages[1]["content"] and "쿠폰 여러 장" in messages[1]["content"]


async def test_분류_중_모델_오류는_그대로_올린다():
    class Broken:
        async def stream(self, messages, tools, meta=None):
            raise LLMError("꺼짐", retryable=True)
            yield  # pragma: no cover

    with pytest.raises(LLMError):
        await classify(Broken(), "안녕", "지수")


# ---------- 빠진 정보 ----------

def test_빠진_정보는_다섯_칸():
    assert set(FIELDS) == set(QUESTIONS) == {"device", "steps", "expected", "screen", "when"}


def test_있는_칸만_빼고_빠진_칸():
    assert parse_missing('{"kind":"bug","present":["screen","expected"]}') == ("bug", ["device", "steps", "when"])


def test_기능_요청은_재현과_빈도를_묻지_않는다():
    assert parse_missing('{"kind":"feature","present":[]}') == ("feature", ["device", "expected", "screen"])
    assert parse_missing('{"kind":"design","present":["screen"]}') == ("design", ["device", "expected"])


def test_형식이_깨지면_묻지_않고_진행한다():
    assert parse_missing("??") == ("bug", [])
    assert parse_missing('{"kind":"bug","present":"x"}') == ("bug", [])


async def test_빠진_정보_판단은_도구_없이_한_번():
    llm = FakeLLM([TurnEnd('{"kind":"bug","present":["screen"]}', [])])
    kind, missing = await check_missing(llm, "결제 페이지에서 쿠폰 쓰면 금액이 이상해요")
    assert kind == "bug" and missing == ["device", "steps", "expected", "when"]
    assert llm.calls[0][1] == []


def test_되묻기_문장은_빠진_칸만_묻는다():
    s = ask_missing(["device", "when"])
    assert QUESTIONS["device"] in s and QUESTIONS["when"] in s and QUESTIONS["steps"] not in s


def test_이미_물었는지():
    assert already_asked([{"role": "user"}, {"role": "route", "intent": "request", "asked": ["device"]}])
    assert not already_asked([{"role": "route", "intent": "request", "asked": []}, {"role": "assistant"}])


# ---------- 노드 ----------

def test_의도마다_노드가_있다():
    assert set(NODES) == set(INTENTS)


def test_노드가_허용한_도구만():
    assert allowed(NODES["files"], "fileflow__index_files")
    assert allowed(NODES["request"], "tracker__create_task")
    assert not allowed(NODES["change"], "tracker__create_task")
    assert not allowed(NODES["status"], "tracker__send_progress_report")
    assert not allowed(NODES["chat"], "tracker__list_tasks")


def test_모든_노드는_근거_없는_일정을_쓰지_않게_한다():
    assert all("조회되지 않은" in node.prompt for node in NODES.values())


def test_되묻기_노드는_원하는_일을_묻는다():
    assert "무엇" in NODES["unclear"].prompt
