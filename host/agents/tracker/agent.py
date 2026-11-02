"""작업 도구 담당 — 사람마다 고른 GitHub · Jira · Notion · Slack에 할 일과 진행 보고를 남긴다.

도구는 지금 대화의 프로젝트(`ctx.project`)와 말한 사람(`ctx.author`)을 기준으로 동작한다.
할 일 보기 · 만들기는 «말한 사람이 고른 도구»에, 진행 보고는 «#진행 채널 + 구성원들이 고른 도구»에 쓴다.
비개발자가 만드는 할 일은 개발자가 고른 도구에 이슈로 만들고, 말한 사람의 도구(예: Notion)에는 그 링크를 담은 기록을 남긴다.
쓰는 일은 모두 사용자 승인을 거친다. 진행 보고는 «통역»이다: 개발자의 말을 쉬운 말로 바꿔 팀에 알린다.
"""

from __future__ import annotations

import re
from datetime import date
from difflib import SequenceMatcher

from agent_host.issue_format import kind_of, render
from agent_host.plainwords import EXAMPLES, plain_note, report_jargon
from agent_host.spec import Agent, ToolContext, ToolError, tool
from agent_host.trackers import REPORT_TITLE, Item, TrackerError

REPORT_CHANNEL = "진행"
PREVIEW_CHARS = 300


def _project(ctx: ToolContext) -> dict:
    if ctx.project is None or ctx.services is None:
        raise ToolError("프로젝트 채널에서만 쓸 수 있다")
    return ctx.project


def _tracker(ctx: ToolContext):
    project = _project(ctx)
    try:
        return ctx.services.tracker(project, ctx.author)
    except TrackerError as e:
        raise ToolError(f"{e} (프로젝트 이름 옆의 «내 작업 도구»에서 고른다)") from e


def _lookup(ctx: ToolContext):
    """진행 조회 · 찾기를 할 도구와 그 설명. 비개발자의 이슈는 개발자 도구에 생기므로(#157) 조회도 그곳을 본다(10/30).
    (도구, «현우의 GitHub 저장소 o/r» 처럼 누구 것인지 붙인 설명 — 말한 사람 도구면 설명만)"""
    project = _project(ctx)
    owner = ctx.services.issue_owner(project, ctx.author)
    if owner is None:
        tracker = _tracker(ctx)
        return tracker, tracker.where()
    try:
        tracker = ctx.services.lookup_tracker(project, ctx.author)
    except TrackerError as e:
        raise ToolError(f"{e} (비개발자의 이슈는 개발자의 작업 도구에 있다)") from e
    return tracker, f"{owner['name']}의 {tracker.where()}"


def _author_name(ctx: ToolContext) -> str:
    account = ctx.services.store.get_account(ctx.author) if ctx.author else None
    return account["name"] if account else "팀원"


def _short(text: str) -> str:
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS] + "…"


# 상태를 비개발자가 읽을 말로(10/27 강사 피드백). 모델에게 맡기면 «닫힘 → 고쳐졌다», «보류 → 개발 중»으로 해석해 버려서
# 코드가 정해 둔 말로만 바꾼다. 모르는 상태는 지어내지 않고 그대로 둔다
_PLAIN = [
    (("보류",), "보류(일정 정해지지 않음)"),
    (("pr 병합",), "반영됨"),
    (("pr 닫힘",), "반영하지 않고 닫힘"),
    (("리뷰 대기", "pr 열림"), "검토 기다림"),
    (("작성 중",), "작성 중"),
    (("닫힘", "done", "완료", "closed", "resolved"), "끝남"),
    (("in progress", "진행 중", "진행중"), "진행 중"),
    (("to do", "todo", "해야 할 일", "backlog"), "아직 시작 전"),
    (("열림", "open"), "아직 끝나지 않음"),
]


def plain_state(state: str) -> str:
    text = (state or "").strip().lower()
    if not text:
        return "상태 확인 필요"
    for words, plain in _PLAIN:
        if any(w in text for w in words):
            return plain
    return state.strip()


