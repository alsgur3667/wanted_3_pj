"""오케스트레이터: 대화 한 턴. 가짜 LLM으로 OpenAI 없이 돈다."""

from __future__ import annotations

import asyncio
import contextlib
import json
import threading

import pytest

from agent_host.approvals import ApprovalBroker
from agent_host.llm import FakeLLM, LLMError, ToolCall, TurnEnd
from agent_host.orchestrator import Orchestrator
from agent_host.presets import Preset
from agent_host.registry import Registry
from agent_host.spec import Agent, Setting, ToolContext, ToolError, tool
from agent_host.store import Store

pytestmark = pytest.mark.anyio

ran: list[str] = []


@tool
def echo(ctx: ToolContext, x: str) -> dict:
    """따라 말한다."""
    ran.append("echo")
    return {"summary": f"echo {x}", "table": None}


def preview_danger(ctx: ToolContext) -> dict:
    return {"summary": "파일 3개를 옮긴다", "table": {"columns": ["파일"], "rows": [["a.txt"]]}}


@tool(requires_approval=True, preview=preview_danger)
def danger(ctx: ToolContext) -> dict:
    """위험한 일을 한다."""
    ran.append("danger")
    return {"summary": "옮겼다", "table": None}


def preview_expired(ctx: ToolContext) -> dict:
    raise ToolError("계획이 만료됨")


@tool(requires_approval=True, preview=preview_expired)
def expired(ctx: ToolContext) -> dict:
    """만료된 계획을 실행한다."""
    ran.append("expired")
    return {"summary": "", "table": None}


@tool
def boom(ctx: ToolContext) -> dict:
    """터진다."""
    raise RuntimeError("터짐")


@tool
def configured(ctx: ToolContext) -> dict:
    """설정이 필요하다."""
    ran.append("configured")
    return {"summary": ctx.settings["key"], "table": None}


gate = threading.Event()
entered = threading.Event()


@tool
def slow(ctx: ToolContext) -> dict:
    """오래 걸린다."""
    entered.set()
    gate.wait(5)
    ran.append("slow")
    return {"summary": "끝", "table": None}


VIEW = {"open": 1, "questions": [{"id": 1}]}


def preview_with_view(ctx: ToolContext) -> dict:
    return {"summary": "배치안", "table": None, "view": VIEW}


@tool(requires_approval=True, preview=preview_with_view)
def layout_apply(ctx: ToolContext) -> dict:
    """미리보기에 view가 있는 도구."""
    return {"summary": "적용", "table": None, "view": {"leak": True}}


@tool
def propose(ctx: ToolContext) -> dict:
    """승인 없는 도구인데 view를 돌려준다."""
    return {"summary": "제안", "table": None, "view": VIEW}


DEMO = Agent(id="demo", name="데모", description="",
             tools=[echo, danger, expired, boom, slow, layout_apply, propose])
CFG = Agent(id="cfg", name="설정", description="", settings=[Setting("key", "키", "text", required=True)], tools=[configured])
PRESETS = {
    "general": Preset("general", "기본", "기본 프롬프트", ["demo", "cfg"]),
    "other": Preset("other", "다른", "다른 프롬프트", ["demo"]),
    "empty": Preset("empty", "없음", "", []),
}


@pytest.fixture(autouse=True)
def reset():
    ran.clear()


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "host.db")


@pytest.fixture
def conv(store):
    return store.create_conversation("general")["id"]


def make(store, script, broker=None):
    llm = FakeLLM(script)
    broker = broker or ApprovalBroker()
    reg = Registry(agents={"demo": DEMO, "cfg": CFG})
    return Orchestrator(reg, PRESETS, store, llm, broker), llm, broker


def call(name: str, args: str = "{}", id: str = "c1") -> ToolCall:
    return ToolCall(id, name, args)


async def collect(gen, broker=None, decide=None):
    events = []
    async for e in gen:
        events.append(e)
        if e["type"] == "approval_request" and decide is not None:
            broker.resolve(e["approval_id"], decide(e))
    return events


def types(events):
    return [e["type"] for e in events]


