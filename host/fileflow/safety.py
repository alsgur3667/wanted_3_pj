"""파일을 옮기기 전에 통과해야 하는 안전 검사.

조회만 한다. 폴더를 만들거나 파일을 바꾸지 않는다.

여기 있는 규칙이 깨지면 사용자가 지정하지 않은 위치의 파일이 바뀔 수 있다.
그래서 이 모듈의 테스트가 가장 많다.
"""

from __future__ import annotations

import os
from collections.abc import Collection
from pathlib import Path

#: 전체 경로 길이 상한. 실측(2026-10-14, 이 환경): 259자 생성 성공, 260자부터 실패.
#: 흔히 말하는 MAX_PATH 260은 끝의 null 문자를 포함한 값이다.
#: 윈도우의 "긴 경로 지원"이 켜져 있으면 더 길어도 되지만, 이 환경은 꺼져 있다.
MAX_PATH_LENGTH = 259

#: 이름 충돌을 풀 때 시도할 최대 횟수
MAX_COLLISION_ATTEMPTS = 1000


class UnsafeRootError(Exception):
    """정리 대상으로 삼으면 안 되는 폴더다. 진행하지 않는다."""


class CollisionError(Exception):
    """빈 이름을 찾지 못했다."""


def protected_roots() -> tuple[Path, ...]:
    """건드리면 안 되는 시스템 폴더.

    경로를 코드에 박지 않고 환경 변수에서 읽는다. 윈도우를 D: 드라이브에
    설치했거나 언어판이 다르면 경로가 달라진다.
    """
    candidates = (
        os.environ.get("SystemRoot"),
        os.environ.get("windir"),
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("ProgramData"),
    )
    roots: list[Path] = []
    for value in candidates:
        if not value:
            continue
        try:
            resolved = Path(value).resolve()
        except OSError:
            continue
        if resolved not in roots:
            roots.append(resolved)
    return tuple(roots)


def validate_root(path: Path | str) -> Path:
    """정리 대상 폴더를 검사하고 정규화된 경로를 돌려준다.

    통과하지 못하면 예외를 던진다. 경고만 하고 진행하지 않는다 —
    되돌릴 수 없는 작업이라 애매한 상태로 넘어가면 안 된다.
    """
    raw = Path(path).expanduser()
    try:
        root = raw.resolve(strict=True)
    except OSError:
        raise UnsafeRootError(f"폴더를 찾을 수 없다: {raw}") from None

    if not root.is_dir():
        raise UnsafeRootError(f"폴더가 아니다: {root}")

    # C:\ 같은 드라이브 루트. 여기를 정리하면 시스템 폴더까지 영향을 받는다.
    if root.parent == root:
        raise UnsafeRootError(f"드라이브 루트는 정리할 수 없다: {root}")

    for protected in protected_roots():
        if root == protected or root.is_relative_to(protected):
            raise UnsafeRootError(f"시스템 폴더는 정리할 수 없다: {root} ({protected} 안쪽)")

    return root


def is_inside(root: Path, candidate: Path) -> bool:
    """candidate가 root 안에 있는가.

    두 경로 모두 resolve()를 거친 뒤 비교한다. 이게 핵심이다 —
    resolve()가 `..`와 심볼릭 링크를 실제 위치로 펼쳐주기 때문에,
    `root/Images/../../evil.txt` 같은 경로가 바깥으로 드러난다.
    문자열로 비교하면 이런 경로가 그대로 통과한다.

    root 자신은 안쪽으로 본다(`is_relative_to`와 같은 규칙).
    """
    try:
        return candidate.resolve().is_relative_to(root.resolve())
    except OSError:
        # 경로를 펼칠 수 없으면 안전한 쪽으로 판단한다
        return False


def exceeds_path_limit(path: Path | str) -> bool:
    """윈도우 경로 길이 제한을 넘는가.

    파일을 카테고리 폴더로 옮기면 경로가 폴더 이름만큼 길어진다.
    원본은 괜찮았는데 목적지에서 넘칠 수 있어서 목적지 기준으로 확인해야 한다.
    """
    return len(str(path)) > MAX_PATH_LENGTH


def taken_key(path: Path) -> str:
    """예약 목록에 넣을 키. 윈도우가 대소문자를 구분하지 않으므로 소문자로 맞춘다."""
    return str(path).lower()


def resolve_collision(destination: Path, taken: Collection[str] = ()) -> Path:
    """목적지에 같은 이름이 있으면 비어 있는 새 이름을 만든다.

        photo.jpg -> photo (1).jpg -> photo (2).jpg ...

    덮어쓰기를 하지 않기 위한 장치다. 윈도우는 대소문자를 구분하지 않아서
    `Photo.JPG`가 있으면 `photo.jpg`도 충돌로 잡힌다(실측 확인).

    `taken`은 **아직 디스크에 없지만 이미 다른 파일이 쓰기로 한** 경로 모음이다
    (`taken_key`로 만든 키). 이게 없으면 계획을 세우는 동안 서로 다른 두 파일이
    같은 목적지를 받는다. 목적지 폴더가 아직 만들어지지 않았다면 `exists()`가
    둘 다 False를 주기 때문이다. 실측으로 확인한 문제다.

    주의: 이 함수가 "비어 있다"고 판단한 뒤 실제로 옮기기 전까지 사이에
    다른 프로그램이 같은 이름을 만들 수 있다. 그래서 mover가 옮기기 직전에
    다시 확인한다. 여기서 끝내지 않는다.
    """

    def is_free(candidate: Path) -> bool:
        return not candidate.exists() and taken_key(candidate) not in taken

    if is_free(destination):
        return destination

    stem, suffix = destination.stem, destination.suffix
    for number in range(1, MAX_COLLISION_ATTEMPTS + 1):
        candidate = destination.with_name(f"{stem} ({number}){suffix}")
        if is_free(candidate):
            return candidate

    raise CollisionError(
        f"{destination.name}과 겹치지 않는 이름을 {MAX_COLLISION_ATTEMPTS}번 시도해도 찾지 못했다"
    )
