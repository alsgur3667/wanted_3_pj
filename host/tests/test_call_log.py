"""상용 API 호출 기록(설계 docs/superpowers/specs/2026-10-29-direct-call-log-design.md) 시험."""

import asyncio
import time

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
    assert rows[0]["reply_head"] == "[도구 호출] tracker__search_tasks({})"   # #188: 도구만 부른 호출도 무엇을 불렀는지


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


# ── CallLogSender: 보내기 · 대기 파일 · 다시 보내기 ──
import json  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

import httpx  # noqa: E402

from agent_host.call_log import CallLogSender  # noqa: E402


def _rec(uid, days_ago=0):
    ts = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    return {"uid": uid, "ts": ts, "model": "gpt-5.6-luna"}


class _Server:
    """게이트웨이 /log 흉내. mode: ok · down · reject · partial(첫 uid 만 받음) · slow."""

    def __init__(self, mode="ok"):
        self.mode, self.got, self.requests = mode, [], 0

    async def __call__(self, request: httpx.Request):
        self.requests += 1
        if self.mode == "down":
            raise httpx.ConnectError("꺼짐", request=request)
        if self.mode == "slow":
            await asyncio.sleep(2)
        rows = json.loads(request.content)
        if self.mode == "reject":
            return httpx.Response(422, json={"error": "형식"})
        keep = rows[:1] if self.mode == "partial" else rows
        new = [r for r in keep if r["uid"] not in {g["uid"] for g in self.got}]
        self.got += new
        return httpx.Response(200, json={"added": len(new), "skipped": len(keep) - len(new), "uids": [r["uid"] for r in keep]})


def _sender(tmp_path, server, **kw):
    http = httpx.AsyncClient(transport=httpx.MockTransport(server))
    return CallLogSender("http://gw", tmp_path / "call-outbox.jsonl", http=http, **kw)


