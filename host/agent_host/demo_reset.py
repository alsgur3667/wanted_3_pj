"""시연 기록 정리(11/02) — 시연을 연습하면 시연 저장소(GitHub)와 Notion 에 이슈 · 기록이 쌓인다. 다음 연습 전에 지운다.

- 대상은 시연 프로젝트(«쇼핑앱»)에 연결된 GitHub 저장소와 Notion 데이터베이스뿐이다.
- GitHub: 처음 시연 자료(scripts/seed_demo_repo.py 의 이슈 · PR 제목)가 아닌 **이슈**만 지운다. PR 은 지우지 않는다.
  이슈 삭제는 저장소 관리자 권한이 필요해 이 PC 의 gh(로그인한 계정)로 지운다. 지운 이슈는 되돌릴 수 없다.
- Notion: 데이터베이스의 페이지를 휴지통으로 보낸다(시드가 없다). Notion 에서 30일 안에 되돌릴 수 있다.
- 지우기 전에 늘 목록(plan_reset)을 먼저 보이고, 지울 때(run_reset)는 목록을 다시 만들어 그 안에 있는 것만 지운다.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from agent_host.trackers import NOTION_VERSION, Http, notion_id, urllib_http

DEMO_PROJECT = "쇼핑앱"
SEED_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "seed_demo_repo.py"


def seed_titles() -> set[str]:
    """처음 시연 자료의 이슈 · PR 제목(시드 스크립트가 원본)."""
    name = "_agency_seed_demo_repo"
    spec = importlib.util.spec_from_file_location(name, SEED_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod   # 시드 스크립트의 @dataclass 가 읽는 동안 모듈을 찾는다
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(name, None)
    return {i["title"] for i in mod.DEMO["issues"]} | {p["title"] for p in mod.DEMO["pulls"]}


def find_demo_project(store) -> dict | None:
    for account in ("hyunwoo", "jisoo", "seoyeon"):
        for p in store.list_projects(account):
            if p.get("name") == DEMO_PROJECT:
                return store.get_project(p["id"])
    return None


def _target(project: dict, kind: str) -> str:
    return next(((m.get("target") or "").strip() for m in project.get("members", [])
                 if m.get("tracker") == kind and (m.get("target") or "").strip()), "")


def _github_issues(repo: str, token: str, http: Http, seeds: set[str]) -> list[dict]:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    out = []
    for page in range(1, 6):
        status, data = http("GET", f"https://api.github.com/repos/{repo}/issues?state=all&per_page=100&page={page}",
                            headers, None)
        if status >= 400:
            raise RuntimeError(f"GitHub 이슈 목록을 읽지 못했다(응답 {status})")
        if not data:
            break
        out += [{"number": i["number"], "title": i["title"]} for i in data
                if "pull_request" not in i and i["title"] not in seeds]
    return sorted(out, key=lambda i: i["number"])


def _notion_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Notion-Version": NOTION_VERSION}


def _notion_pages(database: str, token: str, http: Http) -> list[dict]:
    out, cursor = [], None
    for _ in range(10):
        body = {"page_size": 100, **({"start_cursor": cursor} if cursor else {})}
        status, data = http("POST", f"https://api.notion.com/v1/databases/{database}/query", _notion_headers(token), body)
        if status >= 400:
            raise RuntimeError(f"Notion 데이터베이스를 읽지 못했다(응답 {status})")
        for p in data.get("results", []):
            title = next(("".join(t.get("plain_text", "") for t in v.get("title", []))
                          for v in p.get("properties", {}).values() if v.get("type") == "title"), "")
            out.append({"id": p["id"], "title": title})
        if not data.get("has_more"):
            break
        cursor = data.get("next_cursor")
    return out


def plan_reset(project: dict, env: Mapping[str, str], http: Http = urllib_http, seeds: set[str] | None = None) -> dict:
    """지울 목록. {github: {repo, issues} | None, notion: {target, pages} | None, problems: [이유]}."""
    seeds = seed_titles() if seeds is None else seeds
    plan: dict = {"github": None, "notion": None, "problems": []}
    repo = _target(project, "github")
    if not repo:
        plan["problems"].append("시연 프로젝트에 GitHub 저장소가 연결되지 않았다")
    elif not env.get("GITHUB_TOKEN"):
        plan["problems"].append("GitHub 토큰이 없다: host/.env 에 GITHUB_TOKEN 을 넣는다")
    else:
        try:
            plan["github"] = {"repo": repo, "issues": _github_issues(repo, env["GITHUB_TOKEN"], http, seeds)}
        except (RuntimeError, OSError) as e:
            plan["problems"].append(str(e))
    database = _target(project, "notion")
    if not database:
        plan["problems"].append("시연 프로젝트에 Notion 데이터베이스가 연결되지 않았다")
    elif not env.get("NOTION_TOKEN"):
        plan["problems"].append("Notion 토큰이 없다: host/.env 에 NOTION_TOKEN 을 넣는다")
    else:
        try:
            plan["notion"] = {"target": database, "pages": _notion_pages(notion_id(database), env["NOTION_TOKEN"], http)}
        except (RuntimeError, OSError) as e:
            plan["problems"].append(str(e))
    return plan


def _gh(args: list[str]) -> int:
    exe = shutil.which("gh")
    if exe is None:
        return 127
    return subprocess.run([exe, *args[1:]], capture_output=True, timeout=60).returncode


def run_reset(project: dict, env: Mapping[str, str], http: Http = urllib_http, numbers: list[int] = (),
              page_ids: list[str] = (), seeds: set[str] | None = None,
              runner: Callable[[list[str]], int] | None = None) -> dict:
    """목록을 다시 만들어 그 안에 있는 것만 지운다. {deleted: [번호], archived: [id], failed: [이유], problems}."""
    runner = runner or _gh
    plan = plan_reset(project, env, http, seeds)
    out: dict = {"deleted": [], "archived": [], "failed": [], "problems": plan["problems"]}
    if plan["github"]:
        repo = plan["github"]["repo"]
        allowed = {i["number"] for i in plan["github"]["issues"]}
        for n in sorted(set(numbers) & allowed):
            code = runner(["gh", "issue", "delete", str(n), "--repo", repo, "--yes"])
            if code == 0:
                out["deleted"].append(n)
            else:
                out["failed"].append(f"GitHub #{n}: gh 가 실패했다(코드 {code}). gh 로그인 · 저장소 관리자 권한을 확인한다")
    if plan["notion"]:
        allowed = {p["id"] for p in plan["notion"]["pages"]}
        for pid in [p for p in page_ids if p in allowed]:
            status, _ = http("PATCH", f"https://api.notion.com/v1/pages/{pid}", _notion_headers(env["NOTION_TOKEN"]),
                             {"archived": True})
            if status < 400:
                out["archived"].append(pid)
            else:
                out["failed"].append(f"Notion {pid[:8]}…: 응답 {status}")
    return out
