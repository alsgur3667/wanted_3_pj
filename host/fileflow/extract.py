"""파일에서 글자를 뽑는다: PDF(PyMuPDF) · 오피스(docx · pptx · xlsx) · 텍스트 · 이미지(OCR).

결과는 위치(쪽 · 슬라이드)별 조각이다. 검색 결과에서 «3쪽»처럼 어디에 있는지 보여 주려고 나눈다.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from defusedxml import ElementTree  # 오피스 파일 안 XML: 외부 엔티티 · 폭탄 XML을 막는 파서

from fileflow.ocr import OCRReader, OCRUnavailable

IMAGE = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}
OFFICE = {".docx", ".pptx", ".xlsx"}
TEXT = {".txt", ".md", ".csv", ".log", ".json"}
SCAN_OCR_PAGES = 10  # 스캔 PDF는 앞 10쪽까지만 OCR한다(시간 제한)
SCAN_MIN_CHARS = 20  # 이보다 글자가 적은 쪽은 스캔 쪽으로 본다
TEXT_MAX_CHARS = 2_000_000


class ExtractError(Exception):
    """파일을 열 수 없다(깨짐 · 암호 · 형식 다름)."""


@dataclass(frozen=True)
class Chunk:
    loc: str  # «3쪽», «슬라이드 2», «시트» 또는 «»
    text: str


def kind_of(path: Path) -> str | None:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext in OFFICE:
        return "office"
    if ext in IMAGE:
        return "image"
    if ext in TEXT:
        return "text"
    return None


def extract(path: Path, ocr: OCRReader | None = None) -> list[Chunk]:
    kind = kind_of(path)
    if kind == "pdf":
        chunks = _pdf(path, ocr)
    elif kind == "office":
        chunks = _office(path)
    elif kind == "image":
        if ocr is None:
            raise OCRUnavailable("OCR(PaddleOCR)이 설치되지 않아 이미지를 읽을 수 없다")
        chunks = [Chunk("", ocr.read(path.read_bytes()))]
    elif kind == "text":
        chunks = [Chunk("", _read_text(path))]
    else:
        raise ExtractError(f"글자를 뽑지 않는 형식이다: {path.suffix}")
    return [Chunk(c.loc, c.text.strip()) for c in chunks if c.text.strip()]


def _pdf(path: Path, ocr: OCRReader | None) -> list[Chunk]:
    import pymupdf as fitz

    try:
        doc = fitz.open(path)
    except Exception as e:
        raise ExtractError(f"PDF를 열 수 없다: {e}") from e
    with doc:
        if doc.needs_pass:
            raise ExtractError("암호가 걸린 PDF다")
        chunks = []
        for i, page in enumerate(doc):
            text = page.get_text()
            if len(text.strip()) < SCAN_MIN_CHARS and ocr is not None and i < SCAN_OCR_PAGES:
                png = page.get_pixmap(dpi=150).tobytes("png")
                text = ocr.read(png) or text
            chunks.append(Chunk(f"{i + 1}쪽", text))
        return chunks


def _office(path: Path) -> list[Chunk]:
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            ext = path.suffix.lower()
            if ext == ".docx":
                return [Chunk("", _xml_text(z.read("word/document.xml"), "t", joiner=""))]
            if ext == ".pptx":
                slides = sorted((_slide_no(n), n) for n in names if _slide_no(n))
                return [Chunk(f"슬라이드 {no}", _xml_text(z.read(name), "t", joiner=" ")) for no, name in slides]
            shared = _xml_text(z.read("xl/sharedStrings.xml"), "t", joiner="\n") if "xl/sharedStrings.xml" in names else ""
            return [Chunk("시트", shared)]
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise ExtractError(f"오피스 파일을 열 수 없다: {e}") from e


def _slide_no(name: str) -> int:
    match = re.fullmatch(r"ppt/slides/slide(\d+)\.xml", name)
    return int(match.group(1)) if match else 0


def _xml_text(data: bytes, tag: str, joiner: str) -> str:
    """네임스페이스와 상관없이 `tag` 요소의 글자를 모은다. docx는 문단마다 줄을 바꾼다."""
    root = ElementTree.fromstring(data)
    if joiner == "":  # docx: 문단(p) 안의 조각(t)은 붙이고, 문단끼리는 줄바꿈
        paragraphs = []
        for p in root.iter():
            if p.tag.endswith("}p"):
                paragraphs.append("".join(t.text or "" for t in p.iter() if t.tag.endswith("}" + tag)))
        return "\n".join(paragraphs)
    return joiner.join(t.text or "" for t in root.iter() if t.tag.endswith("}" + tag) or t.tag == tag)


def _read_text(path: Path) -> str:
    data = path.read_bytes()[: TEXT_MAX_CHARS * 2]
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return data.decode(encoding)[:TEXT_MAX_CHARS]
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")[:TEXT_MAX_CHARS]