async def test_도구를_부르고_결과를_LLM에_돌려준다(store, conv):
    orch, llm, _ = make(store, [TurnEnd("", [call("demo__echo", '{"x":"a"}')]), TurnEnd("끝", [])])
    events = await collect(orch.run_turn(conv, "해줘", "general"))
    assert types(events) == ["tool_call", "tool_result", "text_delta", "done"]
    assert events[0] == {"type": "tool_call", "call_id": "c1", "agent": "demo", "tool": "echo", "args": {"x": "a"}}
    assert events[1]["ok"] is True and events[1]["summary"] == "echo a"
    assert llm.calls[1][0][-1]["role"] == "tool"
    tools = [t["function"]["name"] for t in llm.calls[0][1]]
    assert "demo__echo" in tools and "cfg__configured" in tools


async def test_승인_전에는_실행하지_않는다(store, conv):
    orch, _, broker = make(store, [TurnEnd("", [call("demo__danger")]), TurnEnd("완료", [])])
    gen = orch.run_turn(conv, "옮겨", "general")
    events = []
    async for e in gen:
        events.append(e)
        if e["type"] == "approval_request":
            assert ran == []
            assert e["summary"] == "파일 3개를 옮긴다" and e["table"]["rows"] == [["a.txt"]]
            broker.resolve(e["approval_id"], True)
    assert types(events) == ["tool_call", "approval_request", "tool_result", "text_delta", "done"]
    assert ran == ["danger"]
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["ok"] is True and result["denied"] is False


async def test_거절하면_실행하지_않고_거절을_알린다(store, conv):
    orch, llm, broker = make(store, [TurnEnd("", [call("demo__danger")]), TurnEnd("알겠다", [])])
    events = await collect(orch.run_turn(conv, "옮겨", "general"), broker, decide=lambda e: False)
    assert ran == []
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["denied"] is True and result["ok"] is False
    assert "거절" in llm.calls[1][0][-1]["content"]


async def test_고칠_말을_실은_거절은_모델과_기록에_그_말을_남긴다(store, conv):
    orch, llm, broker = make(store, [TurnEnd("", [call("demo__danger")]), TurnEnd("알겠다", [])])
    events = []
    async for e in orch.run_turn(conv, "옮겨", "general"):
        events.append(e)
        if e["type"] == "approval_request":
            broker.resolve(e["approval_id"], False, note="사진은 두고")
    assert ran == []
    want = "사용자가 거절하고 이렇게 고쳐 달라고 했다: 사진은 두고"
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["denied"] is True and result["summary"] == want
    assert want in llm.calls[1][0][-1]["content"]
    saved = [m for m in store.messages(conv) if m["role"] == "tool"]
    assert want in saved[-1]["content"]


async def test_스트림이_닫히면_대기_승인은_자동_거절(store, conv):
    orch, _, broker = make(store, [TurnEnd("", [call("demo__danger")]), TurnEnd("", [])])
    gen = orch.run_turn(conv, "옮겨", "general")
    approval_id = None
    async for e in gen:
        if e["type"] == "approval_request":
            approval_id = e["approval_id"]
            break
    await gen.aclose()
    assert broker.resolve(approval_id, True) is False
    assert ran == []


async def test_같은_승인을_두_번_보내도_한_번만_실행(store, conv):
    orch, _, broker = make(store, [TurnEnd("", [call("demo__danger")]), TurnEnd("", [])])
    answers = []

    def twice(e):
        answers.append(broker.resolve(e["approval_id"], True))
        return True

    await collect(orch.run_turn(conv, "옮겨", "general"), broker, decide=twice)
    assert answers == [True] and ran == ["danger"]


async def test_미리보기가_실패하면_승인을_묻지_않고_실패(store, conv):
    orch, _, broker = make(store, [TurnEnd("", [call("demo__expired")]), TurnEnd("", [])])
    events = await collect(orch.run_turn(conv, "실행", "general"), broker, decide=lambda e: True)
    assert "approval_request" not in types(events)
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["ok"] is False and "만료" in result["error"]
    assert ran == []


