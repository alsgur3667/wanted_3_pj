"""시연 기록 정리 — 시연을 연습하며 시연 저장소(GitHub) · Notion 에 쌓인 이슈 · 기록을 지운다(11/02).

    host\\.venv\\Scripts\\python scripts\\reset_demo.py            지울 목록을 보이고 확인을 받은 뒤 지운다
    host\\.venv\\Scripts\\python scripts\\reset_demo.py --dry-run  목록만 본다
    host\\.venv\\Scripts\\python scripts\\reset_demo.py --yes      묻지 않고 지운다

앱 시연 패널의 «시연 기록 정리» 버튼과 같은 일을 한다(host/agent_host/demo_reset.py).
- 대상: 내 PC 호스트 DB 의 시연 프로젝트 «쇼핑앱»에 연결된 GitHub 저장소 · Notion 데이터베이스
- GitHub: 처음 시연 자료(seed_demo_repo.py)가 아닌 이슈를 gh 로 지운다(되돌릴 수 없다). PR 은 두고
- Notion: 페이지를 휴지통으로 보낸다(Notion 에서 30일 안에 되돌릴 수 있다)
토큰은 host/.env 의 GITHUB_TOKEN · NOTION_TOKEN 을 읽고 출력하지 않는다.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST = ROOT / "host"


def _load():
    sys.path.insert(0, str(HOST))
    from dotenv import load_dotenv

    from agent_host import demo_reset
    from agent_host.__main__ import settings
    from agent_host.store import Store

    load_dotenv(HOST / ".env")
    return demo_reset, Store(settings(os.environ)["db"])


def describe(plan: dict) -> str:
    lines = []
    gh = plan.get("github")
    if gh:
        lines.append(f"GitHub {gh['repo']}: 이슈 {len(gh['issues'])}개를 지운다(되돌릴 수 없다)")
        lines += [f"  #{i['number']} {i['title']}" for i in gh["issues"]]
    nt = plan.get("notion")
    if nt:
        lines.append(f"Notion {nt['target'][:8]}…: 페이지 {len(nt['pages'])}개를 휴지통으로 보낸다")
        lines += [f"  {p['title']}" for p in nt["pages"]]
    lines += [f"확인 필요: {p}" for p in plan.get("problems", [])]
    return "\n".join(lines)


def main(argv: list[str] | None = None, ask=input) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="목록만 본다")
    ap.add_argument("--yes", action="store_true", help="묻지 않고 지운다")
    args = ap.parse_args(argv)
    demo_reset, store = _load()
    project = demo_reset.find_demo_project(store)
    if project is None:
        print(f"시연 프로젝트 «{demo_reset.DEMO_PROJECT}»가 호스트 DB 에 없다")
        return 1
    plan = demo_reset.plan_reset(project, os.environ)
    print(describe(plan))
    numbers = [i["number"] for i in (plan.get("github") or {}).get("issues", [])]
    page_ids = [p["id"] for p in (plan.get("notion") or {}).get("pages", [])]
    if not numbers and not page_ids:
        print("지울 것이 없다")
        return 0
    if args.dry_run:
        return 0
    if not args.yes and ask("지울까요? (y/N) ").strip().lower() != "y":
        print("그만둔다")
        return 0
    out = demo_reset.run_reset(project, os.environ, numbers=numbers, page_ids=page_ids)
    print(f"GitHub 이슈 {len(out['deleted'])}개 지움 · Notion 페이지 {len(out['archived'])}개 휴지통")
    for f in out["failed"]:
        print(f"실패: {f}")
    return 1 if out["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
