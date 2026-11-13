"""자동화 끝난 뒤의 사람 동작: 승인 병합 · 다시 시도 요청 · 오판 표시(11/06 설계 «main 병합» · «다시 시도» · «실행 기록»).

실행기 기록은 고쳐 쓰지 않는다. 사람의 동작은 호스트가 따로 둔 파일(merge.json · retry_requests.jsonl · misjudged.jsonl)에 덧붙인다.
방향이 사람의 선택을 기다릴 때의 다시 시도만 기존 방향 선택(`apply_choice`)으로 넘긴다.
"""

from __future__ import annotations

import json
import re
import subprocess
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from agent_host import automation_view as view
from agent_host.jobs.direction_loop import apply_choice

GH_TIMEOUT = 60
RETRY_FILE = "retry_requests.jsonl"
METHODS = ("merge", "squash")
_write = threading.Lock()


class ActionRefused(Exception):
    """사람에게 이유를 보여 주고 멈춘다. status 는 HTTP 코드다."""

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class GhPr:
    """공식 gh CLI 로 PR 을 읽고 병합한다. 토큰은 gh 가 관리한다."""

    def _run(self, *args: str) -> str:
        done = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=GH_TIMEOUT)
        if done.returncode != 0:
            raise RuntimeError(f"gh 실패: {(done.stderr or '').strip()[:300]}")
        return done.stdout

    def me(self) -> str:
        return self._run("api", "user", "--jq", ".login").strip()

    def pr_view(self, url: str) -> dict:
        return json.loads(self._run("pr", "view", url, "--json", "url,state,isDraft,headRefOid,baseRefName"))

    def pr_ready(self, url: str) -> None:
        self._run("pr", "ready", url)

    def pr_merge(self, url: str, method: str, sha: str) -> None:
        # 머리 커밋이 승인한 것과 다르면 GitHub 가 병합을 거절한다. 읽은 뒤 병합하기 전에 커밋이 추가되는 틈을 막는다
        self._run("pr", "merge", url, f"--{method}", "--match-head-commit", sha)

    def pr_create(self, slug: str, head: str, base: str, title: str, body: str) -> str:
        return self._run("pr", "create", "--repo", slug, "--head", head, "--base", base, "--title", title, "--body", body).strip().splitlines()[-1]

    def repo_state(self, slug: str) -> dict:
        """홈 «내가 할 일» 을 GitHub 와 맞출 때 쓴다(11/13): 열린 PR 주소, «ai:확인대기» 가 붙은 열린 이슈."""
        prs = json.loads(self._run("pr", "list", "--repo", slug, "--state", "open", "--limit", "200", "--json", "url") or "[]")
        pending = json.loads(self._run("issue", "list", "--repo", slug, "--state", "open", "--label", "ai:확인대기", "--limit", "200",
                                       "--json", "number,title") or "[]")
        return {"open_prs": [p["url"] for p in prs], "pending": pending}

    def pr_find(self, slug: str, head: str) -> str:
        found = json.loads(self._run("pr", "list", "--repo", slug, "--head", head, "--state", "all", "--json", "url", "--limit", "1") or "[]")
        if not found:
            raise RuntimeError(f"gh 실패: {head} 의 PR 을 찾지 못했다")
        return found[0]["url"]

    def delete_branch(self, slug: str, name: str) -> None:
        self._run("api", "-X", "DELETE", f"repos/{slug}/git/refs/heads/{name}")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _append(path: Path, row: dict) -> None:
    with _write:
        with Path(path).open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def pr_state(home: Path, run_id: str, gh) -> dict:
    target = view.review_target(home, run_id)
    if target is None:
        raise ActionRefused(404, "기록이 없다")
    if not target["pr"]:
        raise ActionRefused(409, "main 으로 보낼 PR 이 없다")
    run = view.read_run(home, run_id) or {}
    owner = (run.get("repo") or "").split("/")[0]
    try:
        pr, me = gh.pr_view(target["pr"]), gh.me()
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise ActionRefused(502, f"PR 상태를 읽지 못했다: {e}") from None
    if pr.get("state") in view.SETTLED:     # 앱 밖에서 병합하거나 닫았다. 사이드바 «확인»에서 뺀다
        try:
            (Path(target["merge_path"]).parent / view.SEEN_FILE).write_text(json.dumps({"at": _now(), "state": pr.get("state"), "head": pr.get("headRefOid")}), encoding="utf-8")
        except OSError:
            pass
    return {"url": target["pr"], "state": pr.get("state"), "draft": bool(pr.get("isDraft")), "head": pr.get("headRefOid"), "me": me, "owner": owner,
            "is_owner": me == owner}


