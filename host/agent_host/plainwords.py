"""비개발자에게 넘기는 말 — 진행 보고의 쉬운 말 칸을 검사한다. 조회 결과 상태는 tracker 의 plain_state 가 바꾼다.

10/27 직군별 답 품질 측정(docs/tests/role-pairs/README.md): 비개발자 진행 답변 12번 중 6번에 «PR · 리뷰 대기»가,
진행 보고 글 6번 모두에 «PR · 머지 · total()»이 나왔다. 앞은 도구 결과 표의 말을 모델이 그대로 옮겨서였다.
그래서 지시문만 고치지 않고, 모델이 받는 표부터 쉬운 말로 넘기고 보낼 글은 코드가 검사한다.
"""

from __future__ import annotations

import re

# 진행 보고 쉬운 말 칸(plain)에 두지 않는 말. 개발 메모(detail)에는 써도 된다
REPORT_JARGON = ("PR", "풀 리퀘스트", "머지", "merge", "브랜치", "커밋", "commit", "리뷰 대기", "코드 리뷰",
                 "리팩터", "롤백", "핫픽스", "디버그", "엔드포인트", "함수")
_CALL = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*\(\)")   # total() 같은 코드 이름
EXAMPLES = "PR → 코드 변경, 머지 → 반영, 리뷰 대기 → 검토 기다림, total() 같은 코드 이름 → 하는 일(«금액 계산»)"


def report_jargon(text: str) -> list[str]:
    """쉬운 말 칸에 남은 개발 용어. 영어는 낱말 단위로 본다(«PRice» 안의 PR 은 세지 않는다)."""
    found = []
    for w in REPORT_JARGON:
        hit = re.search(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", text, re.I) if w.isascii() else w in text
        if hit:
            found.append(w)
    found += [m for m in _CALL.findall(text) if m not in found]
    return found


_CODE = re.compile(r"`[^`]*`|" + _CALL.pattern)


def strip_code(text: str) -> str:
    """글에서 코드 이름(`x` · total())만 지우고 빈칸을 하나로 줄인다."""
    return re.sub(r"\s+", " ", _CODE.sub("", text or "")).strip()


def plain_note(note: str) -> str:
    """비개발자에게 넘기는 이슈 본문 앞부분에서 코드 이름이 든 조각(문장 · 목록 줄)을 뺀다. 모델이 «`total()`이 배송비를
    더한 뒤…»를 그대로 옮겼다(10/28, P-status-1 비개발자 3번 모두). 본문은 줄바꿈이 공백으로 합쳐져 오므로 « - »도 경계로 본다."""
    parts = re.split(r"(?<=[.!?])\s+|\s+-\s+", note or "")
    return " ".join(p for p in parts if p and not _CODE.search(p))


# 비개발자에게 가는 답 · 조회 결과의 «이슈»(10/29 민혁: 개발자에게는 편하지만 비개발자가 받아들이기 어렵다).
# 지시문(non_dev 말투)만 고쳤을 때 서버 모델 답 42개 중 30개에 «이슈»가 남아 코드가 바꾼다.
# «이슈» · «등록한 문제» 모두 모음으로 끝나 뒤의 조사(을 · 는 · 가 · 로)를 바꾸지 않아도 된다
ISSUE, REGISTERED = "이슈", "등록한 문제"


def plain_issue(text: str) -> str:
    return text.replace(ISSUE, REGISTERED) if text else text


def dev_issue(text: str) -> str:
    """개발자 작업 도구(GitHub)에 쓸 때 거꾸로 «등록한 문제» → «이슈». 우리가 만든 말이라 다른 글을 바꾸지 않는다."""
    return text.replace(REGISTERED, ISSUE) if text else text


class PlainIssueStream:
    """흘려 보내는 답 조각에서 «이슈»를 바꾼다. 조각이 «이»로 끝나면 다음 조각과 이어 볼 때까지 남겨 둔다."""

    def __init__(self):
        self._held = ""

    def feed(self, part: str) -> str:
        text = plain_issue(self._held + part)
        self._held = ""
        if text.endswith(ISSUE[0]):
            text, self._held = text[:-1], ISSUE[0]
        return text

    def flush(self) -> str:
        held, self._held = self._held, ""
        return held
