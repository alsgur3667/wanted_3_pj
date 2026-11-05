"""파일 정리기 — FileFlow 코어를 감싸는 에이전트.

이 파일은 코어 함수를 부르기만 한다. 파일을 실제로 옮기는 코드는 여전히
`fileflow/mover.py` 하나뿐이고, 옮기는 도구는 모두 사용자 승인을 거친다.
"""

from __future__ import annotations

import os
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from agent_host.spec import Agent, Setting, ToolContext, ToolError, tool
from fileflow import destinations, finder, journal, layout, mover, planner, safety, scanner, survey
from fileflow.content_index import ContentIndex
from fileflow.ocr import load_ocr
from fileflow.formatting import format_size

Category = Literal["Images", "Documents", "Videos", "Audio", "Archives", "Others"]

MAX_ROWS = 100
PLAN_ROWS = 50


def _roots(ctx: ToolContext) -> list[Path]:
    return [Path(r) for r in ctx.settings.get("roots") or []]


def _inside_roots(ctx: ToolContext, folder: str) -> Path:
    target = Path(folder)
    if not any(safety.is_inside(root, target) for root in _roots(ctx)):
        raise ToolError(f"설정한 폴더 밖이다: {folder}")
    if not target.is_dir():
        raise ToolError(f"폴더가 없다: {folder}")
    return target


def _content(ctx: ToolContext) -> ContentIndex:
    """내용 색인 DB. 내 PC에만 있다(LOCALAPPDATA/FileFlow/content.db)."""
    if "content" not in ctx.state:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        db = os.environ.get("FILEFLOW_CONTENT_DB") or Path(base) / "FileFlow" / "content.db"
        ctx.state["content"] = ContentIndex(db, ocr=load_ocr())
    return ctx.state["content"]


KIND_NAMES = {"pdf": "PDF", "office": "오피스", "image": "이미지", "text": "텍스트"}


def _index(ctx: ToolContext) -> list[finder.FoundFile]:
    # 처음 한 번만 디스크를 훑는다. 그 뒤 찾기는 메모리에서 바로 거른다 (24만 개 기준 82ms)
    cache = ctx.state.setdefault("index", {})
    files: list[finder.FoundFile] = []
    for root in _roots(ctx):
        key = str(root)
        if key not in cache:
            cache[key], _ = finder.scan_tree(root)
        files.extend(cache[key])
    return files


@tool
def find_files(
    ctx: ToolContext,
    query: str,
    categories: list[Category] = [],  # noqa: B006 — 스키마용 기본값, spec이 호출마다 새로 만든다
    modified_after: date | None = None,
    min_size_mb: float | None = None,
    limit: int = 20,
) -> dict:
    """설정한 폴더에서 파일을 찾는다. query는 공백으로 나눈 조각이 모두 들어간 이름·폴더를 찾는다(순서 무관). 빈 문자열이면 조건만으로 거른다."""
    found = finder.search(
        _index(ctx),
        query=query,
        categories=categories,
        modified_after=datetime.combine(modified_after, datetime.min.time()) if modified_after else None,
        min_size_bytes=int(min_size_mb * 1024 * 1024) if min_size_mb is not None else None,
    )
    shown = found[: max(1, min(limit, MAX_ROWS))]
    rows = [
        [f.name, f.folder or ".", format_size(f.size_bytes), f.modified_at.strftime("%Y-%m-%d"), str(f.path)]
        for f in shown
    ]
    label = f"'{query}' " if query else ""
    summary = f"{label}{len(found):,}개 중 {len(shown)}개" if len(found) > len(shown) else f"{label}{len(found)}개 찾음"
    return {"summary": summary, "table": {"columns": ["이름", "폴더", "크기", "수정일", "경로"], "rows": rows}}


