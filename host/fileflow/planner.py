"""스캔 결과를 "무엇을 어디로 옮길지" 목록으로 바꾼다.

**디스크에 아무것도 쓰지 않는다.** 폴더를 만들지도, 파일을 옮기지도 않는다.
이름 충돌을 확인하느라 읽기는 하지만 변경은 없다.

이것이 미리보기 화면의 내용 전부다. 사용자가 승인하면 mover가 이 목록을 실행한다.
계획과 실행을 나눈 이유: 사용자가 결과를 보고 판단할 기회를 주기 위해서다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fileflow.categories import CATEGORY_ORDER, classify
from fileflow.safety import (
    CollisionError,
    exceeds_path_limit,
    is_inside,
    resolve_collision,
    taken_key,
)
from fileflow.scanner import FileEntry, ScanResult, SkippedItem

#: 그대로 옮긴다
STATUS_OK = "ok"
#: 옮기되 같은 이름이 있어 번호를 붙인다
STATUS_RENAMED = "renamed"
#: 목적지 경로가 윈도우 길이 제한을 넘어 옮길 수 없다
STATUS_SKIP_TOO_LONG = "skip_too_long"
#: 빈 이름을 찾지 못했다
STATUS_SKIP_COLLISION = "skip_collision"
#: 목적지가 대상 폴더 밖이다. 정상 경로에서는 나올 수 없고, 혹시 모를 상황을 막는다
STATUS_SKIP_UNSAFE = "skip_unsafe"

#: 실제로 옮기는 상태
MOVING_STATUSES = frozenset({STATUS_OK, STATUS_RENAMED})


@dataclass(frozen=True)
class MoveItem:
    source: Path
    destination: Path
    category: str
    status: str
    reason: str
    size_bytes: int

    @property
    def will_move(self) -> bool:
        return self.status in MOVING_STATUSES

    @property
    def renamed(self) -> bool:
        return self.status == STATUS_RENAMED


@dataclass(frozen=True)
class MovePlan:
    root: Path
    items: tuple[MoveItem, ...]
    #: 스캔 단계에서 이미 제외된 것들(하위 폴더, 숨김 파일 등). 화면에 이유를 보여주기 위해 들고 간다
    skipped_during_scan: tuple[SkippedItem, ...]

    @property
    def movable(self) -> tuple[MoveItem, ...]:
        return tuple(item for item in self.items if item.will_move)

    @property
    def blocked(self) -> tuple[MoveItem, ...]:
        return tuple(item for item in self.items if not item.will_move)

    @property
    def total_bytes(self) -> int:
        return sum(item.size_bytes for item in self.movable)

    def by_category(self) -> dict[str, tuple[MoveItem, ...]]:
        """카테고리별 묶음. 요약 카드에 쓴다. 비어 있는 카테고리는 넣지 않는다."""
        grouped: dict[str, list[MoveItem]] = {}
        for item in self.items:
            grouped.setdefault(item.category, []).append(item)
        # 화면 순서를 CATEGORY_ORDER로 고정한다 (Others가 항상 마지막)
        return {
            category: tuple(grouped[category])
            for category in CATEGORY_ORDER
            if category in grouped
        }


def build_plan(scan_result: ScanResult) -> MovePlan:
    """스캔 결과 → 이동 계획. 디스크를 바꾸지 않는다."""
    root = scan_result.root
    items: list[MoveItem] = []
    # 이번 계획에서 이미 차지한 목적지. 디스크에는 아직 없지만 다른 파일이 쓰기로 한 자리다.
    # 이게 없으면 목적지 폴더가 아직 없을 때 두 파일이 같은 이름을 받아 하나가 덮어써진다.
    taken: set[str] = set()

    for entry in scan_result.entries:
        items.append(_plan_one(root, entry, taken))

    return MovePlan(
        root=root,
        items=tuple(items),
        skipped_during_scan=scan_result.skipped,
    )


def _plan_one(root: Path, entry: FileEntry, taken: set[str]) -> MoveItem:
    category = classify(entry.name)
    wanted = root / category / entry.name

    def blocked(status: str, reason: str) -> MoveItem:
        return MoveItem(
            source=entry.path,
            destination=wanted,
            category=category,
            status=status,
            reason=reason,
            size_bytes=entry.size_bytes,
        )

    # 구조상 항상 안쪽이지만, 그 전제가 깨졌을 때 조용히 넘어가지 않도록 확인한다
    if not is_inside(root, wanted):
        return blocked(STATUS_SKIP_UNSAFE, f"목적지가 대상 폴더 밖이다: {wanted}")

    try:
        destination = resolve_collision(wanted, taken=taken)
    except CollisionError as exc:
        return blocked(STATUS_SKIP_COLLISION, str(exc))

    # 원본은 짧아도 카테고리 폴더 이름이 붙으면 제한을 넘을 수 있다
    if exceeds_path_limit(destination):
        return blocked(
            STATUS_SKIP_TOO_LONG,
            f"목적지 경로가 {len(str(destination))}자로 제한을 넘는다",
        )

    taken.add(taken_key(destination))
    renamed = destination.name != entry.name
    return MoveItem(
        source=entry.path,
        destination=destination,
        category=category,
        status=STATUS_RENAMED if renamed else STATUS_OK,
        reason=f"같은 이름이 있어 {destination.name}으로 바꾼다" if renamed else "",
        size_bytes=entry.size_bytes,
    )
