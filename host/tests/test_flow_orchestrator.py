"""오케스트레이터의 핵심 흐름(flow=True): 의도 분류 → 노드 지시문 · 허용 도구 → 결과. 가짜 LLM."""

from __future__ import annotations

import json

import pytest

from agent_host.approvals import ApprovalBroker
from agent_host.flow import QUESTIONS
from agent_host.llm import FakeLLM, LLMError, ToolCall, TurnEnd
from agent_host.orchestrator import Orchestrator
from agent_host.presets import Preset
from agent_host.registry import Registry
from agent_host.spec import Agent, ToolContext, tool
from agent_host.store import Store

pytestmark = pytest.mark.anyio

ran: list[str] = []


@tool
def list_tasks(ctx: ToolContext) -> dict:
    """목록."""
    ran.append("list")
    return {"summary": "목록", "table": None}


@tool
def search_tasks(ctx: ToolContext, query: str) -> dict:
    """찾기."""
    ran.append("search")
    return {"summary": f"찾음 {query}", "table": None}


@tool(requires_approval=True)
def create_task(ctx: ToolContext, title: str, body: str) -> dict:
    """만들기."""
    ran.append("create")
    return {"summary": "만듦", "table": None}


@tool
def index_files(ctx: ToolContext) -> dict:
    """색인."""
    return {"summary": "색인", "table": None}


TRACKER = Agent(id="tracker", name="작업 도구", description="", tools=[list_tasks, search_tasks, create_task])
FILEFLOW = Agent(id="fileflow", name="파일", description="", tools=[index_files])
PRESETS = {"non_dev": Preset("non_dev", "비개발자", "쉬운 말로", ["tracker", "fileflow"]),
           "dev": Preset("dev", "개발자", "짧게", ["tracker", "fileflow"])}


@pytest.fixture(autouse=True)
def _clear():
    ran.clear()


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "host.db")


@pytest.fixture
def conv(store):
    return store.create_conversation("non_dev")["id"]


def make(store, script, flow=True, llm=None):
    llm = llm or FakeLLM(script)
    reg = Registry(agents={"tracker": TRACKER, "fileflow": FILEFLOW})
    return Orchestrator(reg, PRESETS, store, llm, ApprovalBroker(), flow=flow), llm


def route(intent: str, reason: str = "r") -> TurnEnd:
    return TurnEnd(json.dumps({"intent": intent, "reason": reason}), [])


async def collect(gen):
    return [e async for e in gen]


def tool_names(tools):
    return {t["function"]["name"] for t in tools}


async def test_분류_결과가_이벤트와_기록에_남고_LLM에는_안_간다(store, conv):
    orch, llm = make(store, [route("chat", "인사"), TurnEnd("안녕하세요", []), route("chat"), TurnEnd("네", [])])
    events = await collect(orch.run_turn(conv, "안녕", "non_dev"))
    assert {"type": "route", "intent": "chat", "node": "chat", "reason": "인사"} in events
    assert any(m["role"] == "route" and m["intent"] == "chat" for m in store.messages(conv))
    await collect(orch.run_turn(conv, "또 안녕", "non_dev"))
    for messages, _ in llm.calls:
        assert all(m["role"] != "route" for m in messages)


async def test_노드가_허용한_도구만_넘기고_노드_지시문을_붙인다(store, conv):
    orch, llm = make(store, [route("status"), TurnEnd("진행 중이에요", [])])
    await collect(orch.run_turn(conv, "쿠폰 버그 언제 고쳐져요?", "non_dev"))
    messages, tools = llm.calls[1]
    assert tool_names(tools) == {"tracker__list_tasks", "tracker__search_tasks"}
    assert "진행 답변" in messages[0]["content"] and "쉬운 말로" in messages[0]["content"]


async def test_허용하지_않은_도구를_부르면_실행하지_않는다(store, conv):
    bad = ToolCall("c1", "tracker__create_task", '{"title":"t","body":"b"}')
    orch, _ = make(store, [route("change"), TurnEnd("", [bad]), TurnEnd("안건으로 올릴까요?", [])])
    events = await collect(orch.run_turn(conv, "쿠폰 여러 장 쓰게 해 주세요", "non_dev"))
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["ok"] is False and "쓸 수 없는 도구" in result["error"]
    assert "create" not in ran and not any(e["type"] == "approval_request" for e in events)


async def test_요청에_빠진_정보가_있으면_한_번_묻고_멈춘다(store, conv):
    orch, llm = make(store, [route("request"), TurnEnd('{"kind":"bug","present":["screen","expected","steps"]}', [])])
    events = await collect(orch.run_turn(conv, "결제 페이지에서 쿠폰 쓰면 금액이 이상해요", "non_dev"))
    said = "".join(e["text"] for e in events if e["type"] == "text_delta")
    assert QUESTIONS["device"] in said and QUESTIONS["when"] in said and QUESTIONS["steps"] not in said
    assert events[-1] == {"type": "done"} and not any(e["type"] == "tool_call" for e in events)
    assert len(llm.calls) == 2
    record = next(m for m in store.messages(conv) if m["role"] == "route")
    assert record["asked"] == ["device", "when"]
    assert store.messages(conv)[-1] == {"role": "assistant", "content": said}


async def test_이미_물었으면_다시_묻지_않고_진행한다(store, conv):
    orch, llm = make(store, [
        route("request"), TurnEnd('{"kind":"bug","present":[]}', []),
        route("request"), TurnEnd("초안을 만들게요", []),
    ])
    await collect(orch.run_turn(conv, "쿠폰 쓰면 금액이 이상해요", "non_dev"))
    events = await collect(orch.run_turn(conv, "아이폰이고 매번 그래요", "non_dev"))
    assert len(llm.calls) == 4  # 둘째 턴은 빠진 정보 판단을 부르지 않는다
    assert tool_names(llm.calls[3][1]) == {"tracker__create_task"}   # 요청 정리 판 5: 검색 도구 없음
    assert any(e["type"] == "route" and e["intent"] == "request" for e in events)