async def test_없는_도구와_깨진_JSON과_잘못된_인자는_실패_결과로(store, conv):
    bad = [call("demo__nope", "{}", "c1"), call("demo__echo", "{x", "c2"), call("demo__echo", '{"y":5}', "c3")]
    orch, _, _ = make(store, [TurnEnd("", bad), TurnEnd("미안", [])])
    events = await collect(orch.run_turn(conv, "해", "general"))
    results = [e for e in events if e["type"] == "tool_result"]
    assert [r["ok"] for r in results] == [False, False, False]
    assert all(r["error"] for r in results)
    assert types(events)[-1] == "done" and ran == []


async def test_도구_예외는_턴을_죽이지_않는다(store, conv):
    orch, _, _ = make(store, [TurnEnd("", [call("demo__boom")]), TurnEnd("실패했다", [])])
    events = await collect(orch.run_turn(conv, "해", "general"))
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["ok"] is False and "터짐" in result["error"]
    assert types(events)[-1] == "done"


async def test_필수_설정이_없으면_settings_required(store, conv):
    orch, llm, _ = make(store, [TurnEnd("", [call("cfg__configured")]), TurnEnd("설정해 주세요", [])])
    events = await collect(orch.run_turn(conv, "해", "general"))
    req = next(e for e in events if e["type"] == "settings_required")
    assert req == {"type": "settings_required", "agent": "cfg", "missing": ["key"]}
    assert ran == []
    assert "설정 필요" in llm.calls[1][0][-1]["content"]


async def test_저장된_설정이_있으면_실행한다(store, conv):
    store.save_settings("cfg", {"key": "값"})
    orch, _, _ = make(store, [TurnEnd("", [call("cfg__configured")]), TurnEnd("", [])])
    events = await collect(orch.run_turn(conv, "해", "general"))
    assert next(e for e in events if e["type"] == "tool_result")["summary"] == "값"


async def test_프리셋에_없는_에이전트_도구는_거부(store, conv):
    orch, llm, _ = make(store, [TurnEnd("", [call("demo__echo", '{"x":"a"}')]), TurnEnd("", [])])
    events = await collect(orch.run_turn(conv, "해", "empty"))
    assert next(e for e in events if e["type"] == "tool_result")["ok"] is False
    assert ran == [] and llm.calls[0][1] == []


async def test_도구_호출_9번째에서_멈춘다(store, conv):
    # 인자를 매번 다르게: 같은 조회를 다시 부르면 실행하지 않는다(10/28 코드 규칙 ③)
    script = [TurnEnd("", [call("demo__echo", f'{{"x":"a{i}"}}', f"c{i}")]) for i in range(9)]
    orch, _, _ = make(store, script)
    events = await collect(orch.run_turn(conv, "계속", "general"))
    assert len(ran) == 8
    assert types(events).count("error") == 1 and types(events)[-1] == "done"


async def test_LLM_오류는_error_이벤트로(store, conv):
    class Broken:
        async def stream(self, messages, tools, meta=None):
            raise LLMError("잠시 안 됨", retryable=True)
            yield  # pragma: no cover

    orch = Orchestrator(Registry(agents={"demo": DEMO}), PRESETS, store, Broken(), ApprovalBroker())
    events = await collect(orch.run_turn(conv, "안녕", "general"))
    assert events == [
        {"type": "error", "message": "잠시 안 됨", "retryable": True},
        {"type": "done"},
    ]


async def test_대화가_저장되어_다음_턴에_이어진다(store, conv):
    orch, llm, _ = make(store, [TurnEnd("첫 답", []), TurnEnd("둘째 답", [])])
    await collect(orch.run_turn(conv, "첫 질문", "general"))
    await collect(orch.run_turn(conv, "둘째 질문", "general"))
    sent = llm.calls[1][0]
    assert sent[0] == {"role": "system", "content": "기본 프롬프트"}
    assert [m["content"] for m in sent[1:]] == ["첫 질문", "첫 답", "둘째 질문"]
    assert store.get_conversation(conv)["title"] == "첫 질문"


