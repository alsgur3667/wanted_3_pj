"""홈 일정 패널의 화면 데이터. GitHub 마일스톤 하나를 개발자 · 비개발자 두 모습으로 만들고,
비개발자용 쉬운 제목과 할 일 순서 제안은 LLM에 맡긴다. 순서를 GitHub에 쓰는 것은 사람이 정한 뒤(apply_order)뿐이다."""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import date

from agent_host.llm import LLM, TurnEnd
from agent_host.plainwords import REPORT_JARGON, plain_note, report_jargon, strip_code
from agent_host.schedule import (badge, dev_due, plain_due, plain_name, priority_of, sort_items, sort_milestones,
                                 status_line)
from agent_host.store import Store

log = logging.getLogger(__name__)

ORDER_LIMIT = 10   # 순서 제안에 보내는 할 일 수. 나머지는 지금 순서대로 뒤에 붙인다
ORDER_FAIL = "제안을 만들지 못했어요. 직접 순서를 정할 수 있어요."
PLAIN_BATCH = 20   # 쉬운 제목을 한 번에 보내는 할 일 수. 답이 길어 잘리지 않게 나눠 보낸다
PLAIN_RETRY = 600  # 묶음이 실패하면(LLM 오류 · 읽을 수 없는 답) 그 할 일은 이만큼(초) 다시 보내지 않는다

PLAIN_PROMPT = (
    "할 일 제목을 개발을 모르는 사람이 읽는 한 줄로 바꾼다. 번호 · 코드 이름 · 영어 약어 없이 쓴다.\n"
    "쉬운 제목에는 할 일 번호를 쓰지 않는다.\n"
    'JSON 객체 하나로만 답한다: {"번호": "쉬운 제목"}'
)
ORDER_PROMPT = (
    "마감일과 할 일 내용을 보고 먼저 할 순서를 정한다. 이유는 한 문장으로 쓴다. 이유에는 할 일 번호를 쓰지 않는다.\n"
    '받은 할 일을 모두 한 번씩 넣어 JSON 배열 하나로만 답한다: [{"number": 14, "reason": "..."}]'
)

NO_NAME = "이름이 아직 없는 일정"   # 비개발자: 이름 전체가 버전 번호이고 설명 첫 줄도 쓸 수 없을 때
NO_TITLE = "준비 중인 할 일"        # 비개발자: 번호 · 코드 이름 · 용어를 빼고 나니 제목이 비었을 때
# 쉬운 말로 바꿔 쓰는 용어(plainwords.EXAMPLES). 나머지 용어는 지운다
PLAIN_TERMS = {"리뷰 대기": "검토 기다림", "PR": "코드 변경", "머지": "반영"}

_ISSUE_NO = re.compile(r"#\d+\s*")
_VERSION_ONLY = re.compile(r"^(?:v\d+(?:\.\d+)*|\d+(?:\.\d+)+)\s*[-:·]?\s*$")   # schedule._VERSION 과 같은 모양
_VERSION_IN_TEXT = re.compile(r"(?<![\w.])v?\d+\.\d+")
# 글 안의 버전 번호와 뒤에 붙은 구분 기호(" - "). _VERSION_IN_TEXT 가 찾는 것은 모두 지운다
_VERSION_STRIP = re.compile(r"(?<![\w.])(?:v\d+(?:\.\d+)*|\d+(?:\.\d+)+)\s*(?:[-:·]\s+)?")
_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.S)


def _shown_ok(text: str, numbers=()) -> bool:
    """비개발자에게 보여도 되는 글: 개발 용어 · `#숫자` · 버전 번호가 없고, LLM에 보낸 할 일 번호(numbers)도 없다.
    "14번"처럼 # 없이 쓴 번호도 막는다. 140 안의 14는 번호로 보지 않는다."""
    if not text or report_jargon(text) or re.search(r"#\d", text) or _VERSION_IN_TEXT.search(text):
        return False
    sent = "|".join(str(n) for n in numbers)
    return not (sent and re.search(rf"(?<!\d)(?:{sent})(?!\d)", text))


