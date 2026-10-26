"""로컬 정리 요약(계획 2026-10-23 작업 14) — 숫자만 모아 서버로. 글 · 오류 문장 · 파일 이름 · 경로는 보내지 않는다."""

from __future__ import annotations

import json

import pytest

from agent_host.summary import build_summary, validate_summary
from tests.test_api import H
from tests.test_session import client, login

SECRET_BITS = ["주문서_최종.xlsx", r"C:\Users\jisoo", "쿠폰 금액", "token=abc", "/home/jisoo"]


def trace_rows():
    return [
        {"ts": "2026-10-26T01:00:00+00:00", "text": "쿠폰 금액이 이상해요", "node": "intake", "result": "ok", "ms": 1200,
         "tools": [{"name": "tracker.create_task", "approval": True, "ok": True}], "error": None},
        {"ts": "2026-10-26T02:00:00+00:00", "text": r"C:\Users\jisoo 정리해 줘", "node": None, "result": "denied", "ms": 800,
         "tools": [{"name": "fileflow.organize", "approval": False, "ok": False}], "error": None},
        {"ts": "2026-10-26T03:00:00+00:00", "text": "token=abc", "node": "chat", "result": "error", "ms": 30000,
         "tools": [], "error": "Connection refused: http://127.0.0.1:8210/home/jisoo"},
        {"ts": "2026-10-25T03:00:00+00:00", "text": "어제 일", "node": "chat", "result": "ok", "ms": 100, "tools": [], "error": None},
    ]


def batches():
    return [{"at": "2026-10-26T11:00:00", "moves": [{"source": r"C:\Users\jisoo\주문서_최종.xlsx", "destination": "x"}] * 3}]


def test_요약은_숫자만_담고_글_경로_오류문장은_없다():
    s = build_summary(trace_rows(), batches(), since="2026-10-26T00:00:00+00:00")
    assert s["turns"] == 3 and s["results"] == {"ok": 1, "denied": 1, "error": 1}
    assert s["nodes"] == {"intake": 1, "legacy": 1, "chat": 1}
    assert s["tools"]["tracker.create_task"] == {"calls": 1, "approved": 1, "denied": 0, "failed": 0}
    assert s["tools"]["fileflow.organize"] == {"calls": 1, "approved": 0, "denied": 1, "failed": 1}
    assert s["errors"] == {"connection": 1}
    assert s["organize"] == {"batches": 1, "files": 3}
    text = json.dumps(s, ensure_ascii=False)
    assert not any(bit in text for bit in SECRET_BITS)
    assert validate_summary(s) == s


@pytest.mark.parametrize("bad", [
    {"turns": 1, "tools": {r"C:\Users\jisoo\a.txt": {"calls": 1}}},           # 경로 모양 키
    {"turns": 1, "nodes": {"주문서_최종.xlsx": 1}},                             # 한글 파일 이름 키
    {"turns": 1, "note": "아무 글"},                                            # 모르는 칸
    {"turns": -1},                                                             # 음수
    {"turns": "3"},                                                            # 숫자가 아님
])
def test_서버는_정해진_모양만_받는다(bad):
    with pytest.raises(ValueError):
        validate_summary({**build_summary([], [], since="2026-10-26T00:00:00+00:00"), **bad})


def test_로컬_호스트는_요약을_만들고_설정으로_끈다(tmp_path, monkeypatch):
    monkeypatch.setenv("FILEFLOW_JOURNAL", str(tmp_path / "journal.jsonl"))
    c = client(tmp_path, monkeypatch)
    head = {**H, "X-Agency-Account": "jisoo"}
    on = c.get("/local-summary", headers=head, params={"since": "2026-10-26T00:00:00+00:00"}).json()
    assert on["enabled"] is True and on["summary"]["turns"] == 0
    assert c.put("/local-summary/setting", headers=head, json={"enabled": False}).json() == {"enabled": False}
    off = c.get("/local-summary", headers=head).json()
    assert off == {"enabled": False, "summary": None}                        # 끄면 만들지도 않는다


def test_서버_호스트는_로그인한_사람의_요약만_받아_한_줄씩_남긴다(tmp_path, monkeypatch):
    log = tmp_path / "local-summaries.jsonl"
    monkeypatch.setenv("AGENT_HOST_SUMMARY_LOG", str(log))
    c = client(tmp_path, monkeypatch, require_token=True)
    s = build_summary(trace_rows(), batches(), since="2026-10-26T00:00:00+00:00")
    assert c.post("/reports/local-summary", headers=H, json=s).status_code == 401
    auth = {**H, "Authorization": f"Bearer {login(c)}"}
    assert c.post("/reports/local-summary", headers=auth, json=s).status_code == 201
    assert c.post("/reports/local-summary", headers=auth, json={**s, "note": "글"}).status_code == 422
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0]["account"] == "jisoo" and rows[0]["summary"]["turns"] == 3
