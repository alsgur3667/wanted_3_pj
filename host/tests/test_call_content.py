"""호출 기록에 보낸 내용 · 도구 값과 결과 남기기 + 경로 기록을 서버로 올리기(#188)."""

from __future__ import annotations

import asyncio
import json

import pytest

from agent_host.approvals import ApprovalBroker
from agent_host.call_log import CallLogSender, RecordingLLM, call_log_from_env, prompt_text, reply_text, turn_log_from_env
from agent_host.llm import FakeLLM, ToolCall, TurnEnd
from agent_host.masking import mask
from agent_host.orchestrator import Orchestrator
from agent_host.registry import Registry
from agent_host.store import Store
from agent_host.trace import TraceLog
from tests.test_orchestrator import CFG, DEMO, PRESETS, call, collect

TOOL_TURN = [
    {"role": "system", "content": "지시문"},
    {"role": "user", "content": "쿠폰 버그 언제 고쳐져요?"},
    {"role": "assistant", "content": None, "tool_calls": [
        {"id": "t1", "type": "function", "function": {"name": "tracker__list_issues", "arguments": '{"q": "쿠폰"}'}}]},
    {"role": "tool", "tool_call_id": "t1", "content": "#127 쿠폰 금액 버그 · 열림"},
]


# ---------- 질문 · 답 칸 ----------

def test_prompt_is_last_message_and_tool_result_is_named():
    assert prompt_text(TOOL_TURN) == "[도구 결과 tracker__list_issues] #127 쿠폰 금액 버그 · 열림"


def test_prompt_is_still_user_text_when_user_is_last():
    assert prompt_text(TOOL_TURN[:2]) == "쿠폰 버그 언제 고쳐져요?"


def test_tool_result_without_matching_call_has_plain_label():
    assert prompt_text([{"role": "tool", "tool_call_id": "zz", "content": "결과"}]) == "[도구 결과] 결과"


def test_reply_text_for_tool_only_answer():
    assert reply_text("", [ToolCall("t1", "tracker__list_issues", '{"q": "쿠폰"}')]) == \
        '[도구 호출] tracker__list_issues({"q": "쿠폰"})'
    assert reply_text("다음 주 화요일이에요", [ToolCall("t1", "x", "{}")]) == "다음 주 화요일이에요"


def test_recording_llm_uses_both_rules():
    rows = []
    inner = FakeLLM([TurnEnd("", [ToolCall("t2", "tracker__get_report", '{"n": 127}')], None)])
    inner.model = "gpt-5.6-luna"
    wrapped = RecordingLLM(inner, rows.append, client="jh-pc")

    async def drain():
        return [p async for p in wrapped.stream(TOOL_TURN, [], meta={})]

    asyncio.run(drain())
    assert rows[0]["prompt_head"].startswith("[도구 결과 tracker__list_issues]")
    assert rows[0]["reply_head"] == '[도구 호출] tracker__get_report({"n": 127})'


def test_mask_hides_secret_shapes():
    text = 'token=ghp_abcdefghijklmnop1234 · "password": "hunter2" · sk-abcdefghijklmnopqrstu'
    out = mask(text, 500)
    assert "ghp_" not in out and "hunter2" not in out and "sk-abc" not in out and out.count("[가림]") == 3


# ---------- 경로 기록: 도구 값 · 결과 ----------

@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "host.db")
    s.add_account("jisoo", "지수", "non_dev", "기획")
    return s


def _lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.anyio
async def test_trace_keeps_tool_args_and_result_heads(store, tmp_path):
    conv = store.create_conversation("general")["id"]
    log = TraceLog(tmp_path / "trace.jsonl")
    orch = Orchestrator(Registry(agents={"demo": DEMO, "cfg": CFG}), PRESETS, store,
                        FakeLLM([TurnEnd("", [call("demo__echo", '{"x": "api_key=abcd1234secret"}')]), TurnEnd("끝", [])]),
                        ApprovalBroker(), tracer=log)
    await collect(orch.run_turn(conv, "해줘", "general", author="jisoo"))
    [t] = _lines(tmp_path / "trace.jsonl")
    [tool] = t["tools"]
    assert tool["name"] == "demo.echo" and tool["ok"] is True
    assert "abcd1234secret" not in tool["args_head"] and "[가림]" in tool["args_head"]
    assert tool["result_head"].startswith("echo ")


# ---------- 경로 기록 서버로 올리기 ----------

def test_trace_log_hands_each_turn_to_sink_with_uid_and_client(tmp_path):
    sent = []
    log = TraceLog(tmp_path / "trace.jsonl", sink=sent.append, client="jh-pc")
    log.write({"ts": "2026-11-02T01:00:00+00:00", "conversation": "c-1", "text": "쿠폰 버그 token=ghp_abcdefghijklmnop12"})
    [row] = sent
    assert len(row["uid"]) == 32 and row["client"] == "jh-pc" and row["conversation"] == "c-1"
    assert "ghp_" not in row["text"]
    assert _lines(tmp_path / "trace.jsonl")[0]["conversation"] == "c-1"   # 로컬 사본도 그대로 남는다


def test_sink_failure_does_not_break_trace(tmp_path):
    def broken(row):
        raise OSError("disk full")
    log = TraceLog(tmp_path / "trace.jsonl", sink=broken, client="jh-pc")
    log.safe_write({"ts": "2026-11-02T01:00:00+00:00", "conversation": "c-1"})
    assert _lines(tmp_path / "trace.jsonl")[0]["conversation"] == "c-1"


def test_turn_sender_posts_to_turns(tmp_path):
    import httpx

    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(200, json={"uids": [r["uid"] for r in json.loads(request.content)]})

    sender = CallLogSender("http://gw", tmp_path / "turn-outbox.jsonl",
                           http=httpx.AsyncClient(transport=httpx.MockTransport(handler)), endpoint="/turns")
    sender.submit({"uid": "u1", "ts": "2099-01-01T00:00:00+00:00"})
    asyncio.run(sender.flush())
    assert seen == ["/turns"] and (tmp_path / "turn-outbox.jsonl").read_text(encoding="utf-8") == ""


def test_turn_log_from_env(tmp_path):
    assert turn_log_from_env({}, tmp_path / "host.db") is None
    s = turn_log_from_env({"CALL_LOG_URL": "http://127.0.0.1:8210/v1"}, tmp_path / "host.db")
    assert s.url == "http://127.0.0.1:8210" and s.endpoint == "/turns" and s.outbox == tmp_path / "turn-outbox.jsonl"
    llm, calls = call_log_from_env({"CALL_LOG_URL": "http://127.0.0.1:8210"}, FakeLLM([]), tmp_path / "host.db")
    assert calls.endpoint == "/log"


def test_create_app_wires_turn_sink(tmp_path, monkeypatch):
    from pathlib import Path

    from agent_host import api

    seen = {}
    real = api.TraceLog

    def spy(*a, **kw):
        seen["log"] = real(*a, **kw)
        return seen["log"]

    monkeypatch.setattr(api, "TraceLog", spy)
    monkeypatch.delenv("AGENT_HOST_TRACE", raising=False)
    sink = [].append
    api.create_app(Path(__file__).resolve().parent.parent, FakeLLM([]), tmp_path / "a.db", tracker_env={},
                   require_token=False, turn_sink=sink)
    assert seen["log"].sink is sink
