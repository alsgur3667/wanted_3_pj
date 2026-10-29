"""핵심 흐름: 역할 확인 → 의도 분류 → 작업 노드 → 결과 전달.

설계: docs/superpowers/specs/2026-10-26-core-flow-design.md
- 의도 분류는 모델을 도구 없이 한 번 불러 정해진 JSON으로만 답하게 한다. 형식이 깨지면 unclear.
- 노드마다 지시문과 쓸 수 있는 도구가 다르다. 일의 순서는 노드 지시문과 코드가 정하고, 모델이 고르게 두지 않는다.
- 요청 정리 노드는 빠진 정보를 한 대화에 한 번만 되묻는다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
import math
from dataclasses import dataclass

from agent_host.llm import TurnEnd
from agent_host.plainwords import EXAMPLES

INTENTS = {
    "request": "버그 신고 · 기능 요청 · 디자인 요청",
    "status": "진행 상황 질문(언제 되나, 누가 하나, 리뷰 대기 등)",
    "change": "이미 정한 범위 · 결정을 바꾸자는 요청, 또는 상대 직군의 말 · 기술 설명을 쉽게 풀어 달라는 부탁",
    "report": "개발자가 진행 보고를 보내 달라는 부탁",
    "files": "내 PC 파일 정리 · 내용으로 찾기",
    "meeting": "회의 내용을 정리해 달라는 부탁(결정 · 보류 · 할 일)",
    "out_of_scope": "팀 협업과 관계없는 일(개인 메일 · 예산안 작성 등)",
    "chat": "인사 · 사용법 질문 · 조언(«어떻게 전달하면 좋을까요?» 같은 방법 질문) · 그 밖",
    "unclear": "무엇을 원하는지 알 수 없음",
}

CLASSIFY_PROMPT = "\n".join([
    "너는 팀 전담 매니저의 접수 창구다. 사용자의 말이 아래 일 중 무엇인지 하나만 고른다.",
    *[f"- {name}: {desc}" for name, desc in INTENTS.items()],
    "request와 change가 겹치면 change를 고른다(이미 정한 결정을 건드리는 요청).",
    "관련 항목이 함께 주어지면 참고만 한다. change 는 두 경우다. ① «보류»된 항목이나 이미 정한 결정 · 범위를 바꾸자는 요청"
    " ② 상대 직군의 말 · 기술 사정 · 일정이 늘어나는 이유를 설명해 달라는 부탁(예: «왜 일정이 늘어나는지 설명해 달라»,"
    " «캐시 무효화가 무슨 뜻이에요?»). 지금 동작이 잘못됐다는 신고 · 어떻게 전달할지 묻는 조언 질문은 관련 항목이 있어도 change 가 아니다.",
    "어떻게 하면 좋을지 묻는 말(조언 · 방법)은 chat 이다. 이슈 · 보고를 실제로 해 달라고 부탁할 때만 request · report 를 고른다.",
    "confidence는 0 ~ 1 사이 숫자로, 고른 일이 맞다고 얼마나 확신하는지 적는다.",
    '다른 말 없이 JSON 하나로만 답한다. 예: {"intent": "request", "confidence": 0.9, "reason": "결제 금액 오류 신고"}',
])
ASK_BELOW = 0.6  # 확신도가 이보다 낮으면 unclear 로 되묻는다(10/26 시험 U-1)

FIELDS = {
    "device": "기기 · 환경",
    "steps": "재현 방법",
    "expected": "기대 결과",
    "screen": "화면 · 위치",
    "when": "빈도 · 시점",
}
QUESTIONS = {
    "device": "어떤 기기(휴대폰 · PC)와 브라우저 · 앱에서 생겼나요?",
    "steps": "어떤 순서로 하면 다시 생기나요?",
    "expected": "원래는 어떻게 되어야 하나요?",
    "screen": "어느 화면 · 어느 버튼에서인가요?",
    "when": "매번 그런가요, 가끔 그런가요? 언제부터인가요?",
}
# 꼭 필요한 칸만 묻는다(C5 10/26: 다 물으니 이미 말한 것 · 뻔한 것까지 물었다). 나머지는 초안에 «확인 필요»
# 버그는 기기 · 재현 방법 · 빈도, 기능 · 디자인 요청은 바라는 모습 · 화면
ESSENTIAL = {"bug": ("device", "steps", "when"), "feature": ("expected", "screen"), "design": ("expected", "screen")}
ASK_AT_MOST = 2
ASK_ORDER = ("device", "when", "expected", "screen", "steps")   # 두 가지만 물을 때 앞에서부터

MISSING_PROMPT = "\n".join([
    "너는 요청 정리 담당이다. 요청 글(캡처에서 읽은 글자 포함)에 아래 정보가 들어 있는지 판단한다."
    " «앞선 말»이 함께 오면 그 말에 나온 정보도 있는 것으로 본다.",
    *[f"- {name}: {desc}" for name, desc in FIELDS.items()],
    "말이나 캡처에서 뻔하게 알 수 있으면 있는 것으로 본다. 예: «로그인 버튼을 눌러도 반응이 없다»에는 화면(로그인 버튼)과"
    " 기대 결과(반응해야 함)가 있다.",
    "재현 방법(steps)은 무엇을 하면 생기는지다. 한 동작으로 생기면 그 동작이 재현 방법이고(«로그인 버튼을 눌러도 반응이 없다»),"
    " 순서를 말했으면 그 순서가 재현 방법이다(«결제하고 완료 화면으로 넘어가면 그래요»). 둘 다 steps 가 있다.",
    "기능 요청에서 하고 싶은 일(예: 엑셀로 내려받기)이 있으면 expected 가, 어느 화면 이야기인지 나오면(예: 주문 내역) screen 이 있다.",
    "kind는 bug(버그) · feature(기능 요청) · design(디자인 요청) 중 하나다. 글씨 크기 · 색 · 배치처럼 화면 모양 문제는 design 이다.",
    '다른 말 없이 JSON 하나로만 답한다. 예: {"kind": "bug", "present": ["screen", "expected"]}',
])

_HERE = Path(__file__).parent


def _lines(name: str) -> list[str]:
    path = _HERE / name
    if not path.is_file():   # 파일이 빠져도 호스트가 뜨게(10/27 검토)
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]


def _stt_fixes() -> str:
    """받아쓰기가 자주 틀리는 말(stt_fixes.txt)과 팀 용어(stt_terms.txt)를 회의 정리 지시문 한 줄로. 파일이 없으면 빈 글."""
    fixes = _lines("stt_fixes.txt")
    terms = [w.strip() for line in _lines("stt_terms.txt") for w in line.split(",") if w.strip()]
    if not fixes and not terms:
        return ""
    return (f"받아쓴 녹음일 때, 문맥상 말이 안 될 때만 바로잡는다(글로 붙인 메모는 그대로 둔다): {', '.join(fixes)}."
            f" 팀 용어: {', '.join(terms)}.")


COMMON = "\n".join([
    "조회되지 않은 일정 · 담당 · 영향은 쓰지 않는다. 이슈 상태(열림 · 닫힘)는 조회한 그대로 옮긴다.",
    "사실 규칙: 사용자나 도구 결과가 말하지 않은 사실(파일 이름 · 이슈 · PR 번호 · 담당 · 날짜 · 원인 · 수치 · 다른 이슈와의 관계)은"
    " 쓰지 않는다. 모르면 «확인 필요»라고 쓴다.",
    "결과 보고 규칙: 도구 결과에 나온 것만 «했다»고 말한다. 실패하거나 남기지 못한 곳은 그대로 말한다."
    " 아무도 말하지 않은 다음 단계(다른 사람 확인 요청 · 일정)를 덧붙이지 않는다.",
])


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


NODES = {
    "request": Node("request", "요청 정리", "\n".join([
        "지금 할 일: 요청 정리. 순서를 지킨다.",
        "1. 아래 «같은 일 후보»가 있으면 번호 · 상태를 알리고 새로 만들지 먼저 묻는다. 닫힌 일이면 다시 생긴 문제로"
        " 새로 만들 수 있다고 함께 말한다. 후보가 없으면 묻지 말고 바로 2번으로 간다.",
        "2. 이슈 초안을 tracker__create_task로 만든다(승인 카드가 뜬다). 본문은 쓰지 말고 kind와 fields(칸)만 넣는다. 모르는 칸은 넣지 않는다.",
        COMMON,
    ]), ("tracker__create_task",), version=5),
    # 2: 되묻기 전 비슷한 항목 · 꼭 필요한 칸만, 3: 디자인 · 기능 판단 예시, 4: 칸으로 이슈(본문 형식은 코드, 10/28),
    # 5: 모델 검색 대신 코드가 찾은 같은 일 후보(10/29 C안 — 낱말로 찾은 디자인 이슈 #4 를 보고 버그 신고를 되물었다, P-request-1)
    "status": Node("status", "진행 답변", "\n".join([
        "지금 할 일: 진행 답변. tracker__list_tasks · tracker__search_tasks로 조회한 내용만으로 답한다.",
        "PR · 리뷰 대기를 물으면 tracker__list_pulls로 열린 PR을 본다(이슈 목록에는 PR이 없다).",
        "조회 결과의 상태 낱말을 바꾸지 않고 그대로 옮긴다. 비개발자에게는 «일 — 상태» 꼴로 한 줄씩, 개발자에게는 번호 · 제목 · 상태 · 링크로.",
        "담당 · 날짜는 조회 결과에 있을 때만 쓰고, 없으면 «확인 필요»라고 쓴다.",
        COMMON,
    ]), ("tracker__list_tasks", "tracker__search_tasks", "tracker__list_pulls"), version=4),
    # 2: PR 목록(C5 10/26), 3: 직군별 꼴 · 쉬운 말 칸(10/27 피드백), 4: 개발자에게도 제목(10/28 측정: 제목 없는 답 11/12)
    "change": Node("change", "통역", "\n".join([
        "지금 할 일: 통역. 이미 정한 결정을 바꾸자는 요청이다. 이슈를 바로 만들지 않는다.",
        "1. tracker__search_tasks로 관련 이슈 · 결정을 찾는다. 핵심 낱말 하나(예: 쿠폰)로 먼저 찾고, 없으면 다른 낱말 하나로 한 번 더 찾는다.",
        "2. 왜 그렇게 정했는지, 바꾸면 일정 · 담당 · 다른 기능에 어떤 영향이 있는지 쉬운 말로 설명한다.",
        "3. 선택지를 준다(예: 다음 회의 안건으로 올리기, 이번 배포 뒤로 미루기). 근거를 못 찾으면 못 찾았다고 말한다.",
        "담당 · 일정은 조회 결과에 있을 때만 쓴다. 없으면 누가 할지 짐작하지 말고 «담당 확인 필요»라고 쓴다.",
        "개발자에게는 찾은 이슈 번호를 적는다. 비개발자에게는 개발 용어를 바꿔 쓴다: " + EXAMPLES,
        COMMON,
    ]), ("tracker__search_tasks",), version=3),
    # 2: 담당을 짐작하지 않기 · 개발자에게 번호 · 비개발자 바꿔 쓰기(10/28 서버 모델: 지어낸 담당 7 · 번호 없음 3 · «PR» 2), 3: 핵심 낱말 하나로 찾기(S4-1 «쿠폰 함께 사용» 0건)
    "report": Node("report", "진행 보고", "\n".join([
        "지금 할 일: 진행 보고. 개발자의 말을 비개발자가 읽을 쉬운 말로 바꿔 tracker__send_progress_report로 보낸다(승인 카드).",
        "글로 먼저 «보낼까요?»라고 묻지 말고 바로 도구를 부른다. 승인 카드가 사람의 확인을 받는다.",
        f"보낼 글(plain)은 비개발자가 읽는다. 개발 용어는 처음부터 바꿔 쓴다: {EXAMPLES}. 번호 · 개발 용어는 detail 에 둔다.",
        "도구 결과 요약이 «일부 남기지 못했다»면 그 말과 못 남긴 곳을 먼저 전한다. «남겼습니다»로 끝내지 않는다.",
        COMMON,
    ]), ("tracker__send_progress_report",), version=4),
    # 2: 글로 확인받지 않고 바로 도구(C5 10/26), 3: 못 남긴 곳 먼저(10/27), 4: 바꿔 쓰기를 미리(10/27 녹화: 첫 글에 «PR» 6/6)
    "files": Node("files", "파일 정리", "\n".join([
        "지금 할 일: 내 PC 파일 정리 · 찾기. 바꾸는 일은 계획을 먼저 보여 주고 승인을 받는다.",
        COMMON,
    ]), ("fileflow__*",)),
    "meeting": Node("meeting", "회의 정리", "\n".join([
        "지금 할 일: 회의 정리. 말한 내용을 항목으로 나누고, 항목마다 아래 순서로 칸(kind)을 하나만 고른다(한 항목은 한 칸에만).",
        "① 누가 무엇을 하겠다 · 해 달라(«제가 할게요 · ~까지 올릴게요 · ~해 주세요»)면 할 일(의견 · 답을 달라는 말은 ④)."
        " 누가 할지 미뤘어도 할 일이다(«담당자 정해지면 하자» · «누가 할지는 다음 회의에서»처럼 사람만 정하지 않은 일은 보류가 아니라 할 일, 담당은 비움)."
        " «물어보고 알려 주겠다»는 할 일이고, 기다리는 답은 질문에도 적는다(보류에 넣지 않는다).",
        "② 합의해 정한 것(«~로 정할게요 · 좋아요 그럼 · ~로 하죠 · 확정», 바꾼 안을 «괜찮다 · 좋네요»로 받아들임)이면 결정. 빠짐없이 옮긴다."
        " 할 일을 결정에 다시 쓰지 않는다.",
        "③ 미루기로 한 것(«다음에 다시 · 나중에 · 오늘은 정하지 말자»)이면 보류. 보류는 회의에서 미루기로 한 것만이고, 일 자체를 미룬 것만이다.",
        "④ 답을 아직 모르는 물음(«~로 할지 모르겠다 · 정해야 한다 · 의견을 들어 봐야 한다») · 막힌 점(«~가 없어서 느려요»)은 할 일이 아니라 질문이다.",
        "항목마다 quote 에 받아쓴 글의 문장 조각을 그대로 옮기고, time 에 그 줄의 [분:초](녹음 시각)를 적는다. 배경은 왜 모였는지(문제 · 숫자) 두세 줄.",
        "화자: «화자 N:»의 같은 번호는 같은 사람이다. 화자마다 speakers 에 적는다."
        " 이름(how=name)은 부르는 말(«현우 님부터요» · «민준 님은요?» 바로 다음에 말한 화자) · 스스로 이름을 밝힘이 있을 때만 붙인다."
        " 받아쓴 글에 그 이름이 실제로 나온 경우에만이고, 녹음을 올린 사람으로 짐작하지 않는다."
        " 이름은 몰라도 말한 내용이 구성원 직함 하나와 뚜렷이 맞으면(코드 · PR · 배포 → 개발, 시안 · 화면 → 디자인 등) role 에 그 직함을 적는다(how=role, 코드가 «추정»을 붙인다)."
        " 둘 다 아니면 how=unknown. evidence 에 그렇게 본 단서를 적고, 그 밖에는 짐작하지 않는다.",
        "담당(owner)은 회의에서 이름이 불린 사람만 담당으로 적고, 모르면 비워 둔다(코드가 화자 표로 채운다). 회의에서 말하지 않은 담당 · 기한은 만들지 않는다.",
        "(확인 필요) 구간은 내용을 지어내지 말고 text 에 «확인 필요»로 옮긴다. " + _stt_fixes(),
        "녹음을 받아쓴 회의면 tracker__draft_minutes 하나로 회의록과 할 일을 남긴다(승인 카드 한 장, 글로 먼저 묻지 않는다)."
        " 도구가 칸 모양이 틀렸다고 하면 고쳐서 다시 부른다. 두 번 틀렸다고 하면 tracker__save_minutes 로 글 회의록을 남기고 할 일은 tracker__create_task 로 만든다.",
        "글로 붙인 회의 메모면 정리해 보여 주고, 할 일을 이슈로 남길지 먼저 묻는다. 원하면 tracker__draft_minutes 로 남긴다.",
        COMMON,
    ]), ("tracker__create_task", "tracker__save_minutes", "tracker__draft_minutes"), version=13),   # 2 ~ 11: 글 회의록 규칙(10/27), 12: 정해진 칸(draft_minutes) — 근거 · 이름 · 담당 · 중복 · 빈 칸은 코드가 지킨다, 13: 사람만 안 정한 일은 할 일(팀 기준 A)
    "out_of_scope": Node("out_of_scope", "범위 안내", "\n".join([
        "지금 할 일: 범위 안내. 팀 협업과 관계없는 요청이다. 할 수 없다고 한 문장으로 말하고,",
        "할 수 있는 일(요청 · 버그 정리, 회의 정리, 진행 답변 · 보고, 통역, 파일 정리)을 짧게 알려 준다. 범위 밖 내용을 대신 써 주지 않는다.",
        COMMON,
    ]), ()),
    "chat": Node("chat", "일반 대화", "\n".join([
        "지금 할 일: 인사 · 사용법 안내. 도구를 쓰지 않고 짧게 답한다.",
        COMMON,
    ]), ()),
    "unclear": Node("unclear", "되묻기", "\n".join([
        "지금 할 일: 되묻기. 사용자가 무엇을 원하는지 알 수 없다. 도구를 쓰지 않고, 원하는 일이 무엇인지 한 문장으로 묻는다.",
        COMMON,
    ]), ()),
}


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


EARLIER = 3   # 빠진 정보 확인에 함께 넘기는 같은 사람의 앞선 말 수


def missing_input(current: str, earlier: list[str]) -> str:
    """빠진 정보 확인에 넘길 글. 앞 말에 기기 · 빈도를 다 말하고 «이거 이슈로 올려 주세요»라고 하면
    지금 말만으로는 다 없다고 판단한다(10/28 S1-pm-bug-05). 같은 사람의 앞선 말을 함께 준다."""
    earlier = [e for e in earlier if e][-EARLIER:]
    if not earlier:
        return current
    return "앞선 말(같은 사람, 오래된 것부터):\n" + "\n".join(f"- {e}" for e in earlier) + f"\n\n지금 말:\n{current}"


# 코드가 글에서 바로 찾는 칸. 작은 모델(서버 Qwen3-VL-8B AWQ)이 «아이폰 15 사파리 · 매번»을 말해도
# 기기 · 빈도가 없다고 답했다(10/28, P-request-1 3번 모두). 찾으면 모델 판단과 상관없이 있는 것으로 본다.
# 영어 낱말은 앞뒤가 영문자가 아닐 때만(«PRice» 의 «PC» 같은 것을 세지 않게)
_SEEN = {
    # «윈도우 · 엣지 · edge»는 기기가 아닌 뜻(팝업 윈도우, edge case)으로도 써서 뒤에 기기 · 브라우저 말이 올 때만(#129 리뷰)
    "device": re.compile(r"아이폰|아이패드|갤럭시|안드로이드|휴대폰|핸드폰|맥북|노트북|데스크톱|크롬|사파리|파이어폭스|웨일|"
                         r"윈도우\s*(에서|10|11|PC|노트북|컴퓨터|데스크톱)|"
                         r"(엣지|(?<![A-Za-z])edge(?![A-Za-z]))\s*(브라우저|browser|에서|로)|(?<![A-Za-z])ms\s*edge(?![A-Za-z])|"
                         r"(?<![A-Za-z])(iphone|ipad|galaxy|android|ios|mac|windows|pc|chrome|safari|firefox)(?![A-Za-z])",
                         re.I),
    "when": re.compile(r"매번|항상|가끔|자주|종종|간혹|계속|때때로|\d+\s*번\s*중|"
                       r"(어제|오늘|아까|지난주|이번\s*주|업데이트\s*(후|뒤)|배포\s*(후|뒤))\s*부터"),
}


# 가리키는 말과 부탁만 있는 짧은 말(«이거 좀 봐 주세요»). 무엇을 원하는지 글에 없으니 되묻기다.
# 서버 모델은 이 말을 요청 · 일반 대화로 분류했다(10/28, P-unclear-1 · U-1 3번 모두). 첨부가 있으면 쓰지 않는다
_POINTING = re.compile(r"^(이거|저거|그거|이것|저것|그것|이건|저건|이게|여기)\s*(좀\s*)?"
                       r"(봐|확인해|체크해|살펴봐|봐줘|확인|체크)\s*(주세요|줘요|줘|주실래요|줄래요|주시겠어요|줄래|요)?$")


def only_pointing(text: str) -> bool:
    plain = re.sub(r"@매니저|[\s.!?~,…]+$", "", (text or "").strip()).strip()
    plain = re.sub(r"[.!?~,…]", "", plain).strip()
    return bool(_POINTING.match(plain))


# 목록을 묻는 말(«지금 열려 있는 일 전부 알려 줘»). 서버 모델이 진행 보고(보내기)로 분류해 조회 없이 «남겼습니다»라고
# 답했다(10/28, P-status-4 6번 모두). 보내기 · 만들기 말이 함께 있으면 쓰지 않는다
_LIST = re.compile(r"(열려\s*있는|열린|남은|남아\s*있는|진행\s*중인|새로\s*올라온|올라온|밀린|리뷰\s*대기|검토\s*기다리)"
                   r"\S*\s*(일|이슈|작업|것|거|PR|목록)")
_WRITE = re.compile(r"보내|남겨|올려|공유해|전해|보고로|만들|등록|추가|바꿔|미뤄|닫아")


def asks_list(text: str) -> bool:
    return bool(_LIST.search(text or "")) and not _WRITE.search(text or "")


# 일정을 물었는데 답에 날짜도 «확인 필요»도 없으면 코드가 한 줄 붙인다. 시연 저장소에는 날짜가 없는데 서버 모델이
# «#6 … — 열림» 한 줄로 끝냈다(10/28, P-status-3 개발자 3번 모두)
_WHEN = re.compile(r"언제|며칠|몇\s*일|까지\s*(돼|되|나와|끝나)|일정")
# «확인이 필요»는 일정 · 날짜를 말한 문장에서만 센다(«추가로 확인이 필요한 사항이 없습니다»를 세지 않게, 10/28 재측정)
_DATED = re.compile(r"확인\s*필요|정해지지|알 수 없|나와 있지|(일정|날짜|기한|담당)[^.\n]{0,20}확인이\s*필요|"
                    r"\d+\s*/\s*\d+|\d+\s*월\s*\d+\s*일|오늘|내일|모레|이번\s*주|다음\s*주|\d+\s*일\s*(뒤|후)")
DATE_NOTE = "일정은 조회 결과에 나와 있지 않아 확인이 필요합니다."  # «확인이 필요»만 쓰면 채점(확인 필요|나와 있지)이 못 알아봤다


def needs_date_note(question: str, reply: str) -> bool:
    return bool(_WHEN.search(question or "")) and not _DATED.search(reply or "")


def seen_in_text(text: str) -> set[str]:
    return {field for field, pattern in _SEEN.items() if pattern.search(text or "")}


async def check_missing(llm, text: str, meta: dict | None = None) -> tuple[str, list[str]]:
    kind, missing = parse_missing(await _ask(llm, MISSING_PROMPT, text, meta, "flow/missing"))
    seen = seen_in_text(text)
    return kind, [f for f in missing if f not in seen]


def same_work_block(items: list) -> str:
    """요청 정리 노드 지시문 끝에 붙이는 같은 일 후보(trackers.Similar.same). 모델이 검색하지 않고 이것만 본다."""
    if not items:
        return "같은 일 후보(코드가 찾음): 없음"
    return "\n".join(["같은 일 후보(코드가 찾음):", *(f"- {i.key} {i.title} ({i.state}) {i.url}".rstrip() for i in items)])


def ask_missing(missing: list[str], similar: list | None = None) -> str:
    """빠진 칸을 묻는 말(두 가지까지). 비슷한 항목이 있으면 먼저 보인다 — 같은 일이면 새로 만들지 않게."""
    shown = sorted(missing, key=ASK_ORDER.index)[:ASK_AT_MOST]
    lines = []
    if similar:
        lines.append("비슷한 항목이 이미 있어요.")
        lines += [f"- {i.key} {i.title} ({i.state}) {i.url}".rstrip() for i in similar]
        lines.append("같은 일이면 새로 만들지 않고 그 항목에 이어 둘게요. 다른 일이라면 아래를 알려 주세요.")
    lines.append(f"이슈로 정리하기 전에 {len(shown)}가지만 확인할게요.")
    lines += [f"- {QUESTIONS[f]}" for f in shown]
    lines.append("모르는 건 모른다고 하셔도 돼요. 그 칸은 확인 필요로 적어 둘게요.")
    return "\n".join(lines)


def answering_question(messages: list[dict]) -> bool:
    """직전 경로 기록이 빠진 정보를 물었는가(지금 말은 그 질문에 대한 답일 수 있다)."""
    last = next((m for m in reversed(messages) if m.get("role") == "route"), None)
    return bool(last and last.get("asked"))


def already_asked(messages: list[dict]) -> bool:
    return any(m.get("role") == "route" and m.get("asked") for m in messages)