def _non_dev(ctx: ToolContext) -> bool:
    account = ctx.services.store.get_account(ctx.author) if ctx.author and ctx.services else None
    return bool(account) and account.get("role") == "non_dev"


def _rows(ctx: ToolContext, items, note: bool = False) -> dict:
    """조회 결과 표. 비개발자에게는 원래 상태 칸(닫힘 · 열림 · 라벨)을 아예 넘기지 않는다 — 작은 모델이 그 칸을
    «고쳐졌다 · 진행 중»으로 해석해 버렸다(10/27 서버 모델 시험). 개발자에게는 번호와 원래 상태를 그대로.
    note: 본문 앞부분(«내용»). 결정 이유(«한 주문에 1장만») · 범위(«이번 배포 범위 아님»)가 본문에만 있다(10/27)."""
    extra = ["내용"] if note else []
    if _non_dev(ctx):
        return {"columns": ["일", "상태", *extra, "번호", "주소"],
                "rows": [[i.title, plain_state(i.state), *([plain_note(i.note)] if note else []), i.key, i.url]
                         for i in items]}
    return {"columns": ["항목", "제목", "상태", "쉬운 말", *extra, "주소"],
            "rows": [[i.key, i.title, i.state, plain_state(i.state), *([i.note] if note else []), i.url] for i in items]}


@tool
def list_tasks(ctx: ToolContext, limit: int = 10) -> dict:
    """말한 사람이 이 프로젝트에서 고른 작업 도구(GitHub 이슈 · Jira · Notion 데이터베이스 · Slack 채널)의 최근 항목을 본다."""
    tracker, where = _lookup(ctx)
    try:
        items = tracker.list_items(max(1, min(limit, 30)))
    except TrackerError as e:
        raise ToolError(str(e)) from e
    if not items:
        return {"summary": f"{where}에 항목이 없다", "table": None}
    # 진행 보고가 있으면 내용 칸을 붙인다(«언제 고쳐져요?»에 보고의 예정 · 원인으로 답하게, 11/02)
    return {"summary": f"{where}의 최근 항목 {len(items)}개",
            "table": _rows(ctx, items, note=any(i.note for i in items))}


@tool
def list_pulls(ctx: ToolContext, limit: int = 10) -> dict:
    """말한 사람의 작업 도구(지금은 GitHub)에서 열린 PR을 본다. 리뷰 대기 · 작성 중을 가린다. «리뷰 대기 뭐 있어?»에 쓴다."""
    tracker, where = _lookup(ctx)
    try:
        items = tracker.list_pulls(max(1, min(limit, 30)))
    except TrackerError as e:
        raise ToolError(str(e)) from e
    what = "검토 중인 코드 변경" if _non_dev(ctx) else "열린 PR"
    if not items:
        return {"summary": f"{where}에 {what}이 없다", "table": None}
    table = _rows(ctx, items) if _non_dev(ctx) else {
        "columns": ["PR", "제목", "상태", "쉬운 말", "주소"],
        "rows": [[i.key, i.title, i.state, plain_state(i.state), i.url] for i in items]}
    return {"summary": f"{where}의 {what} {len(items)}개", "table": table}


@tool
def search_tasks(ctx: ToolContext, query: str, limit: int = 10) -> dict:
    """말한 사람의 작업 도구에서 닫힌 이슈 · PR까지 낱말로 찾는다(지금은 GitHub만). 비슷한 일이 전에 있었는지,
    이미 고쳤는지 볼 때 쓴다. query는 핵심 낱말 1~2개(예: «쿠폰», «로그인 버튼»): 낱말이 모두 들어간 것만 찾으므로
    문장을 통째로 넣지 않는다. 결과가 없으면 낱말을 바꿔 한 번 더 찾는다. 찾은 일을 가리키는 진행 보고도 뒤에 붙는다 —
    «언제 되나요?»에는 그 보고의 내용(예정 · 원인)을 근거로 답한다."""
    tracker, where = _lookup(ctx)
    try:
        items = tracker.search_items(query, max(1, min(limit, 30)))
    except TrackerError as e:
        raise ToolError(str(e)) from e
    if not items:
        return {"summary": f"{where}에서 «{query}»로 찾은 항목이 없다", "table": None}
    return {"summary": f"{where}에서 «{query}»로 찾은 항목 {len(items)}개(닫힌 것 포함)",
            "table": _rows(ctx, items, note=True)}