@tool
def plan_organize(ctx: ToolContext, folder: str) -> dict:
    """폴더 안 파일을 종류별 하위 폴더(Images·Documents 등)로 옮기는 계획을 만든다. 아무것도 옮기지 않는다. 실행은 apply_plan."""
    target = Path(folder)
    if not any(safety.is_inside(root, target) for root in _roots(ctx)):
        raise ToolError(f"설정한 폴더 밖이다: {folder}")
    try:
        root = safety.validate_root(target)
        plan = planner.build_plan(scanner.scan(root))
    except (safety.UnsafeRootError, scanner.ScanError) as e:
        raise ToolError(str(e)) from e

    plan_id = uuid.uuid4().hex[:8]
    ctx.state.setdefault("plans", {})[plan_id] = plan
    counts = ", ".join(f"{category} {len(items)}개" for category, items in plan.by_category().items())
    renamed = sum(1 for item in plan.movable if item.renamed)
    summary = (
        f"계획 {plan_id}: {len(plan.movable)}개 이동 ({counts or '없음'}), "
        f"이름 바뀜 {renamed}개, 옮길 수 없음 {len(plan.blocked)}개"
    )
    return {"summary": summary, "table": _plan_table(plan.items, root), "plan_id": plan_id}


def _plan_table(items, root: Path) -> dict:
    rows = [
        [str(item.source.relative_to(root)), str(item.destination.relative_to(root)) if item.will_move else "-",
         "이동" if item.status == planner.STATUS_OK else "이름 바꿔 이동" if item.renamed else item.reason]
        for item in items[:PLAN_ROWS]
    ]
    return {"columns": ["파일", "이동 위치", "상태"], "rows": rows}


def _plan(ctx: ToolContext, plan_id: str) -> planner.MovePlan:
    plan = ctx.state.get("plans", {}).get(plan_id)
    if plan is None:
        raise ToolError("계획이 만료됨, 다시 만들어 주세요")
    return plan


def _excluded(plan: planner.MovePlan, exclude: list[str]) -> set[str]:
    """제외할 원본 경로. LLM은 표에 보인 상대 경로를 줄 때가 많아 계획 폴더 기준으로 푼다.

    계획에 없는 항목은 조용히 넘기지 않는다. "메모.txt는 빼고"를 놓치면 사용자가
    빼라고 한 파일이 옮겨진다.
    """
    movable = {safety.taken_key(item.source) for item in plan.movable}
    keys = set()
    for p in exclude:
        key = safety.taken_key(plan.root / p)  # 절대 경로면 그대로다
        if key not in movable:
            raise ToolError(f"계획에 없는 파일이라 제외할 수 없다: {p}")
        keys.add(key)
    return keys


def preview_apply(ctx: ToolContext, plan_id: str, exclude: list[str]) -> dict:
    plan = _plan(ctx, plan_id)
    excluded = _excluded(plan, exclude)
    moving = [item for item in plan.movable if safety.taken_key(item.source) not in excluded]
    renamed = sum(1 for item in moving if item.renamed)
    summary = f"{len(moving)}개 이동 · {renamed}개 이름 변경 · {len(plan.movable) - len(moving)}개 제외"
    return {"summary": summary, "table": _plan_table(tuple(moving), plan.root)}


@tool(requires_approval=True, preview=preview_apply)
def apply_plan(ctx: ToolContext, plan_id: str, exclude: list[str] = []) -> dict:  # noqa: B006
    """plan_organize로 만든 계획을 실행한다. 사용자가 승인한 뒤에만 실행된다. exclude에 경로를 넣으면 그 파일은 옮기지 않는다."""
    plan = _plan(ctx, plan_id)
    excluded = _excluded(plan, exclude)
    del ctx.state["plans"][plan_id]  # 같은 계획을 두 번 실행하지 못하게 먼저 꺼낸다
    report = mover.apply_plan(plan, excluded=excluded)
    journal.record(report.root, report.moved)
    ctx.state.pop("index", None)  # 옮긴 뒤에 찾으면 새 위치가 보여야 한다
    problems = [o for o in report.outcomes if o.result != mover.RESULT_MOVED]
    rows = [[o.source.name, o.result, o.reason] for o in problems[:PLAN_ROWS]]
    summary = f"옮김 {len(report.moved)}개, 건너뜀 {len(report.skipped)}개, 실패 {len(report.failed)}개"
    return {"summary": summary, "table": {"columns": ["파일", "결과", "이유"], "rows": rows} if rows else None}


