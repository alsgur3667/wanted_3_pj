"""통합 브랜치: 끝난 작업을 브랜치 하나에 차례로 합쳐 다시 시험한다. 모델을 부르지 않는다.

이슈별 PR 이 서로 겹치는 문제(11/07 #35 · #36 · #37)를 사람이 보기 전에 처리한다.
통합 브랜치의 끝은 언제나 시험을 통과한 커밋이다. 실패하면 합친 커밋을 버리므로 브랜치가 움직이지 않는다.
상태 파일이 실행을 넘어 살아 있어, 끊긴 뒤 새 실행이 같은 브랜치를 잇는다.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from agent_host.jobs.proc import CmdResult, run_cmd, safe_env
from agent_host.jobs.records import _pid_alive, _process_started
from agent_host.jobs.safety import remote_heads

GIT_TIMEOUT = 300
STATE_FOLDER = "integration"
WORK_FOLDER = "job-work"
TAIL_IN_DETAIL = 1500


class RunLocked(RuntimeError):
    """같은 저장소에 살아 있는 실행이 있다."""


class IntegrationDiverged(RuntimeError):
    """통합 브랜치의 원격 끝이 기록과 다르다. 사람이 고쳤을 수 있으므로 덮어쓰지 않고 멈춘다."""


@dataclass(frozen=True)
class MergeResult:
    ok: bool
    kind: str = ""      # conflict · tests · acceptance · push
    detail: str = ""    # 작업자에게 넘겨도 되는 글. 인수 시험 내용을 넣지 않는다
    sha: str = ""


def _name(slug: str) -> str:
    return slug.replace("/", "--")


@contextmanager
def run_lock(home: Path, slug: str) -> Iterator[None]:
    """저장소당 실행 하나. 죽은 실행의 잠금은 넘겨받는다."""
    path = Path(home) / STATE_FOLDER / f"{_name(slug)}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    pid = os.getpid()
    body = json.dumps({"pid": pid, "started": _process_started(pid)})
    for _ in range(2):
        try:
            with path.open("x", encoding="utf-8") as f:
                f.write(body)
            break
        except FileExistsError:
            try:
                seen = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                seen = {}
            owner = seen.get("pid") if isinstance(seen, dict) else None
            if _pid_alive(owner) and (seen.get("started") is None or _process_started(owner) == seen.get("started")):
                raise RunLocked(f"이 저장소의 다른 실행이 돌고 있다(프로세스 {owner})") from None
            path.unlink(missing_ok=True)
    else:
        raise RunLocked("실행 잠금을 잡지 못했다")
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


class Integration:
    def __init__(self, repo: Path, home: Path, slug: str, run_id: str, data: dict):
        self.repo, self.home, self.slug, self.run_id = Path(repo), Path(home), slug, run_id
        self.data = data
        self._lock = threading.Lock()
        self._folder = self.home.parent / WORK_FOLDER / run_id / "integration"
        self._hooks = self.home / STATE_FOLDER / "no-hooks"
        self.on_merge: Callable[[int | None], None] | None = None     # 화면에 지금 합치는 이슈를 알린다

    @property
    def branch(self) -> str:
        return self.data["branch"]

    @property
    def base(self) -> str:
        return self.data["base"]

    @property
    def merged(self) -> list[dict]:
        return self.data["merged"]

    @property
    def baseline(self) -> frozenset[str]:
        return frozenset(self.data["baseline_failed"])

    def tip(self) -> str:
        return self.data["tip"]

    def known_branches(self) -> set[str]:
        return {self.branch, *self.data["jobs"]}

    def add_job_branch(self, name: str) -> None:
        with self._lock:
            if name not in self.data["jobs"]:
                self.data["jobs"].append(name)
                self._save()

    def mark_opened(self, url: str) -> None:
        with self._lock:
            self.data.update(state="opened", pr=url)
            self._save()

    def mark_closed(self) -> None:
        """합친 이슈 없이 끝났다. 다음 실행은 새 main 에서 시작한다."""
        with self._lock:
            self.data["state"] = "empty"
            self._save()
        self.remove_folder()

    def _save(self) -> None:
        save_state(self.home, self.slug, self.data)

    def git(self, *args: str, cwd: Path | None = None) -> CmdResult:
        return _git(self.repo if cwd is None else cwd, *args)

    def folder(self) -> Path:
        """호스트만 쓰는 합치기 폴더. 끝을 꺼내 깨끗하게 맞춘다."""
        if not (self._folder / ".git").exists():
            self._folder.parent.mkdir(parents=True, exist_ok=True)
            self.git("worktree", "prune")
            made = self.git("worktree", "add", "-q", "--detach", "--force", str(self._folder), self.tip())
            if made.rc != 0:
                raise RuntimeError(f"합칠 폴더를 만들지 못했다: {made.err[:300]}")
        for step in (("merge", "--abort"), ("reset", "-q", "--hard", self.tip()), ("clean", "-qfdx")):
            self.git(*step, cwd=self._folder)
        return self._folder

    def _check_remote(self) -> None:
        heads = remote_heads(self.repo)
        if heads is None:
            raise RuntimeError("원격을 확인하지 못했다")
        seen = heads.get(self.branch)
        if seen != self.tip():
            raise IntegrationDiverged(f"{self.branch} 의 원격 끝({(seen or '없음')[:7]})이 기록({self.tip()[:7]})과 다르다")

    def merge(self, number: int, job: str, branch: str, acceptance: str,
              project_tests: Callable, run_acceptance: Callable, load_acceptance: Callable[[str], str]) -> MergeResult:
        """합쳐서 시험하고 통과하면 올린다. 잠금 안에서 모델을 부르지 않는다."""
        with self._lock:
            for row in self.merged:
                if row["job"] == job:
                    return MergeResult(True, sha=row["sha"])
            self._check_remote()
            self._tell(number)
            try:
                folder = self.folder()
                done = self._merge_commit(number, job, branch, folder)
                if isinstance(done, MergeResult):
                    return done
                problem = (self._project_problem(project_tests, folder) or
                           self._acceptance_problem(number, job, acceptance, run_acceptance, load_acceptance, folder))
                if problem:
                    return problem
                return self._publish(number, job, done)
            finally:
                self._tell(None)

    def _tell(self, number: int | None) -> None:
        """기록이 고장 나도 합치기는 계속된다."""
        if self.on_merge:
            try:
                self.on_merge(number)
            except Exception:  # noqa: BLE001
                pass

    def _merge_commit(self, number: int, job: str, branch: str, folder: Path) -> str | MergeResult:
        self._hooks.mkdir(parents=True, exist_ok=True)
        done = self.git("-c", f"core.hooksPath={self._hooks}", "-c", "user.name=agent-host", "-c", "user.email=agent-host@example.invalid",
                        "merge", "-q", "--no-ff", "-m", f"이슈 #{number} 을 합친다 (작업 {job})", branch, cwd=folder)
        if done.rc != 0:
            files = self.git("-c", "core.quotepath=false", "diff", "--name-only", "--diff-filter=U", cwd=folder).out.split()
            self.git("merge", "--abort", cwd=folder)
            if not files:
                raise RuntimeError(f"합치지 못했다: {done.err[:300]}")
            return MergeResult(False, "conflict", "통합 브랜치와 충돌한다: " + ", ".join(files))
        return self.git("rev-parse", "HEAD", cwd=folder).out.strip()

    def _project_problem(self, project_tests: Callable, folder: Path) -> MergeResult | None:
        failed, tail, timed_out = project_tests(folder)
        if timed_out:
            return MergeResult(False, "tests", "합친 뒤 프로젝트 시험이 시간 안에 끝나지 않았다")
        new = failed - self.baseline
        if new:
            return MergeResult(False, "tests", "합친 뒤 시험 실패: " + ", ".join(sorted(new)) + "\n" + tail[-TAIL_IN_DETAIL:])
        return None

    def _acceptance_problem(self, number: int, job: str, acceptance: str, run_acceptance: Callable, load_acceptance: Callable, folder: Path) -> MergeResult | None:
        """이 이슈와 먼저 합친 이슈의 인수 시험. 실패한 이슈 번호와 시험 이름만 돌려주고 내용은 넘기지 않는다."""
        for owner, code in ((number, acceptance), *((row["number"], load_acceptance(row["job"])) for row in self.merged)):
            junit = run_acceptance(code, folder)
            if junit is None or not junit.readable or junit.total == 0 or junit.skipped:
                return MergeResult(False, "acceptance", f"합친 뒤 이슈 #{owner} 의 인수 시험을 확인하지 못했다")
            if junit.failed:
                return MergeResult(False, "acceptance", f"합친 뒤 이슈 #{owner} 의 인수 시험 실패: " + ", ".join(junit.failed))
        return None

    def _publish(self, number: int, job: str, sha: str) -> MergeResult:
        # 올린 뒤 기록하기 전에 끊겨도 다음 실행이 알아보도록 먼저 적는다
        self.data["pending"] = {"number": number, "job": job, "sha": sha}
        self._save()
        pushed = self.git("push", "-q", "origin", f"{sha}:refs/heads/{self.branch}")
        heads = remote_heads(self.repo)
        if heads is None:
            return MergeResult(False, "push", "원격을 확인하지 못했다. 다음 실행이 확인한다")
        if heads.get(self.branch) != sha:
            self.data["pending"] = None
            self._save()
            return MergeResult(False, "push", f"통합 브랜치를 올리지 못했다: {pushed.err[:300]}")
        self.data.update(tip=sha, pending=None)
        self.merged.append({"number": number, "job": job, "sha": sha})
        self._save()
        return MergeResult(True, sha=sha)

    def remove_folder(self) -> None:
        if self._folder.exists():
            self.git("worktree", "remove", "--force", str(self._folder))
            shutil.rmtree(self._folder.parent, ignore_errors=True)
            self.git("worktree", "prune")


def _merge_main(integration: Integration, folder: Path) -> tuple[bool, str]:
    """도중에 바뀐 main 을 합쳐 올린다. (충돌 여부, 문제). 충돌하면 합치지 않고 사람에게 넘긴다."""
    if integration.git("fetch", "-q", "origin", "main").rc != 0:
        return False, "원격 main 을 가져오지 못해 합쳐 보지 못했다"
    if integration.git("merge-base", "--is-ancestor", "origin/main", integration.tip(), cwd=folder).rc == 0:
        return False, ""
    integration._hooks.mkdir(parents=True, exist_ok=True)
    done = integration.git("-c", f"core.hooksPath={integration._hooks}", "-c", "user.name=agent-host", "-c", "user.email=agent-host@example.invalid",
                           "merge", "-q", "--no-ff", "-m", "바뀐 main 을 합친다", "origin/main", cwd=folder)
    if done.rc != 0:
        integration.git("merge", "--abort", cwd=folder)
        return True, ""
    sha = integration.git("rev-parse", "HEAD", cwd=folder).out.strip()
    pushed = integration.git("push", "-q", "origin", f"{sha}:refs/heads/{integration.branch}")
    if pushed.rc != 0:
        integration.git("reset", "-q", "--hard", integration.tip(), cwd=folder)
        return False, f"main 을 합친 커밋을 올리지 못했다: {pushed.err[:200]}"
    integration.data["tip"] = sha
    integration._save()
    return False, ""


def _final_failures(integration: Integration, folder: Path, project_tests: Callable, run_acceptance: Callable, load_acceptance: Callable) -> list[str]:
    """합친 전체의 시험. 인수 시험은 이슈 번호와 이름만 적는다."""
    found = []
    failed, _, timed_out = project_tests(folder)
    if timed_out:
        found.append("프로젝트 시험이 시간 안에 끝나지 않았다")
    new = failed - integration.baseline
    if new:
        found.append("프로젝트 시험 실패: " + ", ".join(sorted(new)))
    for row in integration.merged:
        junit = run_acceptance(load_acceptance(row["job"]), folder)
        if junit is None or not junit.readable or junit.total == 0 or junit.skipped:
            found.append(f"이슈 #{row['number']} 의 인수 시험을 확인하지 못했다")
        elif junit.failed:
            found.append(f"이슈 #{row['number']} 의 인수 시험 실패: " + ", ".join(junit.failed))
    return found


def _pr_body(integration: Integration, issues: list[dict], left: list[dict], result: dict) -> str:
    titles = {i["number"]: i.get("title", "") for i in issues}
    trouble = result["final_failed"] or result["main_conflict"] or result["notes"]
    lines = ["상태: 확인 필요" if trouble or result["review"] else "상태: 시험 통과", ""]
    if trouble:
        lines += ["## 먼저 볼 것", ""]
        if result["main_conflict"]:
            lines.append("- 도중에 바뀐 main 과 충돌한다. 합치지 않았으므로 사람이 풀어야 한다")
        lines += [f"- {x}" for x in (*result["notes"], *result["final_failed"])]
        lines.append("")
    if result["review"]:
        lines += ["## 통합 리뷰", "", result["review"], ""]
    lines += ["## 합친 이슈", ""]
    for row in integration.merged:
        parent = integration.git("rev-parse", f"{row['sha']}^1").out.strip()
        lines.append(f"- Closes #{row['number']} {titles.get(row['number'], '')} ([이 이슈의 변경](https://github.com/{integration.slug}/compare/{parent}...{row['sha']}))")
    lines.append("")
    if left:
        lines += ["## 합치지 못한 이슈", ""]
        lines += [f"- #{i['number']} {i.get('title', '')}: {i.get('reason', '')}" for i in left]
        lines.append("")
    lines += ["## 확인한 것", "", "- 합칠 때마다 프로젝트 시험과 앞서 합친 이슈의 인수 시험을 다시 돌렸다", "- 끝에 깨끗한 폴더에서 전체를 다시 돌렸다", "- 병합은 사람이 한다"]
    return "\n".join(lines) + "\n"


def finish_integration(integration: Integration, issues: list[dict], left: list[dict], project_tests: Callable, run_acceptance: Callable,
                       load_acceptance: Callable[[str], str], review: Callable[[str, Path], str], publish: Callable[[str, str, str], str] | None,
                       clean: Callable[[str], str] = lambda text: text) -> dict:
    """최종 시험과 통합 리뷰 뒤 초안 PR 하나를 연다. 병합은 하지 않는다."""
    result: dict = {"url": "", "final_failed": [], "review": "", "main_conflict": False, "notes": [], "error": ""}
    if not integration.merged:
        integration.mark_closed()
        return result
    folder = integration.folder()
    result["main_conflict"], note = _merge_main(integration, folder)
    if note:
        result["notes"].append(note)
    folder = integration.folder()
    result["final_failed"] = _final_failures(integration, folder, project_tests, run_acceptance, load_acceptance)
    summary = "\n\n".join(f"#{i['number']} {i.get('title', '')}\n{i.get('body', '')}".strip() for i in issues)
    try:
        result["review"] = review(summary, integration.folder())
    except Exception as e:  # noqa: BLE001 — 리뷰를 못 해도 PR 은 연다
        result["review"] = f"통합 리뷰를 하지 못했다: {str(e)[:200]}"
    if publish is None:
        return result
    title = f"[자동화] 이슈 {len(integration.merged)}개를 합쳤다: {integration.branch}"
    try:
        url = publish(integration.branch, title, clean(_pr_body(integration, issues, left, result))) or ""
    except Exception as e:  # noqa: BLE001
        url = f"(PR 을 열지 못함: {str(e)[:200]})"
    if url.startswith("http"):
        result["url"] = url
        integration.mark_opened(url)
        integration.remove_folder()
    else:
        result["error"] = url
    return result


def _git(cwd: Path, *args: str) -> CmdResult:
    env = safe_env(GIT_TERMINAL_PROMPT="0", SSH_ASKPASS="", GCM_INTERACTIVE="never")
    return run_cmd(["git", *args], cwd=cwd, timeout=GIT_TIMEOUT, env=env)


def _state_path(home: Path, slug: str) -> Path:
    return Path(home) / STATE_FOLDER / f"{_name(slug)}.json"


def save_state(home: Path, slug: str, data: dict) -> None:
    path = _state_path(home, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def _resume(repo: Path, home: Path, slug: str, run_id: str, data: dict) -> Integration:
    """끊긴 실행의 통합 브랜치를 잇는다. 끝나지 못한 push 는 원격을 보고 판단한다."""
    heads = remote_heads(repo)
    if heads is None:
        raise RuntimeError("원격을 확인하지 못했다")
    seen, pending = heads.get(data["branch"]), data.get("pending")
    if pending and seen == pending["sha"]:
        data["merged"].append({k: pending[k] for k in ("number", "job", "sha")})
        data["tip"] = seen
    if seen != data["tip"]:
        raise IntegrationDiverged(f"{data['branch']} 의 원격 끝({(seen or '없음')[:7]})이 기록({data['tip'][:7]})과 다르다")
    data["pending"] = None
    save_state(home, slug, data)
    _git(repo, "fetch", "-q", "origin", data["branch"])     # 합칠 때 쓸 커밋이 이 폴더에 있게 한다
    return Integration(repo, home, slug, run_id, data)


def open_integration(repo: Path, home: Path, slug: str, run_id: str, project_tests: Callable) -> Integration:
    """이어 갈 브랜치가 있으면 잇고, 없으면 지금 main 에서 새로 만들어 올린다."""
    repo, home = Path(repo), Path(home)
    path = _state_path(home, slug)
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("state") == "open":
            return _resume(repo, home, slug, run_id, data)
    fetched = _git(repo, "fetch", "-q", "origin", "main")
    if fetched.rc != 0:
        raise RuntimeError(f"원격 main 을 가져오지 못했다: {fetched.err[:300]}")
    base = _git(repo, "rev-parse", "origin/main").out.strip()
    branch = f"auto/{run_id}"
    data = {"state": "open", "branch": branch, "base": base, "tip": base, "baseline_failed": [], "merged": [], "jobs": [], "pending": None, "pr": None}
    integration = Integration(repo, home, slug, run_id, data)
    failed, _, _ = project_tests(integration.folder())
    data["baseline_failed"] = sorted(failed)
    pushed = _git(repo, "push", "-q", "origin", f"{base}:refs/heads/{branch}")
    if pushed.rc != 0:
        raise RuntimeError(f"통합 브랜치를 올리지 못했다: {pushed.err[:300]}")
    save_state(home, slug, data)
    return integration
