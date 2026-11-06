"""이동 실행 테스트.

디스크를 실제로 바꾸는 모듈이라, 바꾸면 안 되는 것이 그대로인지도 함께 확인한다.
모든 파일 작업은 tmp_path 안에서만 한다.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from fileflow.mover import (
    RESULT_FAILED,
    RESULT_MOVED,
    RESULT_SKIPPED,
    apply_items,
    apply_plan,
    undo_batch,
)
from fileflow import journal
from fileflow.planner import STATUS_OK, MoveItem, build_plan
from fileflow.safety import taken_key
from fileflow.scanner import scan


def run(root: Path, excluded=()):
    return apply_plan(build_plan(scan(root)), excluded=excluded)


def make(root: Path, names: list[str], content: str = "x") -> None:
    for name in names:
        (root / name).write_text(content, encoding="utf-8")


# --- 기본 동작 -------------------------------------------------------------


def test_파일을_카테고리_폴더로_옮긴다(tmp_path):
    make(tmp_path, ["a.jpg", "b.pdf", "c.mp3"])
    report = run(tmp_path)

    assert len(report.moved) == 3
    assert (tmp_path / "Images" / "a.jpg").is_file()
    assert (tmp_path / "Documents" / "b.pdf").is_file()
    assert (tmp_path / "Audio" / "c.mp3").is_file()
    # 원본은 사라진다 (이동이므로)
    assert not (tmp_path / "a.jpg").exists()


def test_내용이_보존된다(tmp_path):
    (tmp_path / "doc.pdf").write_text("중요한 내용", encoding="utf-8")
    run(tmp_path)
    assert (tmp_path / "Documents" / "doc.pdf").read_text(encoding="utf-8") == "중요한 내용"


def test_필요한_폴더만_만든다(tmp_path):
    make(tmp_path, ["a.jpg"])
    run(tmp_path)
    # Images만 생기고 Documents/Videos/... 는 안 생긴다
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Images"]


def test_빈_계획은_아무것도_안_한다(tmp_path):
    report = run(tmp_path)
    assert report.outcomes == ()
    assert list(tmp_path.iterdir()) == []


def test_보고서가_결과를_분류한다(tmp_path):
    (tmp_path / "a.jpg").write_text("12345", encoding="utf-8")
    (tmp_path / "b.pdf").write_text("123", encoding="utf-8")
    report = run(tmp_path, excluded={taken_key(tmp_path / "b.pdf")})

    assert len(report.moved) == 1
    assert len(report.skipped) == 1
    assert len(report.failed) == 0
    assert report.moved_bytes == 5  # 옮긴 것만 합산


# --- 덮어쓰지 않는다 (핵심) -------------------------------------------------


def test_기존_파일을_덮어쓰지_않는다(tmp_path):
    images = tmp_path / "Images"
    images.mkdir()
    (images / "photo.jpg").write_text("지켜야 할 기존 파일", encoding="utf-8")
    (tmp_path / "photo.jpg").write_text("새로 옮기는 파일", encoding="utf-8")

    report = run(tmp_path)

    assert (images / "photo.jpg").read_text(encoding="utf-8") == "지켜야 할 기존 파일"
    assert (images / "photo (1).jpg").read_text(encoding="utf-8") == "새로 옮기는 파일"
    assert len(report.moved) == 1


def test_shutil_move와_달리_덮어쓰지_않는다(tmp_path):
    """실측 근거를 테스트로 고정한다.

    shutil.move는 목적지에 같은 이름이 있으면 예외 없이 덮어쓴다(2026-10-14 확인).
    그래서 mover는 rename을 쓴다. 이 차이가 사라지면 바로 알 수 있어야 한다.
    """
    # shutil.move의 동작 확인
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("새 내용", encoding="utf-8")
    b.write_text("기존 내용", encoding="utf-8")
    shutil.move(str(a), str(b))
    assert b.read_text(encoding="utf-8") == "새 내용", "shutil.move가 덮어쓰지 않게 바뀌었다"

    # rename의 동작 확인
    c, d = tmp_path / "c.txt", tmp_path / "d.txt"
    c.write_text("새 내용", encoding="utf-8")
    d.write_text("기존 내용", encoding="utf-8")
    with pytest.raises(FileExistsError):
        c.rename(d)
    assert d.read_text(encoding="utf-8") == "기존 내용"
    assert c.exists()


def test_여러_파일이_같은_이름이어도_하나도_잃지_않는다(tmp_path):
    images = tmp_path / "Images"
    images.mkdir()
    (images / "photo.jpg").write_text("기존", encoding="utf-8")
    (tmp_path / "photo.jpg").write_text("A", encoding="utf-8")
    (tmp_path / "photo (1).jpg").write_text("B", encoding="utf-8")

    run(tmp_path)

    contents = sorted(p.read_text(encoding="utf-8") for p in images.iterdir())
    assert contents == ["A", "B", "기존"], f"내용이 사라졌다: {contents}"


# --- 지정하지 않은 폴더은 건드리지 않는다 ------------------------------------


def test_대상_폴더_밖은_변하지_않는다(tmp_path):
    target = tmp_path / "target"
    untouched = tmp_path / "untouched"
    target.mkdir()
    untouched.mkdir()
    make(target, ["a.jpg", "b.pdf"])
    make(untouched, ["keep1.jpg", "keep2.pdf"], content="그대로")

    before = {p.name: p.read_text(encoding="utf-8") for p in untouched.iterdir()}
    run(target)
    after = {p.name: p.read_text(encoding="utf-8") for p in untouched.iterdir()}

    assert before == after
    assert sorted(p.name for p in untouched.iterdir()) == ["keep1.jpg", "keep2.pdf"]


def test_하위_폴더_내용은_건드리지_않는다(tmp_path):
    make(tmp_path, ["top.jpg"])
    sub = tmp_path / "기존폴더"
    sub.mkdir()
    (sub / "inner.pdf").write_text("그대로", encoding="utf-8")

    run(tmp_path)

    assert (sub / "inner.pdf").read_text(encoding="utf-8") == "그대로"
    assert (tmp_path / "Images" / "top.jpg").is_file()


# --- 제외 ------------------------------------------------------------------


def test_사용자가_제외한_파일은_그대로_둔다(tmp_path):
    make(tmp_path, ["keep.jpg", "move.jpg"])
    report = run(tmp_path, excluded={taken_key(tmp_path / "keep.jpg")})

    assert (tmp_path / "keep.jpg").is_file()
    assert not (tmp_path / "move.jpg").exists()
    assert (tmp_path / "Images" / "move.jpg").is_file()
    assert [o.reason for o in report.skipped] == ["사용자가 제외함"]


def test_전부_제외하면_아무것도_안_옮긴다(tmp_path):
    make(tmp_path, ["a.jpg", "b.pdf"])
    excluded = {taken_key(tmp_path / "a.jpg"), taken_key(tmp_path / "b.pdf")}
    report = run(tmp_path, excluded=excluded)

    assert report.moved == ()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.jpg", "b.pdf"]


def test_제외_목록은_대소문자를_무시한다(tmp_path):
    # 화면에서 경로를 그대로 넘기면 대소문자가 섞여 들어온다.
    # 소문자로 맞추지 않으면 제외가 조용히 무시된다.
    make(tmp_path, ["Photo.JPG"])
    report = run(tmp_path, excluded={str(tmp_path / "Photo.JPG")})  # 소문자 변환 없이
    assert len(report.skipped) == 1, "대문자가 섞인 제외 키가 무시됐다"
    assert (tmp_path / "Photo.JPG").is_file()


def test_목적지가_폴더_밖인_계획은_실행하지_않는다(tmp_path):
    # 정상 경로에서는 나올 수 없지만, 계획이 어떤 이유로든 밖을 가리키면
    # 실행 단계가 마지막으로 막아야 한다.
    from fileflow.planner import STATUS_OK, MoveItem, MovePlan

    outside = tmp_path.parent / "건드리면안됨.jpg"
    outside.write_text("바깥 파일", encoding="utf-8")
    source = tmp_path / "a.jpg"
    source.write_text("원본", encoding="utf-8")

    item = MoveItem(
        source=source,
        destination=outside,
        category="Images",
        status=STATUS_OK,
        reason="",
        size_bytes=2,
    )
    report = apply_plan(MovePlan(root=tmp_path, items=(item,), skipped_during_scan=()))

    assert len(report.failed) == 1
    assert "대상 폴더 밖" in report.failed[0].reason
    assert outside.read_text(encoding="utf-8") == "바깥 파일"  # 안 건드렸다
    assert source.is_file()  # 원본도 그대로


# --- 부분 실패 -------------------------------------------------------------


def test_한_파일이_실패해도_나머지는_진행한다(tmp_path, monkeypatch):
    make(tmp_path, ["a.jpg", "b.jpg", "c.jpg"])

    original_rename = Path.rename

    def flaky_rename(self, target):
        if self.name == "b.jpg":
            raise PermissionError("다른 프로그램이 사용 중")
        return original_rename(self, target)

    monkeypatch.setattr(Path, "rename", flaky_rename)
    report = run(tmp_path)

    assert len(report.moved) == 2
    assert len(report.failed) == 1
    assert report.failed[0].source.name == "b.jpg"
    assert "사용 중" in report.failed[0].reason
    # 실패한 파일은 원래 자리에 남는다
    assert (tmp_path / "b.jpg").is_file()


def test_실행_직전에_원본이_사라지면_실패로_기록(tmp_path):
    make(tmp_path, ["a.jpg"])
    plan = build_plan(scan(tmp_path))
    # 계획을 세운 뒤 다른 곳에서 파일을 치운 상황
    (tmp_path / "a.jpg").rename(tmp_path / "moved_away.jpg")

    report = apply_plan(plan)
    assert len(report.failed) == 1
    assert report.failed[0].reason == "원본을 찾을 수 없다"


def test_계획_이후_같은_이름이_생기면_비켜간다(tmp_path):
    make(tmp_path, ["photo.jpg"])
    plan = build_plan(scan(tmp_path))
    assert plan.items[0].destination == tmp_path / "Images" / "photo.jpg"

    # 계획과 실행 사이에 누군가 같은 이름을 만들었다
    (tmp_path / "Images").mkdir()
    (tmp_path / "Images" / "photo.jpg").write_text("나중에 생긴 파일", encoding="utf-8")

    report = apply_plan(plan)
    assert len(report.moved) == 1
    assert report.moved[0].destination == tmp_path / "Images" / "photo (1).jpg"
    # 나중에 생긴 파일이 지켜졌다
    assert (tmp_path / "Images" / "photo.jpg").read_text(encoding="utf-8") == "나중에 생긴 파일"


def test_계획에서_제외된_항목은_건너뜀으로_기록(tmp_path):
    from fileflow.planner import MoveItem, MovePlan, STATUS_SKIP_TOO_LONG

    item = MoveItem(
        source=tmp_path / "a.jpg",
        destination=tmp_path / "Images" / "a.jpg",
        category="Images",
        status=STATUS_SKIP_TOO_LONG,
        reason="경로가 너무 길다",
        size_bytes=10,
    )
    report = apply_plan(MovePlan(root=tmp_path, items=(item,), skipped_during_scan=()))

    assert len(report.skipped) == 1
    assert report.skipped[0].reason == "경로가 너무 길다"
    assert report.skipped[0].destination is None


# --- 소스 코드 자체 검사 ---------------------------------------------------


def source_files() -> list[Path]:
    project_root = Path(__file__).resolve().parent.parent
    return sorted((project_root / "fileflow").rglob("*.py"))


def test_소스에_삭제_API가_없다():
    """1차 버전은 삭제 기능을 넣지 않는다.

    규칙을 문서에만 적으면 지켜지지 않는다. 코드로 막는다.
    """
    forbidden = [
        "os.remove",
        "os.unlink",
        ".unlink(",
        "shutil.rmtree",
        "os.rmdir",
        "os.removedirs",
        "send2trash",
    ]
    offenders: list[str] = []
    for path in source_files():
        text = path.read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), 1):
            code = line.split("#", 1)[0]  # 주석은 제외
            for pattern in forbidden:
                if pattern in code:
                    offenders.append(f"{path.name}:{line_number} {pattern}")
    assert not offenders, f"삭제 API 사용: {offenders}"


def test_소스에_덮어쓰는_API가_없다():
    """shutil.move와 os.replace는 기존 파일을 덮어쓴다(실측 확인).

    덮어쓰기 금지가 핵심 요구사항이라 코드에서 아예 쓰지 않는다.
    """
    forbidden = ["shutil.move", "os.replace", "copy_function"]
    offenders: list[str] = []
    for path in source_files():
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            for pattern in forbidden:
                if pattern in code:
                    offenders.append(f"{path.name}:{line_number} {pattern}")
    assert not offenders, f"덮어쓰기 가능한 API 사용: {offenders}"


def test_코어에_PySide6_import가_없다():
    """코어는 화면 없이 테스트할 수 있어야 한다.

    import 구문만 본다. 문자열 포함 여부로 검사하면 "PySide6를 쓰지 않는다"는
    주석까지 걸려서, 규칙을 설명하는 글을 못 쓰게 된다.
    """
    import re

    pattern = re.compile(r"^\s*(from|import)\s+PySide6")
    offenders = [
        f"{path.name}:{number}"
        for path in source_files()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.match(line)
    ]
    assert not offenders, f"코어에서 PySide6를 import한다: {offenders}"


def test_코어_순수성_검사가_실제로_동작한다(tmp_path, monkeypatch):
    """검사 자체가 망가지지 않았는지 확인한다.

    위 테스트는 "아무것도 발견하지 못함"을 확인하는 형태라,
    검사가 고장나도 통과한다. 가짜 위반 파일을 만들어 걸리는지 본다.
    """
    import re

    pattern = re.compile(r"^\s*(from|import)\s+PySide6")

    violating = [
        "from PySide6.QtWidgets import QWidget",
        "import PySide6",
        "    from PySide6.QtCore import Qt",
    ]
    for line in violating:
        assert pattern.match(line), f"위반을 못 잡는다: {line!r}"

    allowed = [
        '"""PySide6를 쓰지 않는다."""',
        "# PySide6 금지",
        "MESSAGE = 'PySide6 없이 동작한다'",
    ]
    for line in allowed:
        assert not pattern.match(line), f"설명 글을 위반으로 잡는다: {line!r}"


# --- 고른 폴더 밖으로 옮기기 (apply_items) -----------------------------------


def _item(source: Path, destination: Path) -> MoveItem:
    return MoveItem(
        source=source,
        destination=destination,
        category=destination.parent.name,
        status=STATUS_OK,
        reason="",
        size_bytes=1,
    )


def test_apply_items_moves_folder_outside_root(tmp_path, monkeypatch):
    monkeypatch.setenv("FILEFLOW_JOURNAL", str(tmp_path / "journal.jsonl"))
    root = tmp_path / "Downloads"
    docs = tmp_path / "Docs" / "dev"
    (root / "my-app" / ".git").mkdir(parents=True)
    (root / "my-app" / "main.py").write_text("x", encoding="utf-8")
    docs.mkdir(parents=True)

    report = apply_items(root, [_item(root / "my-app", docs / "my-app")], [docs])

    assert len(report.moved) == 1
    assert not (root / "my-app").exists()
    assert (docs / "my-app" / ".git").is_dir()
    assert (docs / "my-app" / "main.py").read_text(encoding="utf-8") == "x"

    batch = journal.record(root, report.moved)
    undo_batch(batch)
    assert (root / "my-app" / ".git").is_dir()
    assert not (docs / "my-app").exists()


def test_apply_items_refuses_outside_allowed(tmp_path):
    root = tmp_path / "Downloads"
    root.mkdir()
    allowed = tmp_path / "Docs"
    allowed.mkdir()
    elsewhere = tmp_path / "Elsewhere"
    elsewhere.mkdir()
    (root / "a.txt").write_text("x", encoding="utf-8")

    report = apply_items(root, [_item(root / "a.txt", elsewhere / "a.txt")], [allowed])

    assert report.outcomes[0].result == RESULT_FAILED
    assert (root / "a.txt").exists()
    assert not (elsewhere / "a.txt").exists()


def test_apply_items_missing_source_continues(tmp_path):
    root = tmp_path / "Downloads"
    root.mkdir()
    dest = tmp_path / "Docs"
    dest.mkdir()
    make(root, ["gone.txt", "kept.txt"])
    items = [_item(root / "gone.txt", dest / "gone.txt"), _item(root / "kept.txt", dest / "kept.txt")]
    (root / "gone.txt").unlink()

    report = apply_items(root, items, [dest])

    assert [o.result for o in report.outcomes] == [RESULT_FAILED, RESULT_MOVED]
    assert (dest / "kept.txt").exists()