async def test_다른_프리셋으로_보내면_대화_프리셋이_바뀐다(store, conv):
    orch, llm, _ = make(store, [TurnEnd("a", []), TurnEnd("b", [])])
    await collect(orch.run_turn(conv, "1", "general"))
    await collect(orch.run_turn(conv, "2", "other"))
    assert llm.calls[1][0][0]["content"] == "다른 프롬프트"
    assert store.get_conversation(conv)["preset_id"] == "other"


async def test_스트림이_닫혀도_대화_기록이_깨지지_않는다(store, conv):
    """결과 없는 tool_calls가 기록에 남으면 다음 턴에 OpenAI가 요청을 거부한다."""
    orch, _, _ = make(store, [TurnEnd("", [call("demo__danger", id="c9")])])
    gen = orch.run_turn(conv, "옮겨", "general")
    async for e in gen:
        if e["type"] == "approval_request":
            break
    await gen.aclose()
    last = store.messages(conv)[-1]
    assert last["role"] == "tool" and last["tool_call_id"] == "c9"


async def test_실행_중에_끊기면_실행되었을_수_있다고_기록한다(store, conv):
    """도구 스레드는 취소되지 않고 끝까지 돈다. "실행되지 않음"이라 적으면 거짓이 된다."""
    gate.clear()
    entered.clear()
    orch, _, _ = make(store, [TurnEnd("", [call("demo__slow", id="c7")])])

    async def consume():
        async for _ in orch.run_turn(conv, "느린 일", "general"):
            pass

    task = asyncio.create_task(consume())
    while not entered.is_set():
        await asyncio.sleep(0.01)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    gate.set()
    last = store.messages(conv)[-1]
    assert last["tool_call_id"] == "c7" and "실행되었을 수 있음" in last["content"]


async def test_모델_호출마다_누가_어떤_일인지_meta를_붙인다(store, conv):
    """게이트웨이가 토큰 사용량을 계정 · 직무 · 작업별로 묶을 수 있게(설계 2026-10-23 5절)."""
    store.add_account("jisu", "지수", "non_dev")
    orch, llm, _ = make(store, [TurnEnd("", [call("demo__echo", '{"x":"a"}')]), TurnEnd("끝", [])])
    await collect(orch.run_turn(conv, "해줘", "general", author="jisu"))
    first, second = llm.metas
    assert first == {"client": "local-host", "account": "jisu", "role": "non_dev",
                     "task": "manager/general", "conversation": conv}
    assert second["task"] == "after/demo.echo"


async def test_말한_사람이_없으면_계정_직무는_비운다(store, conv):
    orch, llm, _ = make(store, [TurnEnd("끝", [])])
    await collect(orch.run_turn(conv, "안녕", "general"))
    assert llm.metas[0]["account"] is None and llm.metas[0]["role"] is None


async def test_approval_request_carries_view(store, conv):
    orch, _, broker = make(store, [TurnEnd("", [call("demo__layout_apply")]), TurnEnd("완료", [])])
    events = await collect(orch.run_turn(conv, "적용", "general"), broker, decide=lambda e: True)
    request = next(e for e in events if e["type"] == "approval_request")
    assert request["view"] == VIEW
    result = next(e for e in events if e["type"] == "tool_result")
    assert "view" not in result   # 실행 결과에는 view를 싣지 않는다


async def test_approval_request_view_none_by_default(store, conv):
    orch, _, broker = make(store, [TurnEnd("", [call("demo__danger")]), TurnEnd("완료", [])])
    events = await collect(orch.run_turn(conv, "옮겨", "general"), broker, decide=lambda e: True)
    request = next(e for e in events if e["type"] == "approval_request")
    assert "view" in request and request["view"] is None


async def test_view는_대화_기록과_tool_result에_들어가지_않는다(store, conv):
    orch, llm, _ = make(store, [TurnEnd("", [call("demo__propose")]), TurnEnd("끝", [])])
    events = await collect(orch.run_turn(conv, "제안", "general"))
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["summary"] == "제안" and "view" not in result
    saved = [m for m in store.messages(conv) if m["role"] == "tool"]
    assert saved and all("view" not in json.loads(m["content"]) for m in saved)
    assert "view" not in llm.calls[1][0][-1]["content"]