def _term(word: str) -> re.Pattern:
    # report_jargon 과 같은 경계: 영어는 낱말 단위로 본다(PRice 안의 PR 은 건드리지 않는다)
    if word.isascii():
        return re.compile(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", re.I)
    return re.compile(re.escape(word))


def _clean(text: str) -> str:
    """이슈 번호 · 버전 번호 · 코드 이름을 빼고, 용어는 쉬운 말로 바꾸거나 지운다. 남은 게 없으면 빈 문자열."""
    text = _VERSION_STRIP.sub("", _ISSUE_NO.sub("", text)).strip()
    text = plain_note(text) or strip_code(text)
    for word, plain in PLAIN_TERMS.items():
        text = _term(word).sub(plain, text)
    for word in REPORT_JARGON:
        text = _term(word).sub("", text)
    return strip_code(text)


def _fallback_title(title: str) -> str:
    """쉬운 제목이 없을 때 보이는 할 일 제목(_clean). 남은 게 없으면 NO_TITLE."""
    return _clean(title) or NO_TITLE


def plain_milestone_name(title: str, description: str) -> str:
    """비개발자용 일정 이름. 할 일 제목처럼 번호 · 버전 · 용어를 뺀다(_clean). 이름 전체가 버전 번호이거나 빼고 나니
    남은 게 없으면 설명 첫 줄(보여도 되는 글일 때), 그것도 안 되면 NO_NAME.
    api 의 비개발자 이름 고치기는 받은 이름이 이 값과 같으면 이름을 고치지 않은 것으로 본다."""
    name = plain_name(title)
    cleaned = "" if _VERSION_ONLY.match(name) else _clean(name)
    if cleaned:
        return cleaned
    lines = (description or "").strip().splitlines()
    first = lines[0].strip() if lines else ""
    return first if _shown_ok(first) else NO_NAME


def _json(text: str):
    """LLM 답에서 JSON을 읽는다. ```json 감싸기는 벗긴다. 못 읽으면 None."""
    m = _FENCE.match(text)
    try:
        return json.loads(m.group(1) if m else text)
    except (ValueError, TypeError):
        return None


async def _ask(llm: LLM, system: str, user: str, task: str) -> str:
    end = None
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    async for part in llm.stream(messages, [], meta={"task": task}):
        if isinstance(part, TurnEnd):
            end = part
    return end.text if end else ""


class ScheduleService:
    def __init__(self, store: Store, llm: LLM, clock=time.monotonic):
        self.store, self.llm, self.clock = store, llm, clock
        self._retry_at: dict[tuple[str, int], float] = {}   # (저장소, 할 일 번호) → 이 시각 전에는 다시 보내지 않는다

    def plain_title(self, repo: str, issue: dict) -> str:
        return self.store.plain_title(repo, issue["number"], issue["title"]) or _fallback_title(issue["title"])

    def view(self, tracker, role: str, today: date) -> dict:
        """열린 일정 목록(마감일 순). 진행 숫자는 PR을 뺀 이슈를 세어 만든다. 쉬운 제목은 여기서 만들지 않는다."""
        plain = role == "non_dev"
        repo = tracker.target
        pending = False
        milestones = []
        for m in sort_milestones(tracker.list_milestones()):
            issues = tracker.milestone_issues(m["number"])
            total = len(issues)
            closed = sum(1 for i in issues if i["state"] == "closed")
            open_items = sort_items([i for i in issues if i["state"] != "closed"])
            entry = {"number": m["number"], "title": m["title"], "description": m["description"],
                     "url": m["url"], "due_on": m["due_on"],
                     "due_text": dev_due(m["due_on"], today), "badge": badge(m["due_on"], today),
                     "closed": closed, "total": total, "percent": round(closed * 100 / total) if total else 0}
            items = []
            for i in open_items:
                title = i["title"]
                if plain:
                    stored = self.store.plain_title(repo, i["number"], i["title"])
                    pending = pending or stored is None
                    title = stored or _fallback_title(i["title"])
                items.append({"number": i["number"], "title": title, "assignee": i["assignee"],
                              "priority": priority_of(i["labels"])})
            entry["items"] = items
            if plain:
                entry.pop("url")
                entry.update(title=plain_milestone_name(m["title"], m["description"]), due_text=plain_due(m["due_on"]),
                             status=status_line(closed, total))
                # 설명은 GitHub 원문이라 번호 · 버전 · 개발 용어가 들 수 있다. 그런 설명은 비우고 숨겼다고 알린다
                # (앱은 설명 칸을 비운 채 저장하면 description 을 보내지 않아 원문이 그대로 남는다)
                hidden = bool((m["description"] or "").strip()) and not _shown_ok(m["description"])
                entry.update(description="" if hidden else m["description"], description_hidden=hidden)
            milestones.append(entry)
        return {"milestones": milestones, "plain_pending": pending}

    async def fill_plain_titles(self, repo: str, issues: list[dict]) -> None:
        """저장된 쉬운 제목이 없는 것만 PLAIN_BATCH 개씩 바꿔 저장한다. 용어나 보낸 번호가 든 것은 버린다.
        묶음이 실패하면 그 할 일은 PLAIN_RETRY 초 동안 다시 보내지 않는다(홈을 열 때마다 다시 부르지 않게).
        백그라운드 작업으로 돌므로 저장소 오류까지 여기서 기록만 하고 밖으로 내보내지 않는다."""
        try:
            now = self.clock()
            todo = {i["number"]: i["title"] for i in issues
                    if self._retry_at.get((repo, i["number"]), now) <= now
                    and self.store.plain_title(repo, i["number"], i["title"]) is None}
            numbers = list(todo)
            for start in range(0, len(numbers), PLAIN_BATCH):
                batch = {n: todo[n] for n in numbers[start:start + PLAIN_BATCH]}
                if not await self._fill_batch(repo, batch):
                    until = self.clock() + PLAIN_RETRY
                    self._retry_at.update({(repo, n): until for n in batch})
        except Exception:
            log.exception("쉬운 제목 채우기 실패")

    async def _fill_batch(self, repo: str, batch: dict[int, str]) -> bool:
        """묶음 하나를 보내 쓸 수 있는 답만 저장한다. LLM 오류이거나 답을 읽지 못하면 False."""
        user = "\n".join(f"{n}: {title}" for n, title in batch.items())
        try:
            answer = _json(await _ask(self.llm, PLAIN_PROMPT, user, "schedule_plain"))
        except Exception as e:   # LLM이 안 돼도 화면은 정리한 원래 제목으로 보인다
            log.warning("쉬운 제목 만들기 실패: %s", e)
            return False
        if not isinstance(answer, dict):
            log.warning("쉬운 제목 답을 읽지 못함")
            return False
        for key, plain in answer.items():
            number = int(key) if str(key).isdigit() else None
            if number in batch and isinstance(plain, str) and _shown_ok(plain.strip(), batch):
                self.store.save_plain_title(repo, number, batch[number], plain.strip())
        return True

    async def suggest_order(self, tracker, number: int, role: str,
                            issues: list[dict] | None = None, milestones: list[dict] | None = None) -> dict:
        """열린 할 일의 순서와 이유를 제안받는다. GitHub에는 쓰지 않는다. 보낸 할 일이 모두 한 번씩 없으면 실패.
        issues · milestones 를 주면 GitHub를 다시 읽지 않는다(호출한 쪽이 스레드에서 미리 읽을 때)."""
        if issues is None:
            issues = tracker.milestone_issues(number)
        open_items = sort_items([i for i in issues if i["state"] != "closed"])
        if not open_items:
            return {"ok": True, "items": []}
        if milestones is None:
            milestones = tracker.list_milestones()
        due = next((m["due_on"] for m in milestones if m["number"] == number), None)
        head, tail = open_items[:ORDER_LIMIT], open_items[ORDER_LIMIT:]
        lines = [f"마감일: {due[:10] if due else '없음'}"]
        for i in head:
            labels = ", ".join(i["labels"]) or "없음"
            lines.append(f"- {i['number']}: {i['title']} (담당 {i['assignee'] or '없음'}, 라벨 {labels})"
                         f" {i['body'][:200]}".rstrip())
        try:
            answer = _json(await _ask(self.llm, ORDER_PROMPT, "\n".join(lines), "schedule_order"))
        except Exception as e:
            log.warning("순서 제안 실패: %s", e)
            return {"ok": False, "message": ORDER_FAIL}
        if not isinstance(answer, list) or not all(isinstance(a, dict) for a in answer):
            return {"ok": False, "message": ORDER_FAIL}
        numbers = [a.get("number") for a in answer]
        if sorted(n for n in numbers if isinstance(n, int)) != sorted(i["number"] for i in head) \
                or len(numbers) != len(head):
            return {"ok": False, "message": ORDER_FAIL}
        by_number = {i["number"]: i for i in open_items}
        plain = role == "non_dev"

        def title(i: dict) -> str:
            return self.plain_title(tracker.target, i) if plain else i["title"]

        items = []
        for a in answer:
            reason = a.get("reason") if isinstance(a.get("reason"), str) else ""
            if plain and not _shown_ok(reason, (i["number"] for i in head)):
                reason = ""
            items.append({"number": a["number"], "title": title(by_number[a["number"]]), "reason": reason})
        items += [{"number": i["number"], "title": title(i), "reason": ""} for i in tail]
        return {"ok": True, "items": items}

    def apply_order(self, tracker, number: int, issue_numbers: list[int]) -> None:
        """사람이 정한 순서를 `우선 N` 라벨로 남긴다. 이 일정의 열린 이슈와 번호가 정확히 같아야 한다."""
        open_items = {i["number"]: i for i in tracker.milestone_issues(number) if i["state"] != "closed"}
        if len(issue_numbers) != len(set(issue_numbers)) or set(issue_numbers) != set(open_items):
            raise ValueError("이 일정의 열린 할 일 번호와 맞지 않습니다")
        for rank, n in enumerate(issue_numbers, start=1):
            tracker.set_priority(n, open_items[n]["labels"], rank)