def _task_body(ctx: ToolContext, kind: str, fields: dict | None, body: str) -> str:
    """칸(fields)이 있으면 팀 형식(issue_format.py)으로 본문을 만든다. 칸이 없으면 받은 본문 그대로(회의록 할 일 등)."""
    if not fields:
        return body
    try:
        template = ctx.services.issue_formats(_project(ctx))[kind_of(kind)]
    except ValueError as e:
        raise ToolError(str(e)) from e
    made = render(template, fields, requester=_author_name(ctx))
    return made + (f"\n\n## 메모\n{body.strip()}" if body.strip() else "")


def _homes(ctx: ToolContext):
    """할 일을 만들 곳과 기록을 남길 곳. (이슈 도구, 그 설명, 기록 도구 또는 None, 그 설명).
    비개발자가 말하고 개발자가 다른 도구를 쓰면 이슈는 첫 개발자의 도구에, 기록은 말한 사람의 도구에 둔다(10/29:
    지수가 GitHub 이슈를 직접 다루는 것이 어색했다). 그 밖에는 지금처럼 말한 사람의 도구 하나."""
    project = _project(ctx)
    mine = ctx.services.connection(project, ctx.author)
    dev = ctx.services.issue_owner(project, ctx.author)   # 조회(_lookup)와 같은 규칙
    if dev is None:
        tracker = _tracker(ctx)
        return tracker, tracker.where(), None, ""
    try:
        issues = ctx.services.tracker(project, dev["id"])
    except TrackerError as e:
        raise ToolError(f"{e} (개발자의 작업 도구에 이슈를 만든다)") from e
    if mine.get("tracker", "none") == "none":
        return issues, f"{dev['name']}의 {issues.where()}", None, ""
    try:
        record = _tracker(ctx)
    except ToolError as e:
        return issues, f"{dev['name']}의 {issues.where()}", e, f"{_author_name(ctx)}의 작업 도구"
    return issues, f"{dev['name']}의 {issues.where()}", record, f"{_author_name(ctx)}의 {record.where()}"


def preview_create(ctx: ToolContext, title: str, kind: str = "", fields: dict[str, str] | None = None, body: str = "") -> dict:
    """승인 카드. 이미 있는 일을 또 만들지 않게, 모델이 먼저 찾지 않아도 비슷한 항목을 함께 보여 준다.
    본문은 만들 것 그대로 다 보여 준다(사람이 승인하는 것이 본문이다)."""
    tracker, where, record, record_where = _homes(ctx)
    rows = [["제목", title], ["내용", _task_body(ctx, kind, fields, body)]]
    summary = f"{where}에 할 일을 만든다: «{title}»"
    if record_where:
        summary += f" — {record_where}에는 이슈 링크를 담은 기록을 남긴다"
        rows.append(["기록", record_where if not isinstance(record, Exception) else f"남기지 않음 — {record}"])
    try:
        similar = tracker.similar_items(title)
    except TrackerError as e:
        rows.append(["비슷한 항목", f"찾지 못함 — {e}"])
    else:
        rows += [["비슷한 항목", f"{i.key} {i.title} ({i.state}) {i.url}".strip()] for i in similar] or [["비슷한 항목", "없음"]]
        if similar:
            summary += f" — 비슷한 항목 {len(similar)}개가 있다. 같은 일인지 확인한다"
    return {"summary": summary, "table": {"columns": ["칸", "내용"], "rows": rows}}


