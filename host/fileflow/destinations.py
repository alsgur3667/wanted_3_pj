"""파일을 보낼 수 있는 폴더 후보를 모은다.

**이 모듈은 디스크를 읽기만 한다.** 폴더를 만들거나 바꾸지 않는다.

기본 폴더(바탕화면 · 문서 · 사진 · 동영상 · 음악)와 사용자가 추가한 폴더를 후보로 삼고,
각 후보의 하위 폴더를 두 층까지 알려 준다. 어디로 보낼지는 정하지 않는다.
"""

from __future__ import annotations

import json
import os
import stat as stat_module
import sys
from dataclasses import dataclass
from pathlib import Path

from .safety import is_inside, protected_roots

#: 기본 폴더 이름표. 화면과 계획에 이 이름으로 나온다.
KNOWN_LABELS: tuple[str, ...] = ("바탕화면", "문서", "사진", "동영상", "음악")

#: 후보 하나가 가질 수 있는 하위 폴더 수 상한
MAX_CHILDREN = 40

#: 하위 폴더를 읽는 깊이
_MAX_DEPTH = 2

#: 이름표 → (윈도우 Known Folder GUID, 홈 아래 기본 폴더 이름)
_FOLDER_SPECS: dict[str, tuple[str, str]] = {
    "바탕화면": ("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "Desktop"),
    "문서": ("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}", "Documents"),
    "사진": ("{33E28130-4E1E-4676-835A-98395C3BC3BB}", "Pictures"),
    "동영상": ("{18989B1D-99B5-455B-841C-AB7C74E4DDFC}", "Videos"),
    "음악": ("{4BD8D571-6D19-48D3-BE97-422220080E43}", "Music"),
}


@dataclass(frozen=True)
class Destination:
    """보낼 곳 후보 하나.

    children은 path 기준 상대 경로이고 구분자는 항상 "/"다(예: "과제/1학기").
    """

    label: str
    path: Path
    children: tuple[str, ...]


def known_folders() -> dict[str, Path]:
    """이름표 → 실제 경로.

    환경 변수 FILEFLOW_KNOWN_FOLDERS(JSON)가 있으면 그것을 쓴다. 테스트용이다.
    윈도우는 사용자가 폴더를 옮겼을 수 있어 홈 아래를 짐작하지 않고 시스템에 묻는다.
    묻지 못하면 홈 아래 기본 이름으로 대신한다.
    """
    override = os.environ.get("FILEFLOW_KNOWN_FOLDERS")
    if override:
        loaded = json.loads(override)
        return {str(label): Path(value) for label, value in loaded.items()}

    home = Path.home()
    folders: dict[str, Path] = {}
    for label in KNOWN_LABELS:
        guid, fallback = _FOLDER_SPECS[label]
        folders[label] = _windows_known_folder(guid) or home / fallback
    return folders


def gather(root: Path, known: dict[str, Path], extra: list[Path]) -> tuple[Destination, ...]:
    """정리할 폴더 root에서 보낼 수 있는 후보를 모은다. 기본 폴더 다음 추가 폴더 순서다.

    뺄 것:
    - 없거나 폴더가 아닌 경로
    - root 자신이거나 root 안쪽인 경로 (정리할 폴더 안으로 되돌려 보내게 된다)
    - root와 드라이브가 다른 경로
    - 시스템 폴더 안쪽
    root가 후보 안에 있으면(다운로드가 문서 안에 있는 경우) 후보는 두되,
    하위 폴더 목록에서 root와 그 조상만 뺀다.
    """
    root = _resolve(root)
    protected = protected_roots()
    pairs = [*known.items(), *((str(path), path) for path in extra)]

    result: list[Destination] = []
    seen: set[Path] = set()
    for label, raw in pairs:
        path = _resolve(raw)
        if path is None or root is None or path in seen:
            continue
        if not path.is_dir():
            continue
        if path.drive.lower() != root.drive.lower():
            continue
        if is_inside(root, path):
            continue
        if any(is_inside(protected_root, path) for protected_root in protected):
            continue
        seen.add(path)
        result.append(Destination(label, path, _children(path, root)))
    return tuple(result)


def _resolve(path: Path) -> Path | None:
    try:
        return Path(path).expanduser().resolve()
    except OSError:
        return None


def _children(base: Path, root: Path) -> tuple[str, ...]:
    """base 아래 하위 폴더를 두 층까지 모은다. 부모 바로 다음에 그 자식이 온다."""
    found: list[str] = []

    def walk(folder: Path, prefix: str, depth: int) -> None:
        for child in _subfolders(folder):
            if len(found) >= MAX_CHILDREN:
                return
            if child == root or is_inside(root, child):
                # 정리할 폴더 자신과 그 안쪽은 보낼 곳이 아니다. 내려가지도 않는다.
                continue
            name = f"{prefix}{child.name}"
            # root의 조상은 목록에서만 빼고, 그 형제 폴더는 찾도록 계속 내려간다
            if not root.is_relative_to(child):
                found.append(name)
            if depth < _MAX_DEPTH:
                walk(child, f"{name}/", depth + 1)

    walk(base, "", 1)
    return tuple(found)


def _subfolders(folder: Path) -> list[Path]:
    """숨김 · 점 폴더와 링크를 뺀 하위 폴더. 이름 순서다."""
    try:
        names = sorted(folder.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return []
    result: list[Path] = []
    for child in names:
        if child.name.startswith("."):
            continue
        try:
            if child.is_symlink() or not child.is_dir():
                continue
            attributes = getattr(child.stat(), "st_file_attributes", 0)
        except OSError:
            continue
        if attributes & (stat_module.FILE_ATTRIBUTE_HIDDEN | stat_module.FILE_ATTRIBUTE_SYSTEM):
            continue
        result.append(child)
    return result


def _windows_known_folder(guid: str) -> Path | None:
    """SHGetKnownFolderPath로 실제 폴더 위치를 읽는다. 윈도우가 아니거나 실패하면 None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _Guid(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        import uuid

        raw = uuid.UUID(guid)
        folder_id = _Guid(
            raw.time_low,
            raw.time_mid,
            raw.time_hi_version,
            (ctypes.c_ubyte * 8)(*raw.bytes[8:]),
        )
        shell32 = ctypes.windll.shell32
        shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(_Guid),
            wintypes.DWORD,
            wintypes.HANDLE,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetKnownFolderPath.restype = ctypes.c_long
        pointer = ctypes.c_void_p()
        if shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(pointer)) != 0:
            return None
        try:
            return Path(ctypes.wstring_at(pointer))
        finally:
            ctypes.windll.ole32.CoTaskMemFree(pointer)
    except (OSError, AttributeError, ValueError):
        return None
