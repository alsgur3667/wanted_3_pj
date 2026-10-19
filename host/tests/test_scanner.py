"""스캔 테스트.

모든 파일 작업은 tmp_path 안에서만 한다. 실제 폴더는 절대 건드리지 않는다.
"""

from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from fileflow.scanner import (
    SKIP_DIRECTORY,
    SKIP_DOTFILE,
    SKIP_HIDDEN,
    SKIP_SYSTEM,
    ScanError,
    scan,
)


def make_files(root: Path, names: list[str], content: str = "x") -> None:
    for name in names:
        (root / name).write_text(content, encoding="utf-8")


def snapshot(root: Path) -> dict[str, tuple[int, float]]:
    """폴더 상태를 찍어둔다. 스캔이 아무것도 바꾸지 않았는지 비교하는 용도."""
    result: dict[str, tuple[int, float]] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            info = path.stat()
            result[str(path.relative_to(root))] = (info.st_size, info.st_mtime)
        else:
            result[str(path.relative_to(root)) + "/"] = (-1, -1.0)
    return result


def set_hidden(path: Path) -> None:
    subprocess.run(["attrib", "+H", str(path)], capture_output=True, check=False)


def set_system(path: Path) -> None:
    subprocess.run(["attrib", "+S", str(path)], capture_output=True, check=False)


# --- 기본 동작 -------------------------------------------------------------


def test_파일_목록을_읽는다(tmp_path):
    make_files(tmp_path, ["a.jpg", "b.pdf", "c.mp3"])
    result = scan(tmp_path)
    assert {entry.name for entry in result.entries} == {"a.jpg", "b.pdf", "c.mp3"}
    assert result.root == tmp_path


def test_빈_폴더는_빈_목록(tmp_path):
    result = scan(tmp_path)
    assert result.entries == ()
    assert result.skipped == ()
    assert result.total_bytes == 0


def test_크기와_수정시각을_담는다(tmp_path):
    import os

    target = tmp_path / "data.txt"
    target.write_text("hello world", encoding="utf-8")
    # 수정시각을 알려진 값으로 고정한다. 타입만 확인하면 현재시각을 넣어도 통과해버린다
    known = datetime(2020, 5, 17, 13, 45, 30).timestamp()
    os.utime(target, (known, known))

    (entry,) = scan(tmp_path).entries
    assert entry.size_bytes == 11
    assert entry.modified_at == datetime.fromtimestamp(known)
    assert entry.name == "data.txt"
    assert entry.path == tmp_path / "data.txt"


def test_파일마다_자기_수정시각을_갖는다(tmp_path):
    import os

    old, new = tmp_path / "old.txt", tmp_path / "new.txt"
    old.write_text("x", encoding="utf-8")
    new.write_text("x", encoding="utf-8")
    old_ts = datetime(2015, 1, 1, 9, 0, 0).timestamp()
    new_ts = datetime(2024, 12, 31, 23, 59, 0).timestamp()
    os.utime(old, (old_ts, old_ts))
    os.utime(new, (new_ts, new_ts))

    by_name = {entry.name: entry for entry in scan(tmp_path).entries}
    assert by_name["old.txt"].modified_at == datetime.fromtimestamp(old_ts)
    assert by_name["new.txt"].modified_at == datetime.fromtimestamp(new_ts)
    assert by_name["old.txt"].modified_at < by_name["new.txt"].modified_at


def test_총_용량을_합산한다(tmp_path):
    (tmp_path / "a.txt").write_text("12345", encoding="utf-8")
    (tmp_path / "b.txt").write_text("123", encoding="utf-8")
    assert scan(tmp_path).total_bytes == 8


def test_이름순으로_정렬된다(tmp_path):
    make_files(tmp_path, ["zebra.txt", "Apple.txt", "mango.txt"])
    names = [entry.name for entry in scan(tmp_path).entries]
    assert names == ["Apple.txt", "mango.txt", "zebra.txt"]


def test_파일_시스템이_순서를_안_지켜도_정렬한다(tmp_path, monkeypatch):
    # NTFS는 이름순으로 돌려주기 때문에 위 테스트만으로는 정렬 코드를 지워도 통과한다.
    # 파일 시스템이 거꾸로 주는 상황을 만들어 scan이 직접 정렬하는지 확인한다.
    make_files(tmp_path, ["zebra.txt", "Apple.txt", "mango.txt"])

    original_iterdir = Path.iterdir

    def reversed_iterdir(self):
        return reversed(sorted(original_iterdir(self), key=lambda p: p.name.lower()))

    monkeypatch.setattr(Path, "iterdir", reversed_iterdir)

    names = [entry.name for entry in scan(tmp_path).entries]
    assert names == ["Apple.txt", "mango.txt", "zebra.txt"], "scan이 직접 정렬하지 않는다"


