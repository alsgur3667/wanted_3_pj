"""STT · 임베딩 호출 기록(#187) 시험 — 호출마다 게이트웨이 calls 표와 같은 칸의 한 줄을 만든다."""

import asyncio
import io
import wave

import httpx
import pytest

from agent_host.call_log import ServiceLog, call_log_from_env, call_meta, set_call_meta
from agent_host.embed import EmbedUnavailable, Embedder
from agent_host.transcribe import SttClient, SttUnavailable


def _wav(seconds: float, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(seconds * rate))
    return buf.getvalue()


def _log():
    rows = []
    return ServiceLog(rows.append, client="jh-pc"), rows


def test_stt_chunk_is_recorded_with_audio_seconds_and_no_text():
    log, rows = _log()
    stt = SttClient("http://stt/v1", "whisper", http=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"text": "쿠폰은 한 장만 쓰기로 했습니다"}))))
    stt.log = log
    token = set_call_meta({"account": "hyunwoo", "role": "dev", "conversation": "c-9"})
    try:
        assert stt.transcribe_chunk(_wav(12.5)) == "쿠폰은 한 장만 쓰기로 했습니다"
    finally:
        call_meta.reset(token)
    [row] = rows
    assert row["path"] == "audio/transcriptions" and row["model"] == "whisper" and row["task"] == "stt"
    assert (row["account"], row["role"], row["conversation"], row["client"]) == ("hyunwoo", "dev", "c-9", "jh-pc")
    assert row["audio_sec"] == 12.5 and row["status"] == "ok" and isinstance(row["total_ms"], int)
    assert row["prompt_head"] == "" and row["reply_head"] == ""   # 녹음 · 받아쓴 글은 남기지 않는다
    assert row["prompt_tokens"] is None and len(row["uid"]) == 32 and row["ts"].endswith("+00:00")


def test_stt_failure_is_recorded_and_still_raises():
    log, rows = _log()
    stt = SttClient("http://stt/v1", "whisper", http=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(503))))
    stt.log = log
    with pytest.raises(SttUnavailable):
        stt.transcribe_chunk(_wav(3))
    assert rows[0]["status"] == "error" and rows[0]["error"]


def test_stt_prompt_retry_is_one_record():
    log, rows = _log()
    answers = iter([httpx.Response(422), httpx.Response(200, json={"text": "네"})])
    stt = SttClient("http://stt/v1", "whisper", http=httpx.Client(transport=httpx.MockTransport(lambda r: next(answers))))
    stt.log = log
    stt.transcribe_chunk(_wav(2), prompt="지수 님이 참석한 회의입니다.")
    assert len(rows) == 1 and rows[0]["status"] == "ok"


def test_missing_meta_is_unknown():
    log, rows = _log()
    stt = SttClient("http://stt/v1", "whisper", http=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"text": ""}))))
    stt.log = log
    stt.transcribe_chunk(b"not a wav")
    assert rows[0]["account"] == "모름" and rows[0]["audio_sec"] is None


def test_record_failure_does_not_break_stt():
    def broken(row):
        raise OSError("disk full")
    stt = SttClient("http://stt/v1", "whisper", http=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"text": "네"}))))
    stt.log = ServiceLog(broken, client="jh-pc")
    assert stt.transcribe_chunk(_wav(1)) == "네"


def _embed_answer(r):
    return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 0.0]}, {"index": 1, "embedding": [0.0, 1.0]}],
                                     "usage": {"prompt_tokens": 17, "total_tokens": 17}})


def test_embed_call_is_recorded_with_tokens_and_query_head():
    log, rows = _log()
    e = Embedder("http://embed/v1", "bge", http=httpx.Client(transport=httpx.MockTransport(_embed_answer)))
    e.log = log
    e.embed(["쿠폰 쓰면 금액이 이상해요", "결제 쿠폰 버그"])
    [row] = rows
    assert row["path"] == "embeddings" and row["model"] == "bge" and row["task"] == "embed"
    assert row["prompt_tokens"] == 17 and row["prompt_head"] == "쿠폰 쓰면 금액이 이상해요"
    assert row["status"] == "ok"


def test_cached_embed_makes_no_record():
    log, rows = _log()
    e = Embedder("http://embed/v1", "bge", http=httpx.Client(transport=httpx.MockTransport(_embed_answer)))
    e.log = log
    e.embed(["a", "b"])
    e.embed(["a", "b"])
    assert len(rows) == 1


