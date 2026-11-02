"""대시보드 API 시험 — 기록 폴더 · 게이트웨이를 가짜로 두고 화면이 받는 JSON 을 본다."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from dashboard import app as dash
from tests.test_dashboard_sources import RESULT, SCHEMA


@pytest.fixture
def logs(tmp_path):
    con = sqlite3.connect(tmp_path / "gateway.db")
    con.execute(SCHEMA)
    con.execute("INSERT INTO calls (ts, account, role, task, model, prompt_tokens, completion_tokens, ttft_ms, total_ms,"
                " status) VALUES ('2026-10-26T05:00:00+00:00','jisoo','non_dev','node/intake','m',100,20,50,400,'ok')")
    con.commit()
    con.close()
    # 감시 기록은 «최근 N시간»으로 읽으므로 지금 시각으로 쓴다(고정 날짜면 이틀 뒤부터 시험이 깨진다)
    now = datetime.now(timezone(timedelta(hours=9)))
    rec = {"ts": now.isoformat(timespec="seconds"), "gpus": [{"i": 1, "used": 12000, "free": 12000, "total": 24000,
           "util": 30, "power_w": 120.5, "temp_c": 55}], "procs": [], "ram": {"total_mib": 64000, "avail_mib": 50000},
           "oct3": {"oct3-llm": "running"}}
    (tmp_path / f"gpu-{now:%Y-%m}.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
    return tmp_path


def client(logs, gateway=None):
    def handler(req):
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "m", "max_model_len": 16384}]})
        return httpx.Response(200, text='vllm:num_requests_waiting{m="x"} 1.0\nvllm:num_requests_running{m="x"} 2.0\n')

    transport = httpx.MockTransport(gateway or handler)
    return TestClient(dash.create_app(logs, "http://gateway", transport=transport))


def test_첫_화면은_HTML(logs):
    r = client(logs).get("/")
    assert r.status_code == 200 and "운영 대시보드" in r.text


def test_개요는_오늘_호출_토큰_지연_GPU를_한_번에_모델은_따로(logs):
    c = client(logs)
    d = c.get("/api/overview").json()
    assert d["tokens"]["total"] == 120 and d["latency"]["count"] == 1
    assert d["gpu"][0]["power_w"] == 120.5 and d["runs"] == [] and "models" not in d
    m = c.get("/api/models").json()
    assert m["models"][0]["id"] == "m" and m["queue"] == {"waiting": 1.0, "running": 2.0, "kv_cache": None}


def test_모델_서버가_꺼져도_개요는_기다리지_않는다(logs):
    """모델 서버가 꺼져 있으면 개요가 연결 시간 초과까지 늦게 떴다(10/26 화면 확인). 개요는 모델을 부르지 않는다."""
    calls = []

    def down(req):
        calls.append(req.url.path)
        raise httpx.ConnectError("refused")

    c = client(logs, down)
    assert c.get("/api/overview").json()["tokens"]["total"] == 120 and calls == []
    m = c.get("/api/models").json()
    assert m["models"] == [] and m["error"]


def test_토큰_묶음과_호출_목록(logs):
    c = client(logs)
    assert c.get("/api/tokens", params={"group": "role"}).json()[0]["key"] == "non_dev"
    assert c.get("/api/tokens", params={"group": "nope"}).status_code == 400
    assert c.get("/api/calls", params={"account": "jisoo"}).json()[0]["task"] == "node/intake"


def test_시나리오_결과를_올리고_본다(logs):
    c = client(logs)
    r = c.post("/api/runs", json=RESULT)
    assert r.status_code == 201
    name = r.json()["file"]
    assert c.get("/api/runs").json()[0]["label"] == "api-mini"
    assert c.get(f"/api/runs/{name}").json()["scores"][0]["id"] == "A"
    assert c.post("/api/runs", json={"meta": {}}).status_code == 400
    assert c.get("/api/runs/..%2F..%2Fsecret.json").status_code in (400, 404)


def test_너무_큰_결과는_거절(logs):
    big = {**RESULT, "scores": [{"id": "x" * 1000, "passed": True}] * 6000}
    assert client(logs).post("/api/runs", json=big).status_code == 413


def test_시스템_기록(logs):
    d = client(logs).get("/api/system").json()
    assert d["records"][0]["gpus"][0]["temp_c"] == 55


def test_받아쓰기_비교_올리기와_보기(tmp_path):
    from tests.test_dashboard_sources import STT

    c = client(tmp_path)
    r = c.post("/api/stt", json=STT)
    assert r.status_code == 201
    name = r.json()["file"]
    assert c.get("/api/stt").json()[0]["engine"] == "turbo"
    assert c.get(f"/api/stt/{name}").json()["runs"][0]["audio"] == "01-coupon.m4a"
    assert c.post("/api/stt", json={"meta": {}}).status_code == 400
