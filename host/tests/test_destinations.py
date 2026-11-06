"""보낼 곳 후보 수집 테스트. 읽기만 하는 모듈이라 임시 폴더로 충분하다."""

from __future__ import annotations

import json
from pathlib import Path

from fileflow.destinations import KNOWN_LABELS, MAX_CHILDREN, gather, known_folders


def test_gather_excludes_root_and_other_drive(tmp_path: Path) -> None:
    docs = tmp_path / "문서"
    downloads = docs / "다운로드"
    (docs / "과제").mkdir(parents=True)
    downloads.mkdir()
    (downloads / "안쪽").mkdir()

    result = gather(downloads, {"문서": docs}, [Path("Z:/x")])

    assert [d.label for d in result] == ["문서"]
    assert result[0].children == ("과제",)


def test_gather_excludes_destination_inside_root(tmp_path: Path) -> None:
    downloads = tmp_path / "다운로드"
    inner = downloads / "안쪽"
    inner.mkdir(parents=True)
    other = tmp_path / "바탕화면"
    other.mkdir()

    result = gather(downloads, {"문서": inner, "바탕화면": other}, [])

    assert [d.label for d in result] == ["바탕화면"]


def test_gather_skips_missing_and_labels_extra_by_path(tmp_path: Path) -> None:
    root = tmp_path / "다운로드"
    root.mkdir()
    extra = tmp_path / "작업"
    extra.mkdir()

    result = gather(root, {"문서": tmp_path / "없음"}, [extra, tmp_path / "없음2"])

    assert [d.label for d in result] == [str(extra)]


def test_gather_children_two_levels(tmp_path: Path) -> None:
    docs = tmp_path / "문서"
    (docs / "과제" / "1학기" / "깊음").mkdir(parents=True)
    (docs / ".git").mkdir()
    (docs / "과제" / ".숨김").mkdir()
    root = tmp_path / "다운로드"
    root.mkdir()

    result = gather(root, {"문서": docs}, [])

    assert result[0].children == ("과제", "과제/1학기")


def test_gather_caps_children(tmp_path: Path) -> None:
    docs = tmp_path / "문서"
    for number in range(MAX_CHILDREN + 10):
        (docs / f"폴더{number:03d}").mkdir(parents=True)
    root = tmp_path / "다운로드"
    root.mkdir()

    result = gather(root, {"문서": docs}, [])

    assert len(result[0].children) == MAX_CHILDREN


def test_gather_keeps_order_known_then_extra(tmp_path: Path) -> None:
    root = tmp_path / "다운로드"
    root.mkdir()
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()

    result = gather(root, {"바탕화면": a}, [b])

    assert [d.path for d in result] == [a.resolve(), b.resolve()]


def test_known_folders_env_override(tmp_path: Path, monkeypatch) -> None:
    value = {"바탕화면": str(tmp_path / "d"), "문서": str(tmp_path / "m")}
    monkeypatch.setenv("FILEFLOW_KNOWN_FOLDERS", json.dumps(value, ensure_ascii=False))

    assert known_folders() == {k: Path(v) for k, v in value.items()}


def test_known_folders_default_has_all_labels(monkeypatch) -> None:
    monkeypatch.delenv("FILEFLOW_KNOWN_FOLDERS", raising=False)

    assert tuple(known_folders()) == KNOWN_LABELS
