"""통합 브랜치: 끝난 작업을 브랜치 하나에 차례로 합쳐 다시 시험한다. 모델을 부르지 않는다.

이슈별 PR 이 서로 겹치는 문제(11/07 #35 · #36 · #37)를 사람이 보기 전에 처리한다.
통합 브랜치의 끝은 언제나 시험을 통과한 커밋이다. 실패하면 합친 커밋을 버리므로 브랜치가 움직이지 않는다.
상태 파일이 실행을 넘어 살아 있어, 끊긴 뒤 새 실행이 같은 브랜치를 잇는다.
첫 합치기 전에는 원격에 아무것도 올리지 않고 시험도 돌리지 않는다. 이슈 없는 회차가 흔적을 남기지 않게 한다.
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

from agent_host.jobs.proc import CmdResult, git_env, run_cmd
from agent_host.jobs.records import _pid_alive, _process_started, replace_file
from agent_host.jobs.safety import remote_heads

GIT_TIMEOUT = 300
STATE_FOLDER = "integration"
WORK_FOLDER = "job-work"
TAIL_IN_DETAIL = 1500


class RunLocked(RuntimeError):
    """같은 저장소에 살아 있는 실행이 있다."""


class IntegrationDiverged(RuntimeError):
    """통합 브랜치의 원격 끝이 기록과 다르다. 사람이 고쳤을 수 있으므로 덮어쓰지 않고 멈춘다."""


class RetryLater(RuntimeError):
    """원격이 잠깐 끊긴 것처럼 작업자가 고칠 수 없는 실패. 맡은 기록을 두어 다음 실행이 합치기부터 잇는다."""


@dataclass(frozen=True)
class MergeResult:
    ok: bool
    kind: str = ""      # conflict · tests · acceptance · push
    detail: str = ""    # 작업자에게 넘겨도 되는 글. 인수 시험 내용을 넣지 않는다
    sha: str = ""
    owner: int | None = None     # 인수 시험이 실패한 이슈
    owner_job: str = ""
    failed: tuple[str, ...] = ()
    private: str = ""    # 실패 원문. 시험 코드가 섞여 있어 판정에만 넘긴다


def _name(slug: str) -> str:
    return slug.replace("/", "--")


def _lock_alive(path: Path) -> tuple[bool, object]:
    try:
        seen = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, None
    if not isinstance(seen, dict):
        return False, None
    owner = seen.get("pid")
    return _pid_alive(owner) and (seen.get("started") is None or _process_started(owner) == seen.get("started")), owner


def run_lock(home: Path, slug: str):
    """저장소당 실행 하나."""
    return hold_lock(Path(home) / STATE_FOLDER / f"{_name(slug)}.lock", "이 저장소의 다른 실행이 돌고 있다", RunLocked)


@contextmanager
def hold_lock(path: Path, busy: str, error: type[RunLocked] = RunLocked) -> Iterator[None]:
    """프로세스 하나만 잡는 잠금. 죽은 프로세스의 잠금은 넘겨받는다. 내용을 다 쓴 파일만 제자리에 놓아 반쯤 쓴 잠금을 죽은 것으로 보지 않게 한다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pid = os.getpid()
    token = secrets.token_hex(8)
    body = json.dumps({"pid": pid, "started": _process_started(pid), "token": token})
    temp = path.with_name(f"{path.name}.{token}.tmp")
    temp.write_text(body, encoding="utf-8")
    try:
        for _ in range(3):
            try:
                os.link(temp, path)     # 있으면 실패한다
                break
            except FileExistsError:
                alive, owner = _lock_alive(path)
                if alive:
                    raise error(f"{busy}(프로세스 {owner})") from None
                # 치운 것이 그 사이 다른 실행이 잡은 새 잠금이면 돌려놓는다
                moved = path.with_name(f"{path.name}.{token}.old")
                try:
                    os.replace(path, moved)
                except OSError:
                    continue
                if _lock_alive(moved)[0]:
                    try:
                        os.link(moved, path)
                    finally:
                        moved.unlink(missing_ok=True)
                    raise error(busy) from None
                moved.unlink(missing_ok=True)
        else:
            raise error("잠금을 잡지 못했다")
    finally:
        temp.unlink(missing_ok=True)
    try:
        yield
    finally:
        _release(path, token)


