"""게이트웨이 검토(10/23)에서 나온 Important 4건의 시험: 끊김 정리 · 기록 실패 격리 · 오류 칸 가림 · 파일 권한."""

import asyncio
import os
import sqlite3
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from gateway import app as gw

COMPLETION = {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}


def _rows(db):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM calls ORDER BY id")]
    con.close()
    return rows


class FakeResp:
    def __init__(self):
        self.closed = 0

    async def aclose(self):
        self.closed += 1


# ---------- 1. 스트리밍이 끊겨도 기록 한 줄 · 응답 닫기 ----------

def test_finish_before_any_chunk_writes_once_and_closes(tmp_path):
    """응답이 시작되기 전에 끊기면 relay 가 한 번도 돌지 않는다. 그래도 정리(finish)가 한 줄 남기고 닫는다."""
    rec = gw.Recorder(tmp_path / "g.db")
    resp = FakeResp()
    call = gw.StreamCall(rec, gw.CallInfo.empty(model="m"), resp, started=0.0)

    async def go():
        await call.finish()
        await call.finish()          # 응답 뒤 작업과 finally 양쪽에서 불려도 한 번만

    asyncio.run(go())
    [row] = _rows(tmp_path / "g.db")
    assert row["status"] == "끊김" and resp.closed == 1


def test_relay_to_the_end_then_finish_still_one_row(tmp_path):
    rec = gw.Recorder(tmp_path / "g.db")
    resp = FakeResp()
    call = gw.StreamCall(rec, gw.CallInfo.empty(model="m"), resp, started=0.0)

    async def upstream():
        yield b'data: {"choices": [{"delta": {"content": "a"}}]}\n\n'

    async def go():
        async for _ in call.relay(upstream()):
            pass
        await call.finish()

    asyncio.run(go())
    [row] = _rows(tmp_path / "g.db")
    assert row["status"] == "ok" and row["reply_head"] == "a" and resp.closed == 1


# ---------- 2. 기록이 실패해도 모델 호출은 성공 · WAL ----------

def test_record_failure_does_not_break_the_model_call(tmp_path, monkeypatch):
    db = tmp_path / "g.db"
    app = gw.create_app(db, "http://up", transport=httpx.MockTransport(lambda r: httpx.Response(200, json=COMPLETION)))

    def broken(self, info, ts=None):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(gw.Recorder, "write", broken)
    r = TestClient(app).post("/v1/chat/completions", json={"model": "m", "messages": []})
    assert r.status_code == 200 and r.json()["choices"][0]["message"]["content"] == "ok"


def test_db_uses_wal_so_dashboard_reads_do_not_block_writes(tmp_path):
    gw.Recorder(tmp_path / "g.db")
    con = sqlite3.connect(tmp_path / "g.db")
    assert con.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    con.close()


# ---------- 3. 오류 칸 가림 · 더 많은 꼴 ----------

@pytest.mark.parametrize("secret", ['"password": "hunter2"', "api_key=abcd1234efgh", "xapp-1-A0-123-abcdef",
                                    "AKIAIOSFODNN7EXAMPLE"])
def test_mask_catches_more_secret_shapes(secret):
    out = gw.mask(f"앞 {secret} 뒤", 500)
    assert "[가림]" in out and "hunter2" not in out and "abcd1234" not in out \
        and "xapp-1-A0" not in out and "AKIAIOSFODNN7" not in out


def test_error_text_is_masked_too(tmp_path):
    db = tmp_path / "g.db"
    echo = 'bad request: token=ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123 in "password": "hunter2"'
    app = gw.create_app(db, "http://up", transport=httpx.MockTransport(lambda r: httpx.Response(400, text=echo)))
    TestClient(app).post("/v1/chat/completions", json={"model": "m", "messages": []})
    [row] = _rows(db)
    assert row["status"] == "http_400" and "ghp_ABCDEF" not in row["error"] and "hunter2" not in row["error"]


# ---------- 4. 공용 서버에서 남이 못 읽게 ----------

@pytest.mark.skipif(sys.platform == "win32", reason="파일 권한(600)은 리눅스에서만 의미가 있다")
def test_db_file_is_private(tmp_path):
    gw.Recorder(tmp_path / "g.db")
    assert oct(os.stat(tmp_path / "g.db").st_mode & 0o777) == "0o600"


def test_compose_runs_gateway_as_team_user_without_env_file():
    from pathlib import Path

    text = (Path(__file__).resolve().parent.parent / "compose.yml").read_text(encoding="utf-8")
    gateway = text.split("\n  gateway:\n", 1)[1].split("\n\n", 1)[0]
    assert 'user: "${OCT3_UID:-1000}:${OCT3_GID:-1000}"' in gateway
    assert "env_file: []" in gateway          # 서버 .env(HF_TOKEN 등)를 게이트웨이에 넣지 않는다
