"""밤샘 작업 명령.

    python -m agent_host.jobs run --repo <경로> --issue <파일> [--job-id 7] [--model haiku]
    python -m agent_host.jobs resume <번호> --repo <경로>
    python -m agent_host.jobs status <번호> --repo <경로>
    python -m agent_host.jobs decide <번호> approve|fix|discard --repo <경로>
    python -m agent_host.jobs night --repo <경로> --github <소유자/이름> [--publish] [--limit 10]   본인이 ai:승인 을 붙인 이슈를 모두 처리한다
    python -m agent_host.jobs report <실행 번호>   실행 보고서를 기록에서 다시 만든다

쓰는 조건: 본인이 맡긴 작업 · 본인 PC · 본인 로그인(설계 4절). 끝 코드 75 는 사용 한도로 멈춘 것이고 resume 으로 이어 간다.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from types import SimpleNamespace
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from agent_host.jobs.cli_worker import CliWorker, LimitReached
from agent_host.jobs.graph import build_graph, decide, job_status, resume_job, run_job
from agent_host.jobs.integration import (Integration, IntegrationDiverged, RunLocked, finish_integration, hold_lock, open_integration, run_lock,
                                         state_path as integration_state_path)
from agent_host.jobs.proc import run_cmd
from agent_host.jobs.progress import ProgressLog
from agent_host.jobs.queue import APPROVED, NIGHT_LIMIT, GhCli, parse_after, run_night
from agent_host.jobs.sealing import checkpoint_serde, load_sealer
from agent_host.jobs.records import (SUMMARY_LIMIT, JobRecords, RunRecords, _process_started, crash_kind, default_masker, jobs_home, mark_dead_runs,
                                     private_dir_for, replace_file)
from agent_host.jobs.repo_queue import finish, pause_direction, put_back, runner_lock_path, runner_path, take_next
from agent_host.jobs.report import write_report
from agent_host.jobs.safety import deny_rules
from agent_host.jobs.steps import JobSteps, Models, place_refs

EXIT_LIMIT = 75
HEARTBEAT_SEC = 15
MAX_PARALLEL = 3
REVIEW_ISSUE_CHARS = 3000
CHECKPOINT_WAIT_SEC = 30     # 동시에 도는 작업의 쓰기를 기다린다. 기본 5초는 11/07 측정에서 database is locked 로 끝났다
WORK_FOLDER = "job-work"


from agent_host.jobs.awake import keep_awake  # noqa: E402
from agent_host.jobs.chief import Chief  # noqa: E402
from agent_host.jobs.direction import Direction, DirectionLocked, publish_chunk  # noqa: E402
from agent_host.jobs.direction_loop import STOP_FILE, ChunkResult, ChunkStart, Deps, step  # noqa: E402
from agent_host.jobs.flutter_tests import detect_test_cmds, has_flutter  # noqa: E402
from agent_host.jobs.intake import review_draft  # noqa: E402

LOCK_WAIT_SEC = 60
CHIEF_TURNS = 60
UNKNOWN_LIMIT_WAIT_SEC = 1800


def new_run_id() -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def gh_draft_pr(repo: Path):
    """GitHub 초안 PR 을 연다. 병합은 하지 않는다."""
    def publish(branch: str, title: str, body: str) -> str:
        done = run_cmd(["gh", "pr", "create", "--draft", "--head", branch, "--title", title, "--body", body], cwd=repo, timeout=120)
        return done.out.strip() or f"(PR 을 열지 못함: {done.err[:200]})"
    return publish


def gh_integration_pr(repo: Path):
    """통합 브랜치에서 main 으로 가는 초안 PR 을 연다. 병합은 사람이 한다."""
    def publish(branch: str, title: str, body: str) -> str:
        # 앞 실행이 PR 을 연 직후 끊겼으면 이미 있다. 또 만들면 실패만 반복된다
        found = run_cmd(["gh", "pr", "list", "--head", branch, "--state", "open", "--json", "url", "--jq", ".[0].url"], cwd=repo, timeout=120).out.strip()
        if found.startswith("http"):
            return found
        done = run_cmd(["gh", "pr", "create", "--draft", "--base", "main", "--head", branch, "--title", title, "--body", body], cwd=repo, timeout=120)
        return done.out.strip() or f"(PR 을 열지 못함: {done.err[:200]})"
    return publish


def gh_ready(repo: Path):
    """아침에 승인하면 초안을 리뷰 가능 상태로 바꾼다. 병합은 사람이 한다."""
    def ready(branch: str) -> str:
        return run_cmd(["gh", "pr", "ready", branch], cwd=repo, timeout=120).out
    return ready


def link_issue(publish, number: int):
    """PR 본문에 이슈를 잇는다. 완료한 작업만 병합할 때 이슈를 닫는다."""
    def linked(branch: str, title: str, body: str) -> str:
        head = f"Closes #{number}" if body.startswith("상태: 완료") else f"관련 이슈: #{number}"
        return publish(branch, title, f"{head}\n\n{body}")
    return linked


def repo_slug(repo: Path) -> str | None:
    """origin 주소의 소유자/이름."""
    url = run_cmd(["git", "remote", "get-url", "origin"], cwd=repo, timeout=30).out.strip()
    found = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return found.group(1) if found else None


def job_id_for(item: dict, slug: str) -> str:
    """승인 한 번이 작업 한 회차다. 저장소가 다르거나 다시 승인하면 다른 작업이다. 같은 승인이면 멈췄던 작업을 이어 간다."""
    seed = f"{slug}|{item['number']}|{item.get('approved_at')}|{item['text']}"
    return f"issue-{item['number']}-{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:8]}"


def read_acceptance(home: Path, job_id: str) -> str:
    """끝난 작업의 인수 시험을 체크포인트에서 읽는다. 합친 뒤 다시 돌릴 때만 메모리에 둔다."""
    return read_job_value(home, job_id, "acceptance")


def read_job_value(home: Path, job_id: str, key: str) -> str:
    """끝난 작업의 상태 값(인수 시험 · 이슈 글)을 체크포인트에서 읽는다."""
    conn = sqlite3.connect(home / "checkpoints.db", check_same_thread=False, timeout=CHECKPOINT_WAIT_SEC)
    try:
        saved = SqliteSaver(conn, serde=checkpoint_serde(load_sealer(home))).get({"configurable": {"thread_id": str(job_id)}})
    finally:
        conn.close()
    value = (saved or {}).get("channel_values", {}).get(key)
    if not value:
        raise RuntimeError(f"작업 {job_id} 의 {key} 를 찾지 못했다")
    return value


def open_graph(job_id: str, repo: Path, models: Models, publish, home: Path | None = None, worker=None, test_cmd=None, ready=None, run_records=None,
               integration: Integration | None = None, number: int | None = None, refs: Path | None = None, test_cmds=None):
    home = home or jobs_home()
    job_dir = home / str(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    private = private_dir_for(job_dir)
    legacy = (job_dir / "worktree" / ".git").exists()     # 작업 폴더가 기록 폴더 안에 있는 옛 작업
    worker = worker or CliWorker(settings=deny_rules(job_dir, Path.home(), repo, private_dir=private, jobs_root=None if legacy else home))
    sealer = load_sealer(home)
    records = JobRecords(job_dir, private, default_masker(extra=[str(Path(repo).resolve())]),
                         run_id=run_records.id if run_records else None, on_failure=run_records.count_failure if run_records else None, sealer=sealer)
    steps = JobSteps(repo, job_dir, str(job_id), worker, models, test_cmd=test_cmd, publish=publish, ready=ready, records=records,
                     work_dir=home.parent / WORK_FOLDER / str(job_id), integration=integration, number=number, load_acceptance=lambda job: read_acceptance(home, job),
                     load_issue=lambda job: read_job_value(home, job, "issue"), refs=refs, test_cmds=test_cmds)
    conn = sqlite3.connect(home / "checkpoints.db", check_same_thread=False, timeout=CHECKPOINT_WAIT_SEC)
    return build_graph(steps, SqliteSaver(conn, serde=checkpoint_serde(sealer)), log=ProgressLog(job_dir, records=records)), job_dir


def make_night_runner(repo: Path, models: Models, home: Path, publish=None, worker=None, test_cmd=None, ready=None, slug: str = "", run_records=None,
                      integration: Integration | None = None, refs: Path | None = None, test_cmds=None):
    """이슈 하나를 끝 상태까지 돌리는 함수. 같은 승인으로 멈췄던 작업은 처음부터 하지 않고 이어 가고, 끝난 작업은 다시 돌리지 않는다."""
    def run(item: dict) -> dict:
        job_id = job_id_for(item, slug)
        if run_records:
            run_records.link_job(item["number"], job_id, item.get("title", ""))
        linked = link_issue(publish, item["number"]) if publish else None
        graph, job_dir = open_graph(job_id, repo, models, linked, home=home, worker=worker, test_cmd=test_cmd, ready=ready, run_records=run_records,
                                    integration=integration, number=item["number"], refs=refs, test_cmds=test_cmds)
        st = job_status(graph, job_id)
        try:
            if st.get("next") and not st.get("waiting"):
                resume_job(graph, job_id)
            elif not st.get("next"):
                run_job(graph, job_id, item["text"])
        except LimitReached:
            raise
        except Exception as e:
            JobRecords(job_dir, private_dir_for(job_dir), default_masker(extra=[str(Path(repo).resolve())])).add_problem(
                crash_kind(str(e)), "run", st.get("attempts") or 0, str(e)[:SUMMARY_LIMIT])
            raise
        st = job_status(graph, job_id)
        detail = f"시도 {st.get('attempts', 0)}회" + (f"\n{st['feedback']}" if st.get("feedback") else "")
        return {"status": st["status"], "detail": detail if st["status"] != "needs_info" else (st.get("feedback") or ""), "url": st.get("url") or ""}
    return run


def end_status(report: dict) -> str:
    return "stopped" if report["limit_reset_at"] or report["stopped"] or report["left"] else "done"


def run_steps(repo: Path, home: Path, models: Models, run_id: str, test_cmd, test_cmds=None, refs: Path | None = None) -> JobSteps:
    """작업 하나에 딸리지 않는 시험과 통합 리뷰. 기록은 작업과 같은 형식으로 남는다."""
    name = f"integration-{run_id}"
    job_dir = home / name
    job_dir.mkdir(parents=True, exist_ok=True)
    private = private_dir_for(job_dir)
    worker = CliWorker(settings=deny_rules(job_dir, Path.home(), repo, private_dir=private, jobs_root=home))
    records = JobRecords(job_dir, private, default_masker(extra=[str(Path(repo).resolve())]))
    return JobSteps(repo, job_dir, name, worker, models, test_cmd=test_cmd, records=records, work_dir=home.parent / WORK_FOLDER / name, test_cmds=test_cmds, refs=refs)


def read_issue_text(gh, repo: str, number: int, run: RunRecords) -> dict:
    """통합 리뷰와 PR 에 쓸 제목과 본문. 못 읽어도 끝내기를 멈추지 않는다."""
    try:
        issue = gh.issue(repo, number)
        return {"number": number, "title": issue.get("title") or "", "body": (issue.get("body") or "")[:REVIEW_ISSUE_CHARS]}
    except Exception:  # noqa: BLE001
        run.count_failure()
        return {"number": number, "title": (run.data.get("titles") or {}).get(str(number), "")}


def close_integration(a, gh, run: RunRecords, integration: Integration, report: dict, steps: JobSteps, home: Path) -> None:
    """모두 끝났으면 초안 PR 하나로 마무리한다. 합치지 못한 이슈는 이유와 함께 적는다."""
    numbers = [m["number"] for m in integration.merged]
    issues = [read_issue_text(gh, a.github, n, run) for n in numbers]     # 앞 실행에서 합친 이슈는 이번 실행 기록에 없다
    left = [{"number": r["number"], "title": r.get("title", ""), "reason": r.get("reason") or word}
            for key, word in (("gave_up", "포기"), ("blocked", "막힘"), ("failed", "실패"), ("skipped", "건너뜀")) for r in report[key] if "number" in r and r["number"] not in numbers]
    base = integration.base
    result = finish_integration(integration, issues, left, steps._project_tests, steps._run_acceptance, lambda job: read_acceptance(home, job),
                                lambda text, folder: steps.review_integration(text, folder, base), gh_integration_pr(a.repo) if a.publish else None, clean=steps.records.masker.clean)
    run.set_integration(merged=numbers, rows=list(integration.merged), pr=result["url"] or None, final_failed=result["final_failed"], review=result["review"], main_conflict=result["main_conflict"], error=result["error"])
    run.event("integration_end", note=result["url"] or result["error"])
    if result["url"]:
        for n in numbers:
            try:
                gh.comment(a.github, n, f"통합 PR 에 합쳤다: {result['url']}")
            except Exception:  # noqa: BLE001 — 댓글 실패로 실행을 끝내지 않는다
                run.count_failure()
        print(f"초안 PR: {result['url']}")
    elif result["error"]:
        print(result["error"])


def night(a, models: Models) -> int:
    try:
        after = parse_after(a.after or [])
    except ValueError as e:
        print(e)
        return 2
    if not 1 <= a.parallel <= MAX_PARALLEL:
        print(f"--parallel 은 1 ~ {MAX_PARALLEL} 이다")
        return 2
    gh = GhCli()
    home = jobs_home()
    slug = repo_slug(a.repo)
    if slug is None or slug.lower() != a.github.lower():
        print(f"--repo 의 원격({slug})과 --github({a.github})이 다르다. 다른 저장소의 이슈를 이 폴더에서 처리하지 않는다")
        return 2
    try:
        with run_lock(home, slug):
            return _night_locked(a, models, gh, home, slug, after)[0]
    except RunLocked as e:
        print(e)
        return 2


def _night_locked(a, models: Models, gh, home: Path, slug: str, after: dict[int, set[int]], chosen: list[dict] | None = None,
                  owner: str | None = None) -> tuple[int, dict]:
    """(종료 코드, run_night 보고). chosen 을 주면 라벨 대신 그 이슈만 돌린다(앱의 «이슈 맡기기», 11/11). owner 는 통합 상태의 주인이다."""
    for dead in mark_dead_runs(home):
        write_report(home / "runs" / dead, home)
    run = RunRecords(home, new_run_id(), default_masker(extra=[str(a.repo.resolve())]))
    start_commit = run_cmd(["git", "rev-parse", "origin/main"], cwd=a.repo, timeout=30).out.strip()
    runner_commit = run_cmd(["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, timeout=30).out.strip()
    run.start(a.github, {"designer": models.designer, "worker": models.worker, "judge": models.judge, "acceptance": models.acceptance}, start_commit, runner_commit)
    stop_beat = threading.Event()

    def beat() -> None:
        while not stop_beat.wait(HEARTBEAT_SEC):
            run.beat()
    beater = threading.Thread(target=beat, daemon=True)
    beater.start()

    def stop_beating() -> None:
        stop_beat.set()
        beater.join(timeout=HEARTBEAT_SEC)
    test_cmd = a.test_cmd.split() if a.test_cmd else None
    finisher = run_steps(a.repo, home, models, run.id, test_cmd)
    try:
        try:
            integration = open_integration(a.repo, home, slug, run.id, owner=owner)
        except IntegrationDiverged as e:     # 무인 실행이 traceback 으로 끝나지 않게 무엇을 할지 알린다
            print(f"{e}\n사람이 고친 것이면 확인한 뒤 {integration_state_path(home, slug, owner)} 를 지우고 다시 실행한다. 그러면 지금 main 에서 새 통합 브랜치로 시작한다.")
            stop_beating()
            run.event("integration_diverged", note=str(e)[:300])
            run.finish("stopped")
            return 2, {}
        def show_merge(number: int | None) -> None:
            run.set_integration(merging=number, merged=[m["number"] for m in integration.merged], rows=list(integration.merged))
        integration.on_merge = show_merge
        run.set_integration(branch=integration.branch, merged=[m["number"] for m in integration.merged], rows=list(integration.merged), merging=None, pr=None)
        runner = make_night_runner(a.repo, models, home, None, test_cmd=test_cmd, ready=gh_ready(a.repo), slug=slug, run_records=run, integration=integration)

        report = run_night(gh, a.github, gh.me(), runner, home, limit=a.limit, until=time.time() + a.until_hours * 3600, on_event=run.event,
                           parallel=a.parallel, after=after, merged={m["number"] for m in integration.merged}, on_plan=run.set_plan,
                           chosen=chosen, chosen_label=APPROVED)
        if end_status(report) == "done":
            close_integration(a, gh, run, integration, report, finisher, home)
    except BaseException:
        stop_beating()
        run.finish("crashed")
        raise
    stop_beating()
    run.finish(end_status(report))
    if write_report(run.dir, home):
        print(f"실행 보고서: {run.dir / 'report.md'}")
    else:
        print(f"실행 보고서를 쓰지 못했다. 나중에 report {run.id} 로 다시 만든다")
    print(f"자동화 작업 끝: 완료 {len(report['done'])} · 포기 {len(report['gave_up'])} · 막힘 {len(report['blocked'])} · 실패 {len(report['failed'])} · "
          f"건너뜀 {len(report['skipped'])} · 보고 {report['path'] if Path(report['path']).exists() else '없음(처리할 이슈 없음)'}")
    return (EXIT_LIMIT if report["limit_reset_at"] else 0), report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent_host.jobs")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("report").add_argument("run_id")
    sub.add_parser("direction", help="방향 하나를 기록대로 이어 간다").add_argument("direction_id")
    q = sub.add_parser("queue", help="저장소의 작업 묶음 대기열을 차례대로 돌린다(앱이 띄운다)")
    q.add_argument("--repo", required=True, type=Path)
    q.add_argument("--github", required=True)
    for name in ("run", "resume", "status", "decide", "night", "auto"):     # auto 가 새 이름이고 night 은 호환을 위해 남긴다
        p = sub.add_parser(name)
        p.add_argument("--repo", required=True, type=Path)
        p.add_argument("--model", default="haiku", help="모든 역할의 기본 모델")
        p.add_argument("--designer-model")
        p.add_argument("--worker-model")
        p.add_argument("--judge-model")
        p.add_argument("--publish", action="store_true", help="GitHub 초안 PR 을 연다")
        if name == "run":
            p.add_argument("--issue", required=True, type=Path)
            p.add_argument("--job-id")
        elif name in ("night", "auto"):
            p.add_argument("--github", required=True, help="이슈를 읽을 저장소(소유자/이름)")
            p.add_argument("--limit", type=int, default=NIGHT_LIMIT)
            p.add_argument("--until-hours", type=float, default=10, help="이 시간 안에 한도가 풀리면 기다렸다 이어 간다")
            p.add_argument("--test-cmd", help="pytest 가 아닌 시험 명령")
            p.add_argument("--parallel", type=int, default=2, help="함께 돌릴 이슈 수(1~3)")
            p.add_argument("--after", action="append", help="이슈 순서. 36=35,34 는 #35 · #34 를 합친 뒤 #36 을 시작한다")
        else:
            p.add_argument("job_id")
        if name == "decide":
            p.add_argument("answer", choices=["approve", "fix", "discard"])
    a = ap.parse_args(argv)
    if a.cmd == "direction":
        return direction_cmd(a.direction_id)
    if a.cmd == "queue":
        return queue_cmd(a.repo, a.github)
    if a.cmd == "report":
        run_dir = jobs_home() / "runs" / a.run_id
        if not (run_dir / "run.json").exists() or not write_report(run_dir, jobs_home()):
            print(f"실행 {a.run_id} 의 보고서를 만들지 못했다")
            return 2
        print(f"실행 보고서: {run_dir / 'report.md'}")
        return 0
    # 인수 시험은 판정의 기준이라 설계자 모델로 쓴다. 11/06 작은 모델이 쓴 시험이 올바른 코드 셋을 떨어뜨렸다
    models = Models(a.designer_model or a.model, a.worker_model or a.model, a.judge_model or a.model, a.designer_model or a.model)
    if a.cmd in ("night", "auto"):
        return night(a, models)
    job_id = a.job_id or datetime.now().strftime("%Y%m%d-%H%M%S")
    graph, job_dir = open_graph(job_id, a.repo, models, gh_draft_pr(a.repo) if a.publish else None, ready=gh_ready(a.repo))
    try:
        if a.cmd == "run":
            run_job(graph, job_id, a.issue.read_text(encoding="utf-8"))
        elif a.cmd == "resume":
            resume_job(graph, job_id)
        elif a.cmd == "decide":
            decide(graph, job_id, a.answer)
    except LimitReached as e:
        print(f"작업 {job_id}: 사용 한도에 닿아 멈췄다. 풀리는 시각 {e.reset_at}. resume 으로 이어 간다")
        return EXIT_LIMIT
    st = job_status(graph, job_id)
    print(f"작업 {job_id}: {st.get('status')} · 시도 {st.get('attempts')}회 · 확인 대기 {st.get('waiting')} · 폴더 {job_dir}")
    return 0



# ---------- 방향(11/08 설계 «실행기 프로세스») ----------

def _sleep_until(d: Direction, until: float) -> None:
    """한도가 풀릴 때까지 잔다. 멈춤 요청이 오면 일찍 깬다. 살아 있음 표시는 다른 스레드가 쓴다."""
    while time.time() < until and not (d.dir / STOP_FILE).exists():
        time.sleep(min(30.0, max(until - time.time(), 0.0)))


def _limit_nap(d: Direction, seconds: float) -> None:
    """덩어리 안에서 한도를 기다린다. 풀리는 시각을 기록해 화면에 보이고, 멈춤 요청이 오면 일찍 깬다."""
    until = time.time() + seconds
    d.data["limit_reset_at"] = int(until)
    d.save()
    d.set_status("limit", f"한도가 풀리는 시각 {int(until)}")
    _sleep_until(d, until)
    d.data["limit_reset_at"] = None
    d.save()
    d.set_status("running")


def direction_models(d: Direction) -> Models:
    m = d.data["settings"].get("models") or {}
    designer = m.get("designer") or "opus"
    return Models(designer, m.get("worker") or "sonnet", m.get("judge") or designer, m.get("acceptance") or designer, m.get("chief") or "opus")


def _chief_folder(d: Direction, home: Path, repo: Path) -> Path:
    """총괄이 읽을 코드: 마지막 덩어리 끝, 없으면 원격 main. 전용 읽기 폴더를 그 커밋으로 맞춘다."""
    done = [c for c in d.data["chunks"] if c.get("tip")]
    if done:
        tip = done[-1]["tip"]
    else:
        run_cmd(["git", "fetch", "-q", "origin", "main"], cwd=repo, timeout=300)
        tip = run_cmd(["git", "rev-parse", "origin/main"], cwd=repo, timeout=30).out.strip()
    folder = home.parent / WORK_FOLDER / f"direction-{d.id}" / "read"
    if (folder / ".git").exists():
        run_cmd(["git", "checkout", "-q", "--detach", "--force", tip], cwd=folder, timeout=120)
    else:
        folder.parent.mkdir(parents=True, exist_ok=True)
        run_cmd(["git", "worktree", "add", "-q", "--detach", "--force", str(folder), tip], cwd=repo, timeout=300)
    place_refs(d.dir / "refs", folder)     # 11/08 실시험 3: 총괄이 원본 그림을 보지 못하고 계획했다
    return folder


def _chunk_issues(d: Direction, chunk: int, merged: set[int] = frozenset()) -> tuple[list[dict], dict[int, set[int]]]:
    """이번 덩어리에서 돌릴 이슈. 끊긴 덩어리를 이을 때 이미 통합 브랜치에 합친 이슈는 다시 맡지 않는다. 같은 번호는 한 번만 돈다."""
    rows, seen = [], set()
    for r in d.issues_of(chunk):
        if r.get("number") and r["state"] in ("ready", "running") and r["number"] not in merged and r["number"] not in seen:
            seen.add(r["number"])
            rows.append(r)
    numbers = {r["key"]: r["number"] for r in d.issues_of(chunk) if r.get("number")}
    chosen = [{"number": r["number"], "title": r["title"], "body_hash": r["body_hash"], "approved_at": f"dir-{d.id}"} for r in rows]
    after = {r["number"]: {numbers[k] for k in r["after"] if k in numbers} for r in rows if r["after"]}
    return chosen, after


def direction_test_cmds(repo: Path):
    """Flutter 가 있는 저장소만 폴더별 시험을 쓴다. 파이썬만 있으면 지금처럼 뿌리에서 pytest 를 돌린다."""
    cmds = detect_test_cmds(repo)
    return cmds if has_flutter(cmds) else None


def _chunk_merged(d: Direction, chunk: int, integration_merged: list[int], done_now: list[int]) -> list[int]:
    """이 덩어리 이슈 중 통합 브랜치에 들어간 것. 멈추기 전 실행에서 합친 이슈도 넣는다(11/08 실제 시험)."""
    mine = {r["number"] for r in d.issues_of(chunk) if r.get("number")}
    return sorted(n for n in {*integration_merged, *done_now} if n in mine)


def make_direction_deps(d: Direction, home: Path, gh, models: Models) -> Deps:
    repo, slug = Path(d.data["repo"]), d.data["slug"]
    me = gh.me()
    helper = run_steps(repo, home, models, f"direction-{d.id}", None, direction_test_cmds(repo), refs=d.dir / "refs")

    def ask(step_name, prompt, model):
        return helper._ask_read_only(step_name, prompt, model, "chief", CHIEF_TURNS, cwd=_chief_folder(d, home, repo))

    def review(draft, open_issues):
        return review_draft(helper.worker, draft, open_issues, home / "intake", models.designer)

    def retire(old: int, new: int) -> None:
        key = next((r["key"] for r in d.data["issues"] if r.get("number") == old), None)
        if key:
            from agent_host.jobs.direction import retire as close_old
            close_old(gh, d, key, new)

    def run_chunk(chunk: int, start: ChunkStart) -> ChunkResult:
        return run_direction_chunk(d, home, gh, me, models, chunk, start, helper)

    def close_end() -> str | None:
        return close_direction_branch(d, home, gh, helper)

    return Deps(chief=Chief(ask, models.chief), publish=lambda chunk: publish_chunk(gh, d, chunk, me, review), run_chunk=run_chunk,
                open_issues=lambda: gh.open_issues(slug), retire=retire, close_end=close_end)


def _issue_texts(gh, slug: str, numbers: list[int], run: RunRecords | None) -> list[dict]:
    out = []
    for n in numbers:
        try:
            i = gh.issue(slug, n)
            out.append({"number": n, "title": i.get("title") or "", "body": (i.get("body") or "")[:REVIEW_ISSUE_CHARS]})
        except Exception:  # noqa: BLE001
            if run:
                run.count_failure()
            out.append({"number": n, "title": ""})
    return out


def run_direction_chunk(d: Direction, home: Path, gh, me: str, models: Models, chunk: int, start: ChunkStart, helper: JobSteps) -> ChunkResult:
    """덩어리 하나를 3단계 실행기(통합 브랜치 · 동시 실행)로 돌린다."""
    repo, slug = Path(d.data["repo"]), d.data["slug"]
    run = RunRecords(home, new_run_id(), default_masker(extra=[str(repo.resolve())]))
    run_cmd(["git", "fetch", "-q", "origin", "main"], cwd=repo, timeout=300)
    start_commit = run_cmd(["git", "rev-parse", "origin/main"], cwd=repo, timeout=30).out.strip()
    runner_commit = d.data.get("runner_commit") or "unknown"
    run.start(slug, {"designer": models.designer, "worker": models.worker, "judge": models.judge, "acceptance": models.acceptance, "chief": models.chief},
              start_commit, runner_commit)
    run.data["direction"] = {"id": d.id, "chunk": chunk}
    d.chunk(chunk)["run_id"] = run.id
    d.save()
    try:
        integration = open_integration(repo, home, slug, run.id, start=start.start_commit, branch=start.branch, owner=d.id)
    except IntegrationDiverged as e:
        run.finish("stopped")
        return ChunkResult([], [], [], [], "", "", None, "", None, f"통합 브랜치가 기록과 다르다: {str(e)[:200]}")

    def show_merge(number: int | None) -> None:
        run.set_integration(merging=number, merged=[m["number"] for m in integration.merged], rows=list(integration.merged))
    integration.on_merge = show_merge
    chosen, after = _chunk_issues(d, chunk, {m["number"] for m in integration.merged})
    run.set_integration(branch=integration.branch, merged=[m["number"] for m in integration.merged], rows=list(integration.merged), merging=None, pr=None)
    runner = make_night_runner(repo, models, home, None, ready=gh_ready(repo), slug=slug, run_records=run, integration=integration, refs=d.dir / "refs",
                               test_cmds=helper.test_cmds)
    report = run_night(gh, slug, me, runner, home, until=float("inf"), on_event=run.event, parallel=int(d.data["settings"].get("parallel") or 2),
                       after=after, merged={m["number"] for m in integration.merged}, on_plan=run.set_plan, chosen=chosen,
                       should_stop=lambda: (d.dir / STOP_FILE).exists(), sleep=lambda sec: _limit_nap(d, sec))
    reasons = {r["number"]: r.get("reason", "") for k in ("gave_up", "blocked", "failed") for r in report[k] if "number" in r}
    stopped = report["stopped"] or ("사람이 멈췄다" if (d.dir / STOP_FILE).exists() and report["left"] else "")
    limit = report["limit_reset_at"]
    if report["left"] and not stopped and not limit:
        limit = int(time.time()) + UNKNOWN_LIMIT_WAIT_SEC     # 한도 시각을 모른다. 잠시 뒤 다시 잇는다
    if stopped or limit:
        run.finish("stopped")
        write_report(run.dir, home)
        return ChunkResult([], [], [], [], integration.branch, integration.tip(), None, "", limit, stopped)
    numbers = [m["number"] for m in integration.merged]
    merged_now = _chunk_merged(d, chunk, numbers, [r["number"] for r in report["done"]])
    left = [{"number": r["number"], "title": r.get("title", ""), "reason": r.get("reason") or word}
            for key, word in (("gave_up", "포기"), ("blocked", "막힘"), ("failed", "실패"), ("skipped", "건너뜀")) for r in report[key]
            if "number" in r and r["number"] not in numbers]
    base = integration.base
    d.set_phase("checking")     # 통합 리뷰 · 덩어리 끝 화면 대조 · 최종 시험
    result = finish_integration(integration, _issue_texts(gh, slug, numbers, run), left, helper._project_tests, helper._run_acceptance,
                                lambda job: read_acceptance(home, job), lambda text, folder: helper.review_integration(text, folder, base),
                                gh_integration_pr(repo), clean=helper.records.masker.clean, preface=start.preface, publish_pr=start.open_pr)
    run.set_integration(merged=numbers, rows=list(integration.merged), pr=result["url"] or None, final_failed=result["final_failed"], review=result["review"],
                        main_conflict=result["main_conflict"], error=result["error"])
    if result["error"]:
        d.notice(f"덩어리 {chunk} PR: {result['error'][:200]}")
    run.finish(end_status(report))
    write_report(run.dir, home)
    tip = integration.data.get("tip") or start.start_commit or start_commit
    return ChunkResult(merged_now, [r["number"] for r in report["gave_up"] if "number" in r],
                       [r["number"] for k in ("blocked", "failed") for r in report[k] if "number" in r], report["skipped"],
                       integration.branch, tip, result["url"] or None, result["review"] or "", None, "", reasons)


def close_direction_branch(d: Direction, home: Path, gh, helper: JobSteps) -> str | None:
    """«끝에 하나»: 쌓인 방향 브랜치로 초안 PR 하나를 연다."""
    repo, slug = Path(d.data["repo"]), d.data["slug"]
    integration = open_integration(repo, home, slug, f"dir-{d.id}-end", owner=d.id)
    numbers = [m["number"] for m in integration.merged]
    base = integration.base
    result = finish_integration(integration, _issue_texts(gh, slug, numbers, None), [], helper._project_tests, helper._run_acceptance,
                                lambda job: read_acceptance(home, job), lambda text, folder: helper.review_integration(text, folder, base),
                                gh_integration_pr(repo), clean=helper.records.masker.clean)
    if result["error"]:
        d.notice(f"방향 PR 을 열지 못했다: {result['error'][:200]}")
    return result["url"] or None


def direction_cmd(direction_id: str) -> int:
    home = jobs_home()
    try:
        d = Direction.load(home, direction_id)
    except (OSError, ValueError) as e:
        print(f"방향 {direction_id} 을 이어 가지 못한다: {e}")
        return 2
    try:
        with d.lock():
            return _direction_locked(d, home)
    except DirectionLocked as e:
        print(e)
        return 2


def _prepare_direction(d: Direction) -> None:
    from agent_host.jobs.launcher import read_launch
    info = read_launch(d)     # 호스트가 고정 사본으로 띄웠으면 그 커밋이 있다. 사본 안에서는 git 을 읽지 못한다
    d.data["runner_commit"] = (info.get("runner_commit") or d.data.get("runner_commit")
                               or run_cmd(["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, timeout=30).out.strip() or "unknown")
    if d.data["status"] in ("stopped", "failed") and not d.data.get("wait"):     # 11/09: 이어 간 뒤 계획하는 동안 «멈춤»으로 보였다
        d.data["status"] = "running"
    d.save()
    if info.get("dirty") and not info.get("noticed"):
        d.notice("호스트 코드에 커밋하지 않은 변경이 있어 고정 사본 대신 호스트 폴더에서 실행기를 띄웠다")


@contextmanager
def _beating(d: Direction) -> Iterator[None]:
    """방향 기록에 살아 있음 표시를 남긴다. 호스트의 launcher.alive 가 이것을 본다."""
    stop_beat = threading.Event()

    def beat() -> None:
        while True:
            try:
                d.beat()
            except OSError:
                pass
            if stop_beat.wait(HEARTBEAT_SEC):
                return
    beater = threading.Thread(target=beat, daemon=True)
    beater.start()
    try:
        yield
    finally:
        stop_beat.set()
        beater.join(timeout=5)


def _direction_locked(d: Direction, home: Path) -> int:
    _prepare_direction(d)
    try:
        with _beating(d), keep_awake():
            return _direction_loop(d, home)
    except Exception as e:  # noqa: BLE001 — 무인 실행이 traceback 으로만 끝나지 않게 기록에 남긴다
        d.notice(f"실행기가 멈췄다: {str(e)[:300]}")
        d.set_status("failed", str(e)[:200])
        return 1


def _direction_steps(d: Direction, home: Path) -> str:
    """방향을 기다림 · 끝 · 멈춤까지 돌린다. 저장소 실행 잠금은 부르는 쪽이 쥔다. 마지막 걸음 결과를 돌려준다."""
    deps = make_direction_deps(d, home, GhCli(), direction_models(d))
    while True:
        try:
            outcome = step(d, deps)
        except LimitReached as e:     # 총괄 호출이 한도에 닿았다. 실패가 아니라 대기다
            reset = e.reset_at or int(time.time()) + UNKNOWN_LIMIT_WAIT_SEC
            d.data["limit_reset_at"] = reset
            d.save()
            d.set_status("limit", f"총괄 호출이 한도에 닿았다. 풀리는 시각 {reset}")
            _sleep_until(d, reset)
            if (d.dir / STOP_FILE).exists():
                (d.dir / STOP_FILE).unlink(missing_ok=True)
                d.set_status("stopped", "사람이 멈췄다")
                return "stopped"
            continue
        if outcome == "continue":
            continue
        if outcome == "limit":
            _sleep_until(d, d.data.get("limit_reset_at") or time.time())
            continue
        return outcome


def _direction_loop(d: Direction, home: Path) -> int:
    slug = d.data["slug"]
    while True:
        try:
            with run_lock(home, slug):
                _direction_steps(d, home)
                return 0
        except DirectionLocked:
            raise
        except RunLocked:
            if (d.dir / STOP_FILE).exists():
                return 0
            d.data["status"] = "queued"
            d.save()
            time.sleep(LOCK_WAIT_SEC)


def run_direction_until_pause(d: Direction, home: Path) -> str:
    """대기열 실행기가 저장소 잠금을 쥔 채 방향 하나를 돌린다(11/11). wait · done · stopped · failed.
    끝나면 pid 를 비운다. 실행기 프로세스는 다음 묶음을 돌며 살아 있으므로, 비우지 않으면 호스트가 이 방향을 «살아 있음»으로 보고 결정을 받지 않는다."""
    with d.lock():
        _prepare_direction(d)
        try:
            with _beating(d):
                outcome = _direction_steps(d, home)
        except Exception as e:  # noqa: BLE001
            d.notice(f"실행기가 멈췄다: {str(e)[:300]}")
            d.set_status("failed", str(e)[:200])
            outcome = "failed"
        finally:
            d.reload()
            d.data["pid"] = None
            d.data["pid_started"] = None
            d.save()
    return outcome


# ---------- 작업 묶음 대기열(11/11 설계 2-4) ----------

def _write_runner(home: Path, slug: str, info: dict) -> None:
    path = runner_path(home, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    temp.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    replace_file(temp, path)


def _numbers(rows) -> set[int]:
    return {r["number"] if isinstance(r, dict) else int(r) for r in rows or ()}


def _run_bundle(entry: dict, repo: Path, github: str, home: Path, slug: str, gh) -> None:
    a = SimpleNamespace(repo=Path(entry.get("repo") or repo), github=github, publish=True, limit=NIGHT_LIMIT, until_hours=10, test_cmd=None,
                        parallel=int(entry.get("parallel") or 1))
    m = entry.get("models") or {}
    designer = m.get("designer") or "opus"
    models = Models(designer, m.get("worker") or "sonnet", m.get("judge") or designer, m.get("acceptance") or designer)
    owner = f"q-{entry['id']}"
    chosen = [{"number": i["number"], "title": i["title"], "body_hash": i["body_hash"], "approved_at": owner} for i in entry["issues"]]
    code, report = _night_locked(a, models, gh, home, slug, {}, chosen=chosen, owner=owner)
    ended = set().union(*(_numbers(report.get(k)) for k in ("done", "gave_up", "blocked", "failed", "skipped")))
    left = [i for i in entry["issues"] if i["number"] not in ended]
    if code != EXIT_LIMIT:
        if left and (report.get("stopped") or report.get("left")):
            # 연속 실패 · 이슈 읽기 실패 등으로 멈췄다. 남은 이슈로 되돌리면 같은 주인(q-<id>)의 통합 브랜치를 이어
            # 이미 합친 것까지 PR 로 연다. 되풀이되면 실패로 세어 멈춘다(최종 검토 3)
            put_back(home, slug, entry["id"], left, failed=str(report.get("stopped") or "시작하지 못한 이슈가 남았다"))
        else:
            finish(home, slug, entry["id"])
        return
    put_back(home, slug, entry["id"], left)
    until = report.get("limit_reset_at") or time.time() + UNKNOWN_LIMIT_WAIT_SEC
    while time.time() < until:     # 같은 계정이라 다음 묶음도 같은 한도에 걸린다
        time.sleep(min(30.0, max(until - time.time(), 0.0)))


def _run_entry(entry: dict, repo: Path, github: str, home: Path, slug: str, gh) -> None:
    if entry["kind"] == "bundle":
        _run_bundle(entry, repo, github, home, slug, gh)
        return
    d = Direction.load(home, entry["direction"])
    if run_direction_until_pause(d, home) != "wait":
        finish(home, slug, entry["id"])
        return
    d.reload()
    if d.data.get("wait"):
        pause_direction(home, slug, d.id)
    else:     # 실행기가 pid 를 비운 사이 사람이 이미 결정했다. 결정 대기로 두면 다시는 꺼내지 않는다(최종 검토 7)
        put_back(home, slug, entry["id"])


def _queue_loop(repo: Path, github: str, home: Path, slug: str, status: dict) -> int:
    gh = GhCli()
    while True:
        entry = take_next(home, slug)
        if entry is None:
            return 0
        status["entry"] = entry["id"]
        try:
            with ExitStack() as held:
                while True:
                    try:
                        held.enter_context(run_lock(home, slug))
                        break
                    except RunLocked:     # 터미널 auto · 옛 방향 실행기가 돌고 있다. 항목을 버리지 않고 기다린다
                        status["waiting_for"] = "다른 실행"
                        _write_runner(home, slug, {**status, "beat_at": time.time()})
                        time.sleep(LOCK_WAIT_SEC)
                status["waiting_for"] = None
                _run_entry(entry, repo, github, home, slug, gh)
        except Exception as e:  # noqa: BLE001 — 항목을 되돌리고 끝낸다. 호스트가 다시 띄운다
            put_back(home, slug, entry["id"], failed=str(e))
            print(f"대기열 항목 {entry['id']} 을 돌리다 멈췄다: {str(e)[:300]}")
            return 1
        finally:
            status["entry"] = None


def queue_cmd(repo: Path, github: str) -> int:
    home = jobs_home()
    slug = repo_slug(repo)
    if slug is None or slug.lower() != github.lower():
        print(f"--repo 의 원격({slug})과 --github({github})이 다르다")
        return 2
    lock = hold_lock(runner_lock_path(home, github), "이 저장소의 대기열 실행기가 이미 돌고 있다")
    try:
        lock.__enter__()
    except RunLocked as e:
        print(e)
        return 0
    pid = os.getpid()
    status = {"pid": pid, "pid_started": _process_started(pid), "waiting_for": None, "entry": None}
    stop_beat = threading.Event()

    def beat() -> None:
        while True:
            try:
                _write_runner(home, github, {**status, "beat_at": time.time()})
            except OSError:
                pass
            if stop_beat.wait(HEARTBEAT_SEC):
                return
    beater = threading.Thread(target=beat, daemon=True)
    beater.start()
    try:
        with keep_awake():
            return _queue_loop(repo, github, home, github, status)
    finally:
        stop_beat.set()
        beater.join(timeout=5)
        lock.__exit__(None, None, None)


if __name__ == "__main__":
    sys.exit(main())