# 11/12: 다른 스레드가 잠금 파일을 읽는 순간에는 Windows 가 읽기 · 지우기를 막는다(WinError 32).
# 한 번에 포기하면 잠금이 남아 다른 쪽이 10초 기다린 뒤 RunLocked 로 끝났다(대기열 항목을 잃음). 잠깐씩 다시 한다.
RELEASE_WAITS = (0.02, 0.05, 0.1, 0.2, 0.5, 1)


def _release(path: Path, token: str) -> None:
    import time

    for wait in (*RELEASE_WAITS, None):
        try:
            try:
                mine = json.loads(path.read_text(encoding="utf-8")).get("token") == token
            except FileNotFoundError:
                return
            except ValueError:
                return     # 반쯤 쓴 남의 잠금이다. 지우지 않는다
            if mine:     # 남의 잠금은 지우지 않는다
                path.unlink(missing_ok=True)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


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

    def waive(self, job: str, names, by: int, reason: str) -> None:
        """판정이 구현을 가정했다고 본 앞 이슈의 시험을 뺀다. PR 맨 위에 적어 사람이 확인한다."""
        with self._lock:
            self.data.setdefault("waived", {}).setdefault(job, []).append({"names": sorted(names), "by": by, "reason": reason})
            self._save()

    def waived_names(self, job: str) -> set[str]:
        return {n for row in self.data.get("waived", {}).get(job, []) for n in row["names"]}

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
        save_state(self.home, self.slug, self.data)     # 주인은 data["owner"] 로 고른다

    def git(self, *args: str, cwd: Path | None = None) -> CmdResult:
        return _git(self.repo if cwd is None else cwd, *args)

    def folder(self) -> Path:
        """호스트만 쓰는 합치기 폴더. 끝을 꺼내 깨끗하게 맞춘다. 맞추지 못하면 버린 커밋 위에 합치게 되므로 멈춘다."""
        if not (self._folder / ".git").exists():
            self._folder.parent.mkdir(parents=True, exist_ok=True)
            self.git("worktree", "prune")
            made = self.git("worktree", "add", "-q", "--detach", "--force", str(self._folder), self.tip())
            if made.rc != 0:
                raise RetryLater(f"합칠 폴더를 만들지 못했다: {made.err[:300]}")
        self.git("merge", "--abort", cwd=self._folder)
        self.git("reset", "-q", "--hard", self.tip(), cwd=self._folder)
        self.git("clean", "-qfdx", cwd=self._folder)
        if self.git("rev-parse", "HEAD", cwd=self._folder).out.strip() != self.tip():
            raise RetryLater("합칠 폴더를 통합 브랜치 끝으로 맞추지 못했다")
        return self._folder

    def _settle_remote(self) -> None:
        """원격 끝을 기록과 맞춘다. 올린 뒤 답을 못 받은 push 는 여기서 알아본다."""
        heads = remote_heads(self.repo)
        if heads is None:
            raise RetryLater("원격을 확인하지 못했다")
        _settle(self.data, heads.get(self.branch))
        self._save()

    def merge(self, number: int, job: str, commit: str, acceptance: str,
              project_tests: Callable, run_acceptance: Callable, load_acceptance: Callable[[str], str]) -> MergeResult:
        """합쳐서 시험하고 통과하면 올린다. 잠금 안에서 모델을 부르지 않는다."""
        with self._lock:
            self._settle_remote()
            for row in self.merged:
                if row["job"] == job:
                    return MergeResult(True, sha=row["sha"])
            self._tell(number)
            try:
                if not self.data.get("baseline_done"):
                    failed, _, _ = project_tests(self.folder())
                    self.data.update(baseline_failed=sorted(failed), baseline_done=True)
                    self._save()
                folder = self.folder()
                done = self._merge_commit(number, job, commit, folder)
                if isinstance(done, MergeResult):
                    return done
                problem = (self._project_problem(project_tests, folder) or
                           self._acceptance_problem(number, acceptance, run_acceptance, load_acceptance, folder, job))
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

    def _commit_args(self) -> tuple[str, ...]:
        self._hooks.mkdir(parents=True, exist_ok=True)
        return ("-c", f"core.hooksPath={self._hooks}", "-c", "user.name=agent-host", "-c", "user.email=agent-host@example.invalid")

    def _merge_commit(self, number: int, job: str, commit: str, folder: Path) -> str | MergeResult:
        done = self.git(*self._commit_args(), "merge", "-q", "--no-ff", "-m", f"이슈 #{number} 을 합친다 (작업 {job})", commit, cwd=folder)
        if done.rc != 0:
            files = self.git("-c", "core.quotepath=false", "diff", "--name-only", "--diff-filter=U", cwd=folder).out.splitlines()
            self.git("merge", "--abort", cwd=folder)
            if not files:
                raise RetryLater(f"합치지 못했다: {done.err[:300]}")
            return MergeResult(False, "conflict", "통합 브랜치와 충돌한다: " + ", ".join(files))
        return self.git("rev-parse", "HEAD", cwd=folder).out.strip()

    def _new_failures(self, failed: frozenset[str]) -> set[str]:
        """기준에 있던 실패를 뺀다. `(시험 명령 실패)` 같은 전체 실패는 무엇이 깨졌는지 모르므로 빼지 않는다."""
        return {name for name in failed if name.startswith("(") or name not in self.baseline}

    def _project_problem(self, project_tests: Callable, folder: Path) -> MergeResult | None:
        failed, tail, timed_out = project_tests(folder)
        if timed_out:
            return MergeResult(False, "tests", "합친 뒤 프로젝트 시험이 시간 안에 끝나지 않았다")
        new = self._new_failures(failed)
        if new:
            return MergeResult(False, "tests", "합친 뒤 시험 실패: " + ", ".join(sorted(new)) + "\n" + tail[-TAIL_IN_DETAIL:])
        return None

    def _acceptance_problem(self, number: int, acceptance: str, run_acceptance: Callable, load_acceptance: Callable, folder: Path,
                            job: str = "") -> MergeResult | None:
        """이 이슈와 먼저 합친 이슈의 인수 시험. 작업자에게는 실패한 이슈 번호와 시험 이름만 넘긴다."""
        for owner, owner_job, code in ((number, job, acceptance), *((row["number"], row["job"], load_acceptance(row["job"])) for row in self.merged)):
            junit = run_acceptance(code, folder)
            problem = _acceptance_verdict(junit, self.waived_names(owner_job))
            if problem is None:
                continue
            failed = tuple(f for f in (junit.failed if junit else ()) if f.split("[")[0] not in self.waived_names(owner_job))
            if not failed:
                return MergeResult(False, "acceptance", f"합친 뒤 이슈 #{owner} 의 인수 시험을 확인하지 못했다", owner=owner, owner_job=owner_job)
            return MergeResult(False, "acceptance", f"합친 뒤 이슈 #{owner} 의 인수 시험 실패: " + ", ".join(failed),
                               owner=owner, owner_job=owner_job, failed=failed, private=junit.details)
        return None

    def _publish(self, number: int | None, job: str | None, sha: str) -> MergeResult:
        # 올린 뒤 기록하기 전에 끊겨도 다음 확인이 알아보도록 먼저 적는다
        self.data["pending"] = {"number": number, "job": job, "sha": sha}
        self._save()
        pushed = self.git("push", "-q", "origin", f"{sha}:refs/heads/{self.branch}")
        heads = remote_heads(self.repo)
        if heads is None:
            return MergeResult(False, "push", "원격을 확인하지 못했다. 다음 확인 때 판단한다")
        if heads.get(self.branch) != sha:
            self.data["pending"] = None
            self._save()
            return MergeResult(False, "push", f"통합 브랜치를 올리지 못했다: {pushed.err[:300]}")
        _settle(self.data, sha)
        self._save()
        return MergeResult(True, sha=sha)

    def remove_folder(self) -> None:
        if self._folder.exists():
            self.git("worktree", "remove", "--force", str(self._folder))
            shutil.rmtree(self._folder.parent, ignore_errors=True)
            self.git("worktree", "prune")