def test_0바이트_파일도_포함한다(tmp_path):
    (tmp_path / "empty.txt").touch()
    (entry,) = scan(tmp_path).entries
    assert entry.size_bytes == 0


def test_한글과_공백과_이모지_파일명(tmp_path):
    make_files(tmp_path, ["한글 문서.pdf", "my file.txt", "사진😀.png"])
    assert len(scan(tmp_path).entries) == 3


# --- 읽기만 한다 (가장 중요) -------------------------------------------------


def test_스캔은_아무것도_바꾸지_않는다(tmp_path):
    make_files(tmp_path, ["a.jpg", "b.pdf", "c.unknown"])
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "inner.txt").write_text("y", encoding="utf-8")
    set_hidden(tmp_path / "b.pdf")

    before = snapshot(tmp_path)
    scan(tmp_path)
    scan(tmp_path)  # 두 번 돌려도 마찬가지
    after = snapshot(tmp_path)

    assert before == after, "스캔이 폴더를 변경했다"


def test_스캔은_폴더를_만들지_않는다(tmp_path):
    # 카테고리 폴더(Images 등)를 미리 만들어두는 실수를 막는다
    make_files(tmp_path, ["a.jpg"])
    scan(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["a.jpg"]


# --- 건너뛰는 것 -----------------------------------------------------------


def test_하위_폴더는_내려가지_않고_건너뛴다(tmp_path):
    make_files(tmp_path, ["top.txt"])
    sub = tmp_path / "Images"
    sub.mkdir()
    (sub / "inner.jpg").write_text("x", encoding="utf-8")

    result = scan(tmp_path)
    assert [entry.name for entry in result.entries] == ["top.txt"]
    assert [(item.path.name, item.reason) for item in result.skipped] == [
        ("Images", SKIP_DIRECTORY)
    ]


def test_점으로_시작하는_파일은_건너뛴다(tmp_path):
    # .gitignore, .env 를 옮기면 다른 도구가 깨진다
    make_files(tmp_path, ["normal.txt", ".gitignore", ".env"])
    result = scan(tmp_path)
    assert [entry.name for entry in result.entries] == ["normal.txt"]
    assert {item.reason for item in result.skipped} == {SKIP_DOTFILE}


def test_숨김_파일은_건너뛴다(tmp_path):
    make_files(tmp_path, ["visible.txt", "secret.txt"])
    set_hidden(tmp_path / "secret.txt")

    result = scan(tmp_path)
    assert [entry.name for entry in result.entries] == ["visible.txt"]
    assert [(item.path.name, item.reason) for item in result.skipped] == [
        ("secret.txt", SKIP_HIDDEN)
    ]


def test_시스템_파일은_건너뛴다(tmp_path):
    # desktop.ini 처럼 폴더 동작에 관여하는 파일
    make_files(tmp_path, ["normal.txt", "desktop.ini"])
    set_system(tmp_path / "desktop.ini")

    result = scan(tmp_path)
    assert [entry.name for entry in result.entries] == ["normal.txt"]
    assert [item.reason for item in result.skipped] == [SKIP_SYSTEM]


def test_건너뛴_항목도_결과에_남는다(tmp_path):
    # 조용히 빼면 사용자가 "왜 이 파일은 안 옮겨졌지"를 알 수 없다
    make_files(tmp_path, ["a.txt", ".hidden-config"])
    (tmp_path / "folder").mkdir()

    result = scan(tmp_path)
    assert len(result.entries) == 1
    assert len(result.skipped) == 2


# --- 오류 처리 -------------------------------------------------------------


def test_없는_폴더는_ScanError(tmp_path):
    # 빈 목록을 주면 "정리할 파일이 없다"로 오해하게 된다
    with pytest.raises(ScanError, match="폴더를 읽을 수 없다"):
        scan(tmp_path / "없는폴더")


def test_폴더가_아니라_파일을_주면_ScanError(tmp_path):
    target = tmp_path / "file.txt"
    target.write_text("x", encoding="utf-8")
    with pytest.raises(ScanError):
        scan(target)


def test_문자열_경로도_받는다(tmp_path):
    make_files(tmp_path, ["a.txt"])
    assert len(scan(str(tmp_path)).entries) == 1


# --- 분류와의 경계 ---------------------------------------------------------


def test_스캔_결과에_카테고리가_없다(tmp_path):
    # 분류는 planner의 책임이다. 여기서 섞으면 둘 다 테스트하기 어려워진다
    make_files(tmp_path, ["a.jpg"])
    (entry,) = scan(tmp_path).entries
    assert not hasattr(entry, "category")


def test_확장자는_필요할_때_계산한다(tmp_path):
    from fileflow.categories import classify, extension_of

    make_files(tmp_path, ["photo.JPG"])
    (entry,) = scan(tmp_path).entries
    assert extension_of(entry.name) == "jpg"
    assert classify(entry.name) == "Images"