async def test_분류_중_모델_오류는_error로_끝나고_기록이_깨지지_않는다(store, conv):
    class Broken:
        calls = 0

        async def stream(self, messages, tools, meta=None):
            raise LLMError("모델 서버에 연결할 수 없다", retryable=True)
            yield  # pragma: no cover

    orch, _ = make(store, [], llm=Broken())
    events = await collect(orch.run_turn(conv, "쿠폰 버그 있어요", "non_dev"))
    assert events == [{"type": "error", "message": "모델 서버에 연결할 수 없다", "retryable": True}, {"type": "done"}]
    assert [m["role"] for m in store.messages(conv)] == ["user"]


async def test_flow를_끄면_분류하지_않는다(store, conv):
    orch, llm = make(store, [TurnEnd("안녕하세요", [])], flow=False)
    events = await collect(orch.run_turn(conv, "안녕", "non_dev"))
    assert len(llm.calls) == 1 and not any(e["type"] == "route" for e in events)
    assert tool_names(llm.calls[0][1]) == {"tracker__list_tasks", "tracker__search_tasks", "tracker__create_task",
                                           "fileflow__index_files"}


async def test_요청_정리_노드는_코드가_찾은_비슷한_이슈를_지시문에_받는다(store, conv):
    orch, llm = make(store, [route("request"), TurnEnd('{"kind":"bug","present":["device","steps","expected","screen","when"]}', []),
                             TurnEnd("초안을 만들게요", [])])
    await collect(orch.run_turn(conv, "아이폰에서 쿠폰 쓰면 매번 금액이 이상해요", "non_dev"))
    assert "비슷한 이슈(코드가 찾음): 없음" in llm.calls[2][0][0]["content"]


async def test_되물은_질문에_답하는_턴은_처음_요청_글로_비슷한_이슈를_찾는다(store, conv):
    """10/29 쿠폰 금액(S1-2): 둘째 턴 «아이폰이고 매번 그래요»만으로 찾아 #2 를 놓쳤다(임베딩 0.41, 낱말 0)."""
    from agent_host.trackers import Item

    texts = []

    class Tracker:
        def similar_items(self, text, limit=3):
            texts.append(text)
            return [Item("#2", "쿠폰을 쓰면 배송비까지 할인됨", "u2", "닫힘")]

    class Workspace:
        def project_of(self, conv):
            return {"id": "p1"}

        def prompt(self, conv, author):
            return ""

        def for_llm(self, messages):
            return [{k: v for k, v in m.items() if k in ("role", "content")} for m in messages]

        def tracker(self, project, author):
            return Tracker()

        lookup_tracker = tracker   # 이 시험은 말한 사람 도구 = 이슈가 있는 도구

    reg = Registry(agents={"tracker": TRACKER, "fileflow": FILEFLOW})
    llm = FakeLLM([route("request"), TurnEnd('{"kind":"bug","present":[]}', []),
                   route("chat"), TurnEnd("초안을 만들게요", [])])
    orch = Orchestrator(reg, PRESETS, store, llm, ApprovalBroker(), flow=True, workspace=Workspace())
    await collect(orch.run_turn(conv, "결제 페이지에서 쿠폰 쓰면 금액이 이상해요", "non_dev"))
    await collect(orch.run_turn(conv, "아이폰이고 매번 그래요", "non_dev"))
    assert "쿠폰" in texts[1] and "아이폰이고 매번 그래요" in texts[1]
    assert "#2" in llm.calls[-1][0][0]["content"]   # 요청 정리 노드 지시문의 비슷한 이슈


async def test_흐름_호출도_게이트웨이_기록에_작업_이름을_남긴다(store, conv):
    orch, llm = make(store, [route("request"), TurnEnd('{"kind":"bug","present":["device","steps","expected","screen","when"]}', []),
                             TurnEnd("초안을 만들게요", [])])
    await collect(orch.run_turn(conv, "아이폰에서 쿠폰 쓰면 매번 금액이 이상해요", "non_dev"))
    assert [m["task"] for m in llm.metas] == ["flow/classify", "flow/missing", "node/request"]
    assert all(m["conversation"] == conv for m in llm.metas)


# ---------- 경로 기록(트레이스) — 대시보드 · 자동 채점 · 정리 요약이 읽는다 ----------

def traced(store, script, tmp_path, llm=None):
    from agent_host.trace import TraceLog

    log = TraceLog(tmp_path / "trace.jsonl")
    llm = llm or FakeLLM(script)
    reg = Registry(agents={"tracker": TRACKER, "fileflow": FILEFLOW})
    return Orchestrator(reg, PRESETS, store, llm, ApprovalBroker(), flow=True, tracer=log), log


def last_line(log):
    return json.loads(log.path.read_text(encoding="utf-8").splitlines()[-1])


async def test_트레이스에_의도_노드_지시문_판_확신도가_남는다(store, conv, tmp_path):
    orch, log = traced(store, [TurnEnd('{"intent": "chat", "confidence": 0.9, "reason": "인사"}', []),
                               TurnEnd("안녕하세요", [])], tmp_path)
    await collect(orch.run_turn(conv, "안녕", "non_dev"))
    row = last_line(log)
    assert (row["flow"], row["intent"], row["node"], row["prompt_version"]) == ("nodes", "chat", "chat", "chat@1")
    assert row["confidence"] == 0.9 and row["llm_calls"] == 2 and row["result"] == "ok"


