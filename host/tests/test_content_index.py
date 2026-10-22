"""파일 내용 색인(SQLite FTS5): 훑기 · 바뀐 것만 다시 읽기 · 검색."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from fileflow.content_index import ContentIndex
from fileflow.extract import Chunk, ExtractError
from fileflow.ocr import OCRUnavailable


class FakeExtractor:
    """파일 이름별로 정한 글자를 돌려준다. 몇 번 읽었는지 센다."""

    def __init__(self):
        self.calls: list[str] = []

    def __call__(self, path: Path, ocr=None):
        self.calls.append(path.name)
        if path.name.startswith("깨짐"):
            raise ExtractError("열 수 없다")
        if path.suffix == ".png" and ocr is None:
            raise OCRUnavailable("OCR이 설치되지 않았다")
        return [Chunk("1쪽", path.read_text(encoding="utf-8"))]


@pytest.fixture
def folder(tmp_path) -> Path:
    base = tmp_path / "자료"
    base.mkdir()
    (base / "견적서.pdf").write_text("납품 기한은 11월 2일, 합계 120만 원", encoding="utf-8")
    (base / "회의.docx").write_text("결정: 금요일 배포. 담당 현우", encoding="utf-8")
    (base / "메모.txt").write_text("장보기 목록", encoding="utf-8")
    (base / "노래.mp3").write_text("x", encoding="utf-8")  # 색인 대상 아님
    return base


@pytest.fixture
def index(tmp_path) -> tuple[ContentIndex, FakeExtractor]:
    ex = FakeExtractor()
    return ContentIndex(tmp_path / "content.db", extractor=ex), ex


def test_처음_훑으면_모두_새_파일이다(index, folder):
    idx, _ = index
    plan = idx.scan(folder)
    assert plan.counts == {"pdf": 1, "office": 1, "text": 1}
    assert len(plan.new) == 3 and plan.changed == [] and plan.removed == []
    assert plan.estimate_seconds > 0


def test_색인한_뒤_내용으로_찾는다(index, folder):
    idx, _ = index
    report = idx.build(idx.scan(folder))
    assert report.indexed == 3 and report.skipped == []
    hits = idx.search("납품 기한", [folder])
    assert [h.path.name for h in hits] == ["견적서.pdf"]
    assert hits[0].loc == "1쪽" and "납품 기한" in hits[0].snippet


def test_두_글자_한국어도_찾는다(index, folder):
    idx, _ = index
    idx.build(idx.scan(folder))
    assert [h.path.name for h in idx.search("배포", [folder])] == ["회의.docx"]


def test_여러_단어는_모두_들어간_조각만(index, folder):
    idx, _ = index
    idx.build(idx.scan(folder))
    assert [h.path.name for h in idx.search("금요일 현우", [folder])] == ["회의.docx"]
    assert idx.search("금요일 견적", [folder]) == []


def test_퍼센트_같은_특수문자를_그대로_찾는다(index, folder):
    idx, _ = index
    (folder / "할인.txt").write_text("이번 주 10% 할인", encoding="utf-8")
    idx.build(idx.scan(folder))
    assert [h.path.name for h in idx.search("10%", [folder])] == ["할인.txt"]
    assert idx.search("_", [folder]) == []


def test_바뀐_파일만_다시_읽는다(index, folder):
    idx, ex = index
    idx.build(idx.scan(folder))
    ex.calls.clear()
    memo = folder / "메모.txt"
    memo.write_text("장보기 목록과 요청 사항", encoding="utf-8")
    os.utime(memo, (memo.stat().st_atime, memo.stat().st_mtime + 10))
    plan = idx.scan(folder)
    assert [p.name for p in plan.changed] == ["메모.txt"] and plan.new == []
    idx.build(plan)
    assert ex.calls == ["메모.txt"]
    assert [h.path.name for h in idx.search("요청 사항", [folder])] == ["메모.txt"]


def test_지워진_파일은_색인에서_뺀다(index, folder):
    idx, _ = index
    idx.build(idx.scan(folder))
    (folder / "견적서.pdf").unlink()
    plan = idx.scan(folder)
    assert [p.name for p in plan.removed] == ["견적서.pdf"]
    report = idx.build(plan)
    assert report.removed == 1
    assert idx.search("납품", [folder]) == []


def test_실패한_파일은_건너뛰고_이유를_남긴다(index, folder):
    idx, _ = index
    (folder / "깨짐.pdf").write_text("x", encoding="utf-8")
    (folder / "캡처.png").write_text("로그인", encoding="utf-8")
    report = idx.build(idx.scan(folder))
    reasons = {p.name: r for p, r in report.skipped}
    assert "열 수 없다" in reasons["깨짐.pdf"] and "OCR" in reasons["캡처.png"]
    assert report.indexed == 3


def test_한_번에_최대_개수만_색인한다(index, folder):
    idx, _ = index
    report = idx.build(idx.scan(folder), limit=2)
    assert report.indexed == 2 and report.remaining == 1
    assert len(idx.scan(folder).new) == 1  # 남은 것은 다음에


def test_너무_큰_파일은_건너뛴다(index, folder):
    idx, _ = index
    report = idx.build(idx.scan(folder), max_bytes=10)
    assert report.indexed == 0 and all("크다" in r for _, r in report.skipped)


def test_검색은_준_폴더_안에서만(index, folder, tmp_path):
    idx, _ = index
    other = tmp_path / "다른"
    other.mkdir()
    (other / "견적서.txt").write_text("납품 기한 다른 폴더", encoding="utf-8")
    idx.build(idx.scan(folder))
    idx.build(idx.scan(other))
    assert {h.path.parent.name for h in idx.search("납품", [folder])} == {"자료"}


def test_현황(index, folder):
    idx, _ = index
    idx.build(idx.scan(folder))
    status = idx.status([folder])
    assert status["files"] == 3 and status["by_kind"] == {"pdf": 1, "office": 1, "text": 1}