def _last_batch():
    batch = journal.last_batch()
    if batch is None:
        raise ToolError("되돌릴 정리가 없다")
    return batch


def preview_undo(ctx: ToolContext) -> dict:
    batch = _last_batch()
    return {
        "summary": f"{batch.at:%Y-%m-%d %H:%M}에 옮긴 {batch.count}개를 원래 자리로 되돌린다 ({batch.root})",
        "table": {"columns": ["지금 위치", "원래 위치"], "rows": [[m.destination, m.source] for m in batch.moves[:PLAN_ROWS]]},
    }


@tool(requires_approval=True, preview=preview_undo)
def undo_last(ctx: ToolContext) -> dict:
    """가장 최근 정리를 되돌린다. 사용자가 승인한 뒤에만 실행된다."""
    report = mover.undo_batch(_last_batch())
    ctx.state.pop("index", None)
    rows = [[str(o.moved_to), o.result, o.reason] for o in report.outcomes if o.result != mover.UNDO_RESTORED]
    summary = f"되돌림 {len(report.restored)}개, 건너뜀 {len(report.skipped)}개, 실패 {len(report.failed)}개"
    return {"summary": summary, "table": {"columns": ["파일", "결과", "이유"], "rows": rows[:PLAN_ROWS]} if rows else None}


# --- 보낼 곳 제안 정리: 살펴보기 → 매니저 제안 → 카드 답 → 실행 ---


NO_DESTINATION = "같은 드라이브에 보낼 곳이 없어요. 설정의 보낼 수 있는 곳에 이 드라이브의 폴더를 추가해 주세요"


class ProposedMove(BaseModel):
    item: int
    to: str


class ProposedQuestion(BaseModel):
    item: int
    text: str
    options: list[str]


def _layout(ctx: ToolContext, plan_id: str) -> layout.LayoutPlan:
    plan = ctx.state.get("layouts", {}).get(plan_id)
    if plan is None:
        raise ToolError("계획이 만료됨, 다시 만들어 주세요")
    return plan


@tool
def survey_folder(ctx: ToolContext, folder: str) -> dict:
    """폴더 맨 위 항목(파일과 폴더)과 보낼 곳 후보(기본 폴더 · 설정의 보낼 수 있는 곳, 하위 폴더 두 층)를 살펴본다. 아무것도 옮기지 않는다. 다음은 propose_layout."""
    target = _inside_roots(ctx, folder)
    try:
        found = survey.survey(target)
    except (safety.UnsafeRootError, scanner.ScanError) as e:
        raise ToolError(str(e)) from e
    extra = [Path(p) for p in ctx.settings.get("destinations") or []]
    places = destinations.gather(found.root, destinations.known_folders(), extra)
    if not places:
        raise ToolError(NO_DESTINATION)

    plan_id = uuid.uuid4().hex[:8]
    ctx.state.setdefault("layouts", {})[plan_id] = layout.LayoutPlan(
        plan_id=plan_id, survey=found, destinations=places, moves={}, questions=[], kept={}, extra_allowed=set(),
    )
    lines = [f"계획 {plan_id}: 항목 {len(found.items)}개, 남은 항목 {found.left_over}개", "보낼 곳 후보:"]
    for place in places:
        children = ", ".join(place.children) or "하위 폴더 없음"
        lines.append(f"- {place.label} ({place.path}): {children}")
    rows = [
        [str(item.index), item.path.name, "폴더" if item.is_dir else "파일",
         layout._bundle_note(item) if item.bundle else "-", item.modified_at.strftime("%Y-%m-%d")]
        for item in found.items
    ]
    return {
        "summary": "\n".join(lines),
        "table": {"columns": ["번호", "이름", "종류", "덩어리", "수정일"], "rows": rows},
        "plan_id": plan_id,
    }