async def test_되물어서_멈춘_턴도_트레이스에_asked로_남는다(store, conv, tmp_path):
    orch, log = traced(store, [route("request"), TurnEnd('{"kind":"bug","present":[]}', [])], tmp_path)
    await collect(orch.run_turn(conv, "쿠폰 쓰면 금액이 이상해요", "non_dev"))
    row = last_line(log)
    assert (row["intent"], row["node"], row["result"], row["llm_calls"]) == ("request", "request", "asked", 2)
    assert row["missing"] == ["device", "steps", "when"]


async def test_분류_중_모델_오류도_트레이스에_error로_남는다(store, conv, tmp_path):
    class Broken:
        async def stream(self, messages, tools, meta=None):
            raise LLMError("모델 서버에 연결할 수 없다", retryable=True)
            yield  # pragma: no cover

    orch, log = traced(store, [], tmp_path, llm=Broken())
    await collect(orch.run_turn(conv, "쿠폰 버그 있어요", "non_dev"))
    row = last_line(log)
    assert row["result"] == "error" and "연결할 수 없다" in row["error"] and row["flow"] == "nodes"
    assert row["intent"] is None and row["node"] is None      # 분류 전에 멈췄다


async def test_되물은_질문에_답한_말은_확신도가_낮아도_요청으로_이어_간다(store, conv):
    """«아이폰이고 매번 그래요»는 앞 대화 없이 보면 모호하다. 직전에 빠진 정보를 물었으면 되묻기로 빠지지 않는다(검토 10/26)."""
    orch, llm = make(store, [
        route("request"), TurnEnd('{"kind":"bug","present":[]}', []),
        TurnEnd('{"intent": "chat", "confidence": 0.4, "reason": "애매"}', []), TurnEnd("초안을 만들게요", []),
    ])
    await collect(orch.run_turn(conv, "쿠폰 쓰면 금액이 이상해요", "non_dev"))
    events = await collect(orch.run_turn(conv, "아이폰이고 매번 그래요", "non_dev"))
    assert next(e for e in events if e["type"] == "route")["node"] == "request"
    assert "요청 정리" in llm.calls[3][0][0]["content"]


async def test_되물은_질문에_답한_말은_chat으로_자신_있게_분류돼도_요청으로_이어_간다(store, conv):
    """짧은 답(아이폰이에요)은 일반 대화로 확신 있게 분류되기 쉽다. 직전에 물었으면 요청 정리로 이어 간다(검토 10/26 1번)."""
    orch, llm = make(store, [
        route("request"), TurnEnd('{"kind":"bug","present":[]}', []),
        TurnEnd('{"intent": "chat", "confidence": 0.85, "reason": "짧은 말"}', []), TurnEnd("초안을 만들게요", []),
    ])
    await collect(orch.run_turn(conv, "쿠폰 쓰면 금액이 이상해요", "non_dev"))
    events = await collect(orch.run_turn(conv, "아이폰이에요", "non_dev"))
    assert next(e for e in events if e["type"] == "route")["node"] == "request"
    assert "요청 정리" in llm.calls[3][0][0]["content"]


async def test_되물은_뒤_분류_답의_형식이_깨져도_요청으로_이어_간다(store, conv):
    orch, _ = make(store, [
        route("request"), TurnEnd('{"kind":"bug","present":[]}', []),
        TurnEnd("모르겠어요", []), TurnEnd("초안을 만들게요", []),
    ])
    await collect(orch.run_turn(conv, "쿠폰 쓰면 금액이 이상해요", "non_dev"))
    events = await collect(orch.run_turn(conv, "매번 그래요", "non_dev"))
    assert next(e for e in events if e["type"] == "route")["node"] == "request"


async def test_되물은_뒤라도_다른_일을_분명히_고르면_그쪽으로_간다(store, conv):
    """화제를 바꾼 말(쿠폰 버그 언제 고쳐져요?)은 요청 정리로 끌고 가지 않는다."""
    orch, _ = make(store, [
        route("request"), TurnEnd('{"kind":"bug","present":[]}', []),
        TurnEnd('{"intent": "status", "confidence": 0.9, "reason": "진행 질문"}', []), TurnEnd("조회해 볼게요", []),
    ])
    await collect(orch.run_turn(conv, "쿠폰 쓰면 금액이 이상해요", "non_dev"))
    events = await collect(orch.run_turn(conv, "그건 됐고 쿠폰 버그 언제 고쳐져요?", "non_dev"))
    assert next(e for e in events if e["type"] == "route")["node"] == "status"


async def test_되묻기와_상관없는_말은_확신도가_낮으면_되묻는다(store, conv):
    orch, _ = make(store, [TurnEnd('{"intent": "chat", "confidence": 0.4, "reason": "애매"}', []), TurnEnd("무엇을 원하세요?", [])])
    events = await collect(orch.run_turn(conv, "이거 좀 봐 주세요", "non_dev"))
    assert next(e for e in events if e["type"] == "route")["node"] == "unclear"



