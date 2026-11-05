"""밤샘 작업 명령.

    python -m agent_host.jobs run --repo <경로> --issue <파일> [--job-id 7] [--model haiku]
    python -m agent_host.jobs resume <번호> --repo <경로>
    python -m agent_host.jobs status <번호> --repo <경로>
    python -m agent_host.jobs decide <번호> approve|fix|discard --repo <경로>
    python -m agent_host.jobs night --repo <경로> --github <소유자/이름> [--publish] [--limit 10]   본인이 ai:승인 을 붙인 이슈를 모두 처리한다

쓰는 조건: 본인이 맡긴 작업 · 본인 PC · 본인 로그인(설계 4절). 끝 코드 75 는 사용 한도로 멈춘 것이고 resume 으로 이어 간다.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from agent_host.jobs.cli_worker import CliWorker, LimitReached
from agent_host.jobs.graph import build_graph, decide, job_status, resume_job, run_job
from agent_host.jobs.progress import ProgressLog
from agent_host.jobs.queue import NIGHT_LIMIT, GhCli, run_night
from agent_host.jobs.safety import deny_rules
from agent_host.jobs.steps import JobSteps, Models

EXIT_LIMIT = 75


def jobs_home(env=os.environ) -> Path:
    return Path(env.get("AGENT_JOBS_DIR") or Path(env.get("LOCALAPPDATA") or Path.home()) / "AgentHost" / "jobs")


def gh_draft_pr(repo: Path):
    """GitHub 초안 PR 을 연다. 병합은 하지 않는다."""
    def publish(branch: str, title: str, body: str) -> str:
        done = subprocess.run(["gh", "pr", "create", "--draft", "--head", branch, "--title", title, "--body", body], cwd=repo,
                              capture_output=True, encoding="utf-8", errors="replace")
        return done.stdout.strip() or f"(PR 을 열지 못함: {done.stderr[:200]})"
    return publish


def open_graph(job_id: str, repo: Path, models: Models, publish, home: Path | None = None, worker=None):
    home = home or jobs_home()
    job_dir = home / str(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    worker = worker or CliWorker(settings=deny_rules(job_dir, Path.home()))
    steps = JobSteps(repo, job_dir, str(job_id), worker, models, publish=publish)
    conn = sqlite3.connect(home / "checkpoints.db", check_same_thread=False)
    return build_graph(steps, SqliteSaver(conn), log=ProgressLog(job_dir)), job_dir


def make_night_runner(repo: Path, models: Models, home: Path, publish=None, worker=None):
    """이슈 하나를 끝 상태까지 돌리는 함수. 한도로 멈췄던 작업은 처음부터 하지 않고 이어 간다."""
    def run(item: dict) -> str:
        job_id = f"issue-{item['number']}"
        graph, _ = open_graph(job_id, repo, models, publish, home=home, worker=worker)
        if job_status(graph, job_id).get("next"):
            resume_job(graph, job_id)
        else:
            run_job(graph, job_id, item["text"])
        return job_status(graph, job_id)["status"]
    return run


def night(a, models: Models) -> int:
    gh = GhCli()
    home = jobs_home()
    runner = make_night_runner(a.repo, models, home, gh_draft_pr(a.repo) if a.publish else None)
    report = run_night(gh, a.github, gh.me(), runner, home, limit=a.limit)
    print(f"밤샘 끝: 완료 {len(report['done'])} · 포기 {len(report['gave_up'])} · 막힘 {len(report['blocked'])} · 실패 {len(report['failed'])} · "
          f"건너뜀 {len(report['skipped'])} · 보고 {report['path']}")
    return EXIT_LIMIT if report["limit_reset_at"] else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent_host.jobs")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "resume", "status", "decide", "night"):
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
        elif name == "night":
            p.add_argument("--github", required=True, help="이슈를 읽을 저장소(소유자/이름)")
            p.add_argument("--limit", type=int, default=NIGHT_LIMIT)
        else:
            p.add_argument("job_id")
        if name == "decide":
            p.add_argument("answer", choices=["approve", "fix", "discard"])
    a = ap.parse_args(argv)
    models = Models(a.designer_model or a.model, a.worker_model or a.model, a.judge_model or a.model, a.judge_model or a.model)
    if a.cmd == "night":
        return night(a, models)
    job_id = a.job_id or datetime.now().strftime("%Y%m%d-%H%M%S")
    graph, job_dir = open_graph(job_id, a.repo, models, gh_draft_pr(a.repo) if a.publish else None)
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


if __name__ == "__main__":
    sys.exit(main())