@tool
def propose_layout(
    ctx: ToolContext,
    plan_id: str,
    moves: list[ProposedMove],
    questions: list[ProposedQuestion] = [],  # noqa: B006
) -> dict:
    """survey_folder로 만든 계획에 항목별 보낼 곳(moves)과 질문(questions)을 넣는다. to는 "문서", "문서/과제"처럼 후보 이름표와 하위 경로다. 규칙을 어긴 항목은 이유와 함께 거절한다. 아무것도 옮기지 않는다."""
    plan = _layout(ctx, plan_id)
    if plan.shown:   # 카드를 보여 준 뒤 고칠 말로 다시 제안한다. 고칠 기회를 새로 준다
        plan.retried = False
        plan.shown = False
    reasons = layout.propose(
        plan,
        [(m.item, m.to) for m in moves],
        [(q.item, q.text, list(q.options)) for q in questions],
    )
    rejected = [r for r in reasons if r != layout.RETRY_NOTICE and not layout.is_note(r)]
    lines = [
        f"계획 {plan_id}: 이동 {len(plan.moves)}개 · 질문 {layout.open_questions(plan)}개 받아들임, 거절 {len(rejected)}개",
        *reasons,
    ]
    if rejected and layout.RETRY_NOTICE not in reasons:
        lines.append("거절한 항목을 고쳐 한 번 더 제안할 수 있다")
    view = layout.view(plan)
    return {"summary": "\n".join(lines), "table": None, "view": view}


@tool
def answer_layout(ctx: ToolContext, plan_id: str, question: int, option: int) -> dict:
    """승인 카드에서 고른 질문 보기(option은 0부터)를 계획에 반영한다. 앱이 부른다. 매니저는 부르지 않는다."""
    plan = _layout(ctx, plan_id)
    try:
        layout.answer(plan, question, option)
    except ValueError as e:
        raise ToolError(str(e)) from e
    view = layout.view(plan)
    return {"summary": view["summary"], "table": None, "view": view}


def preview_layout(ctx: ToolContext, plan_id: str) -> dict:
    plan = _layout(ctx, plan_id)
    plan.shown = True
    view = layout.view(plan)
    return {"summary": view["summary"], "table": None, "view": view}


@tool(requires_approval=True, preview=preview_layout)
def apply_layout(ctx: ToolContext, plan_id: str) -> dict:
    """propose_layout으로 채운 계획을 실행한다. 사용자가 승인하고 질문이 모두 풀린 뒤에만 실행된다."""
    plan = _layout(ctx, plan_id)
    remaining = layout.open_questions(plan)
    if remaining:
        raise ToolError(f"확인할 것이 {remaining}개 남아 있어 정리하지 않는다")
    del ctx.state["layouts"][plan_id]  # 같은 계획을 두 번 실행하지 못하게 먼저 꺼낸다

    # 제안 뒤에 디스크가 바뀌었을 수 있어 실행 직전에 규칙을 다시 거친다
    items = {item.index: item for item in plan.survey.items}
    rechecked = []
    for index, target in list(plan.moves.items()):
        reason = layout.check(plan, items[index], target)
        if reason:
            del plan.moves[index]
            rechecked.append([items[index].path.name, mover.RESULT_SKIPPED, reason])

    allowed = [d.path for d in plan.destinations] + [Path(k) for k in plan.extra_allowed]
    report = mover.apply_items(plan.survey.root, layout.move_items(plan), allowed=allowed)
    journal.record(report.root, report.moved)
    ctx.state.pop("index", None)  # 옮긴 뒤에 찾으면 새 위치가 보여야 한다
    problems = [o for o in report.outcomes if o.result != mover.RESULT_MOVED]
    rows = (rechecked + [[o.source.name, o.result, o.reason] for o in problems])[:PLAN_ROWS]
    summary = (
        f"옮김 {len(report.moved)}개, 건너뜀 {len(report.skipped) + len(rechecked)}개, 실패 {len(report.failed)}개"
    )
    return {"summary": summary, "table": {"columns": ["파일", "결과", "이유"], "rows": rows} if rows else None}