def _outbox(tmp_path):
    p = tmp_path / "call-outbox.jsonl"
    return [json.loads(x)["uid"] for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def _write_outbox(tmp_path, lines):
    (tmp_path / "call-outbox.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_flush_sends_and_removes_accepted(tmp_path):
    server = _Server()
    _write_outbox(tmp_path, [json.dumps(_rec("a")), json.dumps(_rec("b"))])
    assert asyncio.run(_sender(tmp_path, server).flush()) == 2
    assert [g["uid"] for g in server.got] == ["a", "b"] and _outbox(tmp_path) == []


def test_server_down_keeps_outbox(tmp_path):
    _write_outbox(tmp_path, [json.dumps(_rec("a"))])
    assert asyncio.run(_sender(tmp_path, _Server("down")).flush()) == 0
    assert _outbox(tmp_path) == ["a"]


def test_only_returned_uids_are_removed(tmp_path):
    _write_outbox(tmp_path, [json.dumps(_rec("a")), json.dumps(_rec("b"))])
    asyncio.run(_sender(tmp_path, _Server("partial")).flush())
    assert _outbox(tmp_path) == ["b"]


def test_4xx_drops_batch(tmp_path):
    _write_outbox(tmp_path, [json.dumps(_rec("a"))])
    asyncio.run(_sender(tmp_path, _Server("reject")).flush())
    assert _outbox(tmp_path) == []


def test_old_rows_are_dropped(tmp_path):
    server = _Server()
    _write_outbox(tmp_path, [json.dumps(_rec("old", days_ago=31)), json.dumps(_rec("new"))])
    asyncio.run(_sender(tmp_path, server).flush())
    assert [g["uid"] for g in server.got] == ["new"] and _outbox(tmp_path) == []


def test_broken_line_is_dropped(tmp_path):
    server = _Server()
    _write_outbox(tmp_path, ['{"uid": "a", "ts"', json.dumps(_rec("b"))])
    asyncio.run(_sender(tmp_path, server).flush())
    assert [g["uid"] for g in server.got] == ["b"] and _outbox(tmp_path) == []


def test_batches_of_500(tmp_path):
    server = _Server()
    _write_outbox(tmp_path, [json.dumps(_rec(f"u{i}")) for i in range(1001)])
    asyncio.run(_sender(tmp_path, server).flush())
    assert server.requests == 3 and len(server.got) == 1001 and _outbox(tmp_path) == []


def test_concurrent_flush_keeps_every_record(tmp_path):
    server = _Server()

    async def go():
        s = _sender(tmp_path, server)
        for i in range(20):
            s.submit(_rec(f"u{i}"))
        await asyncio.gather(s.flush(), s.flush(), *s.pending())
        await s.flush()

    asyncio.run(go())
    assert sorted(g["uid"] for g in server.got) == sorted(f"u{i}" for i in range(20))
    assert len(server.got) == 20 and _outbox(tmp_path) == []


def test_send_does_not_block_stream(tmp_path):
    async def go():
        s = _sender(tmp_path, _Server("slow"), timeout=5)
        started = asyncio.get_running_loop().time()
        s.submit(_rec("a"))
        took = asyncio.get_running_loop().time() - started
        await asyncio.gather(*s.pending())
        return took

    assert asyncio.run(go()) < 0.5
    assert _outbox(tmp_path) == []


def test_submit_outside_event_loop_only_writes_outbox(tmp_path):
    s = _sender(tmp_path, _Server())
    s.submit(_rec("a"))   # 돌고 있는 루프가 없으면 파일에만 쌓고, 다음 flush 가 보낸다
    assert _outbox(tmp_path) == ["a"]


def test_naive_timestamp_does_not_stop_flush(tmp_path):
    server = _Server()
    _write_outbox(tmp_path, [json.dumps({"uid": "a", "ts": datetime.now().isoformat()}), json.dumps(_rec("b"))])
    asyncio.run(_sender(tmp_path, server).flush())
    assert sorted(g["uid"] for g in server.got) == ["a", "b"]


# ── 호스트에 연결: CALL_LOG_URL ──
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from agent_host.call_log import call_log_from_env, start_background  # noqa: E402


class _Model:
    def __init__(self, base_url=None):
        self.model, self.base_url = "gpt-5.6-luna", base_url


def test_wraps_only_when_direct_and_url_set(tmp_path):
    llm, sender = call_log_from_env({"CALL_LOG_URL": "http://127.0.0.1:8210", "AGENT_HOST_CLIENT": "jh-pc"},
                                    _Model(), tmp_path / "host.db")
    assert isinstance(llm, RecordingLLM) and llm.model == "gpt-5.6-luna"
    assert sender.url == "http://127.0.0.1:8210" and sender.outbox == tmp_path / "call-outbox.jsonl"
    assert llm._client == "jh-pc"


def test_gateway_route_is_not_wrapped(tmp_path):
    inner = _Model("http://127.0.0.1:8210/v1")
    llm, sender = call_log_from_env({"CALL_LOG_URL": "http://127.0.0.1:8210"}, inner, tmp_path / "host.db")
    assert llm is inner and sender is not None   # STT · 임베딩 기록은 보낸다(#187)


def test_no_url_is_not_wrapped(tmp_path):
    inner = _Model()
    llm, sender = call_log_from_env({}, inner, tmp_path / "host.db")
    assert llm is inner and sender is None


def test_start_background_flushes_on_startup(tmp_path):
    server = _Server()
    _write_outbox(tmp_path, [json.dumps(_rec("a"))])
    sender = _sender(tmp_path, server)
    app = FastAPI()
    start_background(app, sender, every=3600)
    with TestClient(app):
        for _ in range(50):
            if server.got:
                break
            time.sleep(0.05)
    assert [g["uid"] for g in server.got] == ["a"]


# ── 리뷰 지적(10/29): 404 · 잘린 줄 ──
class _Status(_Server):
    def __init__(self, code):
        super().__init__()
        self.code = code

    async def __call__(self, request):
        self.requests += 1
        return httpx.Response(self.code, text="없음")


def test_404_keeps_outbox(tmp_path):   # 게이트웨이를 다시 배포하기 전 · 주소 잘못: 지우지 않는다
    _write_outbox(tmp_path, [json.dumps(_rec("a"))])
    for code in (404, 401, 429):
        asyncio.run(_sender(tmp_path, _Status(code)).flush())
    assert _outbox(tmp_path) == ["a"]


def test_v1_suffix_is_removed(tmp_path):
    _, sender = call_log_from_env({"CALL_LOG_URL": "http://127.0.0.1:8210/v1/"}, _Model(), tmp_path / "host.db")
    assert sender.url == "http://127.0.0.1:8210"


def test_partial_last_line_does_not_eat_next_record(tmp_path):   # 쓰다가 꺼져 줄 끝 \n 이 없다
    server = _Server()
    (tmp_path / "call-outbox.jsonl").write_text('{"uid": "a", "ts": "2026', encoding="utf-8")
    s = _sender(tmp_path, server)
    s.submit(_rec("b"))
    asyncio.run(s.flush())
    assert [g["uid"] for g in server.got] == ["b"]


def test_cut_korean_byte_does_not_stop_flush(tmp_path):   # 한글 글자 중간에서 잘린 줄
    server = _Server()
    good = json.dumps(_rec("b"), ensure_ascii=False).encode()
    cut = json.dumps({"uid": "a", "prompt_head": "쿠폰"}, ensure_ascii=False).encode()[:-4]
    (tmp_path / "call-outbox.jsonl").write_bytes(cut + b"\n" + good + b"\n")
    asyncio.run(_sender(tmp_path, server).flush())
    assert [g["uid"] for g in server.got] == ["b"] and _outbox(tmp_path) == []
