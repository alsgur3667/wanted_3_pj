"""찾기 코어 테스트.

전부 임시 디렉터리에서 돈다. 실제 폴더는 건드리지 않는다.
"""

from __future__ import annotations

import os
import stat as stat_module
import subprocess
from datetime import datetime, timedelta

import pytest

from fileflow.finder import (
    PROGRESS_EVERY,
    FinderScanError,
    FoundFile,
    scan_tree,
    search,
)


@pytest.fixture
def tree(tmp_path):
    """
    root/
      보고서_2024.pdf
      logo.png
      사진/
        휴가_제주.jpg
        2023/
          휴가_부산.jpg
      문서/
        회의록.docx
    """
    (tmp_path / "보고서_2024.pdf").write_bytes(b"x" * 1000)
    (tmp_path / "logo.png").write_bytes(b"x" * 10)
    (tmp_path / "사진" / "2023").mkdir(parents=True)
    (tmp_path / "문서").mkdir()
    (tmp_path / "사진" / "휴가_제주.jpg").write_bytes(b"x" * 500)
    (tmp_path / "사진" / "2023" / "휴가_부산.jpg").write_bytes(b"x" * 2000)
    (tmp_path / "문서" / "회의록.docx").write_bytes(b"x" * 300)
    return tmp_path


def names(files):
    return sorted(f.name for f in files)


def snapshot(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))


# --- 훑기 -----------------------------------------------------------------


def test_하위_폴더까지_전부_찾는다(tree):
    files, stats = scan_tree(tree)
    assert names(files) == [
        "logo.png",
        "보고서_2024.pdf",
        "회의록.docx",
        "휴가_부산.jpg",
        "휴가_제주.jpg",
    ]
    assert stats.files == 5
    assert stats.folders == 4  # root, 사진, 사진/2023, 문서


def test_훑어도_디스크가_그대로다(tree):
    before = snapshot(tree)
    scan_tree(tree)
    assert snapshot(tree) == before


def test_카테고리와_크기와_수정시각을_담는다(tree):
    files, _ = scan_tree(tree)
    by_name = {f.name: f for f in files}
    assert by_name["휴가_제주.jpg"].category == "Images"
    assert by_name["보고서_2024.pdf"].category == "Documents"
    assert by_name["휴가_부산.jpg"].size_bytes == 2000
    assert isinstance(by_name["logo.png"].modified_at, datetime)


def test_수정시각이_실제_값이다(tmp_path):
    target = tmp_path / "a.txt"
    target.write_bytes(b"x")
    when = datetime(2024, 3, 5, 13, 30).timestamp()
    os.utime(target, (when, when))
    files, _ = scan_tree(tmp_path)
    assert files[0].modified_at == datetime.fromtimestamp(when)


def test_상대_폴더를_알려준다(tree):
    files, _ = scan_tree(tree)
    folders = {f.name: f.folder for f in files}
    assert folders["logo.png"] == ""  # 맨 위
    assert folders["휴가_제주.jpg"] == "사진"
    assert folders["휴가_부산.jpg"] == os.path.join("사진", "2023")


def test_점으로_시작하는_파일과_폴더를_건너뛴다(tmp_path):
    (tmp_path / ".env").write_bytes(b"x")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_bytes(b"x")
    (tmp_path / "보이는파일.txt").write_bytes(b"x")

    files, _ = scan_tree(tmp_path)
    assert names(files) == ["보이는파일.txt"]


def test_숨김_파일을_건너뛴다(tmp_path):
    (tmp_path / "보통.txt").write_bytes(b"x")
    hidden = tmp_path / "숨김.txt"
    hidden.write_bytes(b"x")
    subprocess.run(["attrib", "+H", str(hidden)], capture_output=True, check=False)

    files, _ = scan_tree(tmp_path)
    assert names(files) == ["보통.txt"]
    # 숨김 속성이 실제로 걸렸는지 확인한다. 안 걸렸다면 위 검사는 공짜로 통과한다
    attributes = hidden.stat().st_file_attributes
    assert attributes & stat_module.FILE_ATTRIBUTE_HIDDEN


def test_건너뛰는_폴더_이름(tmp_path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "index.js").write_bytes(b"x")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "a.pyc").write_bytes(b"x")
    (tmp_path / "내파일.js").write_bytes(b"x")

    files, _ = scan_tree(tmp_path)
    assert names(files) == ["내파일.js"]


def test_읽을_수_없는_폴더가_있어도_계속한다(tree, monkeypatch):
    """권한 없는 폴더는 흔하다. 하나 때문에 전체가 실패하면 쓸 수 없는 도구가 된다."""
    real_scandir = os.scandir

    def selective(path):
        if str(path).endswith("문서"):
            raise PermissionError("권한 없음")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", selective)
    files, stats = scan_tree(tree)

    assert stats.unreadable_folders == 1
    assert "회의록.docx" not in names(files)
    assert "휴가_부산.jpg" in names(files)  # 다른 폴더는 그대로 훑었다


def test_없는_폴더는_분명히_실패한다(tmp_path):
    with pytest.raises(FinderScanError) as error:
        scan_tree(tmp_path / "없는폴더")
    assert "찾을 수 없다" in str(error.value)


