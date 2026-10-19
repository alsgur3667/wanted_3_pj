"""skills/ 원본으로 도구별 자동 발견 사본(.claude/skills/ · .agents/skills/)을 만든다.

사본은 한 층으로 평평하게 둔다. 프로젝트판은 skills/<이름>/, superpowers 는
skills/superpowers/<이름>/ 이 각각 <사본 위치>/<이름>/ 이 된다.
Markdown 의 상대 링크는 원본 위치에서 가리키던 실제 파일을 기준으로 다시 계산한다.

    python scripts/sync_skills.py
"""

from __future__ import annotations

import posixpath
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST_ROOTS = (".claude/skills", ".agents/skills")
LINK = re.compile(r"\]\(([^)\s]+)\)")


def flat_key(src: str) -> str | None:
    """원본 경로(저장소 기준)를 사본 안의 경로로 바꾼다. 사본에 넣지 않는 파일은 None."""
    parts = src.split("/")
    if len(parts) < 3 or parts[0] != "skills":
        return None
    if parts[1] == "superpowers":
        return "/".join(parts[2:]) if len(parts) >= 4 else None
    return "/".join(parts[1:])


def _map_target(target: str, dst_root: str) -> str:
    key = flat_key(target)
    return f"{dst_root}/{key}" if key else target


def rewrite_links(text: str, src: str, dst_root: str) -> str:
    """src(원본, 저장소 기준 경로)에 있던 상대 링크를 사본 위치 기준으로 다시 쓴다."""
    dst = f"{dst_root}/{flat_key(src)}"
    src_dir, dst_dir = posixpath.dirname(src), posixpath.dirname(dst)

    def fix(m: re.Match[str]) -> str:
        link = m.group(1)
        if link.startswith("#") or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", link):
            return m.group(0)
        path, sep, anchor = link.partition("#")
        target = posixpath.normpath(posixpath.join(src_dir, path))
        new = posixpath.relpath(_map_target(target, dst_root), dst_dir)
        return f"]({new}{sep}{anchor})"

    return LINK.sub(fix, text)


def build_copies(root: Path, dst_root: str) -> dict[str, bytes]:
    """사본에 들어갈 파일을 {사본 안 경로: 바이트} 로 돌려준다."""
    out: dict[str, bytes] = {}
    for p in sorted((root / "skills").rglob("*")):
        if not p.is_file():
            continue
        src = p.relative_to(root).as_posix()
        key = flat_key(src)
        if key is None:
            continue
        data = p.read_bytes()
        if p.suffix == ".md":
            data = rewrite_links(data.decode("utf-8"), src, dst_root).encode("utf-8")
        out[key] = data
    return out


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for dst_root in DEST_ROOTS:
        dest = ROOT / dst_root
        if dest.exists():
            shutil.rmtree(dest)
        for key, data in build_copies(ROOT, dst_root).items():
            p = dest / key
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        print(f"{dst_root}: {len({k.split('/')[0] for k in build_copies(ROOT, dst_root)})}개 Skill")
    return 0


if __name__ == "__main__":
    sys.exit(main())
