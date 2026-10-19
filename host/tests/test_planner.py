"""계획 수립 테스트.

가장 중요한 것: 계획을 세워도 디스크가 바뀌지 않는다.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from fileflow.planner import (
    STATUS_OK,
    STATUS_RENAMED,
    STATUS_SKIP_TOO_LONG,
    build_plan,
)
from fileflow.scanner import scan


def plan_for(root: Path):
    return build_plan(scan(root))


def make(root: Path, names: list[str], content: str = "x") -> None:
    for name in names:
        (root / name).write_text(content, encoding="utf-8")


def snapshot(root: Path) -> dict[str, tuple[int, float]]:
    result: dict[str, tuple[int, float]] = {}
    for path in sorted(root.rglob("*")):
        key = str(path.relative_to(root))
        if path.is_file():
            info = path.stat()
            result[key] = (info.st_size, info.st_mtime)
        else:
            result[key + "/"] = (-1, -1.0)
    return result


# --- 아무것도 바꾸지 않는다 (가장 중요) --------------------------------------


def test_계획을_세워도_디스크가_바뀌지_않는다(tmp_path):
    make(tmp_path, ["a.jpg", "b.pdf", "c.mp3", "d.unknown"])
    before = snapshot(tmp_path)

    plan_for(tmp_path)
    plan_for(tmp_path)  # 두 번 세워도 마찬가지

    assert snapshot(tmp_path) == before, "계획 수립이 디스크를 변경했다"


def test_카테고리_폴더를_미리_만들지_않는다(tmp_path):
    make(tmp_path, ["a.jpg", "b.pdf"])
    plan_for(tmp_path)
    # Images/ Documents/ 가 생기면 안 된다. 폴더 생성은 mover의 일이다
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.jpg", "b.pdf"]


def test_원본_파일이_그대로_있다(tmp_path):
    make(tmp_path, ["photo.jpg"], content="원본 내용")
    plan_for(tmp_path)
    assert (tmp_path / "photo.jpg").read_text(encoding="utf-8") == "원본 내용"


# --- 기본 분류 -------------------------------------------------------------


def test_카테고리별_목적지를_정한다(tmp_path):
    make(tmp_path, ["a.jpg", "b.pdf", "c.mp3", "d.mp4", "e.zip", "f.xyz"])
    by_source = {item.source.name: item for item in plan_for(tmp_path).items}

    assert by_source["a.jpg"].destination == tmp_path / "Images" / "a.jpg"
    assert by_source["b.pdf"].destination == tmp_path / "Documents" / "b.pdf"
    assert by_source["c.mp3"].destination == tmp_path / "Audio" / "c.mp3"
    assert by_source["d.mp4"].destination == tmp_path / "Videos" / "d.mp4"
    assert by_source["e.zip"].destination == tmp_path / "Archives" / "e.zip"
    assert by_source["f.xyz"].destination == tmp_path / "Others" / "f.xyz"


def test_전부_옮길_수_있으면_상태가_ok(tmp_path):
    make(tmp_path, ["a.jpg", "b.pdf"])
    plan = plan_for(tmp_path)
    assert all(item.status == STATUS_OK for item in plan.items)
    assert len(plan.movable) == 2
    assert plan.blocked == ()


def test_빈_폴더는_빈_계획(tmp_path):
    plan = plan_for(tmp_path)
    assert plan.items == ()
    assert plan.movable == ()
    assert plan.total_bytes == 0


def test_용량을_합산한다(tmp_path):
    (tmp_path / "a.jpg").write_text("12345", encoding="utf-8")
    (tmp_path / "b.pdf").write_text("123", encoding="utf-8")
    assert plan_for(tmp_path).total_bytes == 8


# --- 이름 충돌 -------------------------------------------------------------


def test_목적지에_같은_이름이_있으면_번호를_붙인다(tmp_path):
    images = tmp_path / "Images"
    images.mkdir()
    (images / "photo.jpg").write_text("이미 있는 파일", encoding="utf-8")
    make(tmp_path, ["photo.jpg"])

    (item,) = plan_for(tmp_path).items
    assert item.status == STATUS_RENAMED
    assert item.renamed
    assert item.destination == images / "photo (1).jpg"
    assert "photo (1).jpg" in item.reason


def test_같은_계획_안의_두_파일이_같은_목적지를_받지_않는다(tmp_path):
    """핵심 안전 검사.

    목적지에 photo.jpg가 이미 있으면 원본 photo.jpg는 photo (1).jpg로 비켜간다.
    그런데 원본에 photo (1).jpg도 있으면, 그 파일의 희망 목적지도 photo (1).jpg다.
    디스크에는 아직 없으므로 exists()가 False를 주고, 예약 목록이 없으면
    둘 다 photo (1).jpg를 받아 하나가 다른 하나를 덮어쓴다.

    (대소문자만 다른 이름으로는 재현되지 않는다. 윈도우에서 photo.jpg와
     PHOTO.JPG는 같은 파일이라 애초에 둘 다 존재할 수 없다 — 실측 확인)
    """
    images = tmp_path / "Images"
    images.mkdir()
    (images / "photo.jpg").write_text("목적지에 이미 있는 파일", encoding="utf-8")
    (tmp_path / "photo.jpg").write_text("A", encoding="utf-8")
    (tmp_path / "photo (1).jpg").write_text("B", encoding="utf-8")

    items = plan_for(tmp_path).items
    assert len(items) == 2
    destinations = [str(item.destination).lower() for item in items]
    assert len(set(destinations)) == 2, f"두 파일이 같은 목적지를 받았다: {destinations}"


def test_여러_파일이_연달아_충돌하면_번호가_차례로_붙는다(tmp_path):
    images = tmp_path / "Images"
    images.mkdir()
    (images / "photo.jpg").write_text("기존", encoding="utf-8")
    for name in ("photo.jpg", "photo (1).jpg", "photo (2).jpg"):
        (tmp_path / name).write_text("x", encoding="utf-8")

    destinations = [str(item.destination).lower() for item in plan_for(tmp_path).items]
    assert len(set(destinations)) == 3, f"목적지가 겹친다: {destinations}"
    # 원본 3개 + 기존 1개가 모두 다른 이름을 가져야 한다
    assert str(images / "photo.jpg").lower() not in destinations


def test_충돌이_없으면_이름을_바꾸지_않는다(tmp_path):
    make(tmp_path, ["a.jpg"])
    (item,) = plan_for(tmp_path).items
    assert not item.renamed
    assert item.reason == ""
    assert item.destination.name == "a.jpg"


# --- 경로 길이 -------------------------------------------------------------


def test_목적지가_너무_길면_건너뛴다(tmp_path):
    from fileflow.safety import MAX_PATH_LENGTH

    # 원본은 제한 이내지만 "Documents\" 가 붙으면 넘어가는 길이로 만든다
    base = len(str(tmp_path)) + 1
    name_length = MAX_PATH_LENGTH - base - 3
    if name_length < 20:
        pytest.skip("임시 폴더 경로가 너무 길어 검증 불가")
    name = "a" * (name_length - 4) + ".txt"
    source = tmp_path / name
    source.write_text("x", encoding="utf-8")
    assert len(str(source)) <= MAX_PATH_LENGTH  # 원본은 괜찮다

    (item,) = plan_for(tmp_path).items
    assert item.status == STATUS_SKIP_TOO_LONG
    assert not item.will_move
    assert "제한을 넘는다" in item.reason


# --- 묶기와 순서 -----------------------------------------------------------


def test_카테고리별로_묶는다(tmp_path):
    make(tmp_path, ["a.jpg", "b.png", "c.pdf", "d.xyz"])
    grouped = plan_for(tmp_path).by_category()

    assert set(grouped) == {"Images", "Documents", "Others"}
    assert len(grouped["Images"]) == 2
    assert len(grouped["Documents"]) == 1
    assert len(grouped["Others"]) == 1


def test_카테고리_순서가_고정되고_Others가_마지막(tmp_path):
    make(tmp_path, ["a.xyz", "b.mp3", "c.jpg"])
    assert list(plan_for(tmp_path).by_category()) == ["Images", "Audio", "Others"]


def test_비어있는_카테고리는_넣지_않는다(tmp_path):
    make(tmp_path, ["a.jpg"])
    assert list(plan_for(tmp_path).by_category()) == ["Images"]


# --- 스캔에서 제외된 것 -----------------------------------------------------


def test_스캔에서_제외된_항목을_계획이_들고_간다(tmp_path):
    # 화면에서 "왜 이건 안 옮겨지나"를 설명하려면 이유가 필요하다
    make(tmp_path, ["a.jpg", ".gitignore"])
    (tmp_path / "sub").mkdir()

    plan = plan_for(tmp_path)
    assert len(plan.items) == 1
    assert len(plan.skipped_during_scan) == 2
    assert {item.reason for item in plan.skipped_during_scan} == {"dotfile", "directory"}


def test_하위_폴더_안의_파일은_계획에_없다(tmp_path):
    make(tmp_path, ["top.jpg"])
    sub = tmp_path / "Images"
    sub.mkdir()
    (sub / "inner.jpg").write_text("x", encoding="utf-8")

    plan = plan_for(tmp_path)
    assert [item.source.name for item in plan.items] == ["top.jpg"]


# --- 경계 -----------------------------------------------------------------


def test_목적지는_항상_대상_폴더_안이다(tmp_path):
    from fileflow.safety import is_inside

    make(tmp_path, ["a.jpg", "b.pdf", "..weird.txt", "한글 파일.png"])
    for item in plan_for(tmp_path).items:
        assert is_inside(tmp_path, item.destination), item.destination


def test_원본과_목적지가_다르다(tmp_path):
    make(tmp_path, ["a.jpg"])
    (item,) = plan_for(tmp_path).items
    assert item.source != item.destination
    assert item.source.parent == tmp_path
    assert item.destination.parent == tmp_path / "Images"


def test_목적지가_폴더_밖이면_건너뛴다(tmp_path, monkeypatch):
    # 정상 경로에서는 나올 수 없는 상황이라, 분류 결과를 조작해서 가드가 살아있는지 확인한다.
    # 이 검사가 없으면 분류 규칙이 바뀌었을 때 폴더 밖으로 파일이 나갈 수 있다.
    import fileflow.planner as planner_module

    monkeypatch.setattr(planner_module, "classify", lambda name: "..")
    make(tmp_path, ["a.jpg"])

    (item,) = plan_for(tmp_path).items
    assert item.status == planner_module.STATUS_SKIP_UNSAFE
    assert not item.will_move
    assert "대상 폴더 밖" in item.reason


def test_못_옮기는_파일은_용량에_넣지_않는다(tmp_path):
    from fileflow.safety import MAX_PATH_LENGTH

    # 옮길 수 있는 파일 1개 (5바이트)
    (tmp_path / "ok.jpg").write_text("12345", encoding="utf-8")

    # 경로가 너무 길어 못 옮기는 파일 1개
    base = len(str(tmp_path)) + 1
    name_length = MAX_PATH_LENGTH - base - 3
    if name_length < 20:
        pytest.skip("임시 폴더 경로가 너무 길어 검증 불가")
    long_name = "a" * (name_length - 4) + ".txt"
    (tmp_path / long_name).write_text("1234567890", encoding="utf-8")

    plan = plan_for(tmp_path)
    assert len(plan.movable) == 1
    assert len(plan.blocked) == 1
    # 못 옮기는 파일의 10바이트가 섞이면 사용자가 보는 숫자가 틀린다
    assert plan.total_bytes == 5