@tool(requires_approval=True, preview=preview_create)
def create_task(ctx: ToolContext, title: str, kind: str = "", fields: dict[str, str] | None = None, body: str = "") -> dict:
    """할 일(이슈 · Jira 작업 · Notion 페이지 · Slack 메시지)을 만든다. 보통은 말한 사람이 고른 작업 도구에 만들고,
    비개발자가 말하면 개발자의 작업 도구에 이슈로 만들고 말한 사람의 도구에는 그 링크를 담은 기록을 남긴다. title은 한 줄 요약.
    kind: bug(버그) · feature(기능 요청) · design(디자인 요청 — 글씨 크기 · 색 · 배치처럼 화면 모양 문제).
    fields: 칸 이름 → 말한 내용. 본문 모양은 코드가 팀 형식으로 만든다. 기본 칸 —
    bug: 현상 · 화면 · 환경 · 재현 방법 · 빈도 · 기대 결과 / feature: 하고 싶은 일 · 화면 · 이유 /
    design: 화면 · 지금 모습 · 바라는 모습 · 이유 / 공통: 담당 · 기한 · 근거(요청 원문을 그대로).
    팀 맥락에 «이슈 칸(팀 형식)»이 있으면 그 칸 이름을 쓴다. 모르는 칸은 넣지 않는다(«확인 필요»로 채워진다). 지어내지 않는다.
    body: 칸에 맞지 않는 덧붙일 말(선택). fields 없이 body만 주면 본문을 그대로 쓴다.
    승인 카드에 비슷한 항목이 자동으로 붙는다. 사용자가 전에 있던 일을 물으면 search_tasks로 찾는다."""
    tracker, where, record, record_where = _homes(ctx)
    body = _task_body(ctx, kind, fields, body)
    try:
        item = tracker.create_item(title, body)
    except TrackerError as e:
        raise ToolError(str(e)) from e
    rows = [[item.key, item.url]]
    summary = f"{where}에 만들었다: {item.key} {item.title}"
    if record_where:
        try:
            if isinstance(record, Exception):
                raise TrackerError(str(record))
            note = record.create_item(title, f"개발 쪽 이슈: {item.key} {item.url}".rstrip() + f"\n\n{body}")
            rows.append([record_where, f"{note.key} {note.url}".strip()])
            summary += f". {record_where}에 기록을 남겼다"
        except TrackerError as e:
            rows.append([record_where, f"남기지 못함 — {e}"])
            summary = f"일부 남기지 못했다: {record_where}의 기록. " + summary   # 모델이 «둘 다 남겼다»고 하지 않게
    return {"summary": summary, "table": {"columns": ["항목", "주소"], "rows": rows}}


MINUTES_WHERE = {"issue": "이슈"}   # 회의록 저장 위치. 토큰에 쓰기 권한이 생기면 "pr" 을 더하고, 앱이 승인 카드에서 고르게 한다
MINUTES_LABEL = "회의록"


def _minutes_where(where: str) -> str:
    if where not in MINUTES_WHERE:
        raise ToolError("회의록은 지금 이슈(issue)로만 남긴다")
    return MINUTES_WHERE[where]


_SECTION = re.compile(r"^\s*(?:#+\s*)?(배경|결정|보류|할 일|질문)\s*$")
_NOISE = re.compile(r"\[[0-9:]+\]|[\s\.,·()\[\]«»\-—:]")
SAME_ITEM = 0.6  # 결정 줄과 보류 줄이 이만큼 비슷하면 같은 항목으로 본다


def _same(a: str, b: str) -> bool:
    a, b = _NOISE.sub("", a), _NOISE.sub("", b)
    return bool(a and b) and (a in b or b in a or SequenceMatcher(None, a, b).ratio() >= SAME_ITEM)


def dedupe_minutes(body: str) -> str:
    """보류에 있는 항목을 결정에서 뺀다(10/27 «다크 모드는 나중에 논의»를 두 칸에 적음). 결정이 비면 «없음»."""
    lines = body.split("\n")
    sections, current = {}, None
    for i, line in enumerate(lines):
        m = _SECTION.match(line)
        if m:
            current = m.group(1)
            sections.setdefault(current, [])
        elif current and line.lstrip().startswith("- "):
            sections[current].append(i)
    held = [lines[i].lstrip()[2:] for i in sections.get("보류", [])]
    drop = {i for i in sections.get("결정", []) if any(_same(lines[i].lstrip()[2:], h) for h in held)}
    if not drop:
        return body
    kept = sections["결정"] and all(i in drop for i in sections["결정"])
    out = []
    for i, line in enumerate(lines):
        if i in drop:
            if kept and i == min(drop):
                out.append("- 없음")
            continue
        out.append(line)
    return "\n".join(out)


