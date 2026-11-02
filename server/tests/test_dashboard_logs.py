"""대시보드 #189 — 호출 종류(LLM · STT · 임베딩) · 대화 하나 보기 · 받아쓰기 사용량 · 요청 기록."""

import json
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

from dashboard import app as dash
from dashboard import sources as src
from gateway import app as gw


def _call(ts, path, **kw):
    return {"uid": f"{ts}-{path}", "ts": ts, "client": "jh-pc", "account": "jisoo", "role": "non_dev",
            "task": "manager/non_dev", "conversation": "c-1", "path": path, "model": "m", "prompt_tokens": None,
            "completion_tokens": None, "ttft_ms": None, "total_ms": 100, "status": "ok", "error": "",
            "prompt_head": "", "reply_head": "", **kw}


@pytest.fixture
def logs(tmp_path):
    rec = gw.Recorder(tmp_path / "gateway.db")       # 실제 게이트웨이 표 모양 그대로
    rec.write_many([
        _call("2026-11-02T01:00:01+00:00", "chat/completions", prompt_tokens=900, completion_tokens=40, ttft_ms=300,
              total_ms=800, prompt_head="쿠폰 버그 언제 고쳐져요?", reply_head="[도구 호출] tracker__list_issues({})"),
        _call("2026-11-02T01:00:02+00:00", "chat/completions", prompt_tokens=1100, completion_tokens=60, ttft_ms=200,
              total_ms=900, prompt_head="[도구 결과 tracker__list_issues] #127"),
        _call("2026-11-02T01:00:01.500000+00:00", "embeddings", task="embed", prompt_tokens=17, total_ms=30),
        _call("2026-11-02T02:00:00+00:00", "audio/transcriptions", task="stt", audio_sec=30.0, total_ms=4000,
              conversation="c-2"),
        _call("2026-11-02T02:00:05+00:00", "audio/transcriptions", task="stt", audio_sec=12.5, total_ms=2000,
              conversation="c-2", status="error", error="503"),
        _call("2026-11-01T03:00:00+00:00", "audio/transcriptions", task="stt", audio_sec=20.0, total_ms=3000,
              conversation="c-3"),
    ])
    rec.write_turns([
        {"uid": "t1", "ts": "2026-11-02T01:00:00+00:00", "client": "jh-pc", "conversation": "c-1", "account": "jisoo",
         "role": "non_dev", "title": "기획", "text": "쿠폰 버그 언제 고쳐져요?", "flow": "nodes", "intent": "status",
         "confidence": 0.9, "missing": [], "node": "status", "prompt_version": "v3", "llm_calls": 2, "result": "ok",
         "error": None, "ms": 2500,
         "tools": [{"name": "tracker.list_issues", "approval": None, "ok": True, "args_head": '{"q": "쿠폰"}',
                    "result_head": "#127 열림"}]},
        {"uid": "t2", "ts": "2026-11-02T02:00:00+00:00", "client": "server-host", "conversation": "c-2",
         "account": "hyunwoo", "role": "dev", "title": "개발", "text": "회의 정리해 줘", "flow": "nodes",
         "intent": "meeting", "confidence": 1.0, "missing": [], "node": "meeting", "prompt_version": None,
         "llm_calls": 1, "result": "error", "error": "받아쓰기에 실패했어요", "ms": 9000, "tools": []},
    ])
    (tmp_path / "host-requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [
        {"ts": "2026-11-02T01:00:00+00:00", "account": "jisoo", "method": "GET", "path": "/conversations", "status": 200, "ms": 12.0},
        {"ts": "2026-11-02T01:00:03+00:00", "account": None, "method": "GET", "path": "/conversations", "status": 401, "ms": 2.0},
        {"ts": "2026-11-02T01:00:04+00:00", "account": "jisoo", "method": "POST", "path": "/chat", "status": 500, "ms": 30.0},
    ]) + "{깨진 줄\n", encoding="utf-8")
    return tmp_path


def _client(logs):
    return TestClient(dash.create_app(logs, "http://gw", transport=httpx.MockTransport(lambda r: httpx.Response(503))))


# ---------- 종류 ----------