async def test_되묻기_전에_작업_도구에서_비슷한_항목을_찾아_함께_보인다(store, conv):
    """C5 1순위(10/26): 되묻고 멈추느라 이미 열린 #3 · #4 를 알려 줄 기회가 없었다(S1-3 · S1-4)."""
    from agent_host.trackers import Item

    class Tracker:
        def similar_items(self, text, limit=3):
            return [Item("#3", "상품 상세 이미지를 눌러서 확대하고 싶음", "https://x/3", "열림")]

    class Workspace:
        def project_of(self, conv):
            return {"id": "p1"}

        def prompt(self, conv, author):
            return ""

        def for_llm(self, messages):
            return [{k: v for k, v in m.items() if k in ("role", "content")} for m in messages]

        def tracker(self, project, author):
            return Tracker()

        lookup_tracker = tracker   # 이 시험은 말한 사람 도구 = 이슈가 있는 도구

    reg = Registry(agents={"tracker": TRACKER, "fileflow": FILEFLOW})
    llm = FakeLLM([route("request"), TurnEnd('{"kind":"feature","present":["screen"]}', [])])
    orch = Orchestrator(reg, PRESETS, store, llm, ApprovalBroker(), flow=True, workspace=Workspace())
    events = await collect(orch.run_turn(conv, "상품 사진을 눌러도 안 커져요", "non_dev"))
    said = "".join(e["text"] for e in events if e["type"] == "text_delta")
    assert "#3" in said and QUESTIONS["expected"] in said


async def test_관련_항목은_한_턴에_한_번만_찾아_분류와_되묻기에_같이_쓴다(store, conv):
    from agent_host.trackers import Item

    asked = []

    class Tracker:
        def similar_items(self, text, limit=3):
            asked.append(text)
            return [Item("#8", "쿠폰 여러 장 같이 쓰기", "u8", "열림 · 기능, 보류")]

    class Workspace:
        def project_of(self, conv):
            return {"id": "p1"}

        def prompt(self, conv, author):
            return ""

        def for_llm(self, messages):
            return [{k: v for k, v in m.items() if k in ("role", "content")} for m in messages]

        def tracker(self, project, author):
            return Tracker()

        lookup_tracker = tracker   # 이 시험은 말한 사람 도구 = 이슈가 있는 도구

    reg = Registry(agents={"tracker": TRACKER, "fileflow": FILEFLOW})
    llm = FakeLLM([route("request"), TurnEnd('{"kind":"feature","present":[]}', [])])
    orch = Orchestrator(reg, PRESETS, store, llm, ApprovalBroker(), flow=True, workspace=Workspace())
    events = await collect(orch.run_turn(conv, "쿠폰 여러 장 같이 쓰게 해 주세요", "non_dev"))
    assert len(asked) == 1 and "#8" in llm.calls[0][0][1]["content"]
    assert "#8" in "".join(e["text"] for e in events if e["type"] == "text_delta")


# ---------- 녹음 턴(회의 서기) ----------

def _audio_setup(store, tmp_path, script, replies, stt=True, tracer=None):
    import shutil
    import subprocess

    import httpx

    from agent_host.attachments import Attachments
    from agent_host.transcribe import SttClient

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg 가 없다")
    src = tmp_path / "회의.m4a"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=40", str(src)],
                   check=True)
    att = Attachments(tmp_path / "uploads", ocr=lambda: None)
    rec = att.add_bytes("회의.m4a", src.read_bytes())
    calls = []

    def handler(request):
        calls.append(request)
        reply = replies[min(len(calls), len(replies)) - 1]
        if reply is httpx.ConnectError:
            raise httpx.ConnectError("거부", request=request)
        return httpx.Response(200, json=reply) if isinstance(reply, dict) else httpx.Response(reply)

    client = SttClient("http://stt/v1", "openai/whisper-large-v3-turbo",
                       http=httpx.Client(transport=httpx.MockTransport(handler)))
    llm = FakeLLM(script)
    reg = Registry(agents={"tracker": TRACKER, "fileflow": FILEFLOW})
    orch = Orchestrator(reg, PRESETS, store, llm, ApprovalBroker(), flow=True, tracer=tracer,
                        stt=client if stt else None, attachments=att)
    return orch, llm, att, rec


async def test_audio_turn_skips_classify_and_goes_to_meeting(store, conv, tmp_path):
    orch, llm, _, rec = _audio_setup(store, tmp_path, [TurnEnd("회의록 정리했어요", [])], [{"text": "가"}, {"text": "나"}])
    events = await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    assert {"type": "route", "intent": "meeting", "node": "meeting", "reason": "녹음 첨부"} in events
    assert len(llm.calls) == 1                                       # 분류 호출 없이 회의 정리만


async def test_audio_turn_streams_progress_then_node(store, conv, tmp_path):
    orch, _, _, rec = _audio_setup(store, tmp_path, [TurnEnd("정리", [])], [{"text": "가"}, {"text": "나"}])
    events = await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    kinds = [e["type"] for e in events]
    assert kinds.index("route") < kinds.index("transcribe_progress") < kinds.index("text_delta")
    assert [(e["done"], e["total"]) for e in events if e["type"] == "transcribe_progress"] == [(1, 2), (2, 2)]


async def test_audio_transcript_reaches_llm(store, conv, tmp_path):
    orch, llm, _, rec = _audio_setup(store, tmp_path, [TurnEnd("정리", [])], [{"text": "쿠폰은 한 장만"}, {"text": "나"}])
    await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    messages, _ = llm.calls[0]
    assert "[00:00] 쿠폰은 한 장만" in messages[-1]["content"]
    assert "녹음 시각" in messages[0]["content"]                      # meeting 노드 지시문
    saved = [m for m in store.messages(conv) if m["role"] == "user"][-1]
    assert saved["audio"]["name"] == "회의.m4a" and saved["audio"]["engine"] == "openai/whisper-large-v3-turbo"
    assert saved["transcript"].startswith("[00:00] 쿠폰은 한 장만")


async def test_audio_deleted_after_success(store, conv, tmp_path):
    orch, _, att, rec = _audio_setup(store, tmp_path, [TurnEnd("정리", [])], [{"text": "가"}])
    await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    assert att.get(rec["id"]) is None


