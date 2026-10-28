"""«왜 이렇게 만들었나» 페이지를 만든다 — docs/flow/portfolio/content.yaml → portfolio.html.

    python docs/flow/portfolio/build/build_portfolio.py

- 내용은 content.yaml 만 고친다. 페이지(HTML)는 손으로 고치지 않고 이 도구로 다시 만든다
- 글 안에서는 `코드` · **굵게** · [이름](저장소 경로 또는 https 주소) 세 가지만 쓴다. 나머지 기호는 글자 그대로 나온다
- 저장소 경로 링크가 가리키는 파일이 없으면 페이지를 만들지 않고 멈춘다(결과 파일 이름을 잘못 적는 일을 막는다)
- 글은 여기서 HTML 로 바꿔 페이지 안 데이터(JSON)로 넣고, 화면은 template.html 의 스크립트가 그린다.
  보기는 네 가지(비교표 · 문서 3단 · 흐름 지도 · 잡지형)이고 오른쪽 위 «보기» 드롭다운으로 고른다(10/28 디자인 결정, docs/flow/DESIGN.md)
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
TOKENS = PAGE_DIR.parent / "shared" / "tokens.css"   # 세 페이지 공통 글꼴 · 색(docs/flow/DESIGN.md)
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


SHORT = ("k", "stat", "label", "one")


def check_choice(c: dict) -> None:
    """고른 기록 하나를 검사한다. 근거 종류는 정한 낱말, 한 줄 요약 칸(short)은 모든 보기가 먼저 보여 주므로 꼭 있어야 한다."""
    if c.get("evidence") not in EVIDENCE:
        raise ValueError(f"근거 종류는 {', '.join(EVIDENCE)} 중 하나다: {c.get('evidence')!r}")
    missing = [k for k in SHORT if not (c.get("short") or {}).get(k)]
    if missing:
        raise ValueError(f"short 칸이 비었다({', '.join(missing)}): {c.get('title')!r}")


def _html(node):
    """내용의 모든 글을 HTML 로 바꾼다(칸 이름 · 숫자는 그대로)."""
    if isinstance(node, str):
        return inline(node)
    if isinstance(node, dict):
        return {k: _html(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_html(v) for v in node]
    return node


def page_data(content: dict) -> dict:
    for s in content["sections"]:
        for b in s["blocks"]:
            if b["type"] == "choice":
                check_choice(b)
    data = _html({k: content.get(k) for k in ("title", "lead", "updated", "kpis", "sections")})
    data["title_text"] = content["title"]
    data["evidence"] = EVIDENCE
    data["see_also"] = [{"name": n, "href": _href(p)} for n, p in (content.get("see_also") or {}).items()]
    return data


def data_json(data: dict) -> str:
    """script 안에 넣을 JSON. «</» 를 끊어 페이지 글이 스크립트를 닫지 못하게 한다."""
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def build(content: dict, out: Path) -> Path:
    data = page_data(content)
    page = (TEMPLATE.read_text(encoding="utf-8")
            .replace("{{TITLE}}", html.escape(content["title"]))
            .replace("/*TOKENS*/", TOKENS.read_text(encoding="utf-8"))
            .replace("/*DATA*/", data_json(data)))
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