def _acceptance_verdict(junit, waived: set[str]) -> str | None:
    """인수 시험 결과의 문제. 판정이 뺀 시험의 실패는 문제가 아니지만, 빼고 나서 남은 시험이 없으면 확인하지 못한 것이다."""
    if junit is None or not junit.readable or junit.total == 0 or junit.skipped:
        return "확인하지 못했다"
    hit = [f for f in junit.failed if f.split("[")[0] in waived]
    if len(junit.failed) > len(hit):
        return "실패"
    if hit and junit.total - len(hit) <= 0:
        return "확인하지 못했다"
    return None


def _settle(data: dict, seen: str | None) -> None:
    """원격 끝(seen)으로 기록을 맞춘다. 끝나지 못한 push 가 올라갔으면 반영하고, 아니면 버린다. 그 밖의 차이는 사람이 고친 것이다."""
    pending = data.get("pending")
    if pending and seen == pending["sha"]:
        if pending.get("job"):
            data["merged"].append({k: pending[k] for k in ("number", "job", "sha")})
        data["tip"] = seen
    data["pending"] = None
    pushed = bool(data["merged"]) or data["tip"] != data["base"]
    if seen == data["tip"] or (seen is None and not pushed):     # 첫 합치기 전에는 원격에 브랜치가 없다
        return
    raise IntegrationDiverged(f"{data['branch']} 의 원격 끝({(seen or '없음')[:7]})이 기록({data['tip'][:7]})과 다르다")


