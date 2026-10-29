"""핵심 흐름: 역할 확인 → 의도 분류 → 작업 노드 → 결과 전달.

설계: docs/superpowers/specs/2026-10-26-core-flow-design.md
- 의도 분류는 모델을 도구 없이 한 번 불러 정해진 JSON으로만 답하게 한다. 형식이 깨지면 unclear.
- 노드마다 지시문과 쓸 수 있는 도구가 다르다. 일의 순서는 노드 지시문과 코드가 정하고, 모델이 고르게 두지 않는다.
- 요청 정리 노드는 빠진 정보를 한 대화에 한 번만 되묻는다.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass

from agent_host import prompts
from agent_host.llm import TurnEnd
from agent_host.plainwords import EXAMPLES

# 지시문 글 · 코드 규칙 값은 host/prompts/ 에 있다(목록: host/prompts/README.md). 여기는 읽어서 적용만 한다
_CLASSIFY = prompts.rules("classify")
_MISSING = prompts.rules("missing")
_STATUS = prompts.rules("nodes/status")

INTENTS = _CLASSIFY["intents"]
CLASSIFY_PROMPT = prompts.text("classify/prompt", intents="\n".join(f"- {name}: {desc}" for name, desc in INTENTS.items()))
ASK_BELOW = _CLASSIFY["ask_below"]

FIELDS = _MISSING["fields"]
QUESTIONS = _MISSING["questions"]
ESSENTIAL = {kind: tuple(fields) for kind, fields in _MISSING["essential"].items()}
ASK_AT_MOST = _MISSING["ask_at_most"]
ASK_ORDER = tuple(_MISSING["ask_order"])
MISSING_PROMPT = prompts.text("missing/prompt", fields="\n".join(f"- {name}: {desc}" for name, desc in FIELDS.items()))


def _stt_fixes() -> str:
    """받아쓰기가 자주 틀리는 말(stt_fixes.txt)과 팀 용어(stt_terms.txt)를 회의 정리 지시문 한 줄로. 파일이 없으면 빈 글."""
    fixes = prompts.lines("nodes/meeting/stt_fixes.txt")
    terms = [w.strip() for line in prompts.lines("nodes/meeting/stt_terms.txt") for w in line.split(",") if w.strip()]
    if not fixes and not terms:
        return ""
    return (f"받아쓴 녹음일 때, 문맥상 말이 안 될 때만 바로잡는다(글로 붙인 메모는 그대로 둔다): {', '.join(fixes)}."
            f" 팀 용어: {', '.join(terms)}.")


COMMON = prompts.text("common")


@dataclass(frozen=True)
class Route:
    intent: str
    reason: str = ""
    confidence: float | None = None


@dataclass(frozen=True)
class Node:
    id: str
    name: str
    prompt: str
    tools: tuple[str, ...]  # 허용 도구의 전체 이름. 끝이 __*이면 그 에이전트의 도구 전부
    version: int = 1  # 지시문을 고치면 올린다. 시나리오 결과 · 경로 기록에 «id@판»으로 남아 고치기 전 · 뒤를 비교한다

    @property
    def label(self) -> str:
        return f"{self.id}@{self.version}"


def _node(node_id: str) -> Node:
    """nodes/<id>/prompt.md(이름 · 판 · 지시문)와 rules.yaml(쓸 수 있는 도구)로 노드를 만든다."""
    name = f"nodes/{node_id}/prompt"
    meta = prompts.meta(name)
    text = prompts.text(name, common=COMMON, examples=EXAMPLES, stt_fixes=_stt_fixes())
    return Node(node_id, meta["name"], text, tuple(prompts.rules(f"nodes/{node_id}").get("tools", [])), meta.get("version", 1))


NODES = {node_id: _node(node_id) for node_id in INTENTS}   # 의도마다 노드 하나


def allowed(node: Node, tool_name: str) -> bool:
    return any(tool_name == t or (t.endswith("__*") and tool_name.startswith(t[:-1])) for t in node.tools)


# ---------- 모델 답 해석 ----------

def _json(text: str):
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def parse_route(text: str) -> Route:
    data = _json(text)
    if not data or data.get("intent") not in INTENTS:
        return Route("unclear", "분류 답의 형식이 맞지 않음")
    confidence = data.get("confidence")
    ok = isinstance(confidence, (int, float)) and not isinstance(confidence, bool) and math.isfinite(confidence)
    confidence = float(confidence) if ok and 0 <= confidence <= 1 else None   # NaN · 범위 밖 · 문자열은 보지 않는다
    if confidence is not None and confidence < ASK_BELOW and data["intent"] != "unclear":
        return Route("unclear", f"확신도 {confidence:.2f}로 낮음({data['intent']}?)", confidence)
    return Route(data["intent"], str(data.get("reason", "")), confidence)


def parse_missing(text: str) -> tuple[str, list[str]]:
    """(요청 종류, 빠진 칸). 형식이 깨지면 묻지 않고 진행한다 — 되묻기 실패가 이슈 등록을 막지 않게."""
    data = _json(text)
    kind = data.get("kind") if data and data.get("kind") in ("bug", "feature", "design") else "bug"
    present = data.get("present") if data else None
    if not isinstance(present, list):
        return kind, []
    return kind, [f for f in FIELDS if f in ESSENTIAL[kind] and f not in present]


async def _ask(llm, system: str, user: str, meta: dict | None, task: str) -> str:
    """도구 없이 한 번 부른다. meta는 게이트웨이 기록용 헤더이고, 작업 이름을 task로 바꿔 보낸다."""
    end = None
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    async for part in llm.stream(messages, [], meta={**meta, "task": task} if meta else None):
        if isinstance(part, TurnEnd):
            end = part
    return end.text if end else ""


async def classify(llm, text: str, role_label: str, meta: dict | None = None, related: list | None = None) -> Route:
    """related: 작업 도구에서 찾은 관련 항목(Item). 이미 정했거나 보류된 일을 알아보게 함께 준다."""
    user = f"말한 사람: {role_label}\n{text}"
    if related:
        # 본문 앞부분도 준다: «이번 배포 범위는 아니다» 같은 결정이 본문에만 있다(P-change-2, 10/27)
        user += "\n\n관련 항목(작업 도구에서 찾음):\n" + "\n".join(
            f"- {i.key} {i.title} ({i.state})" + (f" — {i.note}" if getattr(i, "note", "") else "") for i in related)
    return parse_route(await _ask(llm, CLASSIFY_PROMPT, user, meta, "flow/classify"))


EARLIER = _MISSING["earlier"]   # 빠진 정보 확인에 함께 넘기는 같은 사람의 앞선 말 수


def missing_input(current: str, earlier: list[str]) -> str:
    """빠진 정보 확인에 넘길 글. 앞 말에 기기 · 빈도를 다 말하고 «이거 이슈로 올려 주세요»라고 하면
    지금 말만으로는 다 없다고 판단한다(10/28 S1-pm-bug-05). 같은 사람의 앞선 말을 함께 준다."""
    earlier = [e for e in earlier if e][-EARLIER:]
    if not earlier:
        return current
    return "앞선 말(같은 사람, 오래된 것부터):\n" + "\n".join(f"- {e}" for e in earlier) + f"\n\n지금 말:\n{current}"


# 코드가 글에서 바로 찾는 칸(missing/rules.yaml 의 seen), 가리키는 말만 있는 짧은 말(classify/rules.yaml 의 pointing)
_SEEN = {field: prompts.pattern(spec) for field, spec in _MISSING["seen"].items()}
_POINTING = prompts.pattern(_CLASSIFY["pointing"])


def only_pointing(text: str) -> bool:
    plain = re.sub(r"@매니저|[\s.!?~,…]+$", "", (text or "").strip()).strip()
    plain = re.sub(r"[.!?~,…]", "", plain).strip()
    return bool(_POINTING.match(plain))


# 목록을 묻는 말 · 일정 질문에 붙이는 한 줄(nodes/status/rules.yaml)
_LIST = prompts.pattern(_STATUS["list_words"])
_WRITE = prompts.pattern(_STATUS["write_words"])


def asks_list(text: str) -> bool:
    return bool(_LIST.search(text or "")) and not _WRITE.search(text or "")


_WHEN = prompts.pattern(_STATUS["when_words"])
_DATED = prompts.pattern(_STATUS["dated_words"])
DATE_NOTE = _STATUS["date_note"]


def needs_date_note(question: str, reply: str) -> bool:
    return bool(_WHEN.search(question or "")) and not _DATED.search(reply or "")


def seen_in_text(text: str) -> set[str]:
    return {field for field, pattern in _SEEN.items() if pattern.search(text or "")}


async def check_missing(llm, text: str, meta: dict | None = None) -> tuple[str, list[str]]:
    kind, missing = parse_missing(await _ask(llm, MISSING_PROMPT, text, meta, "flow/missing"))
    seen = seen_in_text(text)
    return kind, [f for f in missing if f not in seen]


def similar_block(items: list) -> str:
    """요청 정리 노드 지시문 끝에 붙이는 비슷한 이슈(코드가 찾음). 모델은 검색하지 않고 이것을 알린다."""
    if not items:
        return "비슷한 이슈(코드가 찾음): 없음"
    return "\n".join(["비슷한 이슈(코드가 찾음):", *(f"- {i.key} {i.title} ({i.state}) {i.url}".rstrip() for i in items)])


def ask_missing(missing: list[str], similar: list | None = None) -> str:
    """빠진 칸을 묻는 말(두 가지까지). 비슷한 항목이 있으면 먼저 보인다 — 같은 일인지는 초안 카드에서 사람이 정한다."""
    shown = sorted(missing, key=ASK_ORDER.index)[:ASK_AT_MOST]
    lines = []
    if similar:
        lines.append("비슷한 항목이 이미 있어요.")
        lines += [f"- {i.key} {i.title} ({i.state}) {i.url}".rstrip() for i in similar]
        lines.append("같은 일인지는 다음에 뜨는 초안 카드에서 고르시면 돼요. 그 전에 아래를 알려 주세요.")
    lines.append(f"등록하기 전에 {len(shown)}가지만 확인할게요.")   # «이슈»는 비개발자에게 낯설다(10/29)
    lines += [f"- {QUESTIONS[f]}" for f in shown]
    lines.append("모르는 건 모른다고 하셔도 돼요. 그 칸은 확인 필요로 적어 둘게요.")
    return "\n".join(lines)


def answering_question(messages: list[dict]) -> bool:
    """직전 경로 기록이 빠진 정보를 물었는가(지금 말은 그 질문에 대한 답일 수 있다)."""
    last = next((m for m in reversed(messages) if m.get("role") == "route"), None)
    return bool(last and last.get("asked"))


def already_asked(messages: list[dict]) -> bool:
    return any(m.get("role") == "route" and m.get("asked") for m in messages)
