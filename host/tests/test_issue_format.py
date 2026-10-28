"""이슈 본문 형식 — LLM 은 칸만 채우고 본문 모양은 코드가 정한다(10/28, 10/27 지시문 녹화: 본문 형식이 정해져 있지 않았다)."""

from __future__ import annotations

import pytest

from agent_host.issue_format import DEFAULT_FORMATS, field_names, kind_of, merged_formats, render


def test_기본_버그_형식은_칸을_채우고_빈_칸은_확인_필요():
    body = render(DEFAULT_FORMATS["bug"], {"현상": "결제 버튼이 안 눌린다", "화면": "결제"}, requester="지수")
    assert "## 현상\n결제 버튼이 안 눌린다" in body
    assert "- 화면: 결제" in body and "## 재현 방법\n확인 필요" in body
    assert "- 요청한 사람: 지수" in body and "- 담당: 확인 필요" in body


def test_형식에_없는_칸은_버리지_않고_그_밖에로():
    body = render(DEFAULT_FORMATS["feature"], {"하고 싶은 일": "엑셀로 내려받기", "연락처": "내선 12"}, requester="지수")
    assert body.rstrip().endswith("## 그 밖에\n- 연락처: 내선 12")


def test_요청한_사람은_모델이_준_값보다_코드가_정한_값():
    body = render(DEFAULT_FORMATS["bug"], {"요청한 사람": "현우"}, requester="지수")
    assert "- 요청한 사람: 지수" in body and "현우" not in body


def test_팀_형식의_칸_이름을_순서대로_읽는다():
    assert field_names("### 문제\n{현상}\n- 우선순위: {우선순위}\n{현상}") == ["현상", "우선순위"]
    assert field_names(DEFAULT_FORMATS["bug"])[:2] == ["현상", "화면"]


def test_팀_형식에도_빈_칸은_확인_필요():
    assert render("문제: {현상}\n우선순위: {우선순위}", {"현상": "느림"}, requester="지수") == "문제: 느림\n우선순위: 확인 필요"


def test_종류는_한국어로_와도_받는다():
    assert kind_of("버그") == "bug" and kind_of("기능") == "feature" and kind_of("design") == "design"
    with pytest.raises(ValueError, match="bug · feature · design"):
        kind_of("질문")


def test_앱_설정이_저장소_파일보다_먼저_그_다음이_기본값():
    formats = merged_formats(project={"bug": "앱 버그 {현상}"}, repo={"bug": "저장소 버그", "design": "저장소 디자인 {화면}"})
    assert formats["bug"] == "앱 버그 {현상}" and formats["design"] == "저장소 디자인 {화면}"
    assert formats["feature"] == DEFAULT_FORMATS["feature"]


def test_빈_형식은_무시하고_기본값을_쓴다():
    assert merged_formats(project={"bug": "  "}, repo=None)["bug"] == DEFAULT_FORMATS["bug"]


def test_팀_형식이면_칸_이름을_한_줄로_알려_준다():
    from agent_host.issue_format import custom_fields_line
    assert custom_fields_line(merged_formats(None, None)) == ""
    line = custom_fields_line(merged_formats({"bug": "{현상}\n{우선순위}\n{요청한 사람}"}, None))
    assert line.endswith("버그(bug) — 현상, 우선순위") and "기능" not in line
