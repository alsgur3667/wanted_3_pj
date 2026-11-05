"""매니저(LLM)의 정리 제안을 검사하고, 카드 답을 받아 계획을 고치고, 전후 구조를 만든다.

**이 모듈은 디스크를 쓰지 않는다.** 이름 충돌과 새 폴더 여부를 알아보려고 읽기만 한다.

매니저가 무엇을 제안하든 여기 규칙(설계 4.4)을 통과한 것만 계획에 들어간다.
LLM이 틀려도 사용자가 지정하지 않은 곳으로 파일이 가지 않게 하는 마지막 관문이다.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from . import safety
from .destinations import Destination
from .planner import (
    STATUS_OK,
    STATUS_RENAMED,
    STATUS_SKIP_COLLISION,
    STATUS_SKIP_TOO_LONG,
    MoveItem,
)
from .survey import Item, Survey

#: 질문 보기 중 옮기지 않는 쪽
KEEP = "그대로 두기"
#: 다시 제안해도 규칙을 어겼을 때 이유 목록 맨 앞에 붙는 줄
RETRY_NOTICE = "다시 제안해도 어긴 항목은 그대로 둔다"
#: 같은 항목이 이동과 질문에 함께 있을 때 안내 줄의 끝. 거절이 아니다
NOTE_SUFFIX = "이동과 질문에 함께 있어 질문으로 남겼다"
#: 제안에 들어 있지 않은 항목의 그대로 두는 이유
NOT_PROPOSED = "제안 없음"
#: 카드에서 그대로 두기를 고른 항목의 이유
KEPT_BY_USER = "카드에서 그대로 두기를 골랐다"

_BUNDLE_LABELS = {"code": "코드 프로젝트", "venv": "가상환경이 있는 프로젝트", "program": "프로그램 폴더"}


@dataclass
class Question:
    """카드에 보일 질문 하나. id는 1부터, choice는 고른 보기의 위치(0부터)다."""

    id: int
    item: int
    text: str
    options: list[str]
    choice: int | None = None


@dataclass
class LayoutPlan:
    """정리 계획 하나. moves는 항목 번호 → 보낼 폴더(그 안에 항목 이름 그대로 들어간다).

    kept는 항목 번호 → 그대로 두는 이유, extra_allowed는 카드에서 고른 후보 밖 새 위치
    (`safety.taken_key` 형식)다. retried는 첫 제안을 이미 받았는지를 나타낸다.
    shown은 승인 카드로 보여 줬는지를 나타낸다. 카드가 거절되고 고칠 말로 다시 제안하면
    고칠 기회를 새로 준다.
    """

    plan_id: str
    survey: Survey
    destinations: tuple[Destination, ...]
    moves: dict[int, Path]
    questions: list[Question]
    kept: dict[int, str]
    extra_allowed: set[str]
    retried: bool = False
    shown: bool = False


def resolve_target(text: str, destinations: tuple[Destination, ...]) -> Path | None:
    """보낼 곳 문자열을 경로로 푼다.

    "문서" → 그 후보 경로, "문서/과제" → 후보 경로 아래, 절대 경로 → 그대로.
    풀 수 없으면 None이다.
    """
    text = text.strip()
    if not text:
        return None
    raw = Path(text)
    if raw.is_absolute():
        return raw
    parts = [part for part in text.replace("\\", "/").split("/") if part]
    label, rest = parts[0], parts[1:]
    if any(part in (".", "..") for part in rest):
        return None
    for destination in destinations:
        if destination.label == label:
            return destination.path.joinpath(*rest)
    return None


def check(plan: LayoutPlan, item: Item, target: Path) -> str | None:
    """item을 target 폴더 안으로 보내도 되는지 검사한다. 어기면 이유 한 문장, 통과하면 None.

    target이 디스크에 없어도 된다(새로 만들 폴더일 수 있다).
    """
    name = item.path.name
    if not _in_candidates(plan, target):
        return f"{name}: 보낼 곳이 후보 폴더 안이 아니다({target})"
    # 후보가 고른 폴더의 조상이면 하위 경로가 고른 폴더 안으로 돌아올 수 있다
    if safety.is_inside(plan.survey.root, target):
        return f"{name}: 고른 폴더 자신이나 그 안쪽으로는 보낼 수 없다({target})"
    if target.drive.lower() != plan.survey.root.drive.lower():
        return f"{name}: 정리할 폴더와 드라이브가 달라 보낼 수 없다({target})"
    if any(safety.is_inside(root, target) for root in safety.protected_roots()):
        return f"{name}: 시스템 폴더로는 보낼 수 없다({target})"
    if safety.is_inside(item.path, target):
        return f"{name}: 자기 자신이나 자기 안쪽으로는 보낼 수 없다"
    kind = item.bundle.kind if item.bundle else None
    if kind == "venv":
        return f"{name}: 가상환경이 있는 프로젝트는 옮기지 않는다(옮기면 가상환경을 다시 만들어야 한다)"
    # 프로젝트 자신의 이름은 보지 않는다. 이름은 바뀌지 않으므로 옮겨도 지금보다 나빠지지 않는다.
    if kind == "code" and not str(target).isascii():
        return f"{name}: 코드 프로젝트는 ASCII가 아닌 글자가 든 경로 아래로 보내지 않는다({target})"
    if safety.exceeds_path_limit(target / name):
        return f"{name}: 옮긴 뒤 경로 길이가 제한을 넘는다"
    return None


def propose(
    plan: LayoutPlan,
    moves: list[tuple[int, str]],
    questions: list[tuple[int, str, list[str]]],
) -> list[str]:
    """매니저 제안을 검사해 받아들인 것은 계획에 넣고, 거절 이유 목록을 돌려준다.

    이미 답한 질문과 그 결과는 남기고, 나머지는 이번 제안으로 새로 채운다.
    두 번째 호출부터는 거절된 항목을 이유와 함께 그대로 둔다(다시 제안은 한 번뿐이다).
    """
    items = {item.index: item for item in plan.survey.items}
    answered = [q for q in plan.questions if q.choice is not None]
    answered_items = {q.item for q in answered}
    plan.questions = answered
    plan.moves = {i: t for i, t in plan.moves.items() if i in answered_items}
    plan.kept = {i: r for i, r in plan.kept.items() if i in answered_items}

    reasons: list[str] = []
    rejected: dict[int, str] = {}

    def reject(index: int, reason: str) -> None:
        reasons.append(f"{index}번 {reason}")
        if index in items and index not in answered_items:
            rejected[index] = reason

    move_count = Counter(index for index, _ in moves)
    question_count = Counter(index for index, _, _ in questions)
    invalid: set[int] = set()
    dropped_moves: set[int] = set()
    notes: list[str] = []
    for index in [*move_count, *(i for i in question_count if i not in move_count)]:
        if index not in items:
            reject(index, "항목이 없다")
        elif index in answered_items:
            reject(index, "항목은 이미 카드에서 답했다")
        elif move_count[index] and question_count[index] == 1:
            notes.append(f"{index}번은 {NOTE_SUFFIX}")
            dropped_moves.add(index)
            continue
        elif move_count[index] + question_count[index] > 1:
            reject(index, "항목이 두 번 있다")
        else:
            continue
        invalid.add(index)

    for index, text in moves:
        if index in invalid or index in dropped_moves:
            continue
        target = resolve_target(text, plan.destinations)
        reason = (
            f"보낼 곳을 풀 수 없다({text})"
            if target is None
            else check(plan, items[index], target)
        )
        if reason:
            reject(index, reason)
        else:
            plan.moves[index] = target

    next_id = max((q.id for q in plan.questions), default=0) + 1
    for index, text, options in questions:
        if index in invalid:
            continue
        # 후보 밖 절대 경로도 보기로는 허용한다. 고를 때 answer가 다시 검사한다.
        unresolved = [o for o in options if o != KEEP and resolve_target(o, plan.destinations) is None]
        if unresolved:
            reject(index, f"질문 보기를 풀 수 없다({', '.join(unresolved)})")
            continue
        choices = list(options) if KEEP in options else [*options, KEEP]
        plan.questions.append(Question(next_id, index, text, choices))
        next_id += 1

    mentioned = set(move_count) | set(question_count)
    for index in items:
        if index not in mentioned and index not in answered_items:
            plan.kept[index] = NOT_PROPOSED

    if plan.retried:
        plan.kept.update(rejected)
        if reasons:
            reasons.insert(0, RETRY_NOTICE)
    plan.retried = True
    return [*reasons, *notes]


def is_note(line: str) -> bool:
    """propose가 돌려준 줄 중 거절이 아니라 안내인 줄인지."""
    return line.endswith(NOTE_SUFFIX)


def answer(plan: LayoutPlan, question_id: int, option: int) -> None:
    """카드에서 고른 보기(option은 0부터)를 계획에 반영한다. 규칙을 어기면 ValueError(이유)."""
    question = next((q for q in plan.questions if q.id == question_id), None)
    if question is None:
        raise ValueError(f"{question_id}번 질문이 없다")
    if not 0 <= option < len(question.options):
        raise ValueError(f"{question_id}번 질문에 {option}번 보기가 없다")
    chosen = question.options[option]
    previous_choice = question.choice
    previous_allowed = plan.extra_allowed

    if chosen == KEEP:
        question.choice = option
        plan.extra_allowed = _chosen_outside(plan)
        plan.moves.pop(question.item, None)
        plan.kept[question.item] = KEPT_BY_USER
        return

    target = resolve_target(chosen, plan.destinations)
    if target is None:
        raise ValueError(f"보낼 곳을 풀 수 없다({chosen})")
    item = next(i for i in plan.survey.items if i.index == question.item)
    # 후보 밖 새 위치는 사용자가 카드에서 지금 고르고 있는 것만 허용한다.
    # 같은 질문에 다시 답하면 전에 고른 위치는 빠지도록 매번 답 전체에서 다시 만든다.
    question.choice = option
    plan.extra_allowed = _chosen_outside(plan)
    reason = check(plan, item, target)
    if reason:
        question.choice = previous_choice
        plan.extra_allowed = previous_allowed
        raise ValueError(reason)
    plan.moves[question.item] = target
    plan.kept.pop(question.item, None)


def open_questions(plan: LayoutPlan) -> int:
    """아직 답하지 않은 질문 수."""
    return sum(1 for q in plan.questions if q.choice is None)


def move_items(plan: LayoutPlan) -> tuple[MoveItem, ...]:
    """moves를 이동 항목으로 바꾼다. 같은 이름이 있으면 번호를 붙인다. 디스크는 읽기만 한다."""
    items = {item.index: item for item in plan.survey.items}
    taken: set[str] = set()
    result: list[MoveItem] = []
    for index in sorted(plan.moves):
        item, target = items[index], plan.moves[index]
        wanted = target / item.path.name

        def blocked(status: str, reason: str) -> MoveItem:
            return MoveItem(item.path, wanted, str(target), status, reason, item.size_bytes)

        try:
            destination = safety.resolve_collision(wanted, taken)
        except safety.CollisionError as exc:
            result.append(blocked(STATUS_SKIP_COLLISION, str(exc)))
            continue
        if safety.exceeds_path_limit(destination):
            result.append(
                blocked(STATUS_SKIP_TOO_LONG, f"목적지 경로가 {len(str(destination))}자로 제한을 넘는다")
            )
            continue
        taken.add(safety.taken_key(destination))
        renamed = destination.name != item.path.name
        result.append(
            MoveItem(
                source=item.path,
                destination=destination,
                category=str(target),
                status=STATUS_RENAMED if renamed else STATUS_OK,
                reason=f"같은 이름이 있어 {destination.name}으로 바꾼다" if renamed else "",
                size_bytes=item.size_bytes,
            )
        )
    return tuple(result)


def view(plan: LayoutPlan) -> dict:
    """승인 카드용 JSON. 정리 전 나무, 정리 후 나무, 질문, 남은 질문 수, 요약 한 줄."""
    asking = {q.item for q in plan.questions if q.choice is None}

    def item_node(item: Item, name: str) -> dict:
        """표시 우선순위는 질문 중 > 그대로 둠 > 덩어리다. 질문 중 표시는 양쪽 나무가 같다."""
        node: dict = {"name": name, "dir": item.is_dir, "item": item.index, "mark": None}
        if item.index in asking:
            node["mark"] = "ask"
        elif item.index in plan.kept:
            node["mark"] = "keep"
            node["note"] = plan.kept[item.index]
        elif item.bundle is not None:
            node["mark"] = "bundle"
        if item.bundle is not None and "note" not in node:
            node["note"] = _bundle_note(item)
        return node

    before = [item_node(item, item.path.name) for item in plan.survey.items]

    tops: dict[str, dict] = {}
    new_folders: set[str] = set()

    def folder(parent: dict, name: str, path: Path) -> dict:
        for child in parent["children"]:
            if child.get("dir") and child.get("name") == name and "item" not in child:
                return child
        node = {"name": name, "dir": True, "mark": _new_mark(path, new_folders), "children": []}
        parent["children"].append(node)
        return node

    by_source = {item.path: item for item in plan.survey.items}
    moving = move_items(plan)
    for move in moving:
        item = by_source[move.source]
        target = plan.moves[item.index]
        base, label = _base_of(plan, target)
        key = safety.taken_key(base)
        if key not in tops:
            tops[key] = {
                "name": label,
                "path": str(base),
                "dir": True,
                "mark": _new_mark(base, new_folders),
                "children": [],
            }
        node, path = tops[key], base
        for part in _relative_parts(base, target):
            path = path / part
            node = folder(node, part, path)
        node["children"].append(item_node(item, move.destination.name))

    moved = {by_source[m.source].index for m in moving}
    root = plan.survey.root
    remain_node = {
        "name": root.name,
        "path": str(root),
        "dir": True,
        "mark": "remain",
        "children": [
            item_node(item, item.path.name)
            for item in plan.survey.items
            if item.index not in moved
        ],
    }

    open_count = open_questions(plan)
    bundles = sum(1 for item in plan.survey.items if item.bundle is not None)
    summary = (
        f"{len(moving)}개 이동 · 폴더 {len(new_folders)}개 새로 만듦 · "
        f"덩어리 {bundles}개 · 확인할 것 {open_count}개"
    )
    return {
        "plan_id": plan.plan_id,
        "root": str(root),
        "before": before,
        "after": [*tops.values(), remain_node],
        "questions": [asdict(q) for q in plan.questions],
        "open": open_count,
        "summary": summary,
    }


def _in_candidates(plan: LayoutPlan, target: Path) -> bool:
    """target이 보낼 곳 후보 안이거나 카드에서 고른 새 위치 안인가."""
    if any(safety.is_inside(d.path, target) for d in plan.destinations):
        return True
    return any(safety.is_inside(Path(key), target) for key in plan.extra_allowed)


def _chosen_outside(plan: LayoutPlan) -> set[str]:
    """답한 질문이 지금 고르고 있는 보기 중 후보 밖 절대 경로(`safety.taken_key` 형식)."""
    keys: set[str] = set()
    for question in plan.questions:
        if question.choice is None:
            continue
        target = resolve_target(question.options[question.choice], plan.destinations)
        if target is None or not target.is_absolute():
            continue
        if any(safety.is_inside(d.path, target) for d in plan.destinations):
            continue
        keys.add(safety.taken_key(target))
    return keys


def _base_of(plan: LayoutPlan, target: Path) -> tuple[Path, str]:
    """정리 후 나무에서 target이 매달릴 맨 위 가지. 가장 깊은 후보, 없으면 target 자신."""
    inside = [d for d in plan.destinations if safety.is_inside(d.path, target)]
    if inside:
        best = max(inside, key=lambda d: len(d.path.parts))
        return best.path, best.label
    return target, str(target)


def _relative_parts(base: Path, target: Path) -> tuple[str, ...]:
    try:
        return target.resolve().relative_to(base.resolve()).parts
    except (OSError, ValueError):
        return ()


def _new_mark(path: Path, new_folders: set[str]) -> str | None:
    """아직 디스크에 없는 폴더면 "new"를 주고 새 폴더 수에 센다."""
    if path.exists():
        return None
    new_folders.add(safety.taken_key(path))
    return "new"


def _bundle_note(item: Item) -> str:
    bundle = item.bundle
    return f"{_BUNDLE_LABELS[bundle.kind]}({', '.join(bundle.evidence)})"
