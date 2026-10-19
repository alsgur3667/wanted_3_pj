"""분류 규칙 테스트.

파일 시스템을 전혀 쓰지 않는다. 문자열만 넣고 결과를 본다.
"""

from __future__ import annotations

import pytest

from fileflow.categories import (
    CATEGORY_EXTENSIONS,
    CATEGORY_ORDER,
    OTHERS,
    classify,
    extension_of,
    known_extensions,
)


# --- 확장자 추출 -----------------------------------------------------------


@pytest.mark.parametrize(
    "name, expected",
    [
        ("photo.jpg", "jpg"),
        ("A.JPG", "jpg"),            # 윈도우는 대소문자를 구분하지 않는다
        ("Report.PDF", "pdf"),
        ("archive.tar.gz", "gz"),    # 마지막 것만 본다
        ("report.final.v2.docx", "docx"),
        ("두 단어.pdf", "pdf"),        # 공백과 한글
        ("emoji😀.png", "png"),
    ],
)
def test_확장자를_소문자로_뽑는다(name, expected):
    assert extension_of(name) == expected


@pytest.mark.parametrize("name", ["noext", ".gitignore", "trailing.", "...", ""])
def test_확장자가_없으면_빈_문자열(name):
    # .gitignore 는 "gitignore"가 확장자가 아니다. 점으로 시작하면 이름 전체다
    assert extension_of(name) == ""


def test_Path_객체도_받는다():
    from pathlib import Path

    assert extension_of(Path("C:/users/me/photo.PNG")) == "png"


# --- 분류 ------------------------------------------------------------------


@pytest.mark.parametrize(
    "name, expected",
    [
        ("sunset.jpg", "Images"),
        ("icon.svg", "Images"),
        ("report.pdf", "Documents"),
        ("메모.txt", "Documents"),
        ("보고서.hwp", "Documents"),     # 한글 문서
        ("movie.mp4", "Videos"),
        ("song.mp3", "Audio"),
        ("backup.zip", "Archives"),
        ("archive.tar.gz", "Archives"),
        ("program.exe", OTHERS),
        ("script.py", OTHERS),
        ("noext", OTHERS),
        (".gitignore", OTHERS),
    ],
)
def test_카테고리로_분류한다(name, expected):
    assert classify(name) == expected


def test_대소문자가_달라도_같은_카테고리():
    for name in ("photo.jpg", "photo.JPG", "photo.Jpg", "PHOTO.JPEG"):
        assert classify(name) == "Images", name


def test_모르는_확장자는_전부_Others():
    for name in ("a.xyz", "b.unknown", "c.012", "d.exe"):
        assert classify(name) == OTHERS, name


# --- 규칙 자체의 일관성 -----------------------------------------------------


def test_카테고리가_6개다():
    assert len(CATEGORY_ORDER) == 6
    assert set(CATEGORY_ORDER) == {
        "Images",
        "Documents",
        "Videos",
        "Audio",
        "Archives",
        OTHERS,
    }


def test_Others는_항상_마지막():
    # 미리보기 화면의 카드 순서가 여기에 의존한다
    assert CATEGORY_ORDER[-1] == OTHERS


def test_Others에는_확장자_목록이_없다():
    # Others는 "나머지 전부"라서 목록을 가지면 안 된다
    assert OTHERS not in CATEGORY_EXTENSIONS


def test_확장자가_두_카테고리에_겹치지_않는다():
    seen: dict[str, str] = {}
    for category, extensions in CATEGORY_EXTENSIONS.items():
        for extension in extensions:
            assert extension not in seen, (
                f"{extension!r}가 {seen.get(extension)}와 {category}에 중복"
            )
            seen[extension] = category


def test_확장자_표기가_정규화되어_있다():
    # 점이 붙거나 대문자가 섞이면 조회가 조용히 실패한다
    for category, extensions in CATEGORY_EXTENSIONS.items():
        for extension in extensions:
            assert not extension.startswith("."), f"{category}: {extension!r}에 점이 붙어 있다"
            assert extension == extension.lower(), f"{category}: {extension!r}가 소문자가 아니다"
            assert extension.strip() == extension, f"{category}: {extension!r}에 공백이 있다"
            assert extension, f"{category}: 빈 확장자"


def test_등록된_확장자는_전부_Others가_아니다():
    for extension in known_extensions():
        assert classify(f"file.{extension}") != OTHERS, extension


def test_중복_확장자가_있으면_import_시점에_막힌다():
    # 규칙을 코드로 강제한다. 문서에만 적으면 지켜지지 않는다
    import fileflow.categories as mod

    with pytest.raises(ValueError, match="양쪽에 있다"):
        original = mod.CATEGORY_EXTENSIONS
        try:
            mod.CATEGORY_EXTENSIONS = {
                "Images": frozenset({"jpg"}),
                "Documents": frozenset({"jpg"}),  # 일부러 중복
            }
            mod._build_index()
        finally:
            mod.CATEGORY_EXTENSIONS = original
