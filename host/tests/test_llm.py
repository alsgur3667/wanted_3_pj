"""LLM 어댑터."""

from __future__ import annotations

import pytest

from agent_host.llm import FakeLLM, LLMError, OpenAILLM, ToolCall, TurnEnd


@pytest.mark.anyio
async def test_FakeLLM은_글자를_흘리고_TurnEnd로_끝난다():
    llm = FakeLLM([TurnEnd("안녕하세요", [])])
    out = [x async for x in llm.stream([], [])]
    assert "".join(o for o in out if isinstance(o, str)) == "안녕하세요"
    assert out[-1] == TurnEnd("안녕하세요", [])
    assert len(out) > 2


@pytest.mark.anyio
async def test_FakeLLM은_받은_입력을_기록하고_대본을_차례로_쓴다():
    call = ToolCall("c1", "a__t", "{}")
    llm = FakeLLM([TurnEnd("", [call]), TurnEnd("끝", [])])
    first = [x async for x in llm.stream([{"role": "user", "content": "1"}], [{"x": 1}])]
    second = [x async for x in llm.stream([], [])]
    assert first[-1].tool_calls == [call] and second[-1].text == "끝"
    assert llm.calls[0] == ([{"role": "user", "content": "1"}], [{"x": 1}])


@pytest.mark.anyio
async def test_키가_없으면_재시도_불가_오류():
    with pytest.raises(LLMError) as e:
        [x async for x in OpenAILLM(api_key=None, model="m").stream([], [])]
    assert e.value.retryable is False
    assert "OPENAI_API_KEY" in str(e.value)


@pytest.mark.anyio
async def test_모델이_없어도_재시도_불가_오류():
    with pytest.raises(LLMError) as e:
        [x async for x in OpenAILLM(api_key="sk-x", model="").stream([], [])]
    assert e.value.retryable is False


def test_연결_대상_이름은_실제로_붙는_곳을_말한다():
    assert OpenAILLM("k", "m", "http://127.0.0.1:8210/v1").label == "모델 서버(127.0.0.1:8210)"
    assert OpenAILLM("k", "m", None).label == "OpenAI"


@pytest.mark.anyio
async def test_모델_서버에_못_붙으면_OpenAI가_아니라_서버를_말한다():
    llm = OpenAILLM(api_key="local", model="m", base_url="http://127.0.0.1:9/v1")  # 아무도 듣지 않는 포트
    with pytest.raises(LLMError) as e:
        [x async for x in llm.stream([{"role": "user", "content": "안녕"}], [])]
    assert e.value.retryable is True
    assert "모델 서버(127.0.0.1:9)에 연결할 수 없다" in str(e.value) and "SSH 터널" in str(e.value)
    assert "OpenAI" not in str(e.value)
