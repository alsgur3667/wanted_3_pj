"""Alt 공유 노트의 AI 요약을 회의록 파일로 옮긴다(docs/meetings/).

    uv run --no-project --with playwright --with markdownify --with beautifulsoup4 \\
        python scripts/alt_minutes.py <Alt 노트 링크> [<링크> ...] [--dry-run] [--force]

하는 일
1. 링크를 Edge(없으면 Chromium)로 화면 없이 열어 요약 영역(.slate-editor)을 받는다. Alt 공유 페이지는
   JavaScript로 내용을 그려서 일반 웹 요청으로는 본문이 비어 있다.
2. 노트 제목(«2026.10.21-15시_피드백»)에서 날짜 · 시각 · 종류를 읽는다.
3. 요약 HTML을 Markdown으로 바꾼다. 문장은 바꾸지 않고 형식만 정리한다(표 칸 한 줄, 목록 사이 빈 줄 삭제).
4. docs/meetings/<날짜>/<시각>-<종류>.md 를 쓰고 docs/meetings/README.md 목록에 한 줄을 더한다.
   같은 파일이 이미 있거나 원문 대조가 어긋나면 쓰지 않는다(--force 로만 씀).
5. 표시(굵게 · 번호 · 코드)를 걷어낸 글자가 Alt 원문과 같은지 대조해 결과를 출력한다.

녹음 · 전사는 저장소에 넣지 않고 Alt 링크로만 잇는다. 화자는 Alt 표기(화자 00 등)를 그대로 둔다.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEETINGS = ROOT / "docs" / "meetings"
KIND_LABELS = {"팀회의": "팀 회의", "피드백": "강사 피드백"}   # 제목의 종류 → 표에 쓸 이름
_TITLE = re.compile(r"(\d{4})\.(\d{1,2})\.(\d{1,2})-(\d{1,2})시(?:(\d{1,2})분)?_([^_|\s]+)")
_NOTE_URL = re.compile(r"^https://(?:www\.)?altalt\.io/(?:[a-z]{2}/)?note/([0-9a-f-]{36})/?$")
_ITEM = re.compile(r"^\s*(- |\d+\. )")


class MinutesError(Exception):
    """사용자에게 그대로 보여 줄 오류."""


@dataclass(frozen=True)
class Meta:
    date: str        # 2026-10-21
    time: str        # 15:00
    kind_file: str   # 파일 이름에 쓰는 종류(제목 그대로): 피드백
    kind_label: str  # 표에 쓰는 종류: 강사 피드백

    @property
    def relpath(self) -> str:
        return f"{self.date}/{self.time.replace(':', '')}-{self.kind_file}.md"


def parse_title(title: str) -> Meta:
    """Alt 노트 제목 «YYYY.MM.DD-HH시[MM분]_종류[_…]»에서 날짜 · 시각 · 종류를 읽는다."""
    m = _TITLE.search(title or "")
    if not m:
        raise MinutesError(f"노트 제목에서 날짜 · 시각 · 종류를 읽지 못했다: {title!r} (예: 2026.10.21-15시_피드백)")
    y, mo, d, h, mi, kind = m.groups()
    return Meta(f"{y}-{int(mo):02d}-{int(d):02d}", f"{int(h):02d}:{int(mi or 0):02d}", kind, KIND_LABELS.get(kind, kind))


def note_id(url: str) -> str:
    """Alt 노트 공유 링크인지 확인하고 노트 id 를 돌려준다."""
    m = _NOTE_URL.match(url.strip())
    if not m:
        raise MinutesError(f"Alt 노트 공유 링크가 아니다: {url!r} (예: https://altalt.io/note/<id>)")
    return m.group(1)


def to_markdown(html: str) -> tuple[str, str]:
    """요약 HTML → (요약 제목, Markdown 본문). 문장은 그대로, 형식만 정리한다."""
    from bs4 import BeautifulSoup
    from markdownify import markdownify

    soup = BeautifulSoup(html, "html.parser")
    for cell in soup.find_all(["td", "th"]):           # 표 칸 안의 여러 줄을 한 줄로(표가 깨지지 않게)
        cell.string = " ".join(cell.get_text(" ", strip=True).split())
    md = markdownify(str(soup), heading_style="ATX", bullets="-", strong_em_symbol="*")
    lines, out = re.sub(r"\n{3,}", "\n\n", md).strip().splitlines(), []
    for i, line in enumerate(lines):                    # 목록 항목 사이의 빈 줄만 지운다
        if not line.strip() and out and _ITEM.match(out[-1]) and i + 1 < len(lines) and _ITEM.match(lines[i + 1]):
            continue
        out.append(line)
    title = out[0].lstrip("# ").strip() if out and out[0].startswith("# ") else ""
    body = "\n".join(out[1:] if title else out).strip() + "\n"
    if not title and out and out[0].startswith("## "):   # 10/29 부터 Alt 요약이 h2 로 시작한다 — 제목만 읽고 본문은 그대로
        title = out[0][3:].strip()
    return title, body


def compare_text(title: str, body: str) -> str:
    """원문과 대조할 글. h2 제목은 본문에 이미 있으므로 한 번만 넣는다."""
    return body if body.startswith(f"## {title}\n") else title + "\n" + body


def _plain(text: str) -> str:
    text = re.sub(r"^(\s*(?:#+\s*)?)\d+\. ", r"\1", text, flags=re.M)   # 목록 · 제목 앞 번호(원문 글자에는 없을 수 있음)
    return re.sub(r"[\s|#*\\:\->`]", "", text)


def same_text(source: str, markdown: str) -> bool:
    """표시(굵게 · 번호 · 코드 · 표 · 제목 기호)와 공백을 걷어낸 글자가 원문과 같은가."""
    return _plain(source) == _plain(markdown)


def render_minutes(meta: Meta, title: str, body: str, url: str, alt_title: str) -> str:
    """회의록 파일 내용: 머리 표 + 요약 본문."""
    head = (
        f"# 회의록 — {meta.date} {meta.time} {meta.kind_label}: {title}\n\n"
        f"| 항목 | 내용 |\n|---|---|\n"
        f"| 일시 | {meta.date} {meta.time} |\n| 종류 | {meta.kind_label} |\n"
        f"| 녹음 · 전사 | [Alt 노트 «{alt_title}»]({url}) |\n"
        f"| 출처 | Alt AI 요약을 문장 그대로 옮겼다(형식만 Markdown 으로 정리). 사람이 검토하기 전이다 |\n"
        f"| 화자 | Alt 표기(화자 00 · 01 · 02)를 그대로 둔다. 이름 대응은 확정하지 않았다 |\n\n"
    )
    return head + body


def upsert_row(readme: str, meta: Meta, title: str, url: str, alt_title: str) -> str:
    """README 회의 표에 한 줄을 시각 순서로 넣는다. 같은 회의록 파일 줄이 있으면 그대로 둔다."""
    if f"]({meta.relpath})" in readme:
        return readme
    row = f"| {meta.date} {meta.time} | {meta.kind_label} | {title} | [{meta.relpath}]({meta.relpath}) | [Alt «{alt_title}»]({url}) |"
    lines = readme.splitlines()
    rows = [i for i, l in enumerate(lines) if re.match(r"^\| \d{4}-\d{2}-\d{2} \d{2}:\d{2} \|", l)]
    if not rows:
        raise MinutesError("docs/meetings/README.md 에서 회의 표를 찾지 못했다")
    at = next((i for i in rows if lines[i][2:18] > row[2:18]), rows[-1] + 1)
    lines.insert(at, row)
    return "\n".join(lines) + ("\n" if readme.endswith("\n") else "")


def fetch(url: str) -> tuple[str, str, str]:
    """링크를 화면 없는 브라우저로 열어 (노트 제목, 요약 HTML, 요약 글자)를 받는다."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="msedge", headless=True)
        except Exception:
            browser = p.chromium.launch(headless=True)   # Edge 가 없으면 `playwright install chromium` 필요
        page = browser.new_page(locale="ko-KR")
        page.goto(url, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2500)
        heading = page.locator("h1").first.inner_text().strip() if page.locator("h1").count() else page.title()
        editor = page.locator(".slate-editor").first
        if editor.count() == 0:
            browser.close()
            raise MinutesError(f"요약 영역을 찾지 못했다(Alt 페이지 구조가 바뀌었을 수 있다): {url}")
        html, text = editor.evaluate("e => e.outerHTML"), editor.inner_text()
        browser.close()
    return heading, html, text


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Alt 노트 요약을 docs/meetings/ 회의록으로 옮긴다")
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 보여 준다")
    ap.add_argument("--force", action="store_true", help="같은 회의록 파일이 있거나 원문 대조가 어긋나도 쓴다")
    a = ap.parse_args(argv)
    failed = False
    for url in a.urls:
        try:
            note_id(url)
            alt_title, html, text = fetch(url)
            meta = parse_title(alt_title)
            title, body = to_markdown(html)
            ok = same_text(text, compare_text(title, body))
            path = MEETINGS / meta.relpath
            status = "원문과 일치" if ok else "원문과 다름 — 직접 확인 필요"
            if path.exists() and not a.force:
                print(f"건너뜀(이미 있음): {meta.relpath} · {status}")
                continue
            if not ok and not a.force:                    # 원문과 다르면 쓰지 않는다(확인 뒤 --force)
                print(f"쓰지 않음: {meta.relpath} · {title} · {status}")
                failed = True
                continue
            if not a.dry_run:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(render_minutes(meta, title, body, url, alt_title), encoding="utf-8", newline="\n")
                readme = MEETINGS / "README.md"
                readme.write_text(upsert_row(readme.read_text(encoding="utf-8"), meta, title, url, alt_title),
                                  encoding="utf-8", newline="\n")
            print(f"{'[dry-run] ' if a.dry_run else ''}{meta.relpath} · {meta.kind_label} · {title} · {status}")
            failed |= not ok
        except MinutesError as e:
            print(f"오류: {e}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
