# build_evidence_viewer.py
# wanted_3_pj — 근거 자료 보기 파일(docs/research/evidence-viewer.html) 생성 스크립트
# 2026-10-20
#
# docs/research/ 의 evidence.csv · README.md · 팀원 의견 · 경쟁 서비스 문서를 읽어
# 인터넷 없이 브라우저로 여는 HTML 한 파일을 만든다.
# 사용법: python scripts/build_evidence_viewer.py

import csv
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "docs" / "research"
TEMPLATE = Path(__file__).resolve().parent / "evidence_viewer_template.html"
OUTPUT = RESEARCH / "evidence-viewer.html"

ID_RE = re.compile(r"([TCA])-(\d+)(?:~[TCA]-(\d+))?(\(([^)]*)\))?")


def expand_ids(cell: str) -> list[dict]:
    """「A-01~A-04, A-60(간접)」 같은 칸을 id 목록으로 푼다."""
    result = []
    for m in ID_RE.finditer(cell):
        prefix, start, end, _, tag = m.groups()
        last = int(end) if end else int(start)
        for n in range(int(start), last + 1):
            result.append({"id": f"{prefix}-{n:02d}", "tag": tag or ""})
    return result


def table_rows(lines: list[str], start: int) -> list[list[str]]:
    """start 줄부터 이어지는 마크다운 표의 본문 행을 칸 목록으로 돌려준다."""
    rows = []
    i = start
    while i < len(lines) and not lines[i].startswith("|"):
        i += 1
    i += 2  # 머리글과 구분선
    while i < len(lines) and lines[i].startswith("|"):
        rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
        i += 1
    return rows


def find_line(lines: list[str], text: str) -> int:
    for i, line in enumerate(lines):
        if line.startswith(text):
            return i
    raise ValueError(f"문서에서 찾지 못했다: {text}")


def section(lines: list[str], heading: str) -> list[str]:
    """heading 줄 다음부터 다음 같은 수준 제목 전까지의 줄."""
    i = find_line(lines, heading)
    level = heading.split(" ")[0]
    out = []
    for line in lines[i + 1:]:
        if line.startswith(level + " ") or (len(level) > 2 and line.startswith("## ")):
            break
        out.append(line)
    return out


def load_evidence(matrix: list[dict]) -> list[dict]:
    domestic = {x["id"] for row in matrix for x in row["domestic"]}
    pains = {}
    for row in matrix:
        for col in ("ext_structured", "ext_unstructured", "domestic"):
            for x in row[col]:
                pains.setdefault(x["id"], []).append({"pain": row["key"], "tag": x["tag"]})
    rows = []
    with open(RESEARCH / "data" / "evidence.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            tokens = [t.strip() for t in r["links"].split(";") if t.strip()]
            codex = re.search(r"\(Codex ([^)]+)\)", r["source"])
            rows.append({
                **r,
                "domestic": r["id"] in domestic,
                "out_of_scope": "기준밖참고" in tokens,
                "team": sorted({t for t in tokens if re.fullmatch(r"T-\d+", t) and t != r["id"]}),
                "scenarios": sorted({t for t in tokens if re.fullmatch(r"S[1-4]", t)}),
                "pains": pains.get(r["id"], []),
                "codex": codex.group(1) if codex else "",
            })
    return rows


def load_readme() -> dict:
    lines = (RESEARCH / "README.md").read_text(encoding="utf-8").split("\n")
    matrix = []
    for i, cells in enumerate(table_rows(lines, find_line(lines, "## 근거 매트릭스"))):
        if len(cells) < 7:
            continue
        matrix.append({
            "key": f"P{i + 1}",
            "name": re.sub(r"\s*\((①|②)\)", "", cells[0]),
            "topic": "collab" if "①" in cells[0] else "ai",
            "team": [x["id"] for x in expand_ids(cells[1])],
            "ext_structured": expand_ids(cells[2]),
            "ext_unstructured": expand_ids(cells[3]),
            "domestic": expand_ids(cells[4]),
            "prd": cells[5],
            "agents": cells[6],
        })
    headline = []
    for line in section(lines, "## 발표용 핵심 근거 5개"):
        m = re.match(r"(\d)\. \*\*(.+?)\*\* (.+)", line)
        if m:
            headline.append({"no": m.group(1), "title": m.group(2), "body": m.group(3),
                             "ids": [x["id"] for x in expand_ids(m.group(3)[-30:])]})
        elif line.strip().startswith("- ") and headline:
            headline[-1]["note"] = line.strip()[2:]
    cautions = [l[2:] for l in section(lines, "## 주의") if l.startswith("- ")]
    purpose = next(l for l in section(lines, "## 목적") if l.strip())
    return {"matrix": matrix, "headline": headline, "cautions": cautions, "purpose": purpose}


def load_team() -> list[dict]:
    lines = (RESEARCH / "primary" / "team-opinions-2026-10-16.md").read_text(encoding="utf-8").split("\n")
    raw = "\n".join(section(lines, "## 2. 원문"))
    block = raw.split("```")[1] if "```" in raw else raw
    originals: dict[str, list[str]] = {}
    current = None
    for line in block.split("\n"):
        m = re.match(r"(\d+)\. (.*)", line)
        if m:
            current = m.group(1)
            originals[current] = [line]
        elif current and line.strip():
            originals[current].append(line)
    hypothesis = [l[2:] for l in section(lines, "## 4. 팀 가설") if l.startswith("> ")]
    team = []
    for cells in table_rows(lines, find_line(lines, "## 3. 정리표")):
        no = cells[0]
        team.append({
            "id": f"T-{int(no):02d}", "no": no, "who": cells[1], "summary": cells[2],
            "topic": cells[3], "prd": cells[4], "agent": cells[5],
            "original": "\n".join(originals.get(no, [])),
        })
    return team, hypothesis


def load_competitors() -> dict:
    lines = (RESEARCH / "competitors.md").read_text(encoding="utf-8").split("\n")
    head = lines[find_line(lines, "## 우리 쪽과 겹치는 정도 요약") + 2]
    return {
        "glance": table_rows(lines, find_line(lines, "## 한눈에 보기")),
        "overlap_head": [c.strip() for c in head.strip().strip("|").split("|")],
        "overlap": table_rows(lines, find_line(lines, "## 우리 쪽과 겹치는 정도 요약")),
        "tests": table_rows(lines, find_line(lines, "## 테스트 시나리오 T-01~T-05")),
    }


def main() -> None:
    readme = load_readme()
    team, hypothesis = load_team()
    data = {
        "built": date.today().isoformat(),
        "evidence": load_evidence(readme["matrix"]),
        "team": team,
        "hypothesis": hypothesis,
        "competitors": load_competitors(),
        **readme,
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", payload)
    OUTPUT.write_text(html, encoding="utf-8")
    print(f"OK: {OUTPUT.relative_to(ROOT)} ({len(data['evidence'])}행, {len(html) // 1024}KB)")


if __name__ == "__main__":
    main()
