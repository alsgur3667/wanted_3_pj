"""작업 보관소 담당 — 프로젝트에 연결된 GitHub · Notion · Jira에 할 일과 진행 보고를 남긴다.

도구는 지금 대화의 프로젝트(`ctx.project`)에서만 동작한다. 보관소에 쓰는 일은 모두 사용자 승인을 거친다.
진행 보고는 «통역»이다: 매니저가 개발자의 말을 비개발자가 읽을 쉬운 말로 바꿔 «진행» 채널에 남긴다.
"""

from __future__ import annotations

from datetime import date

from agent_host.spec import Agent, ToolContext, ToolError, tool
from agent_host.trackers import TrackerError

REPORT_CHANNEL = "진행"
PREVIEW_CHARS = 300


def _project(ctx: ToolContext) -> dict:
    if ctx.project is None or ctx.services is None:
        raise ToolError("프로젝트 채널에서만 쓸 수 있다")
    return ctx.project


def _tracker(ctx: ToolContext):
    project = _project(ctx)
    try:
        return ctx.services.tracker(project)
    except TrackerError as e:
        raise ToolError(str(e)) from e


def _author_name(ctx: ToolContext) -> str:
    account = ctx.services.store.get_account(ctx.author) if ctx.author else None
    return account["name"] if account else "팀원"


def _short(text: str) -> str:
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS] + "…"


@tool
def list_tasks(ctx: ToolContext, limit: int = 10) -> dict:
    """이 프로젝트에 연결된 작업 보관소(GitHub 이슈 · Notion 데이터베이스 · Jira)의 최근 항목을 본다."""
    tracker = _tracker(ctx)
    try:
        items = tracker.list_items(max(1, min(limit, 30)))
    except TrackerError as e:
        raise ToolError(str(e)) from e
    if not items:
        return {"summary": f"{tracker.where()}에 열린 항목이 없다", "table": None}
    return {"summary": f"{tracker.where()}의 최근 항목 {len(items)}개",
            "table": {"columns": ["항목", "제목", "상태", "주소"], "rows": [[i.key, i.title, i.state, i.url] for i in items]}}


def preview_create(ctx: ToolContext, title: str, body: str) -> dict:
    tracker = _tracker(ctx)
    return {"summary": f"{tracker.where()}에 할 일을 만든다: «{title}»",
            "table": {"columns": ["칸", "내용"], "rows": [["제목", title], ["내용", _short(body)]]}}


@tool(requires_approval=True, preview=preview_create)
def create_task(ctx: ToolContext, title: str, body: str) -> dict:
    """연결된 작업 보관소에 할 일(이슈 · 페이지 · Jira 작업)을 만든다. title은 한 줄 요약,
    body는 무엇을 · 왜 · 확인 방법. 모르는 내용(환경 · 담당 · 기한)은 지어내지 말고 «확인 필요»로 적는다."""
    tracker = _tracker(ctx)
    try:
        item = tracker.create_item(title, body)
    except TrackerError as e:
        raise ToolError(str(e)) from e
    return {"summary": f"{tracker.where()}에 만들었다: {item.key} {item.title}",
            "table": {"columns": ["항목", "주소"], "rows": [[item.key, item.url]]}}


def _report_where(ctx: ToolContext, ref: str) -> tuple[object | None, str]:
    """(보관소 또는 None, 보관소에 어떻게 남기는지 설명)."""
    project = _project(ctx)
    try:
        tracker = ctx.services.tracker(project)
    except TrackerError as e:
        return None, f"보관소에는 남기지 않는다 — {e}"
    return tracker, f"{tracker.where()} {ref} 댓글" if ref else f"{tracker.where()}에 새 항목"


def preview_report(ctx: ToolContext, plain: str, detail: str = "", ref: str = "") -> dict:
    _project(ctx)
    _, where = _report_where(ctx, ref)
    rows = [["#진행 채널", _short(plain)], ["보관소", where]]
    if detail:
        rows.append(["개발 메모", _short(detail)])
    return {"summary": f"{_author_name(ctx)} 님의 진행 보고를 팀에 알린다", "table": {"columns": ["어디에", "내용"], "rows": rows}}


@tool(requires_approval=True, preview=preview_report)
def send_progress_report(ctx: ToolContext, plain: str, detail: str = "", ref: str = "") -> dict:
    """개발 진행 상황을 팀에 알린다(통역). 개발자가 «진행 보고 보내 줘»처럼 부탁할 때 쓴다.
    plain: 비개발자가 읽을 쉬운 말 보고. 개발 용어를 풀어 쓰고, 무엇이 됐는지 · 남은 것 · 언제 · 누구에게 어떤 영향인지를
    3~5줄로. 대화에 없는 내용은 지어내지 않는다.
    detail: 개발자용 메모(바꾼 파일 · PR · 이슈 번호 등, 선택).
    ref: 보관소 항목(GitHub #12 · Jira SHOP-3 · Notion 페이지 ID, 선택). 있으면 그 항목 댓글로, 없으면 새 항목으로 남긴다.
    «진행» 채널에는 plain을, 보관소에는 plain과 detail을 남긴다."""
    project = _project(ctx)
    name = _author_name(ctx)
    tracker, _ = _report_where(ctx, ref)
    rows = []
    if tracker is not None:
        body = plain + (f"\n\n개발 메모:\n{detail}" if detail else "")
        try:
            if ref:
                rows.append(["보관소", tracker.comment(ref, body)])
            else:
                item = tracker.create_item(f"진행 보고 — {name} {date.today():%m/%d}", body)
                rows.append(["보관소", f"{item.key} {item.url}"])
        except TrackerError as e:
            rows.append(["보관소", f"남기지 못함 — {e}"])
    else:
        rows.append(["보관소", "연결 안 됨 — 채널에만 남김"])
    ctx.services.post_to_channel(project["id"], REPORT_CHANNEL, f"📣 {name} 님 진행 보고\n\n{plain}", by=ctx.author)
    rows.insert(0, ["#진행 채널", "남김"])
    return {"summary": "진행 보고를 #진행 채널에 남겼다", "table": {"columns": ["어디에", "결과"], "rows": rows}}


AGENT = Agent(
    id="tracker",
    name="작업 보관소 담당",
    description="프로젝트에 연결된 GitHub · Notion · Jira에서 할 일을 보고 만들고, 개발 진행을 쉬운 말로 팀에 알린다.",
    tools=[list_tasks, create_task, send_progress_report],
)
