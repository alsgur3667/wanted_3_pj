"""파일 내용 글자 뽑기: PDF · 오피스 · 텍스트 · 이미지(OCR)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

fitz = pytest.importorskip("pymupdf")

from fileflow.extract import ExtractError, extract, kind_of  # noqa: E402
from fileflow.ocr import OCRUnavailable  # noqa: E402


class FakeOCR:
    def __init__(self, text="캡처 속 글자"):
        self.text, self.calls = text, 0

    def read(self, image: bytes) -> str:
        self.calls += 1
        assert image[:4] == b"\x89PNG"  # PNG로 넘긴다
        return self.text


def make_pdf(path: Path, pages: list[str]) -> Path:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text, fontname="korea")  # 한글 내장 글꼴
    doc.save(path)
    return path


def make_zip(path: Path, files: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for name, body in files.items():
            z.writestr(name, body)
    return path


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


@pytest.mark.parametrize(
    "name, kind",
    [("a.PDF", "pdf"), ("b.docx", "office"), ("c.xlsx", "office"), ("d.pptx", "office"), ("e.png", "image"),
     ("f.JPG", "image"), ("g.txt", "text"), ("h.md", "text"), ("i.csv", "text"), ("j.hwp", None), ("k.mp3", None)],
)
def test_종류_판별(name, kind):
    assert kind_of(Path(name)) == kind


def test_PDF는_쪽마다_글자를_뽑는다(tmp_path):
    pdf = make_pdf(tmp_path / "견적.pdf", ["납품 기한은 11월 2일", "합계 1,200,000원"])
    chunks = extract(pdf)
    assert [c.loc for c in chunks] == ["1쪽", "2쪽"]
    assert "납품 기한" in chunks[0].text and "1,200,000" in chunks[1].text


def test_글자_없는_PDF_쪽은_OCR한다_앞_10쪽까지(tmp_path):
    pdf = make_pdf(tmp_path / "스캔.pdf", [""] * 12)
    ocr = FakeOCR("스캔한 계약서")
    chunks = extract(pdf, ocr=ocr)
    assert ocr.calls == 10
    assert chunks[0].loc == "1쪽" and chunks[0].text == "스캔한 계약서"


def test_OCR이_없으면_스캔_쪽은_건너뛴다(tmp_path):
    pdf = make_pdf(tmp_path / "섞임.pdf", ["글자 있는 쪽", ""])
    assert [c.loc for c in extract(pdf, ocr=None)] == ["1쪽"]


def test_docx(tmp_path):
    body = f'<w:document {W}><w:body><w:p><w:r><w:t>회의 결정:</w:t></w:r><w:r><w:t> 금요일 배포</w:t></w:r></w:p></w:body></w:document>'
    docx = make_zip(tmp_path / "회의.docx", {"word/document.xml": body})
    [chunk] = extract(docx)
    assert chunk.text == "회의 결정: 금요일 배포"


def test_pptx는_슬라이드마다(tmp_path):
    slide = lambda t: f'<p:sld xmlns:p="x" {A}><a:t>{t}</a:t></p:sld>'  # noqa: E731
    pptx = make_zip(tmp_path / "발표.pptx", {"ppt/slides/slide2.xml": slide("둘째"), "ppt/slides/slide1.xml": slide("첫째")})
    assert [(c.loc, c.text) for c in extract(pptx)] == [("슬라이드 1", "첫째"), ("슬라이드 2", "둘째")]


def test_xlsx는_공유_문자열을_읽는다(tmp_path):
    shared = f"<sst {S}><si><t>품목</t></si><si><t>노트북 거치대</t></si></sst>"
    xlsx = make_zip(tmp_path / "주문.xlsx", {"xl/sharedStrings.xml": shared})
    [chunk] = extract(xlsx)
    assert "노트북 거치대" in chunk.text


def test_텍스트는_UTF8과_CP949를_읽는다(tmp_path):
    (tmp_path / "a.txt").write_text("요청 목록", encoding="utf-8")
    (tmp_path / "b.txt").write_bytes("예전 메모".encode("cp949"))
    assert extract(tmp_path / "a.txt")[0].text == "요청 목록"
    assert extract(tmp_path / "b.txt")[0].text == "예전 메모"


def test_이미지는_OCR로_읽고_OCR이_없으면_알린다(tmp_path):
    png = tmp_path / "캡처.png"
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 4, 4), False)
    pix.save(png)
    assert extract(png, ocr=FakeOCR("로그인 버튼"))[0].text == "로그인 버튼"
    with pytest.raises(OCRUnavailable):
        extract(png, ocr=None)


def test_깨진_파일은_ExtractError(tmp_path):
    (tmp_path / "깨짐.pdf").write_bytes(b"not a pdf")
    (tmp_path / "깨짐.docx").write_bytes(b"not a zip")
    for name in ["깨짐.pdf", "깨짐.docx"]:
        with pytest.raises(ExtractError):
            extract(tmp_path / name)


def test_빈_글자는_조각을_만들지_않는다(tmp_path):
    (tmp_path / "빈.txt").write_text("   \n", encoding="utf-8")
    assert extract(tmp_path / "빈.txt") == []
