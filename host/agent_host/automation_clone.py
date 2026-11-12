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

    def clone(self, slug: str, dest: str) -> None:
        from agent_host.jobs.proc import run_cmd

        done = run_cmd(["gh", "repo", "clone", slug, dest], timeout=CLONE_TIMEOUT)
        if done.rc != 0:
            raise RuntimeError(f"gh 실패: {(done.err or ('시간 초과' if done.timed_out else ''))[:300]}")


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
        job = {"id": secrets.token_hex(6), "slug": body.slug, "dest": str(dest), "state": "running", "error": None, "repo": None}
        with guard:
            jobs[job["id"]] = job
        if body.remember_root:
            store.set_config(CLONE_ROOT_KEY, str(dest.parent))

        def run() -> None:
            try:
                gh.clone(body.slug, str(dest))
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