def _minutes_title(title: str) -> str:
    """«[회의록] 제목». 모델이 이미 붙였으면 한 번만(10/27 «[회의록] [회의록]»)."""
    title = title.strip()
    while title.startswith("[회의록]"):
        title = title[len("[회의록]"):].strip()
    return f"[회의록] {title}"


def _minutes_homes(ctx: ToolContext) -> list[tuple[str, object]]:
    """회의 정리를 남길 곳: 구성원이 고른 도구마다 하나(같은 도구 · 대상은 한 번). (누구의 어디, 도구 또는 TrackerError).
    개발자는 GitHub 를, 비개발자는 Notion 을 보므로 둘 다 남긴다(11/01). 개발자 도구를 앞에 둬서 먼저 만들고,
    나머지 도구의 회의록 · 할 일에는 그 링크를 넣는다. 아무도 고르지 않았으면 말한 사람의 도구(없으면 그 오류)."""
    project = _project(ctx)
    homes = sorted(ctx.services.team_trackers(project), key=lambda pair: pair[0].get("role") != "dev")
    if not homes:
        tracker = _tracker(ctx)
        return [(tracker.where(), tracker)]
    return [(f"{m['name']}의 {t.where()}" if not isinstance(t, TrackerError) else f"{m['name']}의 작업 도구", t)
            for m, t in homes]


def _home_rows(homes) -> list[list[str]]:
    return [["남길 곳", where if not isinstance(t, TrackerError) else f"{where} — 남기지 않음: {t}"] for where, t in homes]


def _homes_text(homes) -> str:
    return " · ".join(where for where, t in homes if not isinstance(t, TrackerError)) or "남길 곳 없음"


def _dev_links(first: Item | None, tasks: list[Item | None]) -> tuple[str, list[str]]:
    """먼저 남긴 곳(개발자 도구)의 회의록 · 할 일 링크를 다음 곳 본문에 붙일 글로."""
    if first is None:
        return "", ["" for _ in tasks]
    head = f"\n\n개발 쪽 회의록: {first.key} {first.url}".rstrip()
    items = [f"\n개발 쪽 이슈: {t.key} {t.url}".rstrip() if t else "" for t in tasks]
    if any(tasks):
        head += "\n개발 쪽 할 일 이슈:\n" + "\n".join(f"- {t.key} {t.title} {t.url}".rstrip() for t in tasks if t)
    return head, items


def preview_minutes(ctx: ToolContext, title: str, body: str, where: str = "issue") -> dict:
    homes = _minutes_homes(ctx)
    return {"summary": f"{_homes_text(homes)}에 회의록을 남긴다",
            "table": {"columns": ["항목", "내용"], "rows": [["저장 위치", _minutes_where(where)], *_home_rows(homes),
                                                          ["제목", _minutes_title(title)], ["내용", _short(dedupe_minutes(body))]]}}


@tool(requires_approval=True, preview=preview_minutes)
def save_minutes(ctx: ToolContext, title: str, body: str, where: str = "issue") -> dict:
    """회의록을 남긴다(회의 서기). title은 «10/28 쿠폰 회의»처럼 날짜 · 주제, body는 결정 · 보류 · 할 일 · 질문을
    항목마다 녹음 시각과 함께 적은 회의록. 확인 필요 구간은 그대로 옮긴다. where는 저장 위치로 지금은 issue 만 된다.
    구성원이 고른 작업 도구마다(개발자 GitHub · 비개발자 Notion 등) 남긴다. 할 일은 이 도구가 아니라 create_task로 하나씩 만든다."""
    _minutes_where(where)
    text = dedupe_minutes(body)
    made, done, failed, first = [], [], [], None
    for place, tracker in _minutes_homes(ctx):
        if isinstance(tracker, TrackerError):
            failed.append(place)
            made.append([place, "남기지 못함", _minutes_title(title), str(tracker)])
            continue
        link, _ = _dev_links(first, [])
        try:
            item = tracker.create_item(_minutes_title(title), text + link, labels=(MINUTES_LABEL,))
        except TrackerError as e:
            failed.append(place)
            made.append([place, "남기지 못함", _minutes_title(title), str(e)])
            continue
        first = first or item
        done.append(f"{place}에 회의록을 남겼다: {item.key} {item.title}")
        made.append([place, item.key, item.title, item.url])
    if not done:
        raise ToolError("회의록을 어디에도 남기지 못했다: " + " / ".join(r[3] for r in made))
    summary = ". ".join(done) + (f". {', '.join(failed)}에는 남기지 못했다" if failed else "")
    return {"summary": summary, "table": {"columns": ["어디", "항목", "제목", "주소"], "rows": made}}