def merge(home: Path, run_id: str, method: str, commit: str, owner_ok: bool, gh, remember: Callable[[str, str], None]) -> dict:
    """승인 병합. 병합 직전에 PR 을 다시 읽어 승인한 커밋과 다르면 멈춘다."""
    if method not in METHODS:
        raise ActionRefused(422, "병합 방식은 merge 또는 squash 다")
    target = view.review_target(home, run_id)
    shown = view.run_view(home, run_id)
    if target is None or shown is None:
        raise ActionRefused(404, "기록이 없다")
    if not target["pr"]:
        raise ActionRefused(409, "main 으로 보낼 PR 이 없다")
    if target["merge"]:
        raise ActionRefused(409, "이미 병합했다")
    d = target["direction"]
    if shown.get("alive") or (d is not None and d.data.get("status") in ("planning", "running")):
        raise ActionRefused(409, "실행이 아직 돈다. 끝난 뒤 병합한다")
    integration = (view.read_run(home, run_id) or {}).get("integration") or {}
    if integration.get("final_failed"):
        raise ActionRefused(409, "최종 시험에서 떨어진 이슈가 있어 병합하지 않는다")
    state = pr_state(home, run_id, gh)
    if state["state"] != "OPEN":
        raise ActionRefused(409, f"PR 이 열려 있지 않다({state['state']})")
    if state["head"] != commit:
        raise ActionRefused(409, "승인한 커밋과 PR 의 마지막 커밋이 다르다. 그 뒤 커밋이 추가됐다. 화면을 다시 읽고 확인한다")
    if not state["is_owner"] and not owner_ok:
        raise ActionRefused(409, f"저장소 주인({state['owner']})이 아니다. 소유자 확인을 받은 뒤 병합한다")
    try:
        if state["draft"]:
            gh.pr_ready(state["url"])
        gh.pr_merge(state["url"], method, commit)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        raise ActionRefused(502, f"병합하지 못했다: {e}") from None
    record = {"at": _now(), "method": method, "commit": commit, "pr": state["url"], "by": state["me"], "owner_ok": bool(owner_ok), "run": run_id}
    path = Path(target["merge_path"])
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    remember(run_repo(home, run_id), method)
    return record


def run_repo(home: Path, run_id: str) -> str:
    return (view.read_run(home, run_id) or {}).get("repo") or ""


