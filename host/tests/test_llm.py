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


# ---------- 모델 호출에 «누가 · 무슨 일» 헤더 (게이트웨이 기록용, 설계 2026-10-23) ----------

def test_헤더는_빈_값을_빼고_한글은_퍼센트로_바꾼다():
    from agent_host.llm import agency_headers

    h = agency_headers({"client": "local-host", "account": "지수", "role": None, "task": "", "conversation": "c-1"})
    assert h == {"X-Agency-Client": "local-host", "X-Agency-Account": "%EC%A7%80%EC%88%98", "X-Agency-Conversation": "c-1"}
    assert agency_headers(None) == {}


@pytest.mark.anyio
async def test_OpenAILLM은_meta를_헤더로_보낸다():
    from types import SimpleNamespace

    seen = {}

    async def nothing():
        return
        yield

    class Completions:
        async def create(self, **kw):
            seen.update(kw)
            return nothing()

    llm = OpenAILLM(api_key="k", model="m", base_url="http://127.0.0.1:8210/v1/")
    llm._client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    out = [x async for x in llm.stream([], [], meta={"client": "server-host", "account": "jisu", "task": "manager/dev"})]
    assert out[-1] == TurnEnd("", [])
    assert seen["extra_headers"] == {"X-Agency-Client": "server-host", "X-Agency-Account": "jisu",
                                     "X-Agency-Task": "manager%2Fdev"}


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


@pytest.mark.anyio
async def test_추론_강도를_주면_그대로_보내고_없으면_보내지_않는다():
    """gpt-5.6-luna 는 chat completions 에서 도구를 쓰려면 reasoning_effort=none 이어야 한다(10/26 400 오류). vLLM 은 이 칸을 모른다."""
    from types import SimpleNamespace

    seen = []

    async def nothing():
        return
        yield

    class Completions:
        async def create(self, **kw):
            seen.append(kw)
            return nothing()

    for effort in ("none", None):
        llm = OpenAILLM(api_key="k", model="m", reasoning_effort=effort)
        llm._client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
        [x async for x in llm.stream([], [{"type": "function", "function": {"name": "t"}}])]
    assert seen[0]["reasoning_effort"] == "none" and "reasoning_effort" not in seen[1]


@pytest.mark.anyio
async def test_meta_의_tool_choice_는_도구가_있을_때만_요청에_넣는다():
    """통역 · 진행 답변 첫 호출은 도구를 꼭 부르게 한다(10/28 서버 모델이 검색하지 않고 «찾아봤지만 없음»이라고 씀). 헤더로는 보내지 않는다."""
    from types import SimpleNamespace

    seen = []

    async def nothing():
        return
        yield

    class Completions:
        async def create(self, **kw):
            seen.append(kw)
            return nothing()

    llm = OpenAILLM(api_key="k", model="m")
    llm._client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    tools = [{"type": "function", "function": {"name": "t"}}]
    [x async for x in llm.stream([], tools, meta={"task": "node/change", "tool_choice": "required"})]
    [x async for x in llm.stream([], [], meta={"tool_choice": "required"})]
    assert seen[0]["tool_choice"] == "required" and "tool_choice" not in seen[1]
    assert all("tool" not in h.lower() for h in seen[0].get("extra_headers", {}))
