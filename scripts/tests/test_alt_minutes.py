"""scripts/alt_minutes.py 시험 — 네트워크 · 브라우저 없이 변환 · 파일 이름 · 목록 갱신 · 대조만 검사한다."""

import pytest

import alt_minutes as am


# ---------- Alt 노트 제목 읽기 ----------

def test_parse_title_reads_date_time_kind():
    m = am.parse_title("2026.10.21-15시_피드백")
    assert (m.date, m.time, m.kind_file, m.kind_label) == ("2026-10-21", "15:00", "피드백", "강사 피드백")


def test_parse_title_handles_minutes_suffix_and_page_suffix():
    m = am.parse_title("2026.10.6-9시30분_팀회의 | Alt")
    assert (m.date, m.time, m.kind_file, m.kind_label) == ("2026-10-06", "09:30", "팀회의", "팀 회의")


def test_parse_title_keeps_first_kind_token_only():
    # «…_피드백_Alt_녹음본» 처럼 뒤에 붙은 말은 파일 이름에 넣지 않는다
    assert am.parse_title("2026.10.20-15시_피드백_Alt_녹음본").kind_file == "피드백"


def test_parse_title_unknown_kind_is_kept_as_is():
    assert am.parse_title("2026.10.22-10시_리뷰").kind_label == "리뷰"


@pytest.mark.parametrize("bad", ["팀회의", "2026-10-21 15시 피드백", "2026.10.21_피드백", ""])
def test_parse_title_rejects_unknown_format(bad):
    with pytest.raises(am.MinutesError):
        am.parse_title(bad)


def test_relative_path_uses_date_folder_and_time_kind():
    assert am.parse_title("2026.10.21-15시_피드백").relpath == "2026-10-21/1500-피드백.md"


# ---------- 요약 HTML → Markdown ----------

HTML = """<div class="slate-editor">
<h1>제목 한 줄</h1>
<h2>개요</h2>
<ul><li><p><strong>목적:</strong> 기획을 정리한다.</p></li><li><p>둘째 항목</p></li></ul>
<h2>실행 항목</h2>
<table><tr><td><p>담당</p></td><td><p>할 일</p></td></tr>
<tr><td><p>개발팀</p></td><td><p>한 줄 소개</p><p>정리</p></td></tr></table>
</div>"""


def test_to_markdown_splits_title_and_body():
    title, body = am.to_markdown(HTML)
    assert title == "제목 한 줄"
    assert body.startswith("## 개요")


def test_to_markdown_keeps_tables_as_tables_on_one_line_per_row():
    _, body = am.to_markdown(HTML)
    assert "| 담당 | 할 일 |" in body
    assert "| 개발팀 | 한 줄 소개 정리 |" in body


def test_to_markdown_removes_blank_lines_between_list_items():
    _, body = am.to_markdown(HTML)
    assert "- **목적:** 기획을 정리한다.\n- 둘째 항목" in body


# ---------- 원문 대조 ----------

def test_same_text_ignores_markup_and_list_numbers():
    src = "개요\n목적: 기획을 정리한다.\n첫째\n둘째 .py 파일"
    md = "## 개요\n\n- **목적:** 기획을 정리한다.\n1. 첫째\n2. 둘째 `.py` 파일\n"
    assert am.same_text(src, md)


def test_same_text_detects_missing_words():
    assert not am.same_text("목적: 기획을 정리한다. 결정은 보류", "- **목적:** 기획을 정리한다.")


# ---------- 회의록 파일 ----------

def test_render_minutes_has_header_table_and_body():
    meta = am.parse_title("2026.10.21-15시_피드백")
    text = am.render_minutes(meta, "제목 한 줄", "## 개요\n\n- 내용\n", "https://altalt.io/note/abc", "2026.10.21-15시_피드백")
    assert text.startswith("# 회의록 — 2026-10-21 15:00 강사 피드백: 제목 한 줄\n")
    assert "| 녹음 · 전사 | [Alt 노트 «2026.10.21-15시_피드백»](https://altalt.io/note/abc) |" in text
    assert "Alt AI 요약을 문장 그대로 옮겼다" in text and "화자 00" in text
    assert text.rstrip().endswith("- 내용")


