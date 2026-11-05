"""계획을 실제로 실행한다.

**디스크를 바꾸는 유일한 모듈이다.** 파일이 잘못 움직였다면 볼 곳은 여기뿐이다.

삭제는 하지 않는다. 폴더 생성과 이름 변경만 한다.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

from fileflow.planner import MoveItem, MovePlan
from fileflow.safety import (
    CollisionError,
    exceeds_path_limit,
    is_inside,
    resolve_collision,
    taken_key,
)

#: 옮겼다
RESULT_MOVED = "moved"
#: 옮기지 않았다 (계획에서 제외됐거나 사용자가 뺐다). 오류가 아니다
RESULT_SKIPPED = "skipped"
#: 옮기려 했지만 실패했다
RESULT_FAILED = "failed"


@dataclass(frozen=True)
class MoveOutcome:
    source: Path
    #: 실제로 옮겨진 위치. 옮기지 못했으면 None
    destination: Path | None
    category: str
    result: str
    reason: str
    size_bytes: int


@dataclass(frozen=True)
class MoveReport:
    root: Path
    outcomes: tuple[MoveOutcome, ...]

    @property
    def moved(self) -> tuple[MoveOutcome, ...]:
        return tuple(o for o in self.outcomes if o.result == RESULT_MOVED)

    @property
    def skipped(self) -> tuple[MoveOutcome, ...]:
        return tuple(o for o in self.outcomes if o.result == RESULT_SKIPPED)

    @property
    def failed(self) -> tuple[MoveOutcome, ...]:
        return tuple(o for o in self.outcomes if o.result == RESULT_FAILED)

    @property
    def moved_bytes(self) -> int:
        return sum(o.size_bytes for o in self.moved)


def apply_plan(
    plan: MovePlan,
    excluded: Collection[str] = (),
    on_progress: Callable[[int, int], None] | None = None,
) -> MoveReport:
    """계획을 실행한다. `excluded`는 사용자가 뺀 원본 경로(`taken_key` 형식).

    한 파일이 실패해도 멈추지 않는다. 중간에 멈추면 사용자는 어디까지 처리됐는지
    알 수 없고, 남은 파일이 왜 안 옮겨졌는지도 알 수 없다.

    `on_progress(처리한 수, 전체 수)`는 한 건이 끝날 때마다 불린다. 화면에 진행률을
    보여주기 위한 것이다. 이 모듈이 화면을 알 필요는 없으니 함수로만 받는다.
    """
    return apply_items(plan.root, plan.items, [plan.root], excluded, on_progress)


def apply_items(
    root: Path,
    items: Sequence[MoveItem],
    allowed: Sequence[Path],
    excluded: Collection[str] = (),
    on_progress: Callable[[int, int], None] | None = None,
) -> MoveReport:
    """항목을 실행한다. 목적지는 `allowed` 폴더 안이어야 한다.

    `apply_plan`은 대상 폴더 하나만 허용하고, 고른 폴더 밖으로 옮길 때는 호출하는 쪽이
    허용할 위치를 모두 넘긴다. 폴더도 파일과 같은 `rename`으로 옮긴다.
    """
    excluded = {key.lower() for key in excluded}
    total = len(items)
    outcomes = []
    for index, item in enumerate(items, 1):
        outcomes.append(_apply_one(item, allowed, excluded))
        if on_progress is not None:
            on_progress(index, total)
    return MoveReport(root=root, outcomes=tuple(outcomes))


def _apply_one(item: MoveItem, allowed: Sequence[Path], excluded: set[str]) -> MoveOutcome:
    def outcome(result: str, reason: str, destination: Path | None = None) -> MoveOutcome:
        return MoveOutcome(
            source=item.source,
            destination=destination,
            category=item.category,
            result=result,
            reason=reason,
            size_bytes=item.size_bytes,
        )

    if not item.will_move:
        return outcome(RESULT_SKIPPED, item.reason or f"계획 단계에서 제외됨 ({item.status})")

    if taken_key(item.source) in excluded:
        return outcome(RESULT_SKIPPED, "사용자가 제외함")

    if not item.source.exists():
        # 미리보기를 보는 동안 다른 곳에서 파일을 옮기거나 지웠을 수 있다
        return outcome(RESULT_FAILED, "원본을 찾을 수 없다")

    # 계획 단계에서도 확인했지만 다시 본다. 이 검사를 통과해야만 디스크를 건드린다
    if not any(is_inside(a, item.destination) for a in allowed):
        return outcome(RESULT_FAILED, f"목적지가 대상 폴더 밖이다: {item.destination}")

    # 계획을 세운 뒤 실행까지 사이에 같은 이름이 생겼을 수 있다.
    # 계획의 목적지를 그대로 믿지 않고 지금 다시 확인한다.
    try:
        destination = resolve_collision(item.destination)
    except CollisionError as exc:
        return outcome(RESULT_FAILED, str(exc))

    if exceeds_path_limit(destination):
        return outcome(RESULT_FAILED, f"목적지 경로가 {len(str(destination))}자로 제한을 넘는다")

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return outcome(RESULT_FAILED, f"폴더를 만들 수 없다: {type(exc).__name__}: {exc}")

    try:
        # shutil.move가 아니라 rename을 쓴다.
        # 실측(2026-10-14): shutil.move는 목적지에 같은 이름이 있으면 예외 없이 덮어쓴다.
        # rename은 윈도우에서 FileExistsError를 내고 두 파일을 모두 보존한다.
        # 목적지가 항상 대상 폴더 안이라 같은 볼륨이고, 그래서 rename만으로 충분하다.
        # (다른 볼륨이면 rename이 실패하는데, 이 구조에서는 그럴 일이 없다)
        item.source.rename(destination)
    except FileExistsError:
        # 재확인과 rename 사이의 아주 짧은 틈. 덮어쓰지 않고 실패로 남긴다
        return outcome(RESULT_FAILED, f"같은 이름이 방금 생겼다: {destination.name}")
    except PermissionError:
        return outcome(RESULT_FAILED, "파일이 사용 중이거나 권한이 없다")
    except OSError as exc:
        return outcome(RESULT_FAILED, f"{type(exc).__name__}: {exc}")

    return outcome(RESULT_MOVED, "", destination)


#: 되돌렸다
UNDO_RESTORED = "restored"
#: 되돌리지 않았다 (이미 없거나, 원래 자리에 다른 파일이 생겼다)
UNDO_SKIPPED = "skipped"
#: 되돌리려다 실패했다
UNDO_FAILED = "failed"


@dataclass(frozen=True)
class UndoOutcome:
    moved_to: Path
    back_to: Path
    result: str
    reason: str


@dataclass(frozen=True)
class UndoReport:
    batch_id: str
    outcomes: tuple[UndoOutcome, ...]

    @property
    def restored(self) -> tuple[UndoOutcome, ...]:
        return tuple(o for o in self.outcomes if o.result == UNDO_RESTORED)

    @property
    def skipped(self) -> tuple[UndoOutcome, ...]:
        return tuple(o for o in self.outcomes if o.result == UNDO_SKIPPED)

    @property
    def failed(self) -> tuple[UndoOutcome, ...]:
        return tuple(o for o in self.outcomes if o.result == UNDO_FAILED)


def undo_batch(batch) -> UndoReport:
    """기록된 한 번의 정리를 되돌린다. 옮긴 파일을 원래 자리로 이름만 바꿔 되돌린다.

    **여기서도 덮어쓰지 않는다.** 원래 자리에 다른 파일이 생겼다면 되돌리지 않고
    건너뛴다. 되돌리기가 새로운 사고를 만들면 안 된다.

    되돌린 뒤 비어 버린 카테고리 폴더는 **지우지 않는다.** 이 프로그램은 삭제를 하지
    않기로 했고, 빈 폴더 하나가 남는 것이 삭제 기능을 들이는 것보다 낫다.
    """
    # 순서를 따로 맞추지 않는다. 한 번의 정리에서 원본은 모두 고른 폴더의 맨 위 항목이고
    # 목적지는 그 밖이라, 한 항목의 목적지가 다른 항목의 원본이
    # 되는 경우가 없다. 순서가 결과를 바꾸지 않는다.
    outcomes = [_undo_one(move) for move in batch.moves]
    return UndoReport(batch_id=batch.batch_id, outcomes=tuple(outcomes))


def _undo_one(move) -> UndoOutcome:
    moved_to = Path(move.destination)
    back_to = Path(move.source)

    def outcome(result: str, reason: str) -> UndoOutcome:
        return UndoOutcome(moved_to=moved_to, back_to=back_to, result=result, reason=reason)

    if not moved_to.exists():
        # 정리한 뒤 사용자가 직접 옮기거나 지웠을 수 있다
        return outcome(UNDO_SKIPPED, "옮겨 둔 파일이 지금 그 자리에 없다")

    if back_to.exists():
        # 같은 이름의 새 파일이 생겼다. 덮어쓰느니 그대로 둔다.
        # 이 검사를 지워도 rename이 FileExistsError를 내서 덮어쓰기는 막힌다(변이 테스트로 확인).
        # 그래도 남겨 둔다 — 아래 except는 "방금 생겼다"는 드문 경우를 위한 것이고,
        # 흔한 경우에 더 정확한 이유를 보여주기 위해서다
        return outcome(UNDO_SKIPPED, f"원래 자리에 같은 이름이 있다: {back_to.name}")

    try:
        back_to.parent.mkdir(parents=True, exist_ok=True)
        moved_to.rename(back_to)
    except FileExistsError:
        return outcome(UNDO_SKIPPED, f"원래 자리에 같은 이름이 방금 생겼다: {back_to.name}")
    except PermissionError:
        return outcome(UNDO_FAILED, "파일이 사용 중이거나 권한이 없다")
    except OSError as exc:
        return outcome(UNDO_FAILED, f"{type(exc).__name__}: {exc}")

    return outcome(UNDO_RESTORED, "")