def _built(ctx: ToolContext, minutes: dict):
    """정해진 칸 회의록을 코드 규칙으로 확인 · 고친다. 틀리면 무엇이 틀렸는지 ToolError 로(두 번째부터는 글 회의록으로 안내)."""
    from agent_host.minutes import MinutesError, build

    project = _project(ctx)
    members = project.get("members") or []
    turn = ctx.turn if ctx.turn is not None else {}
    try:
        return build(minutes, turn.get("transcript") or "", list(dict.fromkeys(m.get("title") for m in members if m.get("title"))),
                     [m.get("name") for m in members if m.get("name")], turn.get("duration"),
                     {m["name"]: m["title"] for m in members if m.get("name") and m.get("title")})
    except MinutesError as e:
        turn["draft_failures"] = turn.get("draft_failures", 0) + 1
        if turn["draft_failures"] >= 2:
            raise ToolError(f"{e}. 두 번 틀렸으니 tracker__save_minutes 로 글 회의록을 남기고 할 일은 tracker__create_task 로 만든다") from e
        raise ToolError(f"{e}. 고쳐서 다시 부른다") from e


def preview_draft(ctx: ToolContext, minutes: dict) -> dict:
    m = _built(ctx, minutes)
    homes = _minutes_homes(ctx)
    rows = [["회의록", _minutes_title(m.title)], *_home_rows(homes), ["내용", _short(m.text)]]
    rows += [[f"할 일 · {t['group']}", f"{t['title']} — {t['owner']}" + (f" · {t['due']}" if t["due"] else "")] for t in m.tasks]
    rows += [["코드가 고친 것", n] for n in m.notes[:5]]
    return {"summary": f"{_homes_text(homes)}에 회의록 하나와 할 일 {len(m.tasks)}개를 남긴다",
            "table": {"columns": ["항목", "내용"], "rows": rows}}


