"""폴더를 읽어 파일 목록을 만든다.

**이 모듈은 디스크를 읽기만 한다.** 만들지도 지우지도 옮기지도 않는다.
그 보장이 깨지지 않았는지 테스트에서 스캔 전후 폴더 상태를 비교한다.

분류는 하지 않는다. "디스크에 무엇이 있는가"까지가 여기 책임이고,
"어디로 가야 하는가"는 planner의 몫이다 (Phase 3).
"""

from __future__ import annotations

import stat as stat_module
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

#: 건너뛴 이유
SKIP_DIRECTORY = "directory"
SKIP_HIDDEN = "hidden"
SKIP_SYSTEM = "system"
SKIP_DOTFILE = "dotfile"
SKIP_SYMLINK = "symlink"
SKIP_UNREADABLE = "unreadable"


class ScanError(Exception):
    """폴더 자체를 읽을 수 없다. 일부 파일 건너뜀과 달리 진행이 불가능하다."""


@dataclass(frozen=True)
class FileEntry:
    """정리 대상 파일 하나.

    확장자와 카테고리를 여기 담지 않는다. 경로에서 언제든 계산할 수 있는 값을
    복사해 두면 둘이 어긋날 수 있다. 크기와 수정시각은 stat를 한 번 더 부르지 않으려고 담는다.
    """

    path: Path
    size_bytes: int
    modified_at: datetime

    @property
    def name(self) -> str:
        return self.path.name


@dataclass(frozen=True)
class SkippedItem:
    path: Path
    reason: str


@dataclass(frozen=True)
class ScanResult:
    root: Path
    entries: tuple[FileEntry, ...]
    skipped: tuple[SkippedItem, ...]

    @property
    def total_bytes(self) -> int:
        return sum(entry.size_bytes for entry in self.entries)


def scan(root: Path | str) -> ScanResult:
    """선택한 폴더 **바로 아래**의 파일만 읽는다.

    하위 폴더로 내려가지 않는다. 범위가 넓어질수록 잘못 건드릴 위험이 커지고,
    사용자가 결과를 예측하기 어려워진다.
    """
    root = Path(root)
    try:
        children = sorted(root.iterdir(), key=lambda p: p.name.lower())
    except OSError as exc:
        # 폴더를 못 읽으면 할 수 있는 게 없다. 빈 목록을 돌려주면
        # "정리할 파일이 없다"로 오해하게 되므로 분명히 실패시킨다.
        raise ScanError(f"폴더를 읽을 수 없다: {root} ({type(exc).__name__}: {exc})") from None

    entries: list[FileEntry] = []
    skipped: list[SkippedItem] = []

    for child in children:
        reason = _skip_reason(child)
        if reason is not None:
            skipped.append(SkippedItem(child, reason))
            continue
        try:
            info = child.stat()
        except OSError:
            # iterdir와 stat 사이에 파일이 사라지거나 잠길 수 있다
            skipped.append(SkippedItem(child, SKIP_UNREADABLE))
            continue
        entries.append(
            FileEntry(
                path=child,
                size_bytes=info.st_size,
                # 표시·정렬용이라 로컬 시간으로 둔다 (저장하지 않으므로 UTC 변환이 불필요)
                modified_at=datetime.fromtimestamp(info.st_mtime),
            )
        )

    return ScanResult(root=root, entries=tuple(entries), skipped=tuple(skipped))


def _skip_reason(path: Path) -> str | None:
    """건너뛸 이유. 옮겨도 되는 평범한 파일이면 None."""
    # 링크를 따라가면 선택한 폴더 밖의 파일을 건드릴 수 있다. is_file()보다 먼저 본다.
    if path.is_symlink():
        return SKIP_SYMLINK
    if path.is_dir():
        return SKIP_DIRECTORY
    if not path.is_file():
        # 소켓, 장치 파일 등. 평범한 파일이 아니면 건드리지 않는다
        return SKIP_UNREADABLE

    # 윈도우에서 점으로 시작하는 이름은 숨김 속성이 아니다(실측 확인).
    # 하지만 .gitignore, .env 같은 설정 파일을 옮기면 다른 도구가 깨진다.
    if path.name.startswith("."):
        return SKIP_DOTFILE

    try:
        attributes = getattr(path.stat(), "st_file_attributes", 0)
    except OSError:
        return SKIP_UNREADABLE
    if attributes & stat_module.FILE_ATTRIBUTE_HIDDEN:
        return SKIP_HIDDEN
    if attributes & stat_module.FILE_ATTRIBUTE_SYSTEM:
        # desktop.ini 처럼 폴더 동작에 관여하는 파일이 여기 걸린다
        return SKIP_SYSTEM
    return None
