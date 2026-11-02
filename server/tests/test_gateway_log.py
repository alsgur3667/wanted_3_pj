"""게이트웨이 POST /log 시험 — 호스트가 OpenAI 로 바로 부른 호출 기록을 uid 로 한 번만 넣는다(설계 2026-10-29-direct-call-log)."""

import sqlite3

import httpx
from fastapi.testclient import TestClient

from gateway import app as gw


def _client(tmp_path):
    db = tmp_path / "gateway.db"
    app = gw.create_app(db, "http://upstream", transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    return TestClient(app), db


def _rows(db):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM calls ORDER BY id")]
    con.close()
    return rows


def _row(uid, **kw):
    return {"uid": uid, "ts": "2026-10-29T10:00:00+00:00", "client": "local-host", "account": "jisoo", "role": "non_dev",
            "task": "flow/classify", "conversation": "c-1", "path": "chat/completions", "model": "gpt-5.6-luna",
            "prompt_tokens": 900, "completion_tokens": 40, "ttft_ms": 300, "total_ms": 600, "status": "ok",
            "error": "", "prompt_head": "쿠폰 버그 언제 고쳐져요?", "reply_head": "", **kw}


def test_log_inserts_rows(tmp_path):
    c, db = _client(tmp_path)
    r = c.post("/log", json=[_row("a1"), _row("a2")])
    assert r.status_code == 200
    assert r.json()["added"] == 2 and r.json()["skipped"] == 0
    assert sorted(r.json()["uids"]) == ["a1", "a2"]
    rows = _rows(db)
    assert [x["uid"] for x in rows] == ["a1", "a2"]
    assert rows[0]["model"] == "gpt-5.6-luna" and rows[0]["prompt_tokens"] == 900


def test_same_uid_twice_is_skipped(tmp_path):
    c, db = _client(tmp_path)
    c.post("/log", json=[_row("a1")])
    r = c.post("/log", json=[_row("a1"), _row("a2")])
    assert r.json()["added"] == 1 and r.json()["skipped"] == 1
    assert sorted(r.json()["uids"]) == ["a1", "a2"]   # 이미 있던 것도 «받았다»로 돌려준다 — 호스트가 대기 파일에서 지운다
    assert [x["uid"] for x in _rows(db)] == ["a1", "a2"]


def test_log_masks_secret_in_prompt_head(tmp_path):
    c, db = _client(tmp_path)
    c.post("/log", json=[_row("a1", prompt_head="키는 sk-abcdefghijklmnopqrstuvwxyz 입니다")])
    assert "sk-abcdef" not in _rows(db)[0]["prompt_head"]
    assert "[가림]" in _rows(db)[0]["prompt_head"]


def test_old_db_without_uid_gets_column(tmp_path):
    db = tmp_path / "gateway.db"
    con = sqlite3.connect(db)
    con.executescript("""CREATE TABLE calls (
      id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, client TEXT, account TEXT, role TEXT, task TEXT,
      conversation TEXT, path TEXT, model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER, ttft_ms INTEGER,
      total_ms INTEGER, status TEXT, error TEXT, prompt_head TEXT, reply_head TEXT);
      INSERT INTO calls (ts, model) VALUES ('2026-10-28T00:00:00+00:00', 'qwen');""")
    con.commit()
    con.close()
    app = gw.create_app(db, "http://upstream", transport=httpx.MockTransport(lambda r: httpx.Response(200)), keep_days=9999)
    TestClient(app).post("/log", json=[_row("a1")])
    rows = _rows(db)
    assert [(x["model"], x["uid"]) for x in rows] == [("qwen", None), ("gpt-5.6-luna", "a1")]


def test_too_many_rows_is_413(tmp_path):
    c, db = _client(tmp_path)
    r = c.post("/log", json=[_row(f"u{i}") for i in range(501)])
    assert r.status_code == 413
    assert _rows(db) == []


def test_row_without_uid_is_422(tmp_path):
    c, db = _client(tmp_path)
    bad = _row("a1")
    del bad["uid"]
    r = c.post("/log", json=[bad])
    assert r.status_code == 422
    assert _rows(db) == []


def test_stt_row_keeps_audio_seconds(tmp_path):   # #187: STT 호출은 토큰 대신 오디오 길이
    c, db = _client(tmp_path)
    c.post("/log", json=[_row("s1", path="audio/transcriptions", model="whisper", task="stt", prompt_tokens=None,
                              completion_tokens=None, prompt_head="", audio_sec=29.5)])
    [row] = _rows(db)
    assert row["path"] == "audio/transcriptions" and row["audio_sec"] == 29.5


def test_old_db_gets_audio_sec_column(tmp_path):
    db = tmp_path / "gateway.db"
    con = sqlite3.connect(db)
    con.executescript("""CREATE TABLE calls (
      id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, client TEXT, account TEXT, role TEXT, task TEXT,
      conversation TEXT, path TEXT, model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER, ttft_ms INTEGER,
      total_ms INTEGER, status TEXT, error TEXT, prompt_head TEXT, reply_head TEXT, uid TEXT);""")
    con.commit()
    con.close()
    app = gw.create_app(db, "http://upstream", transport=httpx.MockTransport(lambda r: httpx.Response(200)), keep_days=9999)
    TestClient(app).post("/log", json=[_row("a1", audio_sec=3.0)])
    assert _rows(db)[0]["audio_sec"] == 3.0
