"""게이트웨이(모델 호출 기록) 시험. 실제 vLLM 대신 가짜 응답(httpx.MockTransport)을 쓴다."""

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from gateway import app as gw

HEADERS = {"X-Agency-Client": "server-host", "X-Agency-Account": "jisu", "X-Agency-Role": "non_dev",
           "X-Agency-Task": "tracker.create_task", "X-Agency-Conversation": "c-42"}
COMPLETION = {"id": "x", "object": "chat.completion", "model": "m",
              "choices": [{"index": 0, "message": {"role": "assistant", "content": "안녕하세요"}, "finish_reason": "stop"}],
              "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17}}


def _rows(db):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM calls ORDER BY id")]
    con.close()
    return rows


def _client(tmp_path, handler, **kw):
    db = tmp_path / "gateway.db"
    app = gw.create_app(db, "http://upstream", transport=httpx.MockTransport(handler), **kw)
    return TestClient(app), db


def _chat(text="안녕", stream=False):
    body = {"model": "m", "messages": [{"role": "user", "content": text}]}
    if stream:
        body["stream"] = True
    return body


def test_call_is_relayed_and_recorded_with_who_and_tokens(tmp_path):
    client, db = _client(tmp_path, lambda req: httpx.Response(200, json=COMPLETION))
    r = client.post("/v1/chat/completions", json=_chat(), headers=HEADERS)
    assert r.status_code == 200 and r.json()["choices"][0]["message"]["content"] == "안녕하세요"
    [row] = _rows(db)
    assert (row["client"], row["account"], row["role"], row["task"], row["conversation"]) == \
        ("server-host", "jisu", "non_dev", "tracker.create_task", "c-42")
    assert (row["model"], row["prompt_tokens"], row["completion_tokens"], row["status"]) == ("m", 12, 5, "ok")
    assert row["total_ms"] >= 0 and row["reply_head"] == "안녕하세요"


def test_missing_headers_are_recorded_as_unknown(tmp_path):
    client, db = _client(tmp_path, lambda req: httpx.Response(200, json=COMPLETION))
    client.post("/v1/chat/completions", json=_chat())
    [row] = _rows(db)
    assert {row[k] for k in ("client", "account", "role", "task", "conversation")} == {"모름"}


def test_stream_asks_for_usage_and_records_first_token_time(tmp_path):
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        chunks = [{"choices": [{"delta": {"content": "안"}}]}, {"choices": [{"delta": {"content": "녕"}}]},
                  {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 2}}]
        text = "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})

    client, db = _client(tmp_path, handler)
    with client.stream("POST", "/v1/chat/completions", json=_chat(stream=True), headers=HEADERS) as r:
        body = "".join(r.iter_text())
    assert seen["body"]["stream_options"] == {"include_usage": True}
    assert "data: [DONE]" in body and '"안"' in body
    [row] = _rows(db)
    assert (row["prompt_tokens"], row["completion_tokens"], row["status"]) == (9, 2, "ok")
    assert row["ttft_ms"] is not None and row["reply_head"] == "안녕"


def test_stream_cut_midway_is_recorded_as_cut(tmp_path):
    """듣는 쪽이 중간에 끊어도 기록은 «끊김»으로 한 줄 남는다."""
    db = tmp_path / "gateway.db"
    rec = gw.Recorder(db)

    async def upstream():
        yield b'data: {"choices": [{"delta": {"content": "a"}}]}\n\n'
        yield b'data: {"choices": [{"delta": {"content": "b"}}]}\n\n'

    async def go():
        relay = gw.relay(upstream(), rec, gw.CallInfo.empty(model="m", prompt_head="질문"), started=0.0)
        await relay.__anext__()
        await relay.aclose()

    asyncio.run(go())
    [row] = _rows(db)
    assert row["status"] == "끊김" and row["reply_head"] == "a"


def test_upstream_down_gives_502_and_records_error(tmp_path):
    def handler(req):
        raise httpx.ConnectError("refused")

    client, db = _client(tmp_path, handler)
    r = client.post("/v1/chat/completions", json=_chat(), headers=HEADERS)
    assert r.status_code == 502 and "모델 서버" in r.json()["error"]
    [row] = _rows(db)
    assert row["status"] == "upstream_down" and "refused" in row["error"]


def test_secrets_are_masked_and_heads_are_short(tmp_path):
    client, db = _client(tmp_path, lambda req: httpx.Response(200, json=COMPLETION))
    secret = ("토큰 ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 슬랙 xoxb-123-456-abcdef "
              "키 sk-proj-abcdefghijklmnopqrstuvwx password=hunter2 ") + "가" * 900
    client.post("/v1/chat/completions", json=_chat(secret))
    [row] = _rows(db)
    head = row["prompt_head"]
    for leaked in ("ghp_ABCDEFG", "xoxb-123", "sk-proj-abc", "hunter2"):
        assert leaked not in head
    assert "[가림]" in head and len(head) <= 500


def test_body_storage_can_be_turned_off(tmp_path):
    client, db = _client(tmp_path, lambda req: httpx.Response(200, json=COMPLETION), store_body=False)
    client.post("/v1/chat/completions", json=_chat("비밀 대화"))
    [row] = _rows(db)
    assert row["prompt_head"] == "" and row["reply_head"] == "" and row["completion_tokens"] == 5


def test_rows_older_than_keep_days_are_pruned(tmp_path):
    rec = gw.Recorder(tmp_path / "gateway.db", keep_days=30)
    old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    rec.write(gw.CallInfo.empty(model="old"), ts=old)
    rec.write(gw.CallInfo.empty(model="new"))
    rec.prune()
    assert [r["model"] for r in _rows(tmp_path / "gateway.db")] == ["new"]


def test_models_and_metrics_are_relayed_without_records(tmp_path):
    def handler(req):
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "m"}]})
        return httpx.Response(200, text="vllm:num_requests_waiting 0\n")

    client, db = _client(tmp_path, handler)
    assert client.get("/v1/models").json()["data"][0]["id"] == "m"
    assert "num_requests_waiting" in client.get("/metrics").text
    assert client.get("/health").json() == {"ok": True}
    assert not db.exists() or _rows(db) == []


def test_percent_encoded_headers_are_decoded(tmp_path):
    """호스트는 한글 · / 를 퍼센트로 바꿔 보낸다(host agency_headers). 기록에는 원래 글자로."""
    client, db = _client(tmp_path, lambda req: httpx.Response(200, json=COMPLETION))
    client.post("/v1/chat/completions", json=_chat(),
                headers={"X-Agency-Account": "%EC%A7%80%EC%88%98", "X-Agency-Task": "manager%2Fdev"})
    [row] = _rows(db)
    assert (row["account"], row["task"]) == ("지수", "manager/dev")


def test_tool_call_only_stream_still_records_first_token_time(tmp_path):
    """매니저가 글 없이 도구만 부르는 응답도 «첫 응답까지 시간»을 남긴다(실제 서버 10/23: ttft 가 비었음)."""
    db = tmp_path / "gateway.db"
    rec = gw.Recorder(db)

    async def upstream():
        yield b'data: {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "t"}}]}}]}\n\n'
        yield b'data: {"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 4}}\n\n'

    async def go():
        async for _ in gw.relay(upstream(), rec, gw.CallInfo.empty(model="m"), started=0.0):
            pass

    asyncio.run(go())
    [row] = _rows(db)
    assert row["ttft_ms"] is not None and row["completion_tokens"] == 4