def test_진행_상황을_알린다(tmp_path):
    for index in range(PROGRESS_EVERY + 3):
        (tmp_path / f"f{index}.txt").write_bytes(b"x")

    seen = []
    files, _ = scan_tree(tmp_path, on_progress=seen.append)
    assert PROGRESS_EVERY in seen          # 중간 보고
    assert seen[-1] == len(files)          # 마지막엔 전체 개수
    assert len(files) == PROGRESS_EVERY + 3


def test_중간에_멈출_수_있다(tree):
    """실수로 거대한 폴더를 골랐을 때 빠져나올 길이 있어야 한다."""
    files, stats = scan_tree(tree, should_stop=lambda: True)
    assert stats.stopped
    assert files == ()


# --- 거르기 ---------------------------------------------------------------


def test_빈_검색어는_전부_돌려준다(tree):
    files, _ = scan_tree(tree)
    assert len(search(files)) == 5


def test_이름_일부로_찾는다(tree):
    files, _ = scan_tree(tree)
    assert names(search(files, query="휴가")) == ["휴가_부산.jpg", "휴가_제주.jpg"]


def test_대소문자를_무시한다(tree):
    files, _ = scan_tree(tree)
    assert names(search(files, query="LOGO")) == ["logo.png"]
    assert names(search(files, query="PNG")) == ["logo.png"]


def test_여러_조각을_치면_모두_들어있어야_한다(tree):
    """이름을 정확히 기억하지 못할 때를 위한 것이다. 순서는 상관없다."""
    files, _ = scan_tree(tree)
    assert names(search(files, query="보고 2024")) == ["보고서_2024.pdf"]
    assert names(search(files, query="2024 보고")) == ["보고서_2024.pdf"]
    assert search(files, query="보고 2023") == ()


def test_폴더_이름으로도_찾는다(tree):
    """'사진 폴더에 있던 거'처럼 기억할 때가 있다."""
    files, _ = scan_tree(tree)
    assert names(search(files, query="사진")) == ["휴가_부산.jpg", "휴가_제주.jpg"]
    assert names(search(files, query="사진 2023")) == ["휴가_부산.jpg"]


def test_고른_폴더_위쪽_경로는_검색에_안_들어간다(tree):
    """전체 경로로 검색하면 C:\\Users\\내이름 같은 공통 부분에 전부 걸린다."""
    files, _ = scan_tree(tree)
    outside = tree.parent.name
    assert search(files, query=outside) == ()


def test_종류로_거른다(tree):
    files, _ = scan_tree(tree)
    assert names(search(files, categories=["Images"])) == [
        "logo.png",
        "휴가_부산.jpg",
        "휴가_제주.jpg",
    ]
    assert len(search(files, categories=["Images", "Documents"])) == 5


def test_수정_날짜로_거른다(tmp_path):
    old = tmp_path / "작년.txt"
    new = tmp_path / "오늘.txt"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    long_ago = (datetime.now() - timedelta(days=400)).timestamp()
    os.utime(old, (long_ago, long_ago))

    files, _ = scan_tree(tmp_path)
    recent = search(files, modified_after=datetime.now() - timedelta(days=7))
    assert names(recent) == ["오늘.txt"]


def test_크기로_거른다(tree):
    files, _ = scan_tree(tree)
    big = search(files, min_size_bytes=1000)
    assert names(big) == ["보고서_2024.pdf", "휴가_부산.jpg"]


def test_조건을_겹쳐_쓴다(tree):
    files, _ = scan_tree(tree)
    result = search(files, query="휴가", categories=["Images"], min_size_bytes=1000)
    assert names(result) == ["휴가_부산.jpg"]


def test_거르기는_디스크를_읽지_않는다(tree):
    """글자를 칠 때마다 디스크를 다시 읽으면 느려서 쓸 수 없다."""
    files, _ = scan_tree(tree)
    for path in tree.rglob("*"):
        if path.is_file():
            path.unlink()  # 원본을 다 지워도 결과는 같아야 한다

    assert names(search(files, query="휴가")) == ["휴가_부산.jpg", "휴가_제주.jpg"]


def test_검색용_문자열을_미리_만들어_둔다(tree):
    """글자를 칠 때마다 경로를 다시 계산하면 수만 개에서 느려진다 (실측 1.5초)."""
    files, _ = scan_tree(tree)
    by_name = {f.name: f for f in files}
    assert by_name["logo.png"].search_key == "logo.png"
    assert by_name["휴가_부산.jpg"].search_key == os.path.join("사진", "2023", "휴가_부산.jpg").lower()


def test_결과_순서가_훑은_순서를_지킨다(tree):
    """거르기는 순서를 바꾸지 않는다. 정렬은 화면이 한다."""
    files, _ = scan_tree(tree)
    result = search(files)
    assert [f.name for f in result] == [f.name for f in files]


def test_찾기_코어에_PySide6와_이동_코드가_없다():
    """찾기는 읽기만 한다. import 구문으로 못 박는다."""
    import re
    from pathlib import Path

    source = (Path(__file__).resolve().parent.parent / "fileflow" / "finder.py").read_text(
        encoding="utf-8"
    )
    forbidden = re.compile(r"^\s*(from|import)\s+(PySide6|shutil)|fileflow\.mover", re.MULTILINE)
    assert not forbidden.search(source)
    for pattern in ("unlink(", "rmtree", ".rename(", ".write_"):
        assert pattern not in source, f"찾기 코어가 디스크를 바꾼다: {pattern}"
