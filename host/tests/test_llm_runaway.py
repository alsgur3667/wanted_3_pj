"""답이 끝없이 반복될 때 멈추기(11/02 시연: Qwen 이 «결론 · 선택지»를 14,333토큰 · 122초 반복)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from agent_host.llm import OpenAILLM, TurnEnd, models_from_env, repeating

BLOCK = "📌 결론\n현재는 원인 파악이 우선이고, 코드 변경이 반영되지 않았어요.\n✅ 선택지\n1. 다음 회의 안건으로 올리기 — 원인 파악이 더 필요해요.\n2. 이번 배포 뒤로 미루기\n"


def _chunk(text):
    return SimpleNamespace(usage=None, choices=[SimpleNamespace(delta=SimpleNamespace(content=text, tool_calls=None))])


class FakeStream:
    def __init__(self, pieces):
        self.pieces, self.closed, self.sent = list(pieces), False, 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.closed or not self.pieces:
            raise StopAsyncIteration
        self.sent += 1
        return _chunk(self.pieces.pop(0))

    async def close(self):
        self.closed = True


def _fake_openai(monkeypatch, pieces):
    import openai

    seen = {}
    stream = FakeStream(pieces)

    class Completions:
        async def create(self, **kw):
            seen.update(kw)
            return stream

    class Client:
        def __init__(self, **kw):
            self.chat = SimpleNamespace(completions=Completions())

    monkeypatch.setattr(openai, "AsyncOpenAI", Client)
    return seen, stream


def _drain(llm):
    async def go():
        return [p async for p in llm.stream([{"role": "user", "content": "왜 하루 더 걸려요?"}], [])]
    return asyncio.run(go())


def test_repeating_detects_third_copy():
    # 덩어리 200자가 세 번 나와야 한다: 97자짜리 묶음이면 다섯 바퀴쯤에서 알아본다
    assert not repeating(BLOCK * 3)
    assert repeating(BLOCK * 5)
    assert not repeating("가나다라마바사아자차카타파하" * 3)   # 짧은 글은 보지 않는다
    assert not repeating("서로 다른 문장이 이어진다. " + "".join(f"{i}번째 줄은 다른 말이다.\n" for i in range(80)))


def test_stream_stops_on_repetition_and_closes_upstream(monkeypatch):
    pieces = [BLOCK[i:i + 20] for i in range(0, len(BLOCK), 20)] * 50   # 끝없이 같은 묶음
    _, stream = _fake_openai(monkeypatch, pieces)
    parts = _drain(OpenAILLM("EMPTY", "qwen", "http://127.0.0.1:8210/v1"))
    end = parts[-1]
    assert isinstance(end, TurnEnd) and stream.closed                 # 서버 생성도 멈추게 연결을 닫는다
    assert end.text.count("📌 결론") <= 6                  # 다섯 바퀴쯤에서 알아본 직후(조각 8개마다 본다)
    assert "같은 말이 반복돼 답을 멈췄어요" in "".join(p for p in parts if isinstance(p, str))
    assert stream.sent < len(pieces) // 10


def test_normal_answer_is_untouched(monkeypatch):
    _fake_openai(monkeypatch, ["원인을 찾았고 ", "내일 고칠 예정이에요."])
    parts = _drain(OpenAILLM("EMPTY", "qwen", "http://127.0.0.1:8210/v1"))
    assert parts[-1].text == "원인을 찾았고 내일 고칠 예정이에요."


def test_max_tokens_is_sent_when_set(monkeypatch):
    seen, _ = _fake_openai(monkeypatch, ["네"])
    _drain(OpenAILLM("EMPTY", "qwen", "http://127.0.0.1:8210/v1", max_tokens=3072))
    assert seen["max_tokens"] == 3072
    seen, _ = _fake_openai(monkeypatch, ["네"])
    _drain(OpenAILLM("sk-x", "gpt-5.6-luna"))
    assert "max_tokens" not in seen


def test_server_profile_has_a_cap_by_default():
    models, _ = models_from_env({"LLM_SERVER_BASE_URL": "http://x/v1", "LLM_GPT_API_KEY": "sk-x"})
    assert models["server"].max_tokens == 3072 and models["gpt"].max_tokens is None
    models, _ = models_from_env({"LLM_SERVER_BASE_URL": "http://x/v1", "LLM_SERVER_MAX_TOKENS": "1024"})
    assert models["server"].max_tokens == 1024


def test_closing_mid_answer_closes_upstream(monkeypatch):
    """앱이 «답 멈추기»로 연결을 끊으면 호스트가 이 생성기를 닫는다. 그때 서버(vLLM) 연결도 닫아 생성을 멈춘다."""
    _, stream = _fake_openai(monkeypatch, ["앞부분 "] * 100)
    llm = OpenAILLM("EMPTY", "qwen", "http://127.0.0.1:8210/v1")

    async def go():
        gen = llm.stream([{"role": "user", "content": "안녕"}], [])
        assert await gen.__anext__() == "앞부분 "
        await gen.aclose()

    asyncio.run(go())
    assert stream.closed


def test_link_list_is_not_repetition():
    """회의 정리 답의 할 일 링크 목록(줄마다 같은 앞부분, 번호만 다름)을 되풀이로 잘못 끊었다(11/02 서버 모델 시연 8번)."""
    links = "".join(f"{n}. **할 일 {n}번: 담당과 기한은 회의록대로**\n   - **장소**: 현우의 GitHub 저장소 "
                    f"(https://github.com/pjh6954/shopping-app-demo/issues/{70 + n})\n" for n in range(1, 14))
    # 흘려 받는 동안 줄 중간(번호가 나오기 전)에도 보므로 모든 앞부분을 본다
    assert not any(repeating(links[:i]) for i in range(1, len(links) + 1))