# --- 내용 검색: 문서 · PDF 글자, 이미지 속 글자(OCR)로 찾는다 ---


def preview_index(ctx: ToolContext, folder: str) -> dict:
    target = _inside_roots(ctx, folder)
    plan = _content(ctx).scan(target)
    total = sum(plan.counts.values())
    minutes = plan.estimate_seconds / 60
    if not plan.todo:
        estimate = "없음(새로 읽을 파일이 없다)"
    elif minutes >= 1:
        estimate = f"약 {minutes:.0f}분"
    else:
        estimate = f"약 {max(1, round(plan.estimate_seconds))}초"
    ocr = "" if _content(ctx).ocr or not plan.counts.get("image") else " · OCR이 설치되지 않아 이미지는 건너뜀"
    summary = (f"{target.name} 안 {total}개 — 새 파일 {len(plan.new)} · 바뀐 파일 {len(plan.changed)} · "
               f"그대로 {len(plan.same)} · 지워진 파일 {len(plan.removed)}, 예상 {estimate}{ocr}")
    rows = [[KIND_NAMES[k], str(n)] for k, n in plan.counts.items()]
    return {"summary": summary, "table": {"columns": ["종류", "개수"], "rows": rows}}


@tool(requires_approval=True, preview=preview_index)
def index_files(ctx: ToolContext, folder: str) -> dict:
    """폴더 안 문서 · PDF · 이미지의 글자를 뽑아 내용 검색 색인을 만든다(바뀐 파일만). 사용자가 승인한 뒤에만 실행된다. 이미지와 스캔 PDF는 OCR로 읽는다."""
    target = _inside_roots(ctx, folder)
    index = _content(ctx)
    report = index.build(index.scan(target))
    summary = f"색인 {report.indexed}개, 지워진 파일 정리 {report.removed}개, 건너뜀 {len(report.skipped)}개"
    if report.remaining:
        summary += f", 남은 {report.remaining}개는 다시 실행하면 이어서 색인"
    rows = [[p.name, reason] for p, reason in report.skipped[:PLAN_ROWS]]
    return {"summary": summary, "table": {"columns": ["건너뛴 파일", "이유"], "rows": rows} if rows else None}


@tool
def search_content(ctx: ToolContext, query: str, limit: int = 20) -> dict:
    """색인한 파일의 내용(문서 글자, 이미지 속 글자)에서 찾는다. 공백으로 나눈 낱말이 모두 들어간 곳을 보여 준다. 먼저 index_files로 색인해야 한다."""
    hits = _content(ctx).search(query, _roots(ctx), limit=max(1, min(limit, MAX_ROWS)))
    if not hits:
        return {"summary": f"'{query}'가 들어간 내용을 찾지 못했다. 아직 색인하지 않은 폴더라면 index_files로 먼저 색인한다", "table": None}
    rows = [[h.path.name, h.loc or "-", h.snippet, str(h.path)] for h in hits]
    return {"summary": f"'{query}' {len(hits)}곳", "table": {"columns": ["파일", "위치", "일치 부분", "경로"], "rows": rows}}


@tool
def index_status(ctx: ToolContext) -> dict:
    """내용 검색 색인 현황(색인한 파일 수, 종류별)."""
    status = _content(ctx).status(_roots(ctx))
    kinds = ", ".join(f"{KIND_NAMES[k]} {n}" for k, n in status["by_kind"].items()) or "없음"
    return {"summary": f"색인한 파일 {status['files']}개 ({kinds})", "table": None}


AGENT = Agent(
    id="fileflow",
    name="파일 정리기",
    description="PC의 파일을 이름·종류·날짜와 내용(문서 · PDF 글자, 이미지 속 글자)으로 찾고, 폴더를 종류별로 정리합니다",
    settings=[
        Setting("roots", "다룰 폴더", type="folders", required=True),
        Setting("destinations", "보낼 수 있는 곳", type="folders"),
    ],
    tools=[
        find_files, plan_organize, apply_plan, undo_last, index_files, search_content, index_status,
        survey_folder, propose_layout, answer_layout, apply_layout,
    ],
)
