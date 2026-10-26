"""서버 호스트 설정(계획 2026-10-23 작업 9) — 환경 변수가 없으면 지금(로컬 호스트)과 똑같이 돈다."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from agent_host.__main__ import settings
from agent_host.api import create_app
from agent_host.llm import FakeLLM, TurnEnd
from agent_host.registry import load_agents
from tests.test_api import H, HOST, FakeTeamSource


def test_환경_변수가_없으면_지금과_같다(tmp_path):
    s = settings({}, home=tmp_path)
    assert (s["bind"], s["port"]) == ("127.0.0.1", 8765)
    assert s["db"] == tmp_path / "AgentHost" / "host.db"


def test_서버에서는_바인딩_포트_DB를_바꾼다(tmp_path):
    s = settings({"AGENT_HOST_BIND": "0.0.0.0", "AGENT_HOST_PORT": "8766", "AGENT_HOST_DB": "/data/host.db"}, home=tmp_path)
    assert (s["bind"], s["port"], s["db"]) == ("0.0.0.0", 8766, Path("/data/host.db"))


def test_켤_직원을_고를_수_있다():
    every = load_agents(HOST / "agents").agents
    only = load_agents(HOST / "agents", only={"tracker"}).agents
    assert {"tracker", "fileflow"} <= set(every) and set(only) == {"tracker"}


def _first_meta(tmp_path, monkeypatch, **env):
    for k in ("AGENT_HOST_AGENTS", "AGENT_HOST_CLIENT"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    llm = FakeLLM([TurnEnd("안녕하세요", [])])
    app = create_app(HOST, llm, tmp_path / "host.db", team_source=FakeTeamSource(), tracker_env={})
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    agents = set(a["id"] for a in client.get("/agents", headers=H).json()["agents"])
    conv = client.post("/conversations", headers=H, json={"preset_id": "non_dev"}).json()
    with client.stream("POST", f"/conversations/{conv['id']}/messages", headers=H,
                       json={"text": "안녕", "preset_id": "non_dev"}) as r:
        list(r.iter_lines())
    return llm.metas[0], agents


def test_보낸_쪽_이름과_켤_직원은_환경_변수로(tmp_path, monkeypatch):
    meta, agents = _first_meta(tmp_path / "a", monkeypatch)
    assert meta["client"] == "local-host" and "fileflow" in agents            # 기본은 지금 그대로
    meta, agents = _first_meta(tmp_path / "b", monkeypatch, AGENT_HOST_CLIENT="server-host",
                               AGENT_HOST_AGENTS="tracker")
    assert meta["client"] == "server-host" and agents == {"tracker"}         # 서버는 파일 정리(fileflow)를 켜지 않는다