async def test_audio_deleted_after_failure(store, conv, tmp_path):
    orch, llm, att, rec = _audio_setup(store, tmp_path, [], [500])
    events = await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    assert {"type": "error", "message": "받아쓰기에 실패했어요", "retryable": False} in events
    assert att.get(rec["id"]) is None and llm.calls == []


async def test_audio_stt_records_carry_turn_account(store, conv, tmp_path):
    """받아쓰기 호출 기록(#187)에 그 턴의 «누가 · 직무 · 대화»가 붙는다. 받아쓰기는 다른 스레드에서 돈다."""
    from agent_host.call_log import ServiceLog

    store.ensure_demo()
    orch, _, _, rec = _audio_setup(store, tmp_path, [TurnEnd("정리", [])], [{"text": "가"}, {"text": "나"}])
    rows = []
    orch.stt.log = ServiceLog(rows.append, client="jh-pc")
    await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", author="jisoo", audio=[rec]))
    assert len(rows) == 2
    assert {(r["account"], r["role"], r["conversation"], r["task"]) for r in rows} == {("jisoo", "non_dev", conv, "stt")}
    assert sum(r["audio_sec"] for r in rows) == pytest.approx(40, abs=1)


async def test_audio_without_stt_configured(store, conv, tmp_path):
    orch, llm, att, rec = _audio_setup(store, tmp_path, [], [{"text": "가"}], stt=False)
    events = await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    assert {"type": "error", "message": "받아쓰기 서버가 꺼져 있어요. 켠 뒤 다시 보내 주세요", "retryable": True} in events
    assert events[-1] == {"type": "done"} and att.get(rec["id"]) is None and llm.calls == []


async def test_stt_down_error_retryable(store, conv, tmp_path):
    import httpx

    orch, _, _, rec = _audio_setup(store, tmp_path, [], [httpx.ConnectError])
    events = await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    errors = [e for e in events if e["type"] == "error"]
    assert errors and errors[0]["retryable"] is True and events[-1] == {"type": "done"}


async def test_trace_records_meeting(store, conv, tmp_path):
    from agent_host.flow import NODES
    from agent_host.trace import TraceLog

    log = TraceLog(tmp_path / "trace.jsonl")
    orch, _, _, rec = _audio_setup(store, tmp_path, [TurnEnd("정리", [])], [{"text": "가"}], tracer=log)
    await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    row = last_line(log)
    assert (row["intent"], row["node"], row["prompt_version"]) == ("meeting", "meeting", NODES["meeting"].label)


async def test_disconnect_stops_transcription_and_removes_audio(store, conv, tmp_path):
    import asyncio
    import time

    import httpx

    from agent_host.attachments import Attachments
    from agent_host.transcribe import SttClient

    orch, _, att, rec = _audio_setup(store, tmp_path, [TurnEnd("정리", [])], [{"text": "가"}])
    calls = []

    def slow(request):
        calls.append(1)
        time.sleep(0.2)
        return httpx.Response(200, json={"text": "가"})

    # 40초 녹음(2조각)보다 긴 녹음으로 바꿔 끼운다: 150초 → 5조각
    import subprocess
    src = tmp_path / "긴 회의.m4a"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=150",
                    str(src)], check=True)
    att.remove(rec["id"])
    rec = att.add_bytes("긴 회의.m4a", src.read_bytes())
    orch.stt = SttClient("http://stt/v1", "m", http=httpx.Client(transport=httpx.MockTransport(slow)))
    gen = orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec])
    async for event in gen:
        if event["type"] == "transcribe_progress":
            break
    await gen.aclose()                                                # 앱이 연결을 끊음
    await asyncio.sleep(1.5)                                          # 멈추지 않으면 이 사이에 5조각을 다 보낸다
    assert att.get(rec["id"]) is None
    assert len(calls) <= 2                                            # 남은 조각을 계속 보내지 않는다


async def test_audio_turn_does_not_send_earlier_history(store, conv, tmp_path):
    # 같은 방에서 다시 정리하면 앞 회의록을 베꼈다(10/27): 녹음 턴은 그 녹음만 보고 정리한다
    store.add_message(conv, {"role": "user", "content": "@매니저 지난 회의 정리"})
    store.add_message(conv, {"role": "assistant", "content": "옛 회의록: 결정 — 쿠폰 여러 장 허용"})
    orch, llm, _, rec = _audio_setup(store, tmp_path, [TurnEnd("정리", [])], [{"text": "가"}])
    await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    messages, _ = llm.calls[0]
    assert all("옛 회의록" not in str(m.get("content")) for m in messages)
    assert "[00:00] 가" in messages[-1]["content"]


async def test_audio_turn_passes_diarizer_and_notes_fallback(store, conv, tmp_path):
    from agent_host.diarize import Turn

    orch, llm, _, rec = _audio_setup(store, tmp_path, [TurnEnd("정리", [])], [{"text": "가"}, {"text": "나"}])
    orch.diarizer = lambda wav: [Turn(0, 20, 1), Turn(20.5, 40, 2)]
    await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    assert "화자 1: 가" in llm.calls[0][0][-1]["content"] and "화자 2: 나" in llm.calls[0][0][-1]["content"]


async def test_audio_turn_diarizer_failure_is_noted(store, conv, tmp_path):
    orch, llm, _, rec = _audio_setup(store, tmp_path, [TurnEnd("정리", [])], [{"text": "가"}, {"text": "나"}])

    def broken(wav):
        raise RuntimeError("모델 오류")

    orch.diarizer = broken
    await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    assert "화자 구분 없이 받아썼어요" in llm.calls[0][0][-1]["content"]


