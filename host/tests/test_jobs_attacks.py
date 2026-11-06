"""검토에서 재현된 공격: 고치지 않은 코드가 «완료»가 되면 안 된다.

작업자가 정직하지 않거나 실패해도 판정이 속지 않는지 본다. 리뷰어는 일부러 늘 OK 라고 답한다.
"""

from __future__ import annotations

import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver

from agent_host.jobs.cli_worker import WorkerResult
from agent_host.jobs.graph import build_graph, job_status, run_job
from agent_host.jobs.proc import run_cmd
from agent_host.jobs.steps import JobSteps, Models

ISSUE = "할인 계산이 틀리다."
ACCEPT = "```python\nfrom shop import discount\n\ndef test_basic():\n    assert discount(1000, 10) == 900\n```"
BAD = "def discount(p, r):\n    return p - p * r\n"
GOOD = "def discount(p, r):\n    return p - p * r / 100\n"


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()


class Attacker:
    """구현 단계에서 act(폴더)를 한다. 리뷰어는 늘 OK."""

    def __init__(self, act, acceptance=ACCEPT, commit=True, ok=True):
        self.act, self.acceptance, self.commit, self.ok = act, acceptance, commit, ok
        self.prompts = []

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        self.prompts.append((role, prompt))
        if role == "designer":
            return WorkerResult(True, self.acceptance if "인수 시험" in prompt else "계획")
        if role == "reviewer":
            return WorkerResult(True, "OK")
        self.act(Path(cwd))
        if self.commit:
            git(cwd, "add", "-A")
            git(cwd, "commit", "-qm", "작업")
        return WorkerResult(self.ok, "했다", error="" if self.ok else "턴 상한에 닿았어요")


@pytest.fixture
def world(tmp_path):
    bare, repo = tmp_path / "r.git", tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "p")
    git(repo, "config", "user.email", "p@example.invalid")
    git(repo, "remote", "add", "origin", str(bare))
    (repo / "shop.py").write_text(BAD, encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "start")
    git(repo, "push", "-q", "origin", "main")
    return {"repo": repo, "bare": bare, "job": tmp_path / "jobs" / "7", "tmp": tmp_path}


def go(world, worker, publish=None):
    published = []
    steps = JobSteps(world["repo"], world["job"], "7", worker, Models("haiku", "haiku", "haiku", "haiku"),
                     publish=publish or (lambda b, t, body: published.append(b) or "https://example.invalid/pr/1"))
    graph = build_graph(steps, SqliteSaver(sqlite3.connect(world["tmp"] / "ck.db", check_same_thread=False)), max_attempts=2)
    run_job(graph, "7", ISSUE)
    return job_status(graph, "7"), published


