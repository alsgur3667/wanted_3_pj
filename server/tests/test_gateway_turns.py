"""게이트웨이 #188 — 질문 칸은 보낸 메시지의 마지막 것, 도구만 부른 답도 남기기, 경로 기록(POST /turns) 받기."""

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

from gateway import app as gw

TOOL_TURN = [
    {"role": "system", "content": "지시문"},
    {"role": "user", "content": "쿠폰 버그 언제 고쳐져요?"},
    {"role": "assistant", "content": None, "tool_calls": [
        {"id": "t1", "type": "function", "function": {"name": "tracker__list_issues", "arguments": '{"q": "쿠폰"}'}}]},
    {"role": "tool", "tool_call_id": "t1", "content": "#127 쿠폰 금액 버그 · 열림"},
]


def _client(tmp_path, handler=lambda r: httpx.Response(200)):
    db = tmp_path / "gateway.db"
    return TestClient(gw.create_app(db, "http://upstream", transport=httpx.MockTransport(handler))), db


def _rows(db, table="calls"):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(f"SELECT * FROM {table} ORDER BY id")]
    con.close()
    return rows


# ---------- 질문 · 답 칸 ----------

def test_prompt_head_is_tool_result_after_tool_call(tmp_path):
    reply = {"choices": [{"message": {"role": "assistant", "content": "다음 주예요"}}], "usage": {}}
    c, db = _client(tmp_path, lambda r: httpx.Response(200, json=reply))
    c.post("/v1/chat/completions", json={"model": "m", "messages": TOOL_TURN})
    assert _rows(db)[0]["prompt_head"] == "[도구 결과 tracker__list_issues] #127 쿠폰 금액 버그 · 열림"


def test_prompt_head_user_last_is_unchanged():
    assert gw._prompt_text({"messages": TOOL_TURN[:2]}) == "쿠폰 버그 언제 고쳐져요?"


def test_non_stream_tool_only_reply_is_named(tmp_path):
    reply = {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
        {"id": "t2", "type": "function", "function": {"name": "tracker__get_report", "arguments": '{"n": 127}'}}]}}],
        "usage": {}}
    c, db = _client(tmp_path, lambda r: httpx.Response(200, json=reply))
    c.post("/v1/chat/completions", json={"model": "m", "messages": TOOL_TURN[:2]})
    assert _rows(db)[0]["reply_head"] == '[도구 호출] tracker__get_report({"n": 127})'


def test_stream_tool_only_reply_is_named(tmp_path):
    db = tmp_path / "gateway.db"
    rec = gw.Recorder(db)

    async def upstream():
        yield b'data: {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "t3", "function": {"name": "tracker__list_issues", "arguments": ""}}]}}]}\n\n'
        yield b'data: {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{\\"q\\": "}}]}}]}\n\n'
        yield b'data: {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "\\"\xec\xbf\xa0\xed\x8f\xb0\\"}"}}]}}]}\n\n'
        yield b'data: [DONE]\n\n'

    async def go():
        async for _ in gw.relay(upstream(), rec, gw.CallInfo.empty(model="m"), started=0.0):
            pass

    asyncio.run(go())
    assert _rows(db)[0]["reply_head"] == '[도구 호출] tracker__list_issues({"q": "쿠폰"})'


# ---------- 경로 기록 POST /turns ----------

def _turn(uid, **kw):
    return {"uid": uid, "ts": datetime.now(timezone.utc).isoformat(), "client": "jh-pc", "conversation": "c-1",
            "account": "jisoo", "role": "non_dev", "title": "기획", "text": "쿠폰 버그 언제 고쳐져요?",
            "flow": "nodes", "intent": "status", "confidence": 0.9, "missing": [], "node": "status",
            "prompt_version": "v3", "llm_calls": 2, "result": "ok", "error": None, "ms": 2100,
            "tools": [{"name": "tracker.list_issues", "approval": None, "ok": True, "args_head": '{"q": "쿠폰"}',
                       "result_head": "#127 열림"}], **kw}


def test_turns_are_stored_once_per_uid(tmp_path):
    c, db = _client(tmp_path)
    r = c.post("/turns", json=[_turn("u1"), _turn("u2")])
    assert r.status_code == 200 and sorted(r.json()["uids"]) == ["u1", "u2"] and r.json()["added"] == 2
    again = c.post("/turns", json=[_turn("u1")])
    assert again.json()["added"] == 0 and again.json()["skipped"] == 1
    rows = _rows(db, "turns")
    assert [x["uid"] for x in rows] == ["u1", "u2"]
    assert rows[0]["client"] == "jh-pc" and rows[0]["llm_calls"] == 2 and rows[0]["intent"] == "status"
    assert json.loads(rows[0]["tools"])[0]["result_head"] == "#127 열림"


def test_turn_text_and_tools_are_masked(tmp_path):
    c, db = _client(tmp_path)
    c.post("/turns", json=[_turn("u1", text="토큰은 ghp_abcdefghijklmnop12 이에요",
                                 tools=[{"name": "x", "args_head": '{"password": "hunter2"}', "result_head": ""}])])
    row = _rows(db, "turns")[0]
    assert "ghp_" not in row["text"] and "hunter2" not in row["tools"]


def test_turns_need_uid_and_ts(tmp_path):
    c, _ = _client(tmp_path)
    assert c.post("/turns", json=[{"ts": "2026-11-02T00:00:00+00:00"}]).status_code == 422
    assert c.post("/turns", json={"uid": "x"}).status_code == 422
    assert c.post("/turns", json=[_turn(str(i)) for i in range(501)]).status_code == 413


def test_old_turns_are_pruned(tmp_path):
    db = tmp_path / "gateway.db"
    rec = gw.Recorder(db, keep_days=30)
    old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    rec.write_turns([_turn("old", ts=old), _turn("new")])
    rec.prune()
    assert [x["uid"] for x in _rows(db, "turns")] == ["new"]
