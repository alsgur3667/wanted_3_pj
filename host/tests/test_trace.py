"""경로 기록(트레이스): 한 턴에 한 줄 — 역할 · 의도 · 노드 · 도구(승인 · 결과) · 결과 (설계 2026-10-26 5절)."""

from __future__ import annotations

import json

import pytest

from agent_host.approvals import ApprovalBroker
from agent_host.llm import FakeLLM, TurnEnd
from agent_host.orchestrator import Orchestrator
from agent_host.registry import Registry
from agent_host.store import Store
from agent_host.trace import TraceLog
from tests.test_orchestrator import CFG, DEMO, PRESETS, call, collect

pytestmark = pytest.mark.anyio


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "host.db")
    s.add_account("jisoo", "지수", "non_dev", "기획")
    return s


def make(store, tmp_path, script):
    log = TraceLog(tmp_path / "trace.jsonl")
    orch = Orchestrator(Registry(agents={"demo": DEMO, "cfg": CFG}), PRESETS, store, FakeLLM(script), ApprovalBroker(),
                        tracer=log)
    return orch, tmp_path / "trace.jsonl"


def lines(path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]


async def test_한_턴에_한_줄_누가_어떤_경로였는지(store, tmp_path):
    conv = store.create_conversation("general")["id"]
    orch, path = make(store, tmp_path, [TurnEnd("", [call("demo__echo", '{"x":"a"}')]), TurnEnd("끝", [])])
    await collect(orch.run_turn(conv, "해줘", "general", author="jisoo"))
    [t] = lines(path)
    assert (t["conversation"], t["account"], t["role"], t["title"]) == (conv, "jisoo", "non_dev", "기획")
    assert t["node"] == "manager/general" and t["flow"] == "legacy"
    assert t["tools"] == [{"name": "demo.echo", "approval": None, "ok": True, "args_head": '{"x": "a"}',
                           "result_head": "echo a"}]
    assert t["result"] == "ok" and t["llm_calls"] == 2 and t["ms"] >= 0 and t["text"] == "해줘"


async def test_승인을_거절하면_denied(store, tmp_path):
    conv = store.create_conversation("general")["id"]
    orch, path = make(store, tmp_path, [TurnEnd("", [call("demo__danger")]), TurnEnd("알겠다", [])])
    events = await collect(orch.run_turn(conv, "옮겨", "general", author="jisoo"),
                           broker=orch.approvals, decide=lambda e: False)
    assert "approval_request" in [e["type"] for e in events]
    [t] = lines(path)
    assert [{k: x[k] for k in ("name", "approval", "ok")} for x in t["tools"]] ==         [{"name": "demo.danger", "approval": False, "ok": False}] and t["result"] == "denied"
    assert t["tools"][0]["result_head"] == "사용자가 거절함"


async def test_도구가_실패하면_failed(store, tmp_path):
    conv = store.create_conversation("general")["id"]
    orch, path = make(store, tmp_path, [TurnEnd("", [call("demo__boom")]), TurnEnd("안 됐다", [])])
    await collect(orch.run_turn(conv, "터뜨려", "general"))
    [t] = lines(path)
    assert t["tools"][0]["ok"] is False and t["result"] == "failed" and t["account"] is None


async def test_기록이_실패해도_대화는_그대로(store, tmp_path):
    class Broken(TraceLog):
        def write(self, record):
            raise OSError("디스크 가득")

    conv = store.create_conversation("general")["id"]
    orch = Orchestrator(Registry(agents={"demo": DEMO}), PRESETS, store, FakeLLM([TurnEnd("끝", [])]), ApprovalBroker(),
                        tracer=Broken(tmp_path / "x.jsonl"))
    events = await collect(orch.run_turn(conv, "안녕", "general"))
    assert events[-1]["type"] == "done"


def test_앱은_DB_옆_trace_jsonl에_턴마다_남긴다(tmp_path):
    from fastapi.testclient import TestClient

    from agent_host.api import create_app
    from tests.test_api import HOST, H, FakeTeamSource

    app = create_app(HOST, FakeLLM([TurnEnd("안녕하세요", [])]), tmp_path / "host.db", team_source=FakeTeamSource(),
                     tracker_env={})
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    conv = client.post("/conversations", headers=H, json={"preset_id": "non_dev"}).json()
    with client.stream("POST", f"/conversations/{conv['id']}/messages", headers=H,
                       json={"text": "안녕", "preset_id": "non_dev"}) as r:
        list(r.iter_lines())
    [t] = lines(tmp_path / "trace.jsonl")
    assert t["conversation"] == conv["id"] and t["node"] == "manager/non_dev" and t["result"] == "ok"


def test_다시_불러_성공한_도구는_실패로_세지_않는다():
    """진행 보고가 용어 검사에 한 번 걸리고 다시 불러 성공했는데 턴이 «도구 실패»로 남았다(11/02 시연 13번)."""
    from agent_host.trace import TurnTrace

    t = TurnTrace("c-1", "hyunwoo", "dev", "개발", "진행 보고 보내 줘")
    for i, ok in enumerate((False, True)):
        t.see({"type": "tool_call", "call_id": f"c{i}", "agent": "tracker", "tool": "send_progress_report", "args": {}})
        t.see({"type": "tool_result", "call_id": f"c{i}", "ok": ok, "summary": "x"})
    assert t.finish()["result"] == "ok"
    t2 = TurnTrace("c-1", "hyunwoo", "dev", "개발", "진행 보고 보내 줘")
    t2.see({"type": "tool_call", "call_id": "x", "agent": "tracker", "tool": "send_progress_report", "args": {}})
    t2.see({"type": "tool_result", "call_id": "x", "ok": False, "summary": "x"})
    assert t2.finish()["result"] == "failed"                 # 끝내 성공하지 못하면 그대로 실패