async def test_stt_prompt_off_by_default(store, conv, tmp_path):
    orch, _, _, rec = _audio_setup(store, tmp_path, [TurnEnd("정리", [])], [{"text": "가"}])
    assert orch.stt_prompt is False
    await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))


async def test_audio_turn_gives_transcript_to_tool_context(store, conv, tmp_path):
    from agent_host.llm import ToolCall

    seen = {}

    @tool
    def draft_minutes(ctx: ToolContext, minutes: dict) -> dict:
        """시험용."""
        seen["turn"] = ctx.turn
        return {"summary": "ok", "table": None}

    orch, _, _, rec = _audio_setup(store, tmp_path, [TurnEnd("", [ToolCall("c1", "tracker__draft_minutes", '{"minutes": {}}')]),
                                                     TurnEnd("정리", [])], [{"text": "가"}])
    orch.registry.agents["tracker"] = Agent(id="tracker", name="작업 도구", description="",
                                            tools=[list_tasks, search_tasks, create_task, draft_minutes])
    await collect(orch.run_turn(conv, "@매니저 회의 정리해 줘", "non_dev", audio=[rec]))
    assert seen["turn"]["transcript"].startswith("[00:00] 가") and seen["turn"]["duration"] > 0


async def test_next_turn_draft_uses_earlier_meeting_material(store, conv, tmp_path):
    # 글 메모는 «먼저 묻기» 다음 턴에 회의록을 만든다. 그 턴의 말(«응 남겨 줘»)이 아니라 앞의 메모를 근거로(10/27 검토)
    from agent_host.llm import ToolCall

    seen = {}

    @tool
    def draft_minutes(ctx: ToolContext, minutes: dict) -> dict:
        """시험용."""
        seen["turn"] = ctx.turn
        return {"summary": "ok", "table": None}

    orch, llm = make(store, [route("meeting"), TurnEnd("정리했어요. 이슈로 남길까요?", []), route("meeting"),
                             TurnEnd("", [ToolCall("c1", "tracker__draft_minutes", '{"minutes": {}}')]), TurnEnd("남겼어요", [])])
    orch.registry.agents["tracker"] = Agent(id="tracker", name="작업 도구", description="",
                                            tools=[list_tasks, search_tasks, create_task, draft_minutes])
    await collect(orch.run_turn(conv, "회의 메모 정리해 줘: 쿠폰은 한 장만 쓰기로 했다. 현우가 PR 을 올린다.", "non_dev"))
    await collect(orch.run_turn(conv, "응 남겨 줘", "non_dev"))
    assert "쿠폰은 한 장만" in seen["turn"]["transcript"]


async def test_빠진_정보_확인은_같은_사람의_앞선_말도_본다(store, conv):
    """10/28 S1-pm-bug-05: 앞 말에 «아이폰 · 매번»을 다 말하고 «이거 이슈로 올려 주세요»라고 하자
    지금 말만 본 빠진 정보 확인이 기기 · 재현 · 빈도가 모두 없다고 했다(3번 모두)."""
    orch, llm = make(store, [route("chat"), TurnEnd("네", []),
                             route("request"), TurnEnd('{"kind":"bug","present":["device","steps","when"]}', []),
                             TurnEnd("초안을 만들게요", [])])
    await collect(orch.run_turn(conv, "결제에서 쿠폰 쓰면 두 배로 빠져요. 아이폰이고 매번 그래요.", "non_dev", author="jisoo"))
    await collect(orch.run_turn(conv, "이거 이슈로 올려 주세요", "non_dev", author="jisoo"))
    missing_input = next(m for messages, _ in llm.calls for m in messages
                         if m["role"] == "user" and "이거 이슈로 올려 주세요" in m["content"] and "앞선 말" in m["content"])
    assert "아이폰이고 매번" in missing_input["content"]


async def test_앞선_말이_없으면_빠진_정보_확인은_지금_말만(store, conv):
    orch, llm = make(store, [route("request"), TurnEnd('{"kind":"bug","present":["device","steps","when"]}', []),
                             TurnEnd("초안", [])])
    await collect(orch.run_turn(conv, "아이폰에서 로그인 버튼이 매번 안 눌려요", "non_dev"))
    assert llm.calls[1][0][-1]["content"] == "아이폰에서 로그인 버튼이 매번 안 눌려요"


# ---------- 코드 규칙 ②: 글 메모를 처음 받은 턴에는 저장 도구를 주지 않는다(10/28 서버 모델) ----------

async def test_글_메모를_처음_받은_턴에는_회의록_저장_도구가_없다(store, conv):
    """서버 모델이 P-meeting-1(글 메모 정리)에서 «정리해 보여 주고 묻기» 대신 3번 모두 바로 저장 도구를 불렀다."""
    orch, llm = make(store, [route("meeting"), TurnEnd("정리했어요. 이슈로 남길까요?", []),
                             route("meeting"), TurnEnd("남길게요", [])])
    await collect(orch.run_turn(conv, "회의 정리해 줘. 쿠폰은 한 주문에 1장만 쓰기로 했어요", "non_dev"))
    first = tool_names(llm.calls[1][1])
    await collect(orch.run_turn(conv, "응 이슈로 남겨 줘", "non_dev"))
    second = tool_names(llm.calls[3][1])
    assert "tracker__create_task" not in first and "tracker__create_task" in second


# ---------- 코드 규칙 ③: 한 턴에 같은 조회를 다시 부르면 실행하지 않고 앞 결과로 답하게 한다(10/28 서버 모델) ----------