def _merge_main(integration: Integration, folder: Path) -> tuple[bool, str]:
    """도중에 바뀐 main 을 합쳐 올린다. (충돌 여부, 문제). 충돌하면 합치지 않고 사람에게 넘긴다."""
    if integration.git("fetch", "-q", "origin", "main").rc != 0:
        return False, "원격 main 을 가져오지 못해 합쳐 보지 못했다"
    if integration.git("merge-base", "--is-ancestor", "origin/main", integration.tip(), cwd=folder).rc == 0:
        return False, ""
    done = integration.git(*integration._commit_args(), "merge", "-q", "--no-ff", "-m", "바뀐 main 을 합친다", "origin/main", cwd=folder)
    if done.rc != 0:
        integration.git("merge", "--abort", cwd=folder)
        return True, ""
    sha = integration.git("rev-parse", "HEAD", cwd=folder).out.strip()
    result = integration._publish(None, None, sha)
    if not result.ok:
        integration.git("reset", "-q", "--hard", integration.tip(), cwd=folder)
        return False, f"main 을 합친 커밋을 올리지 못했다: {result.detail[:200]}"
    return False, ""


def _final_failures(integration: Integration, folder: Path, project_tests: Callable, run_acceptance: Callable, load_acceptance: Callable) -> list[str]:
    """합친 전체의 시험. 인수 시험은 이슈 번호와 이름만 적는다."""
    found = []
    failed, _, timed_out = project_tests(folder)
    if timed_out:
        found.append("프로젝트 시험이 시간 안에 끝나지 않았다")
    new = integration._new_failures(failed)
    if new:
        found.append("프로젝트 시험 실패: " + ", ".join(sorted(new)))
    for row in integration.merged:
        junit = run_acceptance(load_acceptance(row["job"]), folder)
        waived = integration.waived_names(row["job"])
        problem = _acceptance_verdict(junit, waived)
        if problem == "확인하지 못했다":
            found.append(f"이슈 #{row['number']} 의 인수 시험을 확인하지 못했다")
        elif problem:
            found.append(f"이슈 #{row['number']} 의 인수 시험 실패: " + ", ".join(f for f in junit.failed if f.split("[")[0] not in waived))
    return found


