"""상용 API 호출 기록(설계 docs/superpowers/specs/2026-10-29-direct-call-log-design.md) 시험."""

import asyncio

import pytest

from agent_host.call_log import RecordingLLM
from agent_host.llm import FakeLLM, LLMError, ToolCall, TurnEnd

META = {"client": "local-host", "account": "jisoo", "role": "non_dev", "task": "flow/classify", "conversation": "c-1"}
MESSAGES = [{"role": "system", "content": "지시문"}, {"role": "user", "content": "쿠폰 버그 언제 고쳐져요?"}]


async def _drain(llm, messages=MESSAGES, tools=(), meta=META):
    return [p async for p in llm.stream(messages, list(tools), meta=meta)]


def _wrap(inner):
    rows = []
    inner.model = "gpt-5.6-luna"
    return RecordingLLM(inner, rows.append, client="local-host"), rows


def test_stream_parts_pass_through_unchanged():
    plain = asyncio.run(_drain(FakeLLM([TurnEnd("안녕하세요", [], {"prompt_tokens": 9, "completion_tokens": 3})])))
    wrapped, _ = _wrap(FakeLLM([TurnEnd("안녕하세요", [], {"prompt_tokens": 9, "completion_tokens": 3})]))
    assert asyncio.run(_drain(wrapped)) == plain


def test_row_has_meta_tokens_and_heads():
    wrapped, rows = _wrap(FakeLLM([TurnEnd("다음 주 화요일이에요", [], {"prompt_tokens": 900, "completion_tokens": 40})]))
    asyncio.run(_drain(wrapped))
    [row] = rows
    assert {k: row[k] for k in META} == META
    assert row["model"] == "gpt-5.6-luna" and row["path"] == "chat/completions" and row["status"] == "ok"
    assert (row["prompt_tokens"], row["completion_tokens"]) == (900, 40)
    assert row["prompt_head"] == "쿠폰 버그 언제 고쳐져요?" and row["reply_head"] == "다음 주 화요일이에요"
    assert len(row["uid"]) == 32 and row["ts"].endswith("+00:00")
    assert isinstance(row["ttft_ms"], int) and isinstance(row["total_ms"], int)


def test_missing_meta_is_unknown_and_image_is_marked():
    wrapped, rows = _wrap(FakeLLM([TurnEnd("네", [], None)]))
    msgs = [{"role": "user", "content": [{"type": "text", "text": "이거 봐 주세요"}, {"type": "image_url", "image_url": {}}]}]
    asyncio.run(_drain(wrapped, messages=msgs, meta=None))
    assert rows[0]["account"] == "모름" and rows[0]["client"] == "local-host"
    assert rows[0]["prompt_head"] == "이거 봐 주세요 [이미지]"
    assert rows[0]["prompt_tokens"] is None


def test_tool_only_reply_records_ttft():
    wrapped, rows = _wrap(FakeLLM([TurnEnd("", [ToolCall("c1", "tracker__search_tasks", "{}")], None)]))
    asyncio.run(_drain(wrapped))
    assert isinstance(rows[0]["ttft_ms"], int)
    assert rows[0]["reply_head"] == ""


class _Failing:
    model = "gpt-5.6-luna"

    async def stream(self, messages, tools, meta=None):
        yield "앞부분"
        raise LLMError("OpenAI에 연결할 수 없다", retryable=True)


def test_failed_call_is_recorded_and_reraised():
    rows = []
    wrapped = RecordingLLM(_Failing(), rows.append, client="local-host")
    with pytest.raises(LLMError):
        asyncio.run(_drain(wrapped))
    assert rows[0]["status"] == "error" and "연결할 수 없다" in rows[0]["error"]
    assert rows[0]["reply_head"] == "앞부분"


def test_sink_failure_does_not_break_stream():
    def broken(_row):
        raise OSError("디스크가 가득 참")

    inner = FakeLLM([TurnEnd("안녕", [], None)])
    inner.model = "m"
    parts = asyncio.run(_drain(RecordingLLM(inner, broken, client="x")))
    assert parts[-1].text == "안녕"


def test_other_attributes_come_from_wrapped_llm():
    inner = FakeLLM([])
    inner.model = "gpt-5.6-luna"
    inner.base_url = None
    wrapped = RecordingLLM(inner, lambda r: None, client="x")
    assert wrapped.model == "gpt-5.6-luna" and wrapped.base_url is None
