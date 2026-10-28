"""«왜 이렇게 만들었나» 페이지를 만든다 — docs/flow/portfolio/content.yaml → portfolio.html.

    python docs/flow/portfolio/build/build_portfolio.py

- 내용은 content.yaml 만 고친다. 페이지(HTML)는 손으로 고치지 않고 이 도구로 다시 만든다
- 글 안에서는 `코드` · **굵게** · [이름](저장소 경로 또는 https 주소) 세 가지만 쓴다. 나머지 기호는 글자 그대로 나온다
- 저장소 경로 링크가 가리키는 파일이 없으면 페이지를 만들지 않고 멈춘다(결과 파일 이름을 잘못 적는 일을 막는다)
- 모델 · 호스트 · 외부 서비스는 부르지 않는다
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PAGE_DIR = ROOT / "docs" / "flow" / "portfolio"
CONTENT = PAGE_DIR / "content.yaml"
TEMPLATE = Path(__file__).with_name("template.html")
EVIDENCE = {"실험": "같은 조건으로 재 봤다", "검토": "자료를 보고 골랐다(재 보지 않음)", "현황": "지금 코드가 하는 일"}

_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_CODE = re.compile(r"`([^`]+)`")
_BOLD = re.compile(r"\*\*([^*]+)\*\*")


def load(path: Path) -> dict:
    import yaml
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _href(target: str) -> str:
    if re.match(r"https?://", target):
        return target
    path, _, anchor = target.partition("#")
    rel = Path(os.path.relpath(ROOT / path, PAGE_DIR)).as_posix()
    return rel + (f"#{anchor}" if anchor else "")


def inline(text: str) -> str:
    """글 한 덩이를 HTML 로. 먼저 이스케이프하고 세 가지 표시만 바꾼다."""
    out = html.escape(str(text), quote=False)
    out = _LINK.sub(lambda m: f'<a href="{html.escape(_href(m.group(2)))}">{m.group(1)}</a>', out)
    out = _CODE.sub(r"<code>\1</code>", out)
    return _BOLD.sub(r"<strong>\1</strong>", out)


def _texts(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _texts(v)
    elif isinstance(node, list):
        for v in node:
            yield from _texts(v)


def broken_links(content: dict, root: Path = ROOT) -> list[str]:
    missing = []
    for text in _texts(content):
        for target in _LINK.findall(text):
            path = target[1].partition("#")[0]
            if not re.match(r"https?://", path) and not (root / path).exists() and path not in missing:
                missing.append(path)
    return missing


def choice_html(c: dict) -> str:
    """모델 하나를 고른 기록: 필요한 일 → 후보 → 고른 것 → 이유 → 실제 결과 → 근거 종류."""
    if c.get("evidence") not in EVIDENCE:
        raise ValueError(f"근거 종류는 {', '.join(EVIDENCE)} 중 하나다: {c.get('evidence')!r}")
    rows = [("필요한 일", c["need"]), ("후보", c["candidates"]), ("고른 것", c["pick"]),
            ("고른 이유", c["why"]), ("실제로 해 본 것", c["result"])]
    if c.get("limit"):
        rows.append(("한계 · 남은 것", c["limit"]))
    body = "".join(f"<dt>{k}</dt><dd>{inline(v)}</dd>" for k, v in rows)
    tag = f'<span class="ev ev-{c["evidence"]}" title="{EVIDENCE[c["evidence"]]}">{c["evidence"]}</span>'
    return f'<article class="choice"><h3>{inline(c["title"])} {tag}</h3><dl>{body}</dl></article>'


def _table(b: dict) -> str:
    head = "".join(f"<th>{inline(h)}</th>" for h in b["columns"])
    rows = "".join("<tr>" + "".join(f"<td>{inline(v)}</td>" for v in r) + "</tr>" for r in b["rows"])
    cap = f"<caption>{inline(b['caption'])}</caption>" if b.get("caption") else ""
    return f'<div class="scroll"><table>{cap}<thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>'


def block_html(b: dict) -> str:
    kind = b["type"]
    title = f"<h3>{inline(b['title'])}</h3>" if b.get("title") and kind != "choice" else ""
    if kind == "choice":
        return choice_html(b)
    if kind == "text":
        return title + "".join(f"<p>{inline(t)}</p>" for t in b["items"])
    if kind == "steps":
        return title + "<ol>" + "".join(f"<li>{inline(t)}</li>" for t in b["items"]) + "</ol>"
    if kind == "list":
        return title + "<ul>" + "".join(f"<li>{inline(t)}</li>" for t in b["items"]) + "</ul>"
    if kind == "table":
        return title + _table(b)
    if kind == "note":
        return f'<aside class="note">{title}' + "".join(f"<p>{inline(t)}</p>" for t in b["items"]) + "</aside>"
    raise ValueError(f"모르는 블록 종류: {kind}")


def body_html(content: dict) -> tuple[str, str]:
    nav, parts = [], []
    for s in content["sections"]:
        nav.append(f'<a href="#{s["id"]}">{inline(s["title"])}</a>')
        blocks = "".join(f'<div class="block">{block_html(b)}</div>' for b in s["blocks"])
        lead = f'<p class="lead">{inline(s["lead"])}</p>' if s.get("lead") else ""
        parts.append(f'<section id="{s["id"]}"><h2>{inline(s["title"])}</h2>{lead}{blocks}</section>')
    return "".join(nav), "".join(parts)


def build(content: dict, out: Path) -> Path:
    nav, body = body_html(content)
    page = (TEMPLATE.read_text(encoding="utf-8")
            .replace("{{TITLE}}", html.escape(content["title"]))
            .replace("{{LEAD}}", inline(content["lead"]))
            .replace("{{UPDATED}}", html.escape(str(content["updated"])))
            .replace("{{SEE_ALSO}}", " · ".join(f'<a href="{html.escape(_href(p))}">{html.escape(n)}</a>'
                                                 for n, p in content["see_also"].items()))
            .replace("{{NAV}}", nav).replace("{{BODY}}", body))
    out.write_text(page, encoding="utf-8", newline="\n")
    return out


def main() -> int:
    content = load(CONTENT)
    missing = broken_links(content)
    if missing:
        print("없는 파일을 가리키는 링크:", json.dumps(missing, ensure_ascii=False), file=sys.stderr)
        return 1
    print(build(content, PAGE_DIR / "portfolio.html"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