@tool(requires_approval=True, preview=preview_draft)
def draft_minutes(ctx: ToolContext, minutes: dict) -> dict:
    """녹음 · 회의 메모를 정해진 칸(JSON)으로 정리해 회의록과 할 일을 한 번에 남긴다(승인 카드 한 장).
    구성원이 고른 작업 도구마다(개발자 GitHub · 비개발자 Notion 등) 같은 회의록과 할 일을 남긴다.
    minutes = {"title": "날짜 · 주제", "background": ["왜 모였는지(문제 · 숫자) [분:초]"],
      "speakers": [{"speaker": 번호, "name": 이름 또는 null, "role": 구성원 직함 또는 null, "how": "name|role|unknown",
                    "evidence": 그렇게 본 단서}],
      "items": [{"kind": "결정|보류|할 일|질문", "text": 내용, "speaker": 말한 화자 번호, "owner": 담당(아는 경우만),
                 "due": 기한(말한 경우만), "quote": 받아쓴 글에서 그대로 옮긴 짧은 근거, "time": "분:초"}]}.
    규칙(근거 확인 · 글에 없는 이름 지움 · 직무 추정 표시 · 담당 채움 · 결정과 보류 중복 · 업무별 묶기)은 이 도구가 지킨다."""
    m = _built(ctx, minutes)
    made, done, failed = [], [], []
    first, first_tasks = None, []
    for place, tracker in _minutes_homes(ctx):
        if isinstance(tracker, TrackerError):
            failed.append(f"{place}(회의록 · 할 일)")
            made.append([place, "남기지 못함", _minutes_title(m.title), str(tracker)])
            continue
        head_link, task_links = _dev_links(first, first_tasks or [None] * len(m.tasks))
        try:
            head = tracker.create_item(_minutes_title(m.title), m.text + head_link, labels=(MINUTES_LABEL,))
        except TrackerError as e:
            failed.append(f"{place}(회의록 · 할 일)")
            made.append([place, "남기지 못함", _minutes_title(m.title), str(e)])
            continue
        made.append([place, head.key, head.title, head.url])
        mark = head.key if first is None else head.url or head.key
        tasks, missed = [], []
        for t, link in zip(m.tasks, task_links):   # 회의록이 생긴 뒤에는 오류로 끝내지 않는다 — 다시 부르면 회의록이 또 생긴다(10/27 검토)
            try:
                item = tracker.create_item(t["title"], f"{t['body']}\n확인: 회의록 {mark}{link}")
                tasks.append(item)
                made.append([place, item.key, item.title, item.url])
            except TrackerError as e:
                tasks.append(None)
                missed.append(t["title"])
                made.append([place, "남기지 못함", t["title"], str(e)])
        if first is None:
            first, first_tasks = head, tasks
        done.append(f"{place}에 회의록 {head.key}와 할 일 {len(m.tasks) - len(missed)}개를 남겼다")
        if missed:
            failed.append(f"{place}의 할 일 {len(missed)}개")
    if not done:
        raise ToolError("회의록을 어디에도 남기지 못했다: " + " / ".join(r[3] for r in made))
    summary = ". ".join(done)
    if failed:
        summary += (f". 남기지 못한 것: {', '.join(failed)} — draft_minutes 를 다시 부르지 말고 "
                    f"tracker__create_task 로 빠진 할 일만 만든다(본문에 «확인: 회의록 {first.key}»)")
    return {"summary": summary, "table": {"columns": ["어디", "항목", "제목", "주소"], "rows": made}}


