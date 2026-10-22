"""파일 정리기의 내용 검색 도구: index_files(승인) · search_content · index_status."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_host.spec import ToolContext, ToolError
from fileflow.content_index import ContentIndex
from fileflow.extract import Chunk
from tests.test_fileflow_agent import preview, run, spec


def fake_extract(path: Path, ocr=None):
    return [Chunk("1쪽", path.read_text(encoding="utf-8"))]


@pytest.fixture
def root(tmp_path) -> Path:
    base = tmp_path / "data" / "문서"
    base.mkdir(parents=True)
    (base / "견적서.pdf").write_text("납품 기한은 11월 2일", encoding="utf-8")
    (base / "회의록.docx").write_text("결정: 금요일 배포", encoding="utf-8")
    (base / "사진.jpg").write_text("x", encoding="utf-8")
    return tmp_path / "data"


@pytest.fixture
def ctx(root, tmp_path) -> ToolContext:
    index = ContentIndex(tmp_path / "content.db", extractor=fake_extract)
    return ToolContext(settings={"roots": [str(root)]}, state={"content": index})


def test_색인은_승인이_필요하고_검색은_필요없다():
    assert spec("index_files").requires_approval
    assert not spec("search_content").requires_approval and not spec("index_status").requires_approval


def test_색인_미리보기는_개수와_예상_시간을_보여주고_아무것도_색인하지_않는다(ctx, root):
    out = preview("index_files", ctx, folder=str(root))
    assert "3개" in out["summary"] and "새 파일 3" in out["summary"] and "예상" in out["summary"]
    kinds = {row[0]: row[1] for row in out["table"]["rows"]}
    assert kinds == {"PDF": "1", "오피스": "1", "이미지": "1"}
    assert run("search_content", ctx, query="납품")["table"] is None  # 아직 색인 전


def test_승인_뒤_색인하면_내용으로_찾는다(ctx, root):
    out = run("index_files", ctx, folder=str(root))
    assert "색인 3개" in out["summary"]
    found = run("search_content", ctx, query="납품 기한")
    assert [r[0] for r in found["table"]["rows"]] == ["견적서.pdf"]
    assert found["table"]["columns"] == ["파일", "위치", "일치 부분", "경로"]
    assert "납품 기한" in found["table"]["rows"][0][2]


def test_설정한_폴더_밖은_색인하지_않는다(ctx, tmp_path):
    outside = tmp_path / "밖"
    outside.mkdir()
    with pytest.raises(ToolError, match="설정한 폴더 밖"):
        preview("index_files", ctx, folder=str(outside))
    with pytest.raises(ToolError, match="설정한 폴더 밖"):
        run("index_files", ctx, folder=str(outside))


def test_색인_현황(ctx, root):
    run("index_files", ctx, folder=str(root))
    out = run("index_status", ctx)
    assert "3개" in out["summary"]


def test_찾을_게_없으면_색인을_권한다(ctx):
    out = run("search_content", ctx, query="없는 말")
    assert out["table"] is None and "index_files" in out["summary"]


def test_다시_색인할_게_없으면_미리보기에_알린다(ctx, root):
    run("index_files", ctx, folder=str(root))
    out = preview("index_files", ctx, folder=str(root))
    assert "그대로 3" in out["summary"] and "새로 읽을 파일이 없다" in out["summary"]
