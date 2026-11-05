"""대화 한 턴: LLM ↔ 도구 ↔ 승인.

규칙 두 가지가 이 파일의 중심이다.
- `requires_approval` 도구는 사용자가 승인하기 전에 절대 실행하지 않는다.
- 도구 하나가 실패해도(없는 도구, 깨진 인자, 예외) 턴은 이어간다. 실패는 LLM에 결과로
  돌려줘서 사용자에게 설명하게 한다.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from contextvars import ContextVar
from collections.abc import AsyncIterator

from pydantic import ValidationError

from agent_host import prompts
from agent_host.approvals import ApprovalBroker
from agent_host.attachments import content_for_llm
from agent_host.call_log import call_meta, set_call_meta
from agent_host.flow import (DATE_NOTE, NODES, Node, Route, allowed, already_asked, answering_question, ask_missing,
                             asks_list, check_missing, classify, missing_input, needs_date_note, only_pointing,
                             similar_block)
from agent_host.llm import LLM, LLMError, ToolCall, TurnEnd
from agent_host.project import without_members
from agent_host.plainwords import PlainIssueStream, plain_issue
from agent_host.presets import DEFAULT_PRESET, Preset
from agent_host.registry import SEPARATOR, Registry
from agent_host.spec import ToolContext, ToolError
from agent_host.trace import TraceLog, TurnTrace
from agent_host.transcribe import UNAVAILABLE, SttClient, SttUnavailable, TranscribeError, stt_prompt, transcribe
from agent_host.store import Store, effective_settings, missing_required

# 글 메모 첫 턴 · 규칙 ⑤ · 첫 호출 도구 필수의 값은 host/prompts/nodes/*/rules.yaml(목록: host/prompts/README.md)
MEMO_FIRST_TURN = prompts.text("nodes/meeting/memo_first_turn")   # 글 메모 첫 턴에 지시문 끝에 붙이는 줄
MEMO_WRITE_TOOLS = tuple(prompts.rules("nodes/meeting")["memo_write_tools"])   # 글 메모 첫 턴에 빼는 도구
NO_MEMBER_NODES = tuple(n for n in NODES if prompts.rules(f"nodes/{n}").get("no_members"))   # 규칙 ⑤: 구성원 목록 없이 답하는 노드
MUST_LOOKUP_NODES = tuple(n for n in NODES if prompts.rules(f"nodes/{n}").get("must_lookup"))   # 첫 호출에 도구를 꼭 부르는 노드


def _result(ok: bool, summary: str = "", table=None, error: str | None = None, denied: bool = False) -> dict:
    return {"ok": ok, "summary": summary, "table": table, "error": error, "denied": denied}


def _fail(error: str) -> dict:
    return _result(False, summary=error, error=error)


class Orchestrator:
    def __init__(
        self,
        registry: Registry,
        presets: dict[str, Preset],
        store: Store,
        llm: LLM,
        approvals: ApprovalBroker,
        max_tool_calls: int = 8,
        workspace=None,
        client: str = "local-host",
        flow: bool = False,
        tracer: TraceLog | None = None,
        stt: SttClient | None = None,
        attachments=None,
        diarizer=None,
        stt_prompt: bool = False,
    ):
        self.registry = registry
        self.presets = presets
        self.store = store
        self.llm = _Counting(llm)   # 처리 기록용: 이 턴의 모델 호출 수 · 토큰을 센다
        self.approvals = approvals
        self.max_tool_calls = max_tool_calls
        self.workspace = workspace  # 프로젝트 맥락(구성원 · 말하는 사람 · 채널 · 보관소)과 도구 창구
        self.client = client        # 모델 호출 기록에 남는 «보낸 쪽»(로컬 호스트 · 서버 호스트)
        self.flow = flow  # 켜면 한 턴을 의도 분류 → 작업 노드로 나눈다(docs/superpowers/specs/2026-10-26-core-flow-design.md)
        self.tracer = tracer        # 경로 기록(턴마다 한 줄). 없으면 남기지 않는다
        self.stt = stt              # 회의 녹음 받아쓰기 엔진. 없으면 녹음 턴은 «서버가 꺼져 있어요»
        self.attachments = attachments  # 받아쓴 녹음을 지울 첨부 보관소
        self.diarizer = diarizer    # 화자 구분(녹음 → 화자 구간). 없으면 쉼에서 자르고 화자를 붙이지 않는다
        # 받아쓰기 처음 문맥(이름 · 팀 용어). vLLM Whisper turbo 에서는 넣으면 «를, 를, 를…»로 무너져(10/27 실측) 기본은 끔
        self.stt_prompt = stt_prompt
        self._states: dict[str, dict] = {}

    def state_for(self, agent_id: str) -> dict:
        return self._states.setdefault(agent_id, {})

    async def run_turn(self, conversation_id: str, text: str, preset_id: str,
                       author: str | None = None, images: list[dict] | None = None,
                       audio: list[dict] | None = None) -> AsyncIterator[dict]:
        """한 턴. 설정 «처리 기록 보기»(turn_log)가 켜져 있으면 끝날 때(done 직전) 처리 기록을 보내고 대화에 남긴다 —
        어느 직원 · 단계가 맡았는지, 모델을 몇 번 부르고 토큰을 얼마나 썼는지, 어떤 도구를 불렀는지(10/29 시연용)."""
        logging = self.store.get_config("turn_log") == "on"
        used = {"calls": 0, "prompt": 0, "completion": 0, "known": False, "steps": []}
        # STT · 임베딩 호출 기록(#187)이 «누가 · 직무 · 대화»를 여기서 꺼낸다. 계정 조회가 실패해도 아무것도 정해 두지 않게 먼저 한다
        account = self.store.get_account(author) if author else None
        who = set_call_meta({"account": author, "role": account["role"] if account else None,
                             "conversation": conversation_id})
        token = _USAGE.set(used)
        started, route, tools = time.monotonic(), None, []
        turn = self._run_turn(conversation_id, text, preset_id, author, images, audio)
        try:
            async for event in turn:
                if not logging:
                    pass
                elif event["type"] == "route":
                    route = event
                elif event["type"] == "tool_call":
                    tools.append(_tool_name(event.get("agent"), event.get("tool")))
                elif event["type"] == "done":
                    log = _turn_log(route, used, tools, started)
                    self.store.add_message(conversation_id, {"role": "turn_log", **log})
                    yield {"type": "turn_log", **log}
                yield event
        finally:
            await turn.aclose()
            for var, tok in ((_USAGE, token), (call_meta, who)):
                try:
                    var.reset(tok)
                except ValueError:   # 앱이 연결을 끊어 다른 맥락에서 닫힐 때
                    pass

    async def _run_turn(self, conversation_id: str, text: str, preset_id: str,
                        author: str | None = None, images: list[dict] | None = None,
                        audio: list[dict] | None = None) -> AsyncIterator[dict]:
        conv = self.store.get_conversation(conversation_id)
        if conv is not None and conv["preset_id"] != preset_id:
            self.store.set_preset(conversation_id, preset_id)
        preset = self.presets.get(preset_id) or self.presets[DEFAULT_PRESET]
        message = {"role": "user", "content": text}
        if author:
            message["author"] = author
        if images:
            message["images"] = images  # 첨부 이미지와 OCR로 읽은 글자
        failure = None
        if audio:
            # 녹음 턴: 분류하지 않고 회의 정리로 간다. 받아쓰기는 메시지를 저장하기 전에 끝낸다(받아쓴 글을 함께 남긴다)
            yield {"type": "route", "intent": "meeting", "node": "meeting", "reason": "녹음 첨부"}
            heard = None
            members = (self.workspace.project_of(conv) or {}).get("members", []) if self.workspace else []
            listening = self._transcribe(audio[0], [m.get("name", "") for m in members if isinstance(m, dict)])
            try:
                async for event in listening:
                    if event["type"] == "transcript":
                        heard = event["result"]
                    elif event["type"] == "error":
                        failure = event
                    else:
                        yield event
            finally:
                await listening.aclose()   # 앱이 연결을 끊어도 받아쓰기를 멈추고 녹음을 지운다
            message["audio"] = {"name": audio[0].get("name", ""), "duration": heard.duration if heard else None,
                                "engine": heard.engine if heard else None, "failed": heard.failed() if heard else None}
            if heard:
                message["transcript"] = heard.text()
        # 녹음 턴은 그 녹음만 보고 정리한다. 같은 방의 앞 회의록을 넘기면 모델이 그대로 베낀다(10/27 실측)
        since = len(self.store.messages(conversation_id)) if audio else 0
        self.store.add_message(conversation_id, message)
        self.store.set_title_if_empty(conversation_id, text.strip()[:30])
        tools = self._tools_for(preset)
        project = self.workspace.project_of(conv) if self.workspace else None
        context = self.workspace.prompt(conv, author) if self.workspace else ""
        system = f"{preset.system_prompt}\n\n{context}" if context else preset.system_prompt
        # 이 턴의 재료: 회의 정리 도구(draft_minutes)가 근거 문장을 받아쓴 글 · 붙인 메모에서 확인한다
        turn = self._meeting_material(conversation_id, message)
        place = {"project": project, "author": author, "turn": turn}
        account = self.store.get_account(author) if author else None
        # 게이트웨이 기록용: 첫 호출은 «매니저/프리셋», 도구를 부른 뒤의 호출은 «after/직원.도구»
        meta = {"client": self.client, "account": author, "role": account["role"] if account else None,
                "task": f"manager/{preset.id}", "conversation": conversation_id}
        trace = TurnTrace(conversation_id, author, meta["role"], account.get("title") if account else None, text,
                          node=meta["task"])

        node = None
        related: list = []
        if audio:
            route = Route("meeting", "녹음 첨부", 1.0)
            node = NODES["meeting"]
            trace.flow, trace.intent, trace.confidence = "nodes", route.intent, route.confidence
            trace.node, trace.prompt_version = node.id, node.label
            self.store.add_message(conversation_id, {"role": "route", "intent": route.intent, "node": node.id,
                                                     "reason": route.reason, "asked": []})
            if failure:
                trace.see(failure)
                self._write_trace(trace)
                yield failure
                yield {"type": "done"}
                return
        elif self.flow:
            # 2 의도 분류 → 노드. 요청 정리 노드는 빠진 정보를 한 대화에 한 번만 되묻는다
            asked: list[str] = []
            _checked_missing = False
            try:
                # 관련 항목은 한 턴에 한 번 찾아 분류(결정 변경 알아보기) · 되묻기 · 요청 정리 노드(비슷한 이슈)에 같이 쓴다.
                # 되물은 질문에 답하는 턴은 처음 요청 글도 함께 넣어 찾는다 — «아이폰이고 매번 그래요»만으로는 못 찾았다(10/29 S1-2)
                history = self.store.messages(conversation_id)[:-1]
                answering = answering_question(history)
                query = content_for_llm(message)
                if answering:
                    asked_about = [content_for_llm(m) for m in history if m.get("role") == "user" and m.get("author") == author]
                    query = "\n".join([*asked_about[-1:], query])
                related = await self._similar(project, author, query)
                route = await classify(self.llm, content_for_llm(message), self._role_label(preset, author), meta,
                                       related=related)
                if route.intent in ("unclear", "chat") and answering:
                    # 분류는 지금 말 하나만 본다. 직전에 빠진 정보를 물었으면 이 말은 그 답이라 요청 정리로 이어 간다.
                    # 짧은 답(아이폰이에요)은 chat으로 자신 있게, 형식이 깨지면 확신도 없는 unclear로 온다.
                    # 다른 일(status 등)을 분명히 고르면 화제를 바꾼 것이라 그대로 둔다. 원치 않는 이슈는 승인 카드에서 거절된다
                    route = Route("request", "되물은 질문에 답함", route.confidence)
                if not message.get("images") and only_pointing(message.get("content") or ""):
                    # «이거 좀 봐 주세요»: 무엇을 원하는지 글에 없다. 서버 모델은 요청 · 대화로 분류했다(10/28) — 코드가 되묻기로
                    route = Route("unclear", "가리키는 말만 있음", route.confidence)
                if route.intent in ("report", "chat", "unclear") and asks_list(message.get("content") or ""):
                    # «지금 열려 있는 일 전부 알려 줘»: 목록을 묻는 말이다. 서버 모델은 진행 보고(보내기)로 분류했다(10/28)
                    route = Route("status", "목록을 묻는 말", route.confidence)
                node = NODES[route.intent]
                if route.intent == "request" and not already_asked(self.store.messages(conversation_id)):
                    earlier = [content_for_llm(m) for m in self.store.messages(conversation_id)[:-1]
                               if m.get("role") == "user" and m.get("author") == author]
                    _, asked = await check_missing(self.llm, missing_input(content_for_llm(message), earlier), meta)
                    _checked_missing = True
            except LLMError as e:
                error = {"type": "error", "message": str(e), "retryable": e.retryable}
                trace.flow, trace.node = "nodes", None   # 분류 전에 멈춤
                trace.see(error)
                self._write_trace(trace)
                yield error
                yield {"type": "done"}
                return
            # 경로 기록: 분류 결과를 그대로 옮긴다(route 이벤트 모양은 바꾸지 않는다)
            trace.flow, trace.intent, trace.confidence = "nodes", route.intent, route.confidence
            trace.node, trace.prompt_version, trace.missing = node.id, node.label, list(asked)
            trace.llm_calls += 2 if _checked_missing else 1   # 분류 · 빠진 정보 판단
            self.store.add_message(conversation_id, {"role": "route", "intent": route.intent, "node": node.id,
                                                     "reason": route.reason, "asked": asked})
            if (used := _USAGE.get()) is not None:
                used["confidence"] = route.confidence   # 처리 기록에만(경로 이벤트 모양은 그대로)
            yield {"type": "route", "intent": route.intent, "node": node.id, "reason": route.reason}
            if asked:
                question = ask_missing(asked, related)
                yield {"type": "text_delta", "text": question}
                self.store.add_message(conversation_id, {"role": "assistant", "content": question})
                trace.result = "asked"
                self._write_trace(trace)
                yield {"type": "done"}
                return
        if node is not None:
            if node.id in NO_MEMBER_NODES and context:
                # 규칙 ⑤: 통역 · 진행 답변에는 구성원 목록을 넘기지 않는다. 서버 모델이 조회 결과에 없는 담당 이름을
                # 이 목록에서 골라 붙였다(10/28). 이름은 사람 말 · 조회 결과에 나온 것만 쓰게 된다
                system = f"{preset.system_prompt}\n\n{without_members(context)}"
            system = f"{system}\n\n{node.prompt}"
            if node.id == "request":
                # 요청 정리 판 5: 비슷한 이슈는 코드가 찾아 넣는다. 모델은 검색하지 않고, 묻지 않고 카드까지 간다(10/29 A 정책)
                system = f"{system}\n\n{similar_block(related)}"   # 노드 지시문이 이 이름으로 가리키므로 바꾸지 않는다(답은 아래에서 바꾼다)
            meta["task"] = f"node/{node.id}"
            tools = [t for t in tools if allowed(node, t["function"]["name"])]
            if node.id == "meeting" and self._first_memo_turn(conversation_id, message):
                # 글 메모는 먼저 정리해 보여 주고 묻는다(지시문). 서버 모델은 이 지시를 따르지 않고 바로 저장했다(10/28) —
                # 처음 받은 턴에는 저장 도구를 주지 않아 물을 수밖에 없게 한다. 다음 턴(«남겨 줘»)부터 준다
                tools = [t for t in tools if t["function"]["name"] not in MEMO_WRITE_TOOLS]
                system = f"{system}\n{MEMO_FIRST_TURN}"

        opened: list[str] = []
        unanswered: list[str] = []  # 이번 LLM 응답의 도구 호출
        started: set[str] = set()  # 실행을 시작한 도구 호출
        answered: set[str] = set()  # 결과를 저장한 도구 호출
        calls_made = 0
        looked: set[tuple[str, str]] = set()  # 이번 턴에 실행한 조회(도구 이름, 인자)
        # 통역 · 진행 답변 첫 호출은 도구를 꼭 부르게 한다. 서버 모델이 검색하지 않고 «찾아봤지만 없음»이라고 썼다(10/28 S4-1)
        must_look = node is not None and node.id in MUST_LOOKUP_NODES and bool(tools)
        try:
            while True:
                messages = [{"role": "system", "content": system}]
                messages += self._for_llm(self.store.messages(conversation_id)[since:])
                end = None
                trace.llm_calls += 1
                try:
                    call_meta = {**meta, "tool_choice": "required"} if must_look else dict(meta)
                    must_look = False
                    # 비개발자에게는 «이슈»를 «등록한 문제»로 바꿔 보낸다(10/29, 지시문만으로는 남았다)
                    plain = PlainIssueStream() if preset.id == "non_dev" else None
                    async for part in self.llm.stream(messages, tools, meta=call_meta):
                        if isinstance(part, str):
                            part = plain.feed(part) if plain else part
                            if part:
                                yield {"type": "text_delta", "text": part}
                        else:
                            end = part
                    rest = plain.flush() if plain else ""
                    if rest:
                        yield {"type": "text_delta", "text": rest}
                    if plain and end is not None:
                        end = TurnEnd(plain_issue(end.text), end.tool_calls)
                except LLMError as e:
                    error = {"type": "error", "message": str(e), "retryable": e.retryable}
                    trace.see(error)
                    yield error
                    yield {"type": "done"}
                    return

                if not end.tool_calls and node is not None and node.id == "status" and needs_date_note(
                        message.get("content") or "", end.text):
                    # 일정을 물었는데 날짜도 «확인 필요»도 없이 끝냈다(10/28 서버 모델) — 코드가 한 줄 붙인다
                    note = f"\n\n{DATE_NOTE}" if end.text else DATE_NOTE
                    yield {"type": "text_delta", "text": note}
                    end = TurnEnd(end.text + note, end.tool_calls)
                self.store.add_message(conversation_id, _assistant_message(end.text, end.tool_calls))
                if not end.tool_calls:
                    yield {"type": "done"}
                    return

                unanswered = [c.id for c in end.tool_calls]
                meta["task"] = "after/" + ",".join(c.name.replace(SEPARATOR, ".") for c in end.tool_calls)
                for tool_call in end.tool_calls:
                    calls_made += 1
                    if calls_made > self.max_tool_calls:
                        error = {"type": "error", "message": "도구 호출이 너무 많아 멈췄다", "retryable": False}
                        trace.see(error)
                        yield error
                        yield {"type": "done"}
                        return
                    async for event in self._run_call(conversation_id, tool_call, preset, opened, started, answered,
                                                      place, node, looked):
                        trace.see(event)
                        yield event
        finally:
            self._write_trace(trace)
            # 연결이 끊기면 대기 중인 승인은 거절로 끝낸다. 실행되지 않는 쪽이 안전하다
            self.approvals.deny_all(opened)
            # 결과 없는 도구 호출이 기록에 남으면 다음 턴에 LLM이 요청을 거부한다
            # 실행 중에 끊겨도 도구 스레드는 끝까지 돈다. 그때는 "실행되지 않음"이 거짓이다
            for call_id in unanswered:
                if call_id in answered:
                    continue
                message = (
                    "연결이 끊겨 결과를 확인하지 못함 — 실행되었을 수 있음"
                    if call_id in started
                    else "실행되지 않음 (중단됨)"
                )
                self._save_result(conversation_id, call_id, _fail(message))

    def _for_llm(self, messages: list[dict]) -> list[dict]:
        messages = [m for m in messages if m.get("role") not in ("route", "turn_log")]  # 경로 · 처리 기록은 사람용, LLM에는 보내지 않는다
        if self.workspace:
            return self.workspace.for_llm(messages)
        keys = ("role", "content", "tool_calls", "tool_call_id")
        return [{**{k: v for k, v in m.items() if k in keys}, "content": content_for_llm(m)} for m in messages]

    async def _similar(self, project: dict | None, author: str | None, text: str) -> list:
        """되묻기 전에 작업 도구에서 비슷한 항목을 찾는다(C5 10/26). 비개발자면 이슈가 있는 개발자 도구에서(10/30). 못 찾거나 도구가 없으면 빈 목록."""
        if not self.workspace or not project:
            return []
        try:
            tracker = self.workspace.lookup_tracker(project, author)   # 비개발자면 이슈가 있는 개발자 도구(10/30)
            return list(await asyncio.to_thread(tracker.similar_items, text))[:3]
        except Exception:  # noqa: BLE001 — 찾기 실패가 되묻기를 막지 않게
            return []

    def _first_memo_turn(self, conversation_id: str, message: dict) -> bool:
        """녹음 없이 글로 회의 정리를 처음 부탁한 턴인가. 이 턴의 경로 기록 바로 앞 기록이 회의 정리가 아니면 처음이다."""
        if message.get("transcript"):
            return False
        routes = [m for m in self.store.messages(conversation_id) if m.get("role") == "route"]
        return len(routes) < 2 or routes[-2].get("intent") != "meeting"

    def _meeting_material(self, conversation_id: str, message: dict) -> dict:
        """회의 정리 근거 글. 이 턴에 녹음이 있으면 그 받아쓴 글, 없으면 이 대화의 가장 최근 녹음 받아쓰기,
        그것도 없으면 최근 사람 말들(글 메모는 «먼저 묻기» 다음 턴에 회의록을 만든다 — 그 턴의 «응 남겨 줘»만 보면 안 된다)."""
        if message.get("transcript"):
            return {"transcript": message["transcript"], "duration": (message.get("audio") or {}).get("duration")}
        earlier = [m for m in self.store.messages(conversation_id) if m.get("role") == "user"][-20:]
        audio = next((m for m in reversed(earlier) if m.get("transcript")), None)
        if audio:
            return {"transcript": audio["transcript"], "duration": (audio.get("audio") or {}).get("duration")}
        texts = [content_for_llm(m) or "" for m in earlier[-6:]]
        if not earlier or earlier[-1] is not message:
            texts.append(content_for_llm(message) or "")
        return {"transcript": "\n".join(t for t in texts if t), "duration": None}

    async def _transcribe(self, record: dict, names: list[str] = ()) -> AsyncIterator[dict]:
        """녹음 하나를 받아쓴다. 진행(transcribe_progress)을 내보내고 끝에 transcript 또는 error 하나. 녹음은 끝나면 지운다."""
        stop = threading.Event()
        work = getter = None
        try:
            path = self.attachments.path(record["id"]) if self.attachments else None
            if self.stt is None:
                raise SttUnavailable(UNAVAILABLE)
            if path is None:
                raise TranscribeError("녹음 파일을 찾지 못했어요. 다시 올려 주세요")
            loop = asyncio.get_running_loop()
            progress: asyncio.Queue = asyncio.Queue()

            def on_progress(done: int, total: int) -> None:
                loop.call_soon_threadsafe(progress.put_nowait, (done, total))

            work = asyncio.ensure_future(asyncio.to_thread(transcribe, path, self.stt, on_progress, stop, self.diarizer,
                                                        stt_prompt(list(names)) if self.stt_prompt else ""))
            while True:
                getter = asyncio.ensure_future(progress.get())
                finished, _ = await asyncio.wait({work, getter}, return_when=asyncio.FIRST_COMPLETED)
                if getter in finished:
                    done, total = getter.result()
                    yield {"type": "transcribe_progress", "done": done, "total": total}
                    continue
                getter.cancel()
                await asyncio.sleep(0)   # 끝나기 직전에 넣은 진행 값까지 꺼낸다
                while not progress.empty():
                    done, total = progress.get_nowait()
                    yield {"type": "transcribe_progress", "done": done, "total": total}
                break
            yield {"type": "transcript", "result": work.result()}
        except TranscribeError as e:
            yield {"type": "error", "message": str(e), "retryable": isinstance(e, SttUnavailable)}
        finally:
            stop.set()
            if getter is not None and not getter.done():
                getter.cancel()

            def forget(_=None) -> None:
                if work is not None and work.done() and not work.cancelled():
                    work.exception()   # 멈춘 뒤의 오류는 버린다(«never retrieved» 경고 막기)
                if self.attachments:
                    try:
                        self.attachments.remove(record["id"])
                    except OSError:
                        pass   # 다른 프로그램이 잡고 있으면 다음 청소(sweep_audio)가 지운다

            if work is not None and not work.done():
                work.add_done_callback(forget)   # 스레드가 조각 하나를 끝내고 멈춘 뒤 지운다(ffmpeg 가 파일을 잡고 있을 수 있다)
            else:
                forget()

    def _write_trace(self, trace: TurnTrace) -> None:
        if self.tracer is not None:
            self.tracer.safe_write(trace.finish())

    def _role_label(self, preset: Preset, author: str | None) -> str:
        account = self.store.get_account(author) if author else None
        return f"{account['name']}({preset.name})" if account else preset.name

    def _tools_for(self, preset: Preset) -> list[dict]:
        tools = []
        for agent_id in preset.agents:
            agent = self.registry.agents.get(agent_id)
            if agent is None:
                continue
            for spec in agent.tool_specs():
                tools.append(
                    {
                        "type": "function",
                        "function": {
                            "name": f"{agent.id}{SEPARATOR}{spec.name}",
                            "description": spec.description,
                            "parameters": spec.parameters,
                        },
                    }
                )
        return tools

    async def _run_call(
        self,
        conversation_id: str,
        tool_call: ToolCall,
        preset: Preset,
        opened: list[str],
        started: set[str],
        answered: set[str],
        place: dict | None = None,
        node: Node | None = None,
        looked: set | None = None,
    ):
        agent_id, _, tool_name = tool_call.name.partition(SEPARATOR)
        try:
            args = json.loads(tool_call.arguments or "{}")
        except json.JSONDecodeError:
            args = None
        yield {
            "type": "tool_call",
            "call_id": tool_call.id,
            "agent": agent_id,
            "tool": tool_name,
            "args": args if isinstance(args, dict) else tool_call.arguments,
        }

        result = None
        found = self.registry.find_tool(tool_call.name)
        if found is None or found[0].id not in preset.agents or (node and not allowed(node, tool_call.name)):
            result = _fail(f"쓸 수 없는 도구: {tool_call.name}")
        elif not isinstance(args, dict):
            result = _fail("도구 인자가 올바른 JSON 객체가 아니다")
        else:
            agent, spec = found
            try:
                kwargs = dict(spec.args_model(**args))
            except ValidationError as e:
                result = _fail(f"잘못된 인자: {_brief(e)}")

            if result is None:
                values = effective_settings(agent, preset, self.store.saved_settings(agent.id))
                missing = missing_required(agent, values)
                if missing:
                    yield {"type": "settings_required", "agent": agent.id, "missing": missing}
                    labels = [s.label for s in agent.settings if s.key in missing]
                    result = _fail(f"설정 필요: {', '.join(labels)}")

            if result is None and looked is not None and not spec.requires_approval:
                # 같은 조회를 한 턴에 다시 부르면 실행하지 않는다. 서버 모델이 같은 찾기를 되풀이하다
                # 도구 상한(8번)에 걸려 멈췄다(10/28). 기록 도구는 승인 카드가 있어 여기서 막지 않는다
                key = (tool_call.name, json.dumps(kwargs, sort_keys=True, ensure_ascii=False, default=str))
                if key in looked:
                    result = _result(True, summary="이미 같은 조회를 했다. 다시 부르지 말고 앞의 결과로 답한다")
                looked.add(key)

            if result is None:
                ctx = ToolContext(settings=values, state=self.state_for(agent.id), services=self.workspace,
                                  **(place or {}))
                if spec.requires_approval:
                    preview = await self._call(spec.preview, ctx, kwargs, keep_view=True) if spec.preview else _result(
                        True, summary=f"{spec.name} 실행"
                    )
                    if not preview["ok"]:
                        result = preview
                    else:
                        approval_id, future = self.approvals.open(tool_call.id)
                        opened.append(approval_id)
                        yield {
                            "type": "approval_request",
                            "approval_id": approval_id,
                            "call_id": tool_call.id,
                            "summary": preview["summary"],
                            "table": preview["table"],
                            "view": preview.get("view"),
                        }
                        decision = await future
                        if not decision:
                            # 거절에 고칠 말이 실려 오면 같은 턴 · 같은 단계에서 매니저가 그 말을 받는다
                            note = getattr(decision, "note", None)
                            summary = f"사용자가 거절하고 이렇게 고쳐 달라고 했다: {note}" if note else "사용자가 거절함"
                            result = _result(False, summary=summary, denied=True)

                if result is None:
                    started.add(tool_call.id)
                    result = await self._call(spec.func, ctx, kwargs)

        if preset.id == "non_dev":   # 모델과 앱이 받는 조회 결과도 «이슈» 대신 «등록한 문제»
            result = _plain_result(result)
        # 먼저 저장한다. 보내는 도중 끊겨도 기록은 실제 결과와 같아야 한다
        self._save_result(conversation_id, tool_call.id, result)
        answered.add(tool_call.id)
        yield {"type": "tool_result", "call_id": tool_call.id, **result}

    @staticmethod
    async def _call(func, ctx: ToolContext, kwargs: dict, keep_view: bool = False) -> dict:
        try:
            out = await asyncio.to_thread(func, ctx, **kwargs)
        except ToolError as e:
            return _fail(str(e))
        except Exception as e:  # 도구 버그가 호스트를 죽이면 안 된다
            return _fail(f"도구 오류: {type(e).__name__}: {e}")
        result = _result(True, summary=out.get("summary", ""), table=out.get("table"))
        if keep_view and out.get("view") is not None:   # view는 승인 카드용이다. 기록 · 모델에는 싣지 않는다
            result["view"] = out["view"]
        return result

    def _save_result(self, conversation_id: str, call_id: str, result: dict) -> None:
        self.store.add_message(
            conversation_id,
            {"role": "tool", "tool_call_id": call_id, "content": json.dumps(result, ensure_ascii=False)},
        )


_USAGE: ContextVar[dict | None] = ContextVar("turn_usage", default=None)


class _Counting:
    """모델 연결을 감싸 지금 턴(_USAGE)의 호출 수 · 토큰을 더한다. 나머지는 감싼 연결 그대로."""

    def __init__(self, llm):
        self._llm = llm

    def __getattr__(self, name):
        return getattr(self._llm, name)

    async def stream(self, messages, tools, meta=None):
        started = time.monotonic()
        async for part in self._llm.stream(messages, tools, meta=meta):
            used = _USAGE.get()
            if isinstance(part, TurnEnd) and used is not None:
                used["calls"] += 1
                usage = part.usage or {}
                if part.usage:
                    used["known"] = True
                    used["prompt"] += usage.get("prompt_tokens") or 0
                    used["completion"] += usage.get("completion_tokens") or 0
                # 호출마다: 무엇을 했나 · 토큰 · 이 호출이 요청한 도구 · 걸린 시간(처리 기록을 펼치면 보인다)
                used["steps"].append({
                    "what": _step_name((meta or {}).get("task", "")),
                    "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
                    "tools": [_tool_name(*c.name.split(SEPARATOR, 1)) if SEPARATOR in c.name else c.name
                              for c in part.tool_calls],
                    "ms": int((time.monotonic() - started) * 1000)})
            yield part


# 처리 기록에 보이는 이름. 지시문 페이지(docs/flow/prompts)의 도구 이름과 같다. 없는 것은 원래 이름
TOOL_NAMES = {"list_tasks": "이슈 목록 보기", "list_pulls": "열린 PR 보기", "search_tasks": "이슈 찾기",
              "create_task": "이슈 만들기", "send_progress_report": "진행 보고 보내기",
              "save_minutes": "글 회의록 남기기", "draft_minutes": "회의록 · 할 일 남기기"}


def _tool_name(agent: str | None, tool: str | None) -> str:
    return TOOL_NAMES.get(tool or "", tool or agent or "")


def _step_name(task: str) -> str:
    """게이트웨이 기록용 작업 이름(meta task) → 처리 기록에 보일 말."""
    if task == "flow/classify":
        return "의도 분류"
    if task == "flow/missing":
        return "빠진 정보 확인"
    if task.startswith("after/"):
        return "도구 결과 읽고 답"
    return "지시문 받고 첫 답"


def _turn_log(route: dict | None, used: dict, tools: list[str], started: float) -> dict:
    node = NODES.get(route["node"]) if route else None
    return {"staff": prompts.meta(f"nodes/{node.id}/prompt").get("staff", "") if node else "매니저",
            "node": node.id if node else None, "label": node.label if node else None,
            "intent": route.get("intent") if route else None, "confidence": used.get("confidence") if route else None,
            "reason": route.get("reason", "") if route else "",
            "llm_calls": used["calls"],
            "prompt_tokens": used["prompt"] if used["known"] else None,
            "completion_tokens": used["completion"] if used["known"] else None,
            "tools": tools, "steps": used["steps"], "ms": int((time.monotonic() - started) * 1000)}


def _plain_result(result: dict) -> dict:
    table = result.get("table")
    if table:
        table = {**table, "columns": [plain_issue(c) for c in table.get("columns", [])],
                 "rows": [[plain_issue(c) if isinstance(c, str) else c for c in row] for row in table.get("rows", [])]}
    error = result.get("error")
    return {**result, "summary": plain_issue(result.get("summary") or ""), "error": plain_issue(error) if error else error,
            "table": table}


def _assistant_message(text: str, tool_calls: list[ToolCall]) -> dict:
    message = {"role": "assistant", "content": text or None}
    if tool_calls:
        message["tool_calls"] = [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
            for c in tool_calls
        ]
    return message


def _brief(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
