"""안전 규칙 테스트.

이 모듈의 규칙이 깨지면 사용자가 지정하지 않은 위치의 파일이 바뀔 수 있다.
그래서 테스트를 가장 촘촘하게 둔다.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from fileflow.safety import (
    MAX_COLLISION_ATTEMPTS,
    MAX_PATH_LENGTH,
    CollisionError,
    UnsafeRootError,
    exceeds_path_limit,
    is_inside,
    protected_roots,
    resolve_collision,
    taken_key,
    validate_root,
)


# --- 대상 폴더 검증 ---------------------------------------------------------


def test_정상_폴더는_통과하고_정규화된다(tmp_path):
    result = validate_root(tmp_path)
    assert result == tmp_path.resolve()
    assert result.is_absolute()


def test_상대_경로도_정규화된다(tmp_path, monkeypatch):
    (tmp_path / "sub").mkdir()
    monkeypatch.chdir(tmp_path)
    assert validate_root("sub") == (tmp_path / "sub").resolve()


def test_점이_섞인_경로도_펼쳐진다(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    messy = tmp_path / "a" / ".." / "b"
    assert validate_root(messy) == (tmp_path / "b").resolve()


def test_없는_폴더는_거부(tmp_path):
    with pytest.raises(UnsafeRootError, match="찾을 수 없다"):
        validate_root(tmp_path / "없는폴더")


def test_파일을_주면_거부(tmp_path):
    target = tmp_path / "file.txt"
    target.write_text("x", encoding="utf-8")
    with pytest.raises(UnsafeRootError, match="폴더가 아니다"):
        validate_root(target)


def test_드라이브_루트는_거부():
    # C:\ 를 정리하면 시스템 폴더까지 영향을 받는다
    drive = Path(Path.cwd().anchor)
    with pytest.raises(UnsafeRootError, match="드라이브 루트"):
        validate_root(drive)


def test_시스템_폴더는_거부():
    system_root = os.environ.get("SystemRoot")
    if not system_root:
        pytest.skip("SystemRoot 환경 변수 없음")
    with pytest.raises(UnsafeRootError, match="시스템 폴더"):
        validate_root(system_root)


def test_시스템_폴더_안쪽도_거부():
    system_root = os.environ.get("SystemRoot")
    if not system_root:
        pytest.skip("SystemRoot 환경 변수 없음")
    inner = Path(system_root) / "System32"
    if not inner.is_dir():
        pytest.skip("System32 없음")
    with pytest.raises(UnsafeRootError, match="시스템 폴더"):
        validate_root(inner)


def test_보호_폴더_목록이_비어있지_않다():
    roots = protected_roots()
    assert roots, "보호 대상 시스템 폴더를 하나도 못 찾았다"
    assert all(path.is_absolute() for path in roots)
    # 경로를 코드에 박지 않고 환경 변수에서 읽는다
    assert any("Windows" in str(path) or "windows" in str(path) for path in roots)


# --- 경로 포함 검사 (경로 탈출 차단) ----------------------------------------


def test_안쪽_경로는_True(tmp_path):
    assert is_inside(tmp_path, tmp_path / "Images" / "a.jpg")
    assert is_inside(tmp_path, tmp_path / "a.jpg")


def test_root_자신은_안쪽으로_본다(tmp_path):
    assert is_inside(tmp_path, tmp_path)


def test_바깥_경로는_False(tmp_path):
    assert not is_inside(tmp_path, tmp_path.parent / "evil.txt")
    assert not is_inside(tmp_path, Path(tmp_path.anchor) / "evil.txt")


def test_점점으로_탈출하는_경로를_막는다(tmp_path):
    # 문자열로만 비교하면 이게 통과한다. resolve()가 실제 위치로 펼쳐준다
    escape = tmp_path / "Images" / ".." / ".." / "evil.txt"
    assert not is_inside(tmp_path, escape)


def test_여러_단계_탈출도_막는다(tmp_path):
    deep = tmp_path / "a" / "b" / "c"
    deep.mkdir(parents=True)
    escape = deep / ".." / ".." / ".." / ".." / "evil.txt"
    assert not is_inside(tmp_path, escape)


def test_이름이_비슷한_옆_폴더를_안쪽으로_보지_않는다(tmp_path):
    # tmp_path가 .../target 일 때 .../target-evil 은 바깥이다.
    # 문자열 startswith로 비교하면 이게 통과해버린다
    target = tmp_path / "target"
    sibling = tmp_path / "target-evil"
    target.mkdir()
    sibling.mkdir()
    assert not is_inside(target, sibling / "a.txt")


# --- 경로 길이 -------------------------------------------------------------


def test_상한_이하는_통과():
    assert not exceeds_path_limit("C:\\" + "a" * (MAX_PATH_LENGTH - 3))


def test_상한_초과는_감지():
    assert exceeds_path_limit("C:\\" + "a" * MAX_PATH_LENGTH)


def test_상한값이_실측과_맞는다(tmp_path):
    # MAX_PATH_LENGTH를 추측으로 두면 실제 실패와 어긋난다.
    # 상한 길이로 실제 파일을 만들어 검증한다.
    base = len(str(tmp_path)) + 1
    name_length = MAX_PATH_LENGTH - base
    if name_length < 10:
        pytest.skip("임시 폴더 경로가 너무 길어 검증 불가")

    ok_path = tmp_path / ("a" * (name_length - 4) + ".txt")
    assert len(str(ok_path)) == MAX_PATH_LENGTH
    assert not exceeds_path_limit(ok_path)
    ok_path.write_text("x", encoding="utf-8")  # 실제로 만들어진다

    too_long = tmp_path / ("a" * (name_length - 3) + ".txt")
    assert len(str(too_long)) == MAX_PATH_LENGTH + 1
    assert exceeds_path_limit(too_long)
    with pytest.raises(OSError):
        too_long.write_text("x", encoding="utf-8")  # 실제로 실패한다


def test_카테고리_폴더가_붙으면_길어진다(tmp_path):
    # 원본은 통과해도 목적지에서 넘칠 수 있다. 목적지 기준으로 봐야 하는 이유
    name = "a" * 200 + ".jpg"
    source = tmp_path / name
    destination = tmp_path / "Documents" / name
    assert len(str(destination)) > len(str(source))


# --- 이름 충돌 해결 ---------------------------------------------------------


def test_충돌이_없으면_그대로(tmp_path):
    target = tmp_path / "photo.jpg"
    assert resolve_collision(target) == target


def test_충돌하면_번호를_붙인다(tmp_path):
    (tmp_path / "photo.jpg").write_text("원본", encoding="utf-8")
    assert resolve_collision(tmp_path / "photo.jpg") == tmp_path / "photo (1).jpg"


def test_번호도_겹치면_다음_번호(tmp_path):
    for name in ("photo.jpg", "photo (1).jpg", "photo (2).jpg"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    assert resolve_collision(tmp_path / "photo.jpg") == tmp_path / "photo (3).jpg"


def test_기존_파일을_건드리지_않는다(tmp_path):
    # 이름만 계산한다. 파일을 만들거나 바꾸면 안 된다
    original = tmp_path / "photo.jpg"
    original.write_text("원본 내용", encoding="utf-8")
    before = {p.name: p.read_text(encoding="utf-8") for p in tmp_path.iterdir()}

    resolve_collision(tmp_path / "photo.jpg")

    after = {p.name: p.read_text(encoding="utf-8") for p in tmp_path.iterdir()}
    assert before == after
    assert original.read_text(encoding="utf-8") == "원본 내용"


def test_대소문자가_달라도_충돌로_본다(tmp_path):
    # 윈도우는 대소문자를 구분하지 않는다(실측 확인).
    # 구분한다고 착각하면 Photo.JPG를 photo.jpg로 덮어쓴다
    (tmp_path / "Photo.JPG").write_text("원본", encoding="utf-8")
    result = resolve_collision(tmp_path / "photo.jpg")
    assert result != tmp_path / "photo.jpg"
    assert result == tmp_path / "photo (1).jpg"


def test_확장자가_없는_파일(tmp_path):
    (tmp_path / "README").write_text("x", encoding="utf-8")
    assert resolve_collision(tmp_path / "README") == tmp_path / "README (1)"


def test_점이_여러_개인_파일(tmp_path):
    (tmp_path / "archive.tar.gz").write_text("x", encoding="utf-8")
    # stem은 archive.tar, suffix는 .gz 로 나뉜다
    assert resolve_collision(tmp_path / "archive.tar.gz") == tmp_path / "archive.tar (1).gz"


def test_한글_파일명(tmp_path):
    (tmp_path / "사진 모음.png").write_text("x", encoding="utf-8")
    assert resolve_collision(tmp_path / "사진 모음.png") == tmp_path / "사진 모음 (1).png"


def test_끝없이_시도하지_않는다(tmp_path, monkeypatch):
    # 상한이 없으면 이상한 상황에서 영원히 돈다
    monkeypatch.setattr(Path, "exists", lambda self: True)
    with pytest.raises(CollisionError, match=str(MAX_COLLISION_ATTEMPTS)):
        resolve_collision(tmp_path / "photo.jpg")


# --- 같은 계획 안에서의 충돌 (예약 목록) ------------------------------------


def test_예약된_경로도_충돌로_본다(tmp_path):
    # 목적지 폴더가 아직 없으면 exists()가 False라, 서로 다른 두 파일이
    # 같은 목적지를 받는다. 실측으로 확인한 문제다.
    target = tmp_path / "Images" / "photo.jpg"
    first = resolve_collision(target)
    assert first == target

    second = resolve_collision(target, taken={taken_key(first)})
    assert second == tmp_path / "Images" / "photo (1).jpg"
    assert second != first


def test_예약_목록은_대소문자를_무시한다(tmp_path):
    target = tmp_path / "Images" / "Photo.JPG"
    taken = {taken_key(tmp_path / "Images" / "photo.jpg")}
    assert resolve_collision(target, taken=taken) == tmp_path / "Images" / "Photo (1).JPG"


def test_디스크와_예약_목록을_함께_본다(tmp_path):
    images = tmp_path / "Images"
    images.mkdir()
    (images / "photo.jpg").write_text("디스크에 이미 있음", encoding="utf-8")

    # 디스크에 photo.jpg, 예약 목록에 photo (1).jpg -> 다음은 (2)
    taken = {taken_key(images / "photo (1).jpg")}
    assert resolve_collision(images / "photo.jpg", taken=taken) == images / "photo (2).jpg"


def test_예약_목록이_비어있으면_기존_동작과_같다(tmp_path):
    (tmp_path / "photo.jpg").write_text("x", encoding="utf-8")
    assert resolve_collision(tmp_path / "photo.jpg", taken=()) == tmp_path / "photo (1).jpg"