def test_kind_of_path():
    assert [src.kind_of(p) for p in ("chat/completions", "audio/transcriptions", "embeddings", None)] == \
        ["llm", "stt", "embed", "llm"]


def test_tokens_group_by_kind_and_filter(logs):
    by_kind = {r["key"]: (r["calls"], r["prompt"]) for r in src.token_usage(logs / "gateway.db", "kind")}
    assert by_kind == {"llm": (2, 2000), "embed": (1, 17), "stt": (3, 0)}
    [llm] = src.token_usage(logs / "gateway.db", "all", kind="llm")
    assert llm["calls"] == 2 and llm["total"] == 2100


def test_latency_counts_llm_only(logs):
    lat = src.latency(logs / "gateway.db")          # 리뷰 #190: STT · 임베딩이 LLM 응답 시간 · 오류율에 섞이지 않게
    assert lat["count"] == 2 and lat["errors"] == 0 and lat["p95_total_ms"] == 900


def test_calls_filter_by_kind_and_conversation(logs):
    db = logs / "gateway.db"
    assert {r["path"] for r in src.calls(db, kind="stt")} == {"audio/transcriptions"}
    assert all(r["kind"] == "stt" for r in src.calls(db, kind="stt"))
    assert {r["conversation"] for r in src.calls(db, conversation="c-2")} == {"c-2"}


# ---------- 대화 하나 보기 ----------

def test_conversation_groups_calls_under_their_turn(logs):
    d = src.conversation(logs / "gateway.db", "c-1")
    [turn] = d["turns"]
    assert turn["intent"] == "status" and turn["tools"][0]["result_head"] == "#127 열림"
    assert [c["path"] for c in turn["calls"]] == ["chat/completions", "embeddings", "chat/completions"]   # 시각 순
    assert d["other_calls"] == []


def test_recent_turns_list(logs):
    rows = src.turns(logs / "gateway.db", limit=10)
    assert [r["uid"] for r in rows] == ["t2", "t1"]
    assert rows[0]["client"] == "server-host" and rows[1]["tools"][0]["name"] == "tracker.list_issues"
    assert [r["uid"] for r in src.turns(logs / "gateway.db", result="error")] == ["t2"]


def test_conversation_without_turns_still_shows_calls(logs):
    d = src.conversation(logs / "gateway.db", "c-3")
    assert d["turns"] == [] and len(d["other_calls"]) == 1


# ---------- 받아쓰기 사용량 ----------

def test_stt_usage_per_kst_day(logs):
    rows = src.stt_usage(logs / "gateway.db")
    assert rows == [
        {"day": "2026-11-01", "chunks": 1, "audio_sec": 20.0, "failed": 0, "avg_ms": 3000},
        {"day": "2026-11-02", "chunks": 2, "audio_sec": 42.5, "failed": 1, "avg_ms": 3000},
    ]


# ---------- 요청 기록 ----------

def test_requests_newest_first_and_errors_only(logs):
    rows = src.read_requests(logs)
    assert [r["status"] for r in rows] == [500, 401, 200]
    assert [r["status"] for r in src.read_requests(logs, errors=True)] == [500, 401]
    assert src.read_requests(logs / "없음") == []


# ---------- API ----------

def test_api_routes(logs):
    c = _client(logs)
    assert c.get("/api/tokens?group=kind").status_code == 200
    assert {r["kind"] for r in c.get("/api/calls?kind=embed").json()} == {"embed"}
    assert c.get("/api/conversations/c-1").json()["turns"][0]["uid"] == "t1"
    assert [r["uid"] for r in c.get("/api/turns?limit=1").json()] == ["t2"]
    assert c.get("/api/stt-usage").json()[-1]["chunks"] == 2
    assert [r["status"] for r in c.get("/api/requests?errors=1").json()] == [500, 401]
    ov = c.get("/api/overview").json()
    assert ov["tokens"]["calls"] == 2 and ov["latency"]["count"] == 2   # 개요 수치는 LLM 만


def test_top_calls_skip_stt(logs):   # STT 는 토큰이 없어 «토큰을 많이 쓴 요청»에 0 으로 섞이지 않게
    assert all(r["task"] != "stt" for r in src.top_calls(logs / "gateway.db", 10))