def _find_run(home: Path, job_id: str) -> tuple[str | None, dict | None, int | None]:
    folder = Path(home) / "runs"
    for path in sorted((p for p in folder.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True) if folder.is_dir() else []:
        run = view.read_run(home, path.name)
        for number, job in ((run or {}).get("jobs") or {}).items():
            if job == job_id:
                return path.name, run, int(number)
    return None, None, None


def retry(home: Path, job_id: str, note: str, attempts: int, change) -> dict:
    """요청을 적어 다시 시도. 방향이 선택을 기다리면 «같은 방향으로 다시»로 넘기고, 아니면 실행기가 읽을 명령 파일에 남긴다."""
    folder = view.job_folder(home, job_id)
    if folder is None:
        raise ActionRefused(404, "기록이 없다")
    run_id, run, number = _find_run(home, job_id)
    if run_id:
        shown = view.run_view(home, run_id) or {}
        row = next((i for i in shown.get("issues", []) if i.get("job") == job_id), None)
        if shown.get("alive") and row and row["state"] in ("running", "queued"):
            raise ActionRefused(409, "이 이슈는 아직 도는 중이다")
    label = f"#{number}" if number is not None else job_id
    text = f"{label} 다시 시도(시도 {attempts}회 더): {note}"
    d = view.direction_of(home, run or {})
    if d is not None and (d.data.get("wait") or {}).get("kind") in ("failed", "switch"):
        result = change(d.id, lambda found: apply_choice(found, "retry", text))
        return {"how": "direction", "direction": result.get("id") if isinstance(result, dict) else d.id}
    _append(folder / RETRY_FILE, {"at": _now(), "number": number, "run": run_id, "note": note, "attempts": attempts})
    return {"how": "recorded"}


def mark_misjudged(home: Path, job_id: str, n: int, note: str) -> dict:
    rows = view.problem_rows(home, job_id)
    if rows is None or not 0 <= n < len(rows):
        raise ActionRefused(404, "그 문제 기록이 없다")
    row = rows[n]
    if row.get("kind") not in view.MARKABLE:
        raise ActionRefused(409, "리뷰 지적이나 판정 줄만 오판으로 표시한다")
    if row.get("misjudged"):
        return row
    folder = view.job_folder(home, job_id)
    _append(folder / view.MISJUDGED_FILE, {"at": _now(), "problem": n, "kind": row.get("kind"), "step": row.get("step"), "note": note,
                                           "summary": str(row.get("summary") or "")[:200]})
    return view.problem_rows(home, job_id)[n]


JUDGE_DECISIONS = ("merge", "discard")
SLUG = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
JUDGE_HEAD = "사람이 허용 범위로 판단해 합침 · 인수 시험 또는 화면 대조는 실패한 상태"


def judge_decide(home: Path, job_id: str, decision: str, gh) -> dict:
    """포기 작업을 사람이 정한다. merge 는 PR 을 여는 데까지, discard 는 원격 · 로컬 작업 브랜치를 지운다.
    이미 정했으면 지난 결정을 돌려주고 gh 를 부르지 않는다(11/09 설계 «사람 판단 화면»)."""
    if decision not in JUDGE_DECISIONS:
        raise ActionRefused(422, "결정은 merge 또는 discard 다")
    data = view.judge(home, job_id)
    if data is None:
        raise ActionRefused(404, "기록이 없다")
    if data["decision"]:
        return data["decision"]
    if not data["can_decide"]:
        raise ActionRefused(409, data["why_not"])
    run = view.read_run(home, data["run"]) if data["run"] else {}
    slug = (run or {}).get("repo") or ""
    # 최종 검토 5: 작업 브랜치(job/…)와 «주인/이름» 저장소가 확실할 때만 gh 를 부른다. 빈 slug 면 gh 가 현재 폴더 저장소를 쓴다
    if not str(data["branch"]).startswith("job/") or not SLUG.match(slug) or not data["run"]:
        raise ActionRefused(409, "작업 브랜치나 저장소를 확실히 알 수 없어 정하지 않는다")
    record = {"at": _now(), "decision": decision, "pr": None, "branch": data["branch"]}
    try:
        if decision == "merge":
            reasons = " / ".join(f"{r['label']}: {r['note'].splitlines()[0]}" for r in data["reasons"])[:600]
            body = f"{JUDGE_HEAD}\n\n남은 이유: {reasons or '없음'}\n작업 기록: {job_id}"
            try:
                record["pr"] = gh.pr_create(slug, data["branch"], data["target"], f"[사람 판단] #{data['number']} {data['title']}", body)
            except RuntimeError as e:     # 최종 검토 2: 앞 요청이 PR 을 연 뒤 끊겼으면 이미 있다. 그 주소를 기록한다
                if "already exists" not in str(e):
                    raise
                record["pr"] = gh.pr_find(slug, data["branch"])
            record["base"] = data["target"]
        else:
            try:
                gh.delete_branch(slug, data["branch"])
            except RuntimeError as e:     # 최종 검토 2: 사람이 먼저 지운 브랜치는 지운 것으로 본다
                if "Reference does not exist" not in str(e):
                    raise
            meta = view.read_json(Path(home) / job_id / "meta.json") or {}
            repo = meta.get("repo")
            done = subprocess.run(["git", "-C", repo, "branch", "-D", "--", data["branch"]], capture_output=True, timeout=30) if repo and Path(repo).is_dir() else None
            record["local_left"] = done is None or done.returncode != 0
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        raise ActionRefused(502, f"GitHub 에 {'PR 을 열지' if decision == 'merge' else '브랜치를 지우지'} 못했다: {e}") from None
    _append(Path(home) / job_id / view.JUDGE_FILE, record)
    return record
