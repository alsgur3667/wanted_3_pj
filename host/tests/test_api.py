"""호스트 API: FastAPI TestClient + 가짜 LLM."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_host.api import create_app
from agent_host.llm import FakeLLM, ToolCall, TurnEnd

HOST = Path(__file__).resolve().parent.parent
H = {"X-Agent-Host": "1"}


def make_client(tmp_path, script=()):
    llm = FakeLLM(list(script))
    return TestClient(create_app(HOST, llm, tmp_path / "host.db"), base_url="http://127.0.0.1:8765"), llm


def sse_events(response) -> list[tuple[str, dict]]:
    events, kind = [], None
    for line in response.iter_lines():
        if line.startswith("event: "):
            kind = line[len("event: "):]
        elif line.startswith("data: "):
            events.append((kind, json.loads(line[len("data: "):])))
    return events


def test_헤더_없는_요청은_403(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.get("/agents").status_code == 403
    assert client.post("/approvals/x", json={"approve": True}).status_code == 403


def test_다른_사이트_Origin은_CORS_허용_안됨(tmp_path):
    client, _ = make_client(tmp_path)
    preflight = {"Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "X-Agent-Host"}
    evil = client.options("/agents", headers={"Origin": "https://evil.example", **preflight})
    assert "access-control-allow-origin" not in evil.headers
    local = client.options("/agents", headers={"Origin": "http://localhost:5173", **preflight})
    assert local.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_다른_Host_헤더는_거부한다_DNS_리바인딩(tmp_path):
    """evil.example이 127.0.0.1을 가리키게 바뀌면 그 페이지는 같은 출처라 헤더를 붙일 수 있다."""
    client, _ = make_client(tmp_path)
    r = client.get("/agents", headers={**H, "Host": "evil.example:8765"})
    assert r.status_code == 400
    assert client.get("/agents", headers={**H, "Host": "localhost:8765"}).status_code == 200


def test_health는_헤더_없이_된다(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.get("/health").json() == {"ok": True}


def test_agents는_fileflow와_필수_설정_누락을_보여준다(tmp_path):
    client, _ = make_client(tmp_path)
    body = client.get("/agents", headers=H).json()
    agent = next(a for a in body["agents"] if a["id"] == "fileflow")
    assert agent["name"] == "파일 정리기"
    assert agent["settings"][0]["key"] == "roots" and agent["settings"][0]["type"] == "folders"
    assert agent["missing"] == ["roots"]
    assert body["failures"] == {}


def test_설정_저장과_검증(tmp_path):
    client, _ = make_client(tmp_path)
    bad = client.put("/agents/fileflow/settings", headers=H, json={"values": {"roots": [str(tmp_path / "없음")]}})
    assert bad.status_code == 422 and "폴더가 없다" in bad.json()["detail"]
    ok = client.put("/agents/fileflow/settings", headers=H, json={"values": {"roots": [str(tmp_path)]}})
    assert ok.status_code == 200 and ok.json()["missing"] == []
    assert client.put("/agents/ghost/settings", headers=H, json={"values": {}}).status_code == 404


def test_프리셋_목록(tmp_path):
    client, _ = make_client(tmp_path)
    ids = [p["id"] for p in client.get("/presets", headers=H).json()]
    assert set(ids) == {"general", "developer", "office"}


def test_메시지_SSE_이벤트_순서(tmp_path):
    client, _ = make_client(tmp_path, [TurnEnd("안녕하세요", [])])
    conv = client.post("/conversations", headers=H, json={"preset_id": "general"}).json()
    with client.stream("POST", f"/conversations/{conv['id']}/messages", headers=H,
                       json={"text": "안녕", "preset_id": "general"}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        events = sse_events(r)
    assert [k for k, _ in events] == ["text_delta"] * 3 + ["done"]
    assert "".join(d["text"] for k, d in events if k == "text_delta") == "안녕하세요"


def test_승인_흐름_SSE(tmp_path):
    root = tmp_path / "data"
    (root / "dl").mkdir(parents=True)
    (root / "dl" / "a.pdf").write_text("x", encoding="utf-8")
    script = [TurnEnd("", [ToolCall("c1", "fileflow__plan_organize", json.dumps({"folder": str(root / "dl")}))]), TurnEnd("계획을 만들었어요", [])]
    client, llm = make_client(tmp_path, script)
    client.put("/agents/fileflow/settings", headers=H, json={"values": {"roots": [str(root)]}})
    conv = client.post("/conversations", headers=H, json={"preset_id": "general"}).json()

    with client.stream("POST", f"/conversations/{conv['id']}/messages", headers=H,
                       json={"text": "계획", "preset_id": "general"}) as r:
        first = sse_events(r)
    plan_id = first[1][1]["summary"].split()[1].rstrip(":")
    llm.script += [
        TurnEnd("", [ToolCall("c2", "fileflow__apply_plan", json.dumps({"plan_id": plan_id}))]),
        TurnEnd("정리했어요", []),
    ]

    seen = []
    with client.stream("POST", f"/conversations/{conv['id']}/messages", headers=H,
                       json={"text": "실행", "preset_id": "general"}) as r:
        kind = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                kind = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                seen.append(kind)
                if kind == "approval_request":
                    assert not (root / "dl" / "Documents").exists()
                    ok = client.post(f"/approvals/{data['approval_id']}", headers=H, json={"approve": True})
                    assert ok.status_code == 200
    assert seen == ["tool_call", "approval_request", "tool_result", "text_delta", "text_delta", "text_delta", "done"]
    assert (root / "dl" / "Documents" / "a.pdf").exists()


def test_모르는_승인_id는_404(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.post("/approvals/없음", headers=H, json={"approve": True}).status_code == 404


def test_대화_목록과_메시지_조회(tmp_path):
    client, _ = make_client(tmp_path, [TurnEnd("답", [])])
    conv = client.post("/conversations", headers=H, json={"preset_id": "general"}).json()
    with client.stream("POST", f"/conversations/{conv['id']}/messages", headers=H,
                       json={"text": "질문", "preset_id": "general"}) as r:
        sse_events(r)
    listed = client.get("/conversations", headers=H).json()
    assert listed[0]["id"] == conv["id"] and listed[0]["title"] == "질문"
    detail = client.get(f"/conversations/{conv['id']}", headers=H).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert client.get("/conversations/없음", headers=H).status_code == 404


def test_없는_대화와_프리셋은_거부(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.post("/conversations/없음/messages", headers=H, json={"text": "a", "preset_id": "general"}).status_code == 404
    assert client.post("/conversations", headers=H, json={"preset_id": "ghost"}).status_code == 422
