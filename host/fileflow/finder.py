"""파일 찾기. 고른 폴더와 그 아래 전부를 훑어 목록을 만들고, 조건으로 걸러낸다.

**읽기만 한다.** 이 모듈에는 파일을 만들거나 옮기거나 지우는 코드가 없다.

`scanner.py`와 나눠 둔 이유:
- `scanner.py`는 **정리**용이다. 맨 위 파일만 보고, 옮겨도 되는지를 따진다.
- 여기는 **찾기**용이다. 하위 폴더까지 전부 내려가고, 옮길 수 있는지는 상관없다.

하위 폴더까지 내려가면 파일이 수만 개가 될 수 있어서 `os.scandir`를 쓴다.
`Path.iterdir` + `stat()`보다 빠르다. 운영체제가 목록을 주면서 크기·수정시각을
함께 주는데, scandir는 그걸 재사용하고 `stat()`은 매번 다시 묻기 때문이다.
"""

from __future__ import annotations

import os
import stat as stat_module
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from fileflow.categories import classify

#: 이 이름의 폴더에는 들어가지 않는다. 사용자의 파일이 아니다
SKIP_FOLDER_NAMES = frozenset(
    {"$recycle.bin", "system volume information", "__pycache__", "node_modules", ".git"}
)

#: 진행 상황을 몇 개마다 알릴지. 너무 자주 알리면 화면 갱신이 스캔보다 느려진다
PROGRESS_EVERY = 500


@dataclass(frozen=True)
class FoundFile:
    """찾기 결과 한 줄.

    **글자를 칠 때마다 쓰이는 값은 미리 만들어 담는다.** 카테고리, 상대 폴더,
    그리고 검색용 소문자 문자열(`search_key`)이 그것이다.

    실측: 24만 개 폴더에서 매번 `relative_to()`와 `lower()`를 다시 부르면 검색 한 번에
    1.5초가 걸렸다. 한 글자 칠 때마다 1.5초면 쓸 수 없는 도구다.
    미리 만들어 두면 같은 조건에서 0.05초였다.
    """

    path: Path
    size_bytes: int
    modified_at: datetime
    category: str
    #: 고른 폴더 기준의 상대 폴더. 맨 위에 있으면 빈 문자열
    folder: str
    #: 검색용. "상대폴더/이름"을 소문자로 만든 것
    search_key: str

    @property
    def name(self) -> str:
        return self.path.name


@dataclass(frozen=True)
class ScanStats:
    """훑은 결과 요약. 읽지 못한 폴더가 있었는지 사용자에게 알리기 위해 센다."""

    files: int
    folders: int
    unreadable_folders: int
    stopped: bool = False


class FinderScanError(Exception):
    """고른 폴더 자체를 읽을 수 없다."""


def scan_tree(
    root: Path | str,
    on_progress: Callable[[int], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> tuple[tuple[FoundFile, ...], ScanStats]:
    """고른 폴더와 그 아래 전부를 훑는다.

    - 숨김·시스템 파일과 폴더, 점으로 시작하는 이름, 바로가기(symlink)는 건너뛴다.
    - **폴더 하나를 못 읽어도 멈추지 않는다.** 권한이 없는 폴더는 흔하다. 세어 두고 넘어간다.
    - `should_stop()`이 True를 돌려주면 그때까지 찾은 것만 들고 끝낸다. 사용자가
      실수로 거대한 폴더를 골랐을 때 빠져나올 길이 있어야 한다.
    """
    root = Path(root)
    if not root.is_dir():
        raise FinderScanError(f"폴더를 찾을 수 없다: {root}")

    found: list[FoundFile] = []
    folders = 0
    unreadable = 0
    stopped = False
    # (폴더, 고른 폴더 기준 상대 경로). 상대 경로를 들고 다니면 파일마다
    # relative_to()를 다시 계산하지 않아도 된다
    stack: list[tuple[Path, str]] = [(root, "")]

    while stack:
        if should_stop is not None and should_stop():
            stopped = True
            break
        current, relative = stack.pop()
        folders += 1
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    if _skip_name(entry.name):
                        continue
                    try:
                        if entry.is_symlink():
                            # 링크를 따라가면 같은 폴더를 무한히 돌 수 있다
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name.lower() not in SKIP_FOLDER_NAMES:
                                child = (
                                    os.path.join(relative, entry.name)
                                    if relative
                                    else entry.name
                                )
                                stack.append((Path(entry.path), child))
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        # 훑는 도중 파일이 사라지거나 잠길 수 있다. 그 한 건만 건너뛴다
                        continue
                    if _hidden_or_system(info):
                        continue
                    found.append(
                        FoundFile(
                            path=Path(entry.path),
                            size_bytes=info.st_size,
                            modified_at=datetime.fromtimestamp(info.st_mtime),
                            category=classify(entry.name),
                            folder=relative,
                            search_key=(
                                os.path.join(relative, entry.name) if relative else entry.name
                            ).lower(),
                        )
                    )
                    if on_progress is not None and len(found) % PROGRESS_EVERY == 0:
                        on_progress(len(found))
        except OSError:
            # 권한 없는 폴더. 전체를 실패시키면 바탕화면 한 번도 못 훑는다
            unreadable += 1
            continue

    if on_progress is not None:
        on_progress(len(found))
    return tuple(found), ScanStats(
        files=len(found), folders=folders, unreadable_folders=unreadable, stopped=stopped
    )


def search(
    files: Iterable[FoundFile],
    query: str = "",
    categories: Collection[str] = (),
    modified_after: datetime | None = None,
    min_size_bytes: int | None = None,
) -> tuple[FoundFile, ...]:
    """조건에 맞는 것만 추린다. **디스크를 다시 읽지 않는다.**

    `query`는 공백으로 나눈 **모든 조각이 들어 있어야** 맞는 것으로 친다.
    "보고 2024"는 "2024_분기보고서.pdf"에 걸린다. 순서는 상관없다 —
    이름을 정확히 기억하지 못할 때가 보통이기 때문이다.

    찾는 대상은 파일 이름만이 아니라 **고른 폴더 기준의 경로 전체**다.
    "사진 휴가"처럼 폴더 이름을 섞어 쳐도 걸린다. 고른 폴더 위쪽(사용자 폴더 경로)은
    모든 파일에 공통으로 들어가므로 검색 대상에서 뺀다.
    """
    tokens = query.lower().split()
    wanted = frozenset(categories)

    result = []
    for item in files:
        if wanted and item.category not in wanted:
            continue
        if modified_after is not None and item.modified_at < modified_after:
            continue
        if min_size_bytes is not None and item.size_bytes < min_size_bytes:
            continue
        key = item.search_key
        if tokens and not all(token in key for token in tokens):
            continue
        result.append(item)
    return tuple(result)


def _skip_name(name: str) -> bool:
    # 윈도우에서 점으로 시작하는 이름은 숨김 속성이 아니다. 하지만 .git, .env 같은
    # 설정 파일·폴더는 찾는 대상이 아니다
    return name.startswith(".")


def _hidden_or_system(info: os.stat_result) -> bool:
    attributes = getattr(info, "st_file_attributes", 0)
    return bool(
        attributes
        & (stat_module.FILE_ATTRIBUTE_HIDDEN | stat_module.FILE_ATTRIBUTE_SYSTEM)
    )