def _pr_body(integration: Integration, issues: list[dict], left: list[dict], result: dict) -> str:
    titles = {i["number"]: i.get("title", "") for i in issues}
    numbers = {row["job"]: row["number"] for row in integration.merged}
    waived = [f"판정이 이슈 #{numbers.get(job, '?')} 의 인수 시험 {', '.join(w['names'])} 을 #{w['by']} 이 바꾼 구현을 가정한 시험으로 보고 빼고 합쳤다: {w['reason']}"
              for job, rows in integration.data.get("waived", {}).items() for w in rows]
    result = {**result, "notes": [*result["notes"], *waived]}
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
                       clean: Callable[[str], str] = lambda text: text, preface: str = "", publish_pr: bool = True) -> dict:
    """최종 시험과 통합 리뷰 뒤 초안 PR 하나를 연다. 병합은 하지 않는다.
    preface 는 PR 본문 맨 위 글이다. publish_pr 이 거짓이면 시험과 리뷰만 하고 브랜치를 열어 둔다(«끝에 하나»의 중간 덩어리)."""
    result: dict = {"url": "", "final_failed": [], "review": "", "main_conflict": False, "notes": [], "error": ""}
    if not integration.merged:
        integration.mark_closed()
        return result
    try:
        integration._settle_remote()     # 시험한 커밋과 PR 의 끝이 같아야 «확인한 것»이 맞는 말이 된다
    except (IntegrationDiverged, RetryLater) as e:
        result["error"] = str(e)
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
    if publish is None or not publish_pr:
        return result
    title = f"[자동화] 이슈 {len(integration.merged)}개를 합쳤다: {integration.branch}"
    try:
        body = _pr_body(integration, issues, left, result)
        url = publish(integration.branch, title, clean(f"{preface}\n\n{body}" if preface else body)) or ""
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
    return run_cmd(["git", *args], cwd=cwd, timeout=GIT_TIMEOUT, env=git_env())


def state_path(home: Path, slug: str, owner: str | None = None) -> Path:
    """묶음 주인마다 파일 하나다(11/11 대기열 설계). 주인이 없으면 터미널 밤 실행의 공용 파일이다."""
    return Path(home) / STATE_FOLDER / (f"{_name(slug)}--{owner}.json" if owner else f"{_name(slug)}.json")


def save_state(home: Path, slug: str, data: dict) -> None:
    path = state_path(home, slug, data.get("owner"))
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    replace_file(temp, path)


def _resume(repo: Path, home: Path, slug: str, run_id: str, data: dict) -> Integration:
    """끊긴 실행의 통합 브랜치를 잇는다. 끝나지 못한 push 는 원격을 보고 판단한다."""
    heads = remote_heads(repo)
    if heads is None:
        raise RuntimeError("원격을 확인하지 못했다")
    _settle(data, heads.get(data["branch"]))
    save_state(home, slug, data)
    if data["branch"] in heads:
        _git(repo, "fetch", "-q", "origin", data["branch"])     # 합칠 때 쓸 커밋이 이 폴더에 있게 한다
    return Integration(repo, home, slug, run_id, data)


def _adopt_shared(home: Path, slug: str, owner: str) -> None:
    """11/10 까지는 방향도 공용 파일에 상태를 두었다. 그 방향이 열어 둔 상태면 자기 파일로 옮긴다."""
    shared = state_path(home, slug)
    try:
        data = json.loads(shared.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if data.get("state") == "open" and data.get("direction") == owner:
        save_state(home, slug, {**data, "owner": owner})
        shared.unlink(missing_ok=True)


def open_integration(repo: Path, home: Path, slug: str, run_id: str, start: str | None = None, branch: str | None = None, owner: str | None = None) -> Integration:
    """이어 갈 브랜치가 있으면 잇고, 없으면 지금 main(또는 start 커밋)을 기준으로 정한다. 원격에는 첫 합치기 때 올린다.
    start · branch 는 방향의 덩어리가 앞 덩어리 끝에서 이어 가거나 방향 브랜치를 쓸 때 준다(11/08)."""
    repo, home = Path(repo), Path(home)
    path = state_path(home, slug, owner)
    if owner and not path.exists():
        _adopt_shared(home, slug, owner)
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("state") == "open":
            data["owner"] = owner
            return _resume(repo, home, slug, run_id, data)
    fetched = _git(repo, "fetch", "-q", "origin", "main")
    if fetched.rc != 0:
        raise RuntimeError(f"원격 main 을 가져오지 못했다: {fetched.err[:300]}")
    base = start or _git(repo, "rev-parse", "origin/main").out.strip()
    data = {"state": "open", "branch": branch or f"auto/{run_id}", "base": base, "tip": base, "baseline_failed": [], "baseline_done": False, "merged": [], "jobs": [], "pending": None, "pr": None, "direction": owner, "owner": owner}
    save_state(home, slug, data)
    return Integration(repo, home, slug, run_id, data)