# ---------- 목록(README) 갱신 ----------

README = """# 회의록

설명.

| 일시 | 종류 | 주제 | 회의록 | 녹음 · 전사 |
|---|---|---|---|---|
| 2026-10-16 14:00 | 팀 회의 | A | [2026-10-16/1400-팀회의.md](2026-10-16/1400-팀회의.md) | [Alt «x»](https://altalt.io/note/1) |
| 2026-10-20 15:00 | 강사 피드백 | B | [2026-10-20/1500-피드백.md](2026-10-20/1500-피드백.md) | [Alt «y»](https://altalt.io/note/2) |

끝 문장.
"""


def test_upsert_row_inserts_in_time_order_and_keeps_footer():
    meta = am.parse_title("2026.10.19-16시_피드백")
    out = am.upsert_row(README, meta, "C", "https://altalt.io/note/3", "2026.10.19-16시_피드백")
    rows = [l for l in out.splitlines() if l.startswith("| 2026")]
    assert [r.split(" | ")[0] for r in rows] == ["| 2026-10-16 14:00", "| 2026-10-19 16:00", "| 2026-10-20 15:00"]
    assert out.rstrip().endswith("끝 문장.")


def test_upsert_row_does_not_duplicate_existing_file():
    meta = am.parse_title("2026.10.20-15시_피드백")
    out = am.upsert_row(README, meta, "B", "https://altalt.io/note/2", "y")
    assert out == README


def test_url_check_accepts_only_alt_note_links():
    assert am.note_id("https://altalt.io/note/db71c805-e004-4528-bf56-6f80bb52f24c") == "db71c805-e004-4528-bf56-6f80bb52f24c"
    with pytest.raises(am.MinutesError):
        am.note_id("https://example.com/note/abc")


def test_same_text_ignores_numbers_after_heading_marks():
    # Alt 화면은 제목 번호를 그림으로만 그려서, 원문 글자에는 번호가 없다
    assert am.same_text("논의 사항\n해결하려는 문제", "## 논의 사항\n\n### 1. 해결하려는 문제\n")


# ---------- 실행: 원문과 다르면 쓰지 않는다 ----------

def _fake_run(monkeypatch, tmp_path, source_text):
    (tmp_path / "README.md").write_text(README, encoding="utf-8")
    monkeypatch.setattr(am, "MEETINGS", tmp_path)
    monkeypatch.setattr(am, "fetch", lambda url: ("2026.10.22-10시_팀회의", HTML, source_text))
    return am.main(["https://altalt.io/note/db71c805-e004-4528-bf56-6f80bb52f24c"])


def test_main_does_not_write_when_text_differs(monkeypatch, tmp_path):
    code = _fake_run(monkeypatch, tmp_path, "전혀 다른 글")
    assert code == 1
    assert not (tmp_path / "2026-10-22" / "1000-팀회의.md").exists()
    assert "2026-10-22" not in (tmp_path / "README.md").read_text(encoding="utf-8")


def test_main_writes_when_text_matches(monkeypatch, tmp_path):
    source = "제목 한 줄\n개요\n목적: 기획을 정리한다.\n둘째 항목\n실행 항목\n담당 할 일\n개발팀 한 줄 소개 정리"
    assert _fake_run(monkeypatch, tmp_path, source) == 0
    assert (tmp_path / "2026-10-22" / "1000-팀회의.md").exists()


def test_to_markdown_reads_title_from_h2_when_summary_has_no_h1():
    # 10/29 Alt 요약은 첫 제목이 h2 로 온다. 제목은 읽고, 본문의 «## 제목»은 남긴다(10/27 회의록과 같은 모양)
    title, body = am.to_markdown("<h2>시연 준비 회의</h2><h3>개요</h3><ul><li>요약</li></ul>")
    assert title == "시연 준비 회의"
    assert body.startswith("## 시연 준비 회의")


def test_compare_text_does_not_repeat_h2_title():
    title, body = am.to_markdown("<h2>시연 준비 회의</h2><p>요약</p>")
    assert am.compare_text(title, body).count("시연 준비 회의") == 1
    title, body = am.to_markdown(HTML)
    assert am.compare_text(title, body) == title + "\n" + body
