"""docs/flow/portfolio/build/build_portfolio.py 시험 — content.yaml 을 페이지 데이터로 바꾸는 규칙. 모델 · 호스트 없이."""

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "docs" / "flow" / "portfolio" / "build"))
import build_portfolio as bp  # noqa: E402

CHOICE = {"type": "choice", "title": "t", "need": "a", "candidates": "b", "pick": "c", "why": "d", "result": "e",
          "evidence": "실험", "short": {"k": "LLM", "stat": "67 / 78", "label": "점수", "one": "한 줄"}}


def page_data(html: str) -> dict:
    return json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1))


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
    bp.check_choice(CHOICE)
    with pytest.raises(ValueError, match="근거"):
        bp.check_choice({**CHOICE, "evidence": "우수함"})


def test_고른_기록에는_한_줄_요약과_핵심_숫자가_있어야_한다():
    """시안 03 · 04 · 10 · 12 모두 «한 줄 요약 + 핵심 숫자»를 먼저 보여 준다(10/28 디자인 결정)."""
    with pytest.raises(ValueError, match="short"):
        bp.check_choice({k: v for k, v in CHOICE.items() if k != "short"})


def test_데이터의_글은_html_로_바뀌고_스크립트를_끊지_않는다():
    data = bp.page_data({"title": "t", "lead": "`x` </script>", "updated": "u", "see_also": {}, "kpis": [],
                         "sections": [{"id": "models", "title": "1", "blocks": [CHOICE]}]})
    assert data["lead"].startswith("<code>x</code>")
    assert "</script>" not in bp.data_json(data)


def test_실제_내용의_링크는_모두_저장소에_있다():
    content = bp.load(bp.CONTENT)
    assert bp.broken_links(content, ROOT) == []


def test_페이지에는_네_가지_보기_드롭다운과_모든_절과_다른_페이지_링크가_들어간다(tmp_path):
    content = bp.load(bp.CONTENT)
    html = bp.build(content, tmp_path / "p.html").read_text(encoding="utf-8")
    data = page_data(html)
    assert [s["title"] for s in data["sections"]] == [s["title"] for s in content["sections"]]
    hrefs = [s["href"] for s in data["see_also"]]
    assert "../service-explained/ai-service-explained.html" in hrefs and "../prompts/manager-prompts.html" in hrefs
    for view in ("matrix", "docs", "flow", "editorial"):
        assert f'<option value="{view}">' in html   # 오른쪽 위 드롭다운 하나로 고른다(10/28)


def test_페이지는_공통_토큰_파일을_쓴다(tmp_path):
    """docs/flow/shared/tokens.css 를 세 페이지가 함께 쓴다(DESIGN.md). 값은 한 곳에서만 고친다."""
    html = bp.build(bp.load(bp.CONTENT), tmp_path / "p.html").read_text(encoding="utf-8")
    tokens = (ROOT / "docs" / "flow" / "shared" / "tokens.css").read_text(encoding="utf-8")
    assert "/*TOKENS*/" not in html and tokens.strip() in html


def test_올려둔_portfolio_페이지는_지금_내용으로_다시_만든_것과_같다(tmp_path):
    """content.yaml · template 을 고치고 페이지를 다시 만들지 않으면 올려둔 페이지가 옛 내용을 보인다."""
    built = bp.build(bp.load(bp.CONTENT), tmp_path / "p.html").read_text(encoding="utf-8")
    committed = (bp.PAGE_DIR / "portfolio.html").read_text(encoding="utf-8")
    assert built.replace("\r\n", "\n") == committed.replace("\r\n", "\n"), \
        "python docs/flow/portfolio/build/build_portfolio.py 로 다시 만들어 주세요"
