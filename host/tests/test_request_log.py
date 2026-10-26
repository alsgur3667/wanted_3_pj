"""요청 기록(계획 2026-10-23 작업 11) — 서버 호스트는 요청 하나에 한 줄(누가 · 어느 API · 시각 · 결과 · 걸린 시간)."""

from __future__ import annotations

import json

from tests.test_session import client, login


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_서버_호스트는_요청마다_한_줄을_남긴다(tmp_path, monkeypatch):
    log = tmp_path / "requests.jsonl"
    monkeypatch.delenv("AGENT_HOST_REQUEST_LOG", raising=False)
    c = client(tmp_path, monkeypatch, require_token=True)
    token = login(c)
    c.get("/conversations", headers={"X-Agent-Host": "1", "Authorization": f"Bearer {token}"})
    c.get("/conversations", headers={"X-Agent-Host": "1", "Authorization": "Bearer nope"})
    rows = lines(log)
    assert [(r["method"], r["path"], r["status"]) for r in rows] == [
        ("POST", "/login", 200), ("GET", "/conversations", 200), ("GET", "/conversations", 401)]
    assert rows[1]["account"] == "jisoo" and rows[2]["account"] is None
    assert all(isinstance(r["ms"], (int, float)) and r["ts"] for r in rows)
    assert token not in log.read_text(encoding="utf-8") and "nope" not in log.read_text(encoding="utf-8")


def test_로컬_호스트는_따로_켜지_않으면_남기지_않는다(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENT_HOST_REQUEST_LOG", raising=False)
    c = client(tmp_path, monkeypatch)
    c.get("/conversations", headers={"X-Agent-Host": "1", "X-Agency-Account": "jisoo"})
    assert not (tmp_path / "requests.jsonl").exists()


def test_기록_위치를_환경_변수로_정한다(tmp_path, monkeypatch):
    target = tmp_path / "logs" / "host-requests.jsonl"
    monkeypatch.setenv("AGENT_HOST_REQUEST_LOG", str(target))
    c = client(tmp_path, monkeypatch)
    c.get("/health")
    assert lines(target)[0]["path"] == "/health"