def test_embed_failure_is_recorded_and_still_raises():
    log, rows = _log()
    e = Embedder("http://embed/v1", "bge", http=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    e.log = log
    with pytest.raises(EmbedUnavailable):
        e.embed(["a"])
    assert rows[0]["status"] == "error" and rows[0]["path"] == "embeddings"


def test_meta_reaches_worker_thread():
    """받아쓰기는 asyncio.to_thread 로 돈다. 턴에서 정한 «누가»가 그 스레드까지 간다."""
    log, rows = _log()

    async def turn():
        set_call_meta({"account": "jisoo", "role": "non_dev", "conversation": "c-1"})
        await asyncio.to_thread(log.record, "embeddings", "bge", "embed", 0.0)

    asyncio.run(turn())
    assert rows[0]["account"] == "jisoo"


def test_sender_exists_even_when_llm_goes_through_gateway(tmp_path):
    inner = type("M", (), {"model": "qwen", "base_url": "http://127.0.0.1:8210/v1"})()
    llm, sender = call_log_from_env({"CALL_LOG_URL": "http://127.0.0.1:8210"}, inner, tmp_path / "host.db")
    assert llm is inner                       # 게이트웨이가 기록하므로 감싸지 않는다(두 번 남지 않게)
    assert sender is not None and sender.outbox == tmp_path / "call-outbox.jsonl"   # STT · 임베딩 기록은 보낸다


def test_create_app_hands_call_log_to_stt_and_embedder(tmp_path, monkeypatch):
    from pathlib import Path

    from agent_host import api
    from agent_host.llm import FakeLLM

    seen = {}
    real_ws, real_orch = api.Workspace, api.Orchestrator

    def ws_spy(*a, **kw):
        seen["ws"] = real_ws(*a, **kw)
        return seen["ws"]

    def orch_spy(*a, **kw):
        seen["orch"] = real_orch(*a, **kw)
        return seen["orch"]

    monkeypatch.setattr(api, "Workspace", ws_spy)
    monkeypatch.setattr(api, "Orchestrator", orch_spy)
    monkeypatch.setenv("EMBED_BASE_URL", "http://127.0.0.1:8220/v1")
    monkeypatch.setenv("STT_BASE_URL", "http://127.0.0.1:8230/v1")
    log, _ = _log()
    api.create_app(Path(__file__).resolve().parent.parent, FakeLLM([]), tmp_path / "a.db", tracker_env={},
                   require_token=False, call_log=log)
    assert seen["ws"].embedder.log is log and seen["orch"].stt.log is log


def test_submit_from_worker_thread_is_sent_without_waiting_5_minutes(tmp_path):
    """받아쓰기 · 임베딩은 작업 스레드에서 기록한다. 이벤트 루프로 넘겨 바로 보낸다(리뷰 #190)."""
    import json as _json

    from agent_host.call_log import CallLogSender

    sent = []

    def handler(request):
        rows = _json.loads(request.content)
        sent.extend(rows)
        return httpx.Response(200, json={"uids": [r["uid"] for r in rows]})

    sender = CallLogSender("http://gw", tmp_path / "call-outbox.jsonl",
                           http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    async def main():
        loop_task = asyncio.create_task(sender.run_forever(every=3600))
        await asyncio.sleep(0.05)
        await asyncio.to_thread(sender.submit, {"uid": "w1", "ts": "2099-01-01T00:00:00+00:00"})
        for _ in range(100):
            if sent:
                break
            await asyncio.sleep(0.02)
        loop_task.cancel()

    asyncio.run(main())
    assert [r["uid"] for r in sent] == ["w1"]


def test_seconds_never_raises():
    from agent_host.transcribe import _seconds

    assert _seconds("not bytes") is None


def test_openai_base_url_still_wrapped_when_not_gateway(tmp_path):
    """서버 호스트는 OPENAI_BASE_URL=https://api.openai.com/v1 로 GPT 를 부른다. 게이트웨이가 아니므로 호스트가 남긴다."""
    from agent_host.call_log import RecordingLLM

    inner = type("M", (), {"model": "gpt-5.6-luna", "base_url": "https://api.openai.com/v1"})()
    llm, sender = call_log_from_env({"CALL_LOG_URL": "http://gateway:8000"}, inner, tmp_path / "host.db")
    assert isinstance(llm, RecordingLLM) and sender is not None


def test_gateway_base_url_is_not_wrapped_even_with_v1(tmp_path):
    inner = type("M", (), {"model": "qwen", "base_url": "http://gateway:8000/v1"})()
    llm, _ = call_log_from_env({"CALL_LOG_URL": "http://gateway:8000"}, inner, tmp_path / "host.db")
    assert llm is inner
