"""docs/flow/portfolio/build/build_portfolio.py 시험 — content.yaml 을 페이지로 바꾸는 규칙. 모델 · 호스트 없이."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "docs" / "flow" / "portfolio" / "build"))
import build_portfolio as bp  # noqa: E402


def test_글은_이스케이프하고_코드_굵게_링크만_바꾼다():
    out = bp.inline("<b>는 그대로, `total()` 은 코드, **굵게**, [결과](docs/tests/x.md)")
    assert "&lt;b&gt;" in out and "<code>total()</code>" in out and "<strong>굵게</strong>" in out
    assert '<a href="../../tests/x.md">결과</a>' in out


def test_바깥_주소는_그대로_둔다():
    assert '<a href="https://github.com/alsgur3667/wanted_3_pj/pull/132">#132</a>' in bp.inline(
        "[#132](https://github.com/alsgur3667/wanted_3_pj/pull/132)")


def test_없는_파일을_가리키는_링크를_찾는다(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "있음.md").write_text("x", encoding="utf-8")
    content = {"sections": [{"blocks": [{"type": "text", "items": ["[가](docs/있음.md) [나](docs/없음.md)"]}]}]}
    assert bp.broken_links(content, tmp_path) == ["docs/없음.md"]


def test_근거_종류는_정한_낱말만_쓴다():
    bp.choice_html({"title": "t", "need": "a", "candidates": "b", "pick": "c", "why": "d", "result": "e", "evidence": "실험"})
    with pytest.raises(ValueError, match="근거"):
        bp.choice_html({"title": "t", "need": "a", "candidates": "b", "pick": "c", "why": "d", "result": "e", "evidence": "우수함"})


def test_실제_내용의_링크는_모두_저장소에_있다():
    content = bp.load(bp.CONTENT)
    assert bp.broken_links(content, ROOT) == []


def test_페이지에는_모든_절_제목과_다른_페이지_링크가_들어간다(tmp_path):
    content = bp.load(bp.CONTENT)
    html = bp.build(content, tmp_path / "p.html").read_text(encoding="utf-8")
    for section in content["sections"]:
        assert section["title"] in html
    assert "../service-explained/ai-service-explained.html" in html and "../prompts/manager-prompts.html" in html
