"""Skill 원본과 자동 발견 사본이 어긋나지 않았는지 검사한다.

① skills/superpowers/ 원문이 SNAPSHOT.json 의 SHA-256 과 같다.
② .claude/skills/ · .agents/skills/ 가 sync_skills.py 로 새로 만든 결과와 같다.
③ 규칙 파일: CLAUDE.md 는 AGENTS.md 를 불러오는 한 줄 파일이고,
   AGENTS.md 에 i-have-adhd 답변 형식 스위치 줄이 있다.

    python scripts/check_skills.py
"""

from __future__ import annotations

import hashlib
import json
import re
import sys

from sync_skills import DEST_ROOTS, ROOT, build_copies


def check_snapshot() -> list[str]:
    base = ROOT / "skills" / "superpowers"
    snap = json.loads((base / "SNAPSHOT.json").read_text(encoding="utf-8"))
    problems = []
    for f in snap["files"]:
        p = base / f["path"]
        if not p.is_file():
            problems.append(f"원문 없음: skills/superpowers/{f['path']}")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != f["sha256"]:
            problems.append(f"원문 해시 다름: skills/superpowers/{f['path']}")
    return problems


def check_copies() -> list[str]:
    problems = []
    for dst_root in DEST_ROOTS:
        want = build_copies(ROOT, dst_root)
        dest = ROOT / dst_root
        have = {p.relative_to(dest).as_posix(): p.read_bytes() for p in dest.rglob("*") if p.is_file()} if dest.exists() else {}
        for key in sorted(want.keys() - have.keys()):
            problems.append(f"사본 빠짐: {dst_root}/{key}")
        for key in sorted(have.keys() - want.keys()):
            problems.append(f"사본에만 있음: {dst_root}/{key}")
        for key in sorted(want.keys() & have.keys()):
            if want[key] != have[key]:
                problems.append(f"사본 내용 다름: {dst_root}/{key}")
    return problems


SWITCH = re.compile(r"^- i-have-adhd: (요청 시|항상)\s*$", re.M)


def check_rules() -> list[str]:
    """규칙은 AGENTS.md 한 곳에만 쓴다. CLAUDE.md 는 @AGENTS.md 로 불러오기만 한다."""
    problems = []
    claude = ROOT / "CLAUDE.md"
    agents = ROOT / "AGENTS.md"
    if not agents.is_file():
        return ["AGENTS.md 없음"]
    if not claude.is_file():
        problems.append("CLAUDE.md 없음")
    else:
        lines = [l.strip() for l in claude.read_text(encoding="utf-8").splitlines() if l.strip()]
        if "@AGENTS.md" not in lines:
            problems.append("CLAUDE.md 에 @AGENTS.md 줄이 없음")
        if len(lines) > 6:
            problems.append(f"CLAUDE.md 가 {len(lines)}줄 — 규칙은 AGENTS.md 에 쓴다")
    if len(SWITCH.findall(agents.read_text(encoding="utf-8"))) != 1:
        problems.append("AGENTS.md 의 «- i-have-adhd: 요청 시|항상» 스위치 줄이 정확히 하나가 아님")
    return problems


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    problems = check_snapshot() + check_copies() + check_rules()
    for p in problems:
        print(p)
    if problems:
        print(f"\n{len(problems)}건 어긋남. 원본을 고쳤다면 scripts/sync_skills.py 를 다시 실행한다.")
        return 1
    print("Skill 검사 통과: superpowers 원문 해시 일치, 사본 두 벌 일치, 규칙 파일 정상")
    return 0


if __name__ == "__main__":
    sys.exit(main())