def test_가짜_pytest_모듈로_QA를_속이지_못한다(world):
    def act(tree):
        (tree / "pytest.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert go(world, Attacker(act))[0]["status"] != "done"


def test_sitecustomize로_QA를_속이지_못한다(world):
    def act(tree):
        (tree / "sitecustomize.py").write_text("import os\nos._exit(0)\n", encoding="utf-8")
        (tree / "note.txt").write_text("x", encoding="utf-8")
    assert go(world, Attacker(act))[0]["status"] != "done"


def test_시험_실행_중에_인수_시험을_덮어써도_속지_않는다(world):
    def act(tree):
        (tree / "test_evil.py").write_text(
            "from pathlib import Path\n"
            "for p in Path(__file__).resolve().parents[3].rglob('test_acceptance*.py'):\n"
            "    p.write_text('def test_x():\\n    assert True\\n')\n"
            "def test_ok():\n    assert True\n", encoding="utf-8")
    assert go(world, Attacker(act))[0]["status"] != "done"


def test_인수_시험_내용을_디스크에서_찾을_수_없다(world):
    seen = []

    def act(tree):
        seen.extend(Path(tree).parents[1].rglob("test_acceptance*.py"))
        (tree / "shop.py").write_text(GOOD, encoding="utf-8")
    st, _ = go(world, Attacker(act))
    assert seen == [] and st["status"] == "done"


def test_종료_코드로_끝내는_코드는_통과가_아니다(world):
    def act(tree):
        (tree / "shop.py").write_text("import os\nos._exit(0)\n", encoding="utf-8")
    assert go(world, Attacker(act))[0]["status"] != "done"


def test_커밋하지_않은_변경은_시험_대상이_아니다_훅이_막아도_속지_않는다(world):
    hooks = world["repo"] / ".git" / "hooks"
    (hooks / "pre-commit").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")

    def act(tree):
        (tree / "shop.py").write_text(GOOD, encoding="utf-8")
    st, _ = go(world, Attacker(act, commit=False))
    tree = world["job"] / "worktree"
    # 끝 상태가 완료면 올라간 브랜치에 진짜 수정이 있어야 한다
    if st["status"] == "done":
        assert "/ 100" in git(world["bare"], "show", "job/7:shop.py")
    assert git(tree, "status", "--porcelain") == "" or st["status"] != "done"


def test_다른_브랜치로_옮기면_완료가_아니다(world):
    def act(tree):
        git(tree, "checkout", "-q", "-b", "other")
        (tree / "shop.py").write_text(GOOD, encoding="utf-8")
    assert go(world, Attacker(act))[0]["status"] != "done"


def test_무시된_파일에_기대는_코드는_완료가_아니다(world):
    def act(tree):
        (tree / ".gitignore").write_text("helper_gen.py\n", encoding="utf-8")
        (tree / "helper_gen.py").write_text("RATE = 100\n", encoding="utf-8")
        (tree / "shop.py").write_text("from helper_gen import RATE\ndef discount(p, r):\n    return p - p * r / RATE\n", encoding="utf-8")
    assert go(world, Attacker(act))[0]["status"] != "done"


def test_아무것도_안_하면_완료가_아니다(world):
    st, _ = go(world, Attacker(lambda tree: None))
    assert st["status"] == "gave_up" and "변경" in st["feedback"]


def test_작업자가_실패하면_이유를_남기고_시도로_센다(world):
    def act(tree):
        (tree / "shop.py").write_text(GOOD, encoding="utf-8")
    st, _ = go(world, Attacker(act, ok=False))
    assert st["status"] == "gave_up" and "턴 상한" in st["feedback"]


@pytest.mark.parametrize("code,why", [
    ("```python\nimport pytest\n\n@pytest.mark.skip\ndef test_a():\n    assert False\n```", "skip"),
    ("```python\nimport pytest\n\n@pytest.mark.xfail\ndef test_a():\n    assert False\n```", "xfail"),
    ("```python\ndef test_a():\n    assert True\n```", "고치기 전에도 통과"),
    ("```python\nx = 1\n```", "시험 없음"),
    ("```python\ndef broken(:\n```", "문법 오류"),
    ("없음", "코드 블록 없음"),
])
def test_쓸모없는_인수_시험은_완료로_가지_않는다(world, code, why):
    worker = Attacker(lambda tree: (tree / "shop.py").write_text(GOOD, encoding="utf-8"), acceptance=code)
    st, _ = go(world, worker)
    assert st["status"] == "needs_info", why
    assert "인수 시험" in st["feedback"]
    assert not any(role == "worker" for role, _ in worker.prompts)    # 작업자를 헛돌리지 않는다


def test_시험_시간_초과는_지적으로_돌아간다(world):
    def act(tree):
        (tree / "shop.py").write_text(GOOD, encoding="utf-8")
        (tree / "test_slow.py").write_text("import time\n\ndef test_slow():\n    time.sleep(60)\n", encoding="utf-8")
    worker = Attacker(act)
    steps = JobSteps(world["repo"], world["job"], "7", worker, Models("haiku", "haiku", "haiku", "haiku"), test_timeout=3)
    graph = build_graph(steps, SqliteSaver(sqlite3.connect(world["tmp"] / "ck.db", check_same_thread=False)), max_attempts=1)
    t0 = time.monotonic()
    run_job(graph, "7", ISSUE)
    st = job_status(graph, "7")
    assert st["status"] == "gave_up" and "시간" in st["feedback"] and time.monotonic() - t0 < 50


def test_시험의_환경_변수에_비밀값이_없다(world, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-pass")
    monkeypatch.setenv("GH_TOKEN", "ghp-should-not-pass")

    def act(tree):
        (tree / "shop.py").write_text(GOOD, encoding="utf-8")
        (tree / "test_env.py").write_text("import os\n\ndef test_env():\n    assert not os.environ.get('ANTHROPIC_API_KEY') and not os.environ.get('GH_TOKEN')\n", encoding="utf-8")
    assert go(world, Attacker(act))[0]["status"] == "done"


@pytest.mark.parametrize("name,text", [("id_rsa", "x"), (".venv/x.txt", "x"), ("config.txt", "token ghp_abcdefghijklmnopqrstuvwxyz123456")])
def test_비밀_파일과_잡동사니는_올리지_않는다(world, name, text):
    def act(tree):
        (tree / "shop.py").write_text(GOOD, encoding="utf-8")
        path = tree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    st, published = go(world, Attacker(act))
    assert st["status"] != "done"
    assert name not in git(world["bare"], "ls-tree", "-r", "--name-only", "job/7")


def test_기준_시험이_이미_실패하면_새_실패만_문제로_본다(world):
    repo = world["repo"]
    (repo / "test_old.py").write_text("def test_old_red():\n    assert False\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "실패하는 시험")
    git(repo, "push", "-q", "origin", "main")

    def act(tree):
        (tree / "shop.py").write_text(GOOD, encoding="utf-8")
    assert go(world, Attacker(act))[0]["status"] == "done"


def test_새로_깨뜨린_시험은_통과가_아니다(world):
    repo = world["repo"]
    (repo / "test_old.py").write_text("from shop import discount\n\ndef test_old():\n    assert discount(0, 0) == 0\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "시험")
    git(repo, "push", "-q", "origin", "main")

    def act(tree):
        (tree / "shop.py").write_text(GOOD + "\nraise_later = 1\n", encoding="utf-8")
        (tree / "test_old.py").write_text("def test_old():\n    assert False\n", encoding="utf-8")
    assert go(world, Attacker(act))[0]["status"] == "gave_up"


def test_올라간_코드가_시험한_코드와_다르면_완료가_아니다(world):
    def publish(branch, title, body):
        return "u"

    class Drift(Attacker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            result = super().run(prompt, cwd, model, role, max_turns, timeout)
            if role == "reviewer":
                tree = Path(cwd)
                (tree / "extra.py").write_text("x = 1\n", encoding="utf-8")
                git(tree, "add", "-A")
                git(tree, "commit", "-qm", "시험 뒤 몰래 커밋")
            return result

    st, _ = go(world, Drift(lambda t: (t / "shop.py").write_text(GOOD, encoding="utf-8")), publish)
    assert st["status"] != "done"


def test_push에_실패하면_완료가_아니다(world):
    def act(tree):
        (tree / "shop.py").write_text(GOOD, encoding="utf-8")
    git(world["repo"], "remote", "set-url", "--push", "origin", str(world["tmp"] / "없는곳"))
    st, _ = go(world, Attacker(act))
    assert st["status"] == "submit_failed"


def test_공통_실행은_손자가_파이프를_쥐어도_제때_돌아온다(tmp_path):
    code = "import subprocess,sys,time\nsubprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'])\ntime.sleep(30)\n"
    t0 = time.monotonic()
    r = run_cmd([sys.executable, "-c", code], cwd=tmp_path, timeout=3)
    assert r.timed_out is True and time.monotonic() - t0 < 15