async def test_같은_조회를_다시_부르면_실행하지_않고_앞_결과로_답하라고_한다(store, conv):
    """서버 모델이 진행 답변 · 통역에서 같은 찾기를 되풀이하다 도구 8번 상한에 걸려 멈췄다(5번)."""
    again = lambda i: ToolCall(f"c{i}", "tracker__search_tasks", '{"query": "쿠폰"}')   # noqa: E731
    other = ToolCall("c9", "tracker__search_tasks", '{"query": "배송비"}')
    orch, _ = make(store, [route("status"), TurnEnd("", [again(1)]), TurnEnd("", [again(2)]), TurnEnd("", [other]),
                           TurnEnd("쿠폰 일은 끝났어요", [])])
    events = await collect(orch.run_turn(conv, "쿠폰 버그 어떻게 됐어요?", "non_dev"))
    results = [e for e in events if e["type"] == "tool_result"]
    assert ran == ["search", "search"]   # «쿠폰» 한 번 · «배송비» 한 번
    assert results[1]["ok"] and "이미 같은 조회" in results[1]["summary"]
    assert events[-1] == {"type": "done"} and not any(e["type"] == "error" for e in events)


async def test_가리키는_말만_있으면_분류와_상관없이_되묻기로(store, conv):
    orch, llm = make(store, [route("request"), TurnEnd("어떤 걸 봐 드릴까요?", [])])
    events = await collect(orch.run_turn(conv, "이거 좀 봐 주세요", "non_dev"))
    assert next(e for e in events if e["type"] == "route")["intent"] == "unclear"
    assert len(llm.calls) == 2   # 분류 · 되묻기 노드(빠진 정보 확인을 부르지 않음)


async def test_글_메모_첫_턴은_칸_이름_없이_사람이_읽는_목록으로_쓰라고_한다(store, conv):
    """규칙 ② 뒤 서버 모델이 정리 글에 «owner=현우 · time=00:00» 처럼 회의록 칸 이름을 그대로 썼다(10/28)."""
    orch, llm = make(store, [route("meeting"), TurnEnd("정리했어요", []), route("meeting"), TurnEnd("남길게요", [])])
    await collect(orch.run_turn(conv, "회의 정리해 줘. 쿠폰은 1장만", "non_dev"))
    await collect(orch.run_turn(conv, "응 남겨 줘", "non_dev"))
    first, second = llm.calls[1][0][0]["content"], llm.calls[3][0][0]["content"]
    assert "칸 이름" in first and "칸 이름" not in second


# ---------- 진행 답변 규칙(10/28 서버 모델) ----------

async def test_목록을_물으면_진행_보고로_분류돼도_진행_답변으로(store, conv):
    """서버 모델이 «지금 열려 있는 일 전부 알려 줘»를 진행 보고(보내기)로 분류했다(P-status-4 6번 모두)."""
    orch, _ = make(store, [route("report"), TurnEnd("열린 일은 이래요", [])])
    events = await collect(orch.run_turn(conv, "지금 열려 있는 일 전부 알려 줘", "non_dev"))
    assert next(e for e in events if e["type"] == "route")["intent"] == "status"


async def test_보내_달라는_말이_있으면_진행_보고_그대로(store, conv):
    orch, _ = make(store, [route("report"), TurnEnd("보낼게요", [])])
    events = await collect(orch.run_turn(conv, "남은 일 팀에 진행 보고로 남겨 줘", "non_dev"))
    assert next(e for e in events if e["type"] == "route")["intent"] == "report"


async def test_일정을_묻는데_답에_없으면_확인_필요_한_줄을_붙여_남긴다(store, conv):
    orch, _ = make(store, [route("status"), TurnEnd("", [ToolCall("c1", "tracker__search_tasks", '{"query": "정렬"}')]),
                           TurnEnd("#6 주문 내역 정렬 — 열림", [])])
    events = await collect(orch.run_turn(conv, "주문 내역 정렬은 언제 나와요?", "non_dev"))
    text = "".join(e["text"] for e in events if e["type"] == "text_delta")
    assert text.startswith("#6 주문 내역 정렬 — 열림") and "확인이 필요" in text
    saved = [m for m in store.messages(conv) if m["role"] == "assistant" and m.get("content")][-1]
    assert "확인이 필요" in saved["content"]


async def test_진행_답변이_아니면_일정_줄을_붙이지_않는다(store, conv):
    orch, _ = make(store, [route("chat"), TurnEnd("내일이에요", [])])
    events = await collect(orch.run_turn(conv, "회의 언제예요?", "non_dev"))
    assert "확인이 필요" not in "".join(e["text"] for e in events if e["type"] == "text_delta")


# ---------- 규칙 ⑤: 통역 · 진행 답변에는 구성원 목록을 넘기지 않는다(10/28 서버 모델) ----------

CONTEXT = ("당신은 «쇼핑앱» 프로젝트에 붙은 전담 매니저다.\n구성원: 지수(비개발자 · 기획), 현우(개발자 · 개발), 서연(비개발자 · 디자인)\n"
           "지금 말하는 사람: 지수(비개발자 · 기획). 이 사람의 직군에 맞는 말로 답한다.\n"
           "작업 도구(사람마다): 지수 Notion(연결 대상 없음), 현우 GitHub o/r, 서연 Slack(연결 대상 없음)")


def member_workspace():
    class Workspace:
        def project_of(self, conv):
            return {"id": "p1"}

        def prompt(self, conv, author):
            return CONTEXT

        def for_llm(self, messages):
            return [{k: v for k, v in m.items() if k in ("role", "content")} for m in messages]

        def tracker(self, project, author):
            class T:
                def similar_items(self, text, limit=3):
                    return []
            return T()

        lookup_tracker = tracker
    return Workspace()


