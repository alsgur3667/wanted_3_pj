"""폴더 맨 위 항목(파일과 폴더)을 살펴보고, 폴더마다 덩어리인지 판정한다.

**이 모듈은 디스크를 읽기만 한다.** 폴더 크기는 0으로 둔다(디스크 전체를 훑지 않는다).
덩어리 판정은 폴더와 그 아래 한 층(총 두 층)까지만 본다.
"""

from __future__ import annotations

import stat as stat_module
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from fileflow.safety import validate_root
from fileflow.scanner import (
    SKIP_DOTFILE,
    SKIP_HIDDEN,
    SKIP_SYMLINK,
    SKIP_SYSTEM,
    SKIP_UNREADABLE,
    ScanError,
    SkippedItem,
    _skip_reason,
)

#: 코드 프로젝트 표시. 점으로 시작하는 것도 점 파일 건너뛰기와 상관없이 찾는다.
CODE_MARKERS: tuple[str, ...] = (
    ".git",
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    ".vscode",
    "go.mod",
    "Cargo.toml",
    "pubspec.yaml",
)
CODE_GLOBS: tuple[str, ...] = ("*.sln", "*.csproj")
#: Python 가상환경 표시. 코드 표시와 함께 있으면 옮기면 깨지는 프로젝트다.
VENV_MARKER = "pyvenv.cfg"
#: 한 번에 다루는 항목 수 상한. 넘는 만큼은 left_over로 센다.
MAX_ITEMS = 200


@dataclass(frozen=True)
class Bundle:
    """안쪽을 나누지 않고 폴더째로 다뤄야 하는 덩어리. evidence는 폴더 기준 상대 경로."""

    kind: Literal["code", "venv", "program"]
    evidence: tuple[str, ...]


@dataclass(frozen=True)
class Item:
    index: int
    path: Path
    is_dir: bool
    size_bytes: int
    modified_at: datetime
    bundle: Bundle | None


@dataclass(frozen=True)
class Survey:
    root: Path
    items: tuple[Item, ...]
    skipped: tuple[SkippedItem, ...]
    left_over: int


def _sorted_children(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return []


def _code_hits(folder: Path, prefix: str) -> list[str]:
    hits = [prefix + m for m in CODE_MARKERS if (folder / m).exists()]
    for pattern in CODE_GLOBS:
        try:
            hits.extend(prefix + p.name for p in sorted(folder.glob(pattern)))
        except OSError:
            pass
    return hits


def detect_bundle(folder: Path) -> Bundle | None:
    """폴더와 그 아래 한 층에서 표시 파일을 찾아 덩어리 종류를 정한다."""
    folder = Path(folder)
    children = _sorted_children(folder)
    subdirs = [c for c in children if c.is_dir() and not c.is_symlink()]

    code = _code_hits(folder, "")
    venv: list[str] = []
    if (folder / VENV_MARKER).exists():
        venv.append(VENV_MARKER)
    for sub in subdirs:
        code.extend(_code_hits(sub, f"{sub.name}/"))
        if (sub / VENV_MARKER).exists():
            venv.append(f"{sub.name}/{VENV_MARKER}")

    if code:
        return Bundle("venv" if venv else "code", tuple(code + venv))

    exes = [c.name for c in children if c.is_file() and c.suffix.lower() == ".exe"]
    dlls = [c.name for c in children if c.is_file() and c.suffix.lower() == ".dll"]
    if exes and dlls:
        return Bundle("program", (exes[0], dlls[0]))
    return None


def _dir_skip_reason(path: Path) -> str | None:
    """폴더용 건너뛸 이유. scanner._skip_reason은 폴더를 먼저 걸러 내므로 같은 기준을 따로 적용한다."""
    if path.is_symlink():
        return SKIP_SYMLINK
    if path.name.startswith("."):
        return SKIP_DOTFILE
    try:
        attributes = getattr(path.stat(), "st_file_attributes", 0)
    except OSError:
        return SKIP_UNREADABLE
    if attributes & stat_module.FILE_ATTRIBUTE_HIDDEN:
        return SKIP_HIDDEN
    if attributes & stat_module.FILE_ATTRIBUTE_SYSTEM:
        return SKIP_SYSTEM
    return None


def survey(root: Path | str) -> Survey:
    """선택한 폴더 맨 위 항목만 읽는다. 하위 폴더 안은 덩어리 판정에만 쓴다."""
    root = validate_root(root)
    try:
        children = sorted(root.iterdir(), key=lambda p: p.name.lower())
    except OSError as exc:
        raise ScanError(f"폴더를 읽을 수 없다: {root} ({type(exc).__name__}: {exc})") from None

    items: list[Item] = []
    skipped: list[SkippedItem] = []
    left_over = 0

    for child in children:
        is_dir = child.is_dir() and not child.is_symlink()
        reason = _dir_skip_reason(child) if is_dir else _skip_reason(child)
        if reason is not None:
            skipped.append(SkippedItem(child, reason))
            continue
        if len(items) >= MAX_ITEMS:
            left_over += 1
            continue
        try:
            info = child.stat()
        except OSError:
            skipped.append(SkippedItem(child, SKIP_UNREADABLE))
            continue
        items.append(
            Item(
                index=len(items) + 1,
                path=child,
                is_dir=is_dir,
                size_bytes=0 if is_dir else info.st_size,
                modified_at=datetime.fromtimestamp(info.st_mtime),
                bundle=detect_bundle(child) if is_dir else None,
            )
        )

    return Survey(root=root, items=tuple(items), skipped=tuple(skipped), left_over=left_over)