# 댓글 달 항목 모양: GitHub #12(또는 12) · Jira SHOP-3 · Slack 메시지 ts · Notion 페이지 ID.
# 10/27 지시문 녹화에서 모델이 ref 에 «GitHub demo/shopping-app»을 넣어 댓글이 실패했다. 모양이 아니면 새 항목으로 남긴다
_REF = re.compile(r"#?\d+|[A-Z][A-Z0-9]*-\d+|\d+\.\d+|[0-9a-f]{32}|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _ref(ref: str) -> str:
    ref = (ref or "").strip()
    if not _REF.fullmatch(ref):
        return ""
    return f"#{ref}" if ref.isdigit() else ref


def _destinations(ctx: ToolContext, ref: str) -> list[tuple[str, object, str]]:
    """진행 보고를 남길 구성원들의 작업 도구. (누구의 어디, 도구 또는 오류, 남기는 방법).
    ref는 말한 사람의 도구 항목이라 그 도구에서만 댓글로 쓰고, 나머지는 새 항목으로 쓴다."""
    project = _project(ctx)
    mine = ctx.services.connection(project, ctx.author)
    out = []
    for member, tracker in ctx.services.team_trackers(project):
        if isinstance(tracker, TrackerError):
            out.append((f"{member['name']}의 도구", tracker, f"남기지 않음 — {tracker}"))
            continue
        same = (member["tracker"], member["target"]) == (mine.get("tracker"), mine.get("target"))
        how = f"{ref} 댓글" if ref and same else "새 항목"
        out.append((f"{member['name']}의 {tracker.where()}", tracker, how))
    return out


def _check_plain(plain: str) -> None:
    """보낼 글(plain)은 비개발자가 읽는다. 개발 용어가 남았으면 승인 카드를 띄우기 전에 돌려보낸다(10/27: 6번 모두 «PR · 머지»)."""
    words = report_jargon(plain)
    if words:
        raise ToolError(f"보낼 글(plain)에 개발 용어 {', '.join(f'«{w}»' for w in words)}가 있다. 비개발자가 읽는 글이라 "
                        f"쉬운 말로 바꿔 다시 부른다({EXAMPLES}). 개발 용어 · 번호는 detail 에 둔다")


def preview_report(ctx: ToolContext, plain: str, detail: str = "", ref: str = "") -> dict:
    _project(ctx)
    _check_plain(plain)
    ref = _ref(ref)
    rows = [["#진행 채널", _short(plain)]]
    rows += [[where, how] for where, _, how in _destinations(ctx, ref)] or [["작업 도구", "고른 사람이 없다 — 채널에만 남긴다"]]
    if detail:
        rows.append(["개발 메모", _short(detail)])
    return {"summary": f"{_author_name(ctx)} 님의 진행 보고를 팀에 알린다", "table": {"columns": ["어디에", "내용"], "rows": rows}}


@tool(requires_approval=True, preview=preview_report)
def send_progress_report(ctx: ToolContext, plain: str, detail: str = "", ref: str = "") -> dict:
    """개발 진행 상황을 팀에 알린다(통역). 개발자가 «진행 보고 보내 줘»처럼 부탁할 때 쓴다.
    plain: 비개발자가 읽을 쉬운 말 보고. 개발 용어를 풀어 쓰고, 무엇이 됐는지 · 남은 것 · 언제 · 누구에게 어떤 영향인지를
    3~5줄로. 대화에 없는 내용은 지어내지 않는다.
    detail: 개발자용 메모(바꾼 파일 · PR · 이슈 번호 등, 선택).
    ref: 댓글을 달 항목 번호(GitHub #12 · Jira SHOP-3 · Notion 페이지 ID · Slack 메시지 ts). 말한 사람이 항목을 직접 말했을 때만 넣는다.
    저장소 이름 · 주소 · 도구 이름은 넣지 않는다. 모르면 비운다(그러면 새 항목으로 남긴다).
    «진행» 채널에는 plain을, 구성원들이 고른 작업 도구(같은 도구는 한 번)에는 plain과 detail을 남긴다."""
    project = _project(ctx)
    _check_plain(plain)
    ref = _ref(ref)
    name = _author_name(ctx)
    body = plain + (f"\n\n개발 메모:\n{detail}" if detail else "")
    rows = []
    for where, tracker, how in _destinations(ctx, ref):
        if isinstance(tracker, TrackerError):
            rows.append([where, how])
            continue
        try:
            if how.endswith("댓글"):
                rows.append([where, tracker.comment(ref, body) or "댓글 남김"])
            else:
                item = tracker.create_item(f"{REPORT_TITLE} — {name} {date.today():%m/%d}", body)
                rows.append([where, f"{item.key} {item.url}".strip()])
        except TrackerError as e:
            rows.append([where, f"남기지 못함 — {e}"])
    if not rows:
        rows.append(["작업 도구", "고른 사람이 없다 — 채널에만 남김"])
    ctx.services.post_to_channel(project["id"], REPORT_CHANNEL, f"📣 {name} 님 진행 보고\n\n{plain}", by=ctx.author)
    missed = [where for where, result in rows if result.startswith(("남기지 못함", "남기지 않음"))]
    rows.insert(0, ["#진행 채널", "남김"])
    # 한 곳이라도 못 남겼으면 요약이 먼저 말한다 — 모델이 «남겼습니다»라고 하지 않게(S3P-dev-progress, 10/26)
    summary = (f"일부 남기지 못했다: {', '.join(missed)}. #진행 채널에는 남겼다" if missed
               else "진행 보고를 #진행 채널과 팀원들의 작업 도구에 남겼다")
    return {"summary": summary, "table": {"columns": ["어디에", "결과"], "rows": rows}}


AGENT = Agent(
    id="tracker",
    name="작업 도구 담당",
    description="사람마다 고른 GitHub · Jira · Notion · Slack에서 할 일을 보고 만들고, 개발 진행을 쉬운 말로 팀에 알린다.",
    tools=[list_tasks, list_pulls, search_tasks, create_task, send_progress_report, save_minutes, draft_minutes],
)