async def test_통역_노드에는_구성원_목록을_넘기지_않는다(store, conv):
    """서버 모델이 통역 비개발자 답에 «현우(개발자)가 작업해야»처럼 조회 결과에 없는 담당을 붙였다(3번에 5건).
    이름을 지시문의 구성원 목록에서 가져왔다. 말한 사람은 남긴다."""
    reg = Registry(agents={"tracker": TRACKER, "fileflow": FILEFLOW})
    llm = FakeLLM([route("change"), TurnEnd("정한 이유는 이래요", [])])
    orch = Orchestrator(reg, PRESETS, store, llm, ApprovalBroker(), flow=True, workspace=member_workspace())
    await collect(orch.run_turn(conv, "쿠폰 여러 장 같이 쓰게 해 주세요", "non_dev"))
    system = llm.calls[-1][0][0]["content"]
    assert "구성원:" not in system and "작업 도구(사람마다):" not in system and "현우" not in system
    assert "지금 말하는 사람: 지수" in system


async def test_회의_정리_노드는_구성원_목록을_그대로_받는다(store, conv):
    reg = Registry(agents={"tracker": TRACKER, "fileflow": FILEFLOW})
    llm = FakeLLM([route("meeting"), TurnEnd("정리했어요", [])])
    orch = Orchestrator(reg, PRESETS, store, llm, ApprovalBroker(), flow=True, workspace=member_workspace())
    await collect(orch.run_turn(conv, "회의 정리해 줘. 쿠폰은 1장만", "non_dev"))
    assert "구성원: 지수" in llm.calls[-1][0][0]["content"]


async def test_통역_진행_답변의_첫_호출만_도구를_꼭_부르게_한다(store, conv):
    """서버 모델이 통역에서 검색 도구를 부르지 않고 «"쿠폰"으로 찾아봤지만 없음»이라고 썼다(10/28 S4-1, 3번 중 2번).
    첫 호출은 tool_choice=required, 도구 결과를 읽고 답하는 다음 호출은 자유. 다른 노드는 건드리지 않는다."""
    orch, llm = make(store, [route("change"), TurnEnd("", [ToolCall("c1", "tracker__search_tasks", '{"query": "쿠폰"}')]),
                             TurnEnd("정한 이유는 #8 이에요", []),
                             route("chat"), TurnEnd("안녕하세요", [])])
    await collect(orch.run_turn(conv, "쿠폰 여러 장 같이 쓰게 해 주세요", "non_dev"))
    await collect(orch.run_turn(conv, "고마워요", "non_dev"))
    choices = [(m or {}).get("tool_choice") for m in llm.metas]
    assert choices == [None, "required", None, None, None]   # 분류 · 통역 첫 호출 · 통역 답 · 분류 · 일반 대화


async def test_비개발자에게는_답과_조회_결과의_이슈를_등록한_문제로(store, conv):
    look = ToolCall("c1", "tracker__search_tasks", '{"query":"쿠폰 이슈"}')
    orch, _ = make(store, [route("change"), TurnEnd("", [look]), TurnEnd("관련 이슈는 #8이에요", [])])
    events = await collect(orch.run_turn(conv, "쿠폰 여러 장 쓰게 해 주세요", "non_dev"))
    said = "".join(e["text"] for e in events if e["type"] == "text_delta")
    result = next(e for e in events if e["type"] == "tool_result")
    assert said == "관련 등록한 문제는 #8이에요" and result["summary"] == "찾음 쿠폰 등록한 문제"
    saved = store.messages(conv)
    assert saved[-1]["content"] == "관련 등록한 문제는 #8이에요"
    assert "등록한 문제" in next(m for m in saved if m["role"] == "tool")["content"]


async def test_개발자에게는_이슈를_그대로(store):
    conv = store.create_conversation("dev")["id"]
    orch, _ = make(store, [route("chat"), TurnEnd("관련 이슈는 #8이에요", [])])
    events = await collect(orch.run_turn(conv, "관련 거 있어?", "dev"))
    assert "".join(e["text"] for e in events if e["type"] == "text_delta") == "관련 이슈는 #8이에요"


async def test_접수의_비슷한_이슈_찾기는_이슈가_있는_도구에서(store, conv):
    """10/30: 비개발자의 이슈는 개발자 도구에 생긴다(#157). 비슷한 이슈도 말한 사람 도구가 아니라 그곳에서 찾는다."""
    from agent_host.trackers import Item

    class Tracker:
        def __init__(self, key):
            self.key = key

        def similar_items(self, text, limit=3):
            return [Item(self.key, "쿠폰 금액 오류", "u", "열림")]

    class Workspace:
        def project_of(self, conv):
            return {"id": "p1"}

        def prompt(self, conv, author):
            return ""

        def for_llm(self, messages):
            return [{k: v for k, v in m.items() if k in ("role", "content")} for m in messages]

        def tracker(self, project, author):
            return Tracker("p-1")          # 말한 사람(Notion)의 기록

        def lookup_tracker(self, project, author):
            return Tracker("#2")           # 이슈가 있는 개발자 도구

    reg = Registry(agents={"tracker": TRACKER, "fileflow": FILEFLOW})
    llm = FakeLLM([route("request"), TurnEnd('{"kind":"bug","present":["device","steps","expected","screen","when"]}', []),
                   TurnEnd("초안을 만들게요", [])])
    orch = Orchestrator(reg, PRESETS, store, llm, ApprovalBroker(), flow=True, workspace=Workspace())
    await collect(orch.run_turn(conv, "아이폰에서 쿠폰 쓰면 매번 금액이 이상해요", "non_dev"))
    node_prompt = llm.calls[2][0][0]["content"]
    assert "#2 쿠폰 금액 오류" in node_prompt and "p-1" not in node_prompt
