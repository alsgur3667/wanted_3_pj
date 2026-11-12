"""GitHub 에서 가져오기(clone)(11/12).

앱의 저장소 메뉴에서 내 GitHub 저장소를 골라 받는다. 받기는 몇 분 걸릴 수 있어 뒤에서 돌리고, 앱은 상태를 묻는다.
받을 기본 위치는 미리 정해 두지 않는다. 사용자가 처음 고른 곳을 이 PC 호스트 설정에 저장한다(11/12 사용자 지시).
"""

from __future__ import annotations

import json
import re
import secrets
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from agent_host import automation_directions as directions

CLONE_ROOT_KEY = "automation_clone_root"

# git 이 --progress 로 내보내는 줄의 단계 이름 → 앱이 쓰는 이름(11/12 진행률 막대)
PHASES = {"Counting objects": "counting", "Compressing objects": "compressing", "Receiving objects": "receiving",
          "Resolving deltas": "resolving", "Updating files": "checkout", "Checking out files": "checkout"}
PROGRESS = re.compile(r"^(?:remote:\s*)?(" + "|".join(PHASES) + r"):\s+(\d+)%\s*\((\d+)/(\d+)\)(?:,\s*([\d.]+\s*[KMGT]?i?B))?")


def parse_progress(line: str) -> dict | None:
    """«Receiving objects:  45% (123/273), 1.20 MiB | …» 를 단계 · 퍼센트로 읽는다. 진행 줄이 아니면 None"""
    m = PROGRESS.match(line.strip())
    if not m:
        return None
    return {"phase": PHASES[m.group(1)], "percent": int(m.group(2)), "current": int(m.group(3)), "total": int(m.group(4)), "size": m.group(5)}
CLONE_TIMEOUT = 1800
# 계정 이름에는 점이 없다. 저장소 이름이 «.» · «..» 이면 경로를 벗어나므로 막는다
SLUG = re.compile(r"^[A-Za-z0-9-]+/(?!\.\.?$)[A-Za-z0-9_.-]+$")


class GhRepos:
    """gh 로 저장소 목록을 읽고 받는다. 토큰은 gh 가 관리한다."""

    def list_repos(self) -> list[dict]:
        from agent_host.jobs.proc import run_cmd

        jq = ".[] | {slug: .full_name, private: .private, updated_at: .updated_at, size_kb: .size}"
        done = run_cmd(["gh", "api", "user/repos?affiliation=owner,collaborator,organization_member&sort=updated&per_page=100",
                        "--paginate", "--jq", jq], timeout=120)
        if done.rc != 0:
            raise RuntimeError(f"gh 실패: {(done.err or ('시간 초과' if done.timed_out else ''))[:300]}")
        return [json.loads(line) for line in done.out.splitlines() if line.strip()]

    def clone(self, slug: str, dest: str, on_progress=None) -> None:
        """git 의 진행 줄(stderr, «\\r» 로 덮어 씀)을 읽으며 받는다. 시간이 다 되면 끝낸다."""
        import subprocess

        from agent_host.jobs.proc import NO_WINDOW

        proc = subprocess.Popen(["gh", "repo", "clone", slug, dest, "--", "--progress"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
        timer = threading.Timer(CLONE_TIMEOUT, proc.kill)
        timer.start()
        tail: list[str] = []
        try:
            buf = b""
            while True:
                chunk = proc.stderr.read(256)
                if not chunk:
                    break
                buf += chunk
                *lines, buf = re.split(rb"[\r\n]", buf)
                for raw in lines:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    tail = (tail + [line])[-5:]
                    if on_progress:
                        on_progress(line)
            rc = proc.wait()
        finally:
            timer.cancel()
        if rc != 0:
            raise RuntimeError(f"gh 실패: {' / '.join(tail)[:300] or '시간 초과'}")


class RootBody(BaseModel):
    root: str


class CloneBody(BaseModel):
    slug: str
    dest: str
    remember_root: bool = False


def attach_clone(router: APIRouter, store, gh=None) -> None:
    gh = gh or GhRepos()
    jobs: dict[str, dict] = {}
    guard = threading.Lock()

    @router.get("/clone-root")
    async def get_root():
        return {"root": store.get_config(CLONE_ROOT_KEY) or None}

    @router.put("/clone-root")
    async def set_root(body: RootBody):
        if not Path(body.root).is_dir():
            raise HTTPException(422, "없는 폴더다")
        store.set_config(CLONE_ROOT_KEY, body.root)
        return {"root": body.root}

    @router.get("/github/repos")
    async def github_repos():
        try:
            return {"repos": await run_in_threadpool(gh.list_repos)}
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"GitHub 저장소 목록을 읽지 못했다: {e}") from None

    @router.post("/clones")
    async def start(body: CloneBody):
        if not SLUG.match(body.slug):
            raise HTTPException(422, "저장소 이름이 «계정/이름» 꼴이 아니다")
        dest = Path(body.dest)
        if not dest.parent.is_dir():
            raise HTTPException(422, "받을 위치의 상위 폴더가 없다")
        if dest.exists():
            raise HTTPException(409, "그 자리에 같은 이름의 폴더가 이미 있다")
        job = {"id": secrets.token_hex(6), "slug": body.slug, "dest": str(dest), "state": "running", "error": None, "repo": None, "progress": None}
        with guard:
            jobs[job["id"]] = job
        if body.remember_root:
            store.set_config(CLONE_ROOT_KEY, str(dest.parent))

        def progress(line: str) -> None:
            got = parse_progress(line)
            if got:
                with guard:
                    job["progress"] = got

        def run() -> None:
            try:
                gh.clone(body.slug, str(dest), on_progress=progress)
                directions.remember_repo(store, str(dest), body.slug)
                with guard:
                    job.update(state="done", repo={"path": str(dest), "slug": body.slug})
            except Exception as e:  # noqa: BLE001
                with guard:
                    job.update(state="failed", error=str(e)[:400])

        threading.Thread(target=run, daemon=True, name=f"clone-{job['id']}").start()
        with guard:
            return dict(job)

    @router.get("/clones/{job_id}")
    async def status(job_id: str):
        with guard:
            job = jobs.get(job_id)
            if job is None:
                raise HTTPException(404, "받기 기록이 없다")
            return dict(job)
