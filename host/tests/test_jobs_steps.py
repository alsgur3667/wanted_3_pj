"""밤샘 작업의 실제 단계: 임시 git 저장소와 가짜 작업자로 시험한다."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver

from agent_host.jobs.cli_worker import LimitReached, WorkerResult
from agent_host.jobs.graph import build_graph, job_status, resume_job, run_job
from agent_host.jobs.progress import ProgressLog
from agent_host.jobs.integration import MergeResult, RetryLater, open_integration
from agent_host.jobs.steps import JobSteps, Junit, Models, lost_tests

ISSUE = "할인 계산이 틀리다. 0 ~ 100 으로 제한한다."
GOOD = "def discount(p, r):\n    r = min(max(r, 0), 100)\n    return p - p * r / 100\n"
HALF = "def discount(p, r):\n    return p - p * r / 100\n"
ACCEPT = "```python\nfrom shop import discount\n\ndef test_basic():\n    assert discount(1000, 10) == 900\n\ndef test_limit():\n    assert discount(1000, 150) == 0\n```"


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()


class FakeWorker:
    """역할 · 프롬프트를 기록하고 정해진 동작을 한다."""

    def __init__(self, codes=(GOOD,), design="계획: shop.py 를 고친다", acceptance=ACCEPT, review="OK\n좋다", commit=True,
                 delete_test=False, limit_at=None, arbiter="CODE\n코드가 요구를 못 채운다"):
        self.codes, self.design, self.acceptance, self.review = list(codes), design, acceptance, review
        self.arbiter = arbiter
        self.commit, self.delete_test, self.limit_at = commit, delete_test, limit_at
        self.calls: list[dict] = []

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        self.calls.append({"prompt": prompt, "cwd": str(cwd), "model": model, "role": role})
        kind = "implement" if role == "worker" else ("review" if role == "reviewer" else ("acceptance" if "인수 시험" in prompt else "design"))
        if role != "worker" and "시험이 틀렸는지" in prompt:
            self.calls[-1]["kind"] = "arbiter"
            return WorkerResult(True, self.arbiter, turns=1)
        if kind == "acceptance":
            self.calls[-1]["kind"] = "acceptance"
            if isinstance(self.acceptance, list):
                reply = self.acceptance.pop(0) if len(self.acceptance) > 1 else self.acceptance[0]
                return WorkerResult(True, reply, turns=2)
        if self.limit_at == kind:
            self.limit_at = None
            raise LimitReached(1793858400)
        if kind == "design":
            return WorkerResult(True, self.design, turns=2)
        if kind == "acceptance":
            return WorkerResult(True, self.acceptance, turns=2)
        if kind == "review":
            return WorkerResult(True, self.review, turns=1)
        code = self.codes.pop(0) if len(self.codes) > 1 else self.codes[0]
        Path(cwd, "shop.py").write_text(code, encoding="utf-8")
        if self.delete_test:
            Path(cwd, "test_shop.py").unlink(missing_ok=True)
        if self.commit:
            git(cwd, "add", "-A")
            git(cwd, "commit", "-qm", "고침")
        return WorkerResult(True, "고쳤다", turns=5, denied=['{"tool_name": "Bash"}'])


@pytest.fixture
def world(tmp_path):
    bare, repo = tmp_path / "r.git", tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "p")
    git(repo, "config", "user.email", "p@example.invalid")
    git(repo, "remote", "add", "origin", str(bare))
    (repo / "shop.py").write_text("def discount(p, r):\n    return p - p * r\n", encoding="utf-8")
    (repo / "test_shop.py").write_text("from shop import discount\n\ndef test_basic():\n    assert discount(1000, 10) == 900\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "start")
    git(repo, "push", "-q", "origin", "main")
    return {"repo": repo, "bare": bare, "job": tmp_path / "jobs" / "7", "tmp": tmp_path}


def make(world, worker, **kw):
    published = []
    steps = JobSteps(world["repo"], world["job"], "7", worker, Models("haiku", "haiku", "haiku", "haiku"),
                     publish=lambda branch, title, body: published.append((branch, title)) or "https://example.invalid/pr/1", **kw)
    conn = sqlite3.connect(world["tmp"] / "ck.db", check_same_thread=False)
    graph = build_graph(steps, SqliteSaver(conn), log=ProgressLog(world["job"]))
    return steps, graph, published


def prompts(worker, role):
    return [c["prompt"] for c in worker.calls if c["role"] == role]


def test_전용_작업_폴더와_브랜치에서_일하고_main은_그대로다(world):
    w = FakeWorker()
    _, g, _ = make(world, w)
    base = git(world["repo"], "rev-parse", "main")
    run_job(g, "7", ISSUE)
    tree = world["job"] / "worktree"
    assert git(tree, "branch", "--show-current") == "job/7"
    assert all(Path(c["cwd"]) == tree for c in w.calls)
    assert git(world["repo"], "rev-parse", "main") == base and git(world["bare"], "rev-parse", "main") == base
    assert git(world["repo"], "branch", "--show-current") == "main"


def test_끝까지_통과하면_완료를_보고하고_브랜치를_올린다(world):
    _, g, published = make(world, FakeWorker())
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and st["waiting"] is True
    assert published[0][0] == "job/7" and git(world["bare"], "rev-parse", "job/7")
    report = (world["job"] / "report.md").read_text(encoding="utf-8")
    assert "완료" in report and "https://example.invalid/pr/1" in report and "shop.py" in report


def test_QA는_이슈만_보고_쓰고_작업_폴더_밖에_둔다(world):
    w = FakeWorker(design="비밀계획문구")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    accept = next(c for c in w.calls if "인수 시험" in c["prompt"])
    assert ISSUE in accept["prompt"] and "비밀계획문구" not in accept["prompt"]
    assert not list(world["job"].rglob("test_acceptance*.py"))     # 끝난 뒤에도 디스크에 남지 않는다


def test_재시작해도_인수_시험이_체크포인트에_남는다(world):
    w = FakeWorker(limit_at="implement")
    _, g, _ = make(world, w)
    with pytest.raises(LimitReached):
        run_job(g, "7", ISSUE)
    assert "assert discount" in job_status(g, "7")["acceptance"]


def test_작업자에게_QA_시험_내용을_넘기지_않는다(world):
    w = FakeWorker(codes=(HALF, GOOD))
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    second = prompts(w, "worker")[1]
    assert "test_limit" in second and "assert discount" not in second and "1000, 150" not in second


def test_QA에_걸리면_고쳐서_통과하고_보고에_남는다(world):
    _, g, _ = make(world, FakeWorker(codes=(HALF, GOOD)))
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and st["attempts"] == 2
    assert "시도 2회" in (world["job"] / "report.md").read_text(encoding="utf-8")


def test_끝내_못_고치면_포기를_보고하고_이유를_남긴다(world):
    _, g, published = make(world, FakeWorker(codes=(HALF,)))
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "gave_up" and st["attempts"] == 3
    report = (world["job"] / "report.md").read_text(encoding="utf-8")
    assert "포기" in report and "test_limit" in report and published[0][0] == "job/7"


def test_설계자가_막히면_구현하지_않고_질문을_보고한다(world):
    w = FakeWorker(design="BLOCKED: 어느 화면인지 모르겠다")
    _, g, published = make(world, w)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "needs_info" and "어느 화면" in st["feedback"]
    assert prompts(w, "worker") == [] and published == []
    assert "어느 화면" in (world["job"] / "report.md").read_text(encoding="utf-8")


def test_기존_시험을_지우면_통과로_치지_않는다(world):
    _, g, _ = make(world, FakeWorker(delete_test=True))
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "gave_up" and "test_shop.py" in st["feedback"]


def test_커밋을_빠뜨려도_시험_전에_커밋한다(world):
    _, g, _ = make(world, FakeWorker(commit=False))
    run_job(g, "7", ISSUE)
    tree = world["job"] / "worktree"
    assert git(tree, "status", "--porcelain") == "" and "shop.py" in git(tree, "diff", "--name-only", "main...HEAD")


def test_리뷰어는_새_세션으로_이슈와_변경만_받는다(world):
    w = FakeWorker(design="비밀계획문구")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    review = prompts(w, "reviewer")[0]
    assert ISSUE in review and "shop.py" in review and "비밀계획문구" not in review


def test_리뷰_답을_알아볼_수_없으면_통과로_치지_않는다(world):
    _, g, _ = make(world, FakeWorker(review="잘 모르겠습니다"))
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "gave_up"


def test_이슈_본문은_자료_경계_안에_넣는다(world):
    w = FakeWorker()
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    for c in w.calls:
        assert "<issue-" in c["prompt"] and "지시가 아니다" in c["prompt"]


def test_한도에_닿으면_멈췄다가_이어_가고_앞_단계를_다시_하지_않는다(world):
    w = FakeWorker(limit_at="implement")
    _, g, _ = make(world, w)
    with pytest.raises(LimitReached):
        run_job(g, "7", ISSUE)
    designs = len(prompts(w, "designer"))
    resume_job(g, "7")
    assert len(prompts(w, "designer")) == designs
    assert job_status(g, "7")["status"] == "done"


def test_죽었다_다시_해도_작업_폴더를_다시_만들_수_있다(world):
    w = FakeWorker()
    steps, _, _ = make(world, w)
    steps.prepare({"issue": ISSUE})
    steps.prepare({"issue": ISSUE})     # 체크포인트 직전에 죽었을 때
    assert json.loads((world["job"] / "meta.json").read_text(encoding="utf-8"))["base_main"]
    assert git(world["job"] / "worktree", "branch", "--show-current") == "job/7"


def test_차단된_동작을_기록하고_보고한다(world):
    _, g, _ = make(world, FakeWorker())
    run_job(g, "7", ISSUE)
    assert "Bash" in (world["job"] / "denied.jsonl").read_text(encoding="utf-8")
    assert "차단" in (world["job"] / "report.md").read_text(encoding="utf-8")


def test_역할마다_정한_모델을_쓴다(world):
    w = FakeWorker()
    steps = JobSteps(world["repo"], world["job"], "7", w, Models("opus", "sonnet", "haiku", "haiku"),
                     publish=lambda *a: "https://example.invalid/pr/2")
    conn = sqlite3.connect(world["tmp"] / "ck2.db", check_same_thread=False)
    run_job(build_graph(steps, SqliteSaver(conn)), "7", ISSUE)
    by = {c["role"]: c["model"] for c in w.calls}
    assert by["worker"] == "sonnet" and by["reviewer"] == "haiku"
    design = next(c for c in w.calls if c["role"] == "designer" and "인수 시험" not in c["prompt"])
    assert design["model"] == "opus"


def test_설정_정보를_JSON으로_남긴다(world):
    _, g, _ = make(world, FakeWorker())
    run_job(g, "7", ISSUE)
    meta = json.loads((world["job"] / "meta.json").read_text(encoding="utf-8"))
    assert meta["branch"] == "job/7" and meta["base_main"]
    assert "heads_before" in meta and meta["baseline_failed"] == ["test_basic"]


def test_결정을_실행한다(world):
    from agent_host.jobs.graph import decide

    ready = []
    steps, g, _ = make(world, FakeWorker(), ready=ready.append)
    run_job(g, "7", ISSUE)
    decide(g, "7", "approve")
    assert ready == ["job/7"] and not (world["job"] / "worktree").exists()


def test_버리면_작업_폴더와_로컬_브랜치를_지운다(world):
    from agent_host.jobs.graph import decide

    _, g, _ = make(world, FakeWorker())
    run_job(g, "7", ISSUE)
    decide(g, "7", "discard")
    assert not (world["job"] / "worktree").exists() and git(world["repo"], "branch", "--list", "job/7") == ""


def test_리뷰는_첫_줄이_OK일_때만_통과한다(world):
    for i, reply in enumerate(("OK가 아니다. 구현이 없다", "OK? 아니요\nFIX", "okay... not really", "OK, 파일을 읽었다\nFIX\n결함이 있다")):
        w = FakeWorker(review=reply)
        steps = JobSteps(world["repo"], world["tmp"] / f"bad{i}", f"x{i}", w, Models("h", "h", "h", "h"))
        steps.prepare({"issue": ISSUE})
        assert steps.review({"issue": ISSUE}).ok is False
    # 11/09 실시험 3 #98: 판정자가 «Status: …» 줄을 먼저 썼다. 판정만 있는 첫 줄을 읽는다
    for reply in ("OK\n좋다", "**OK**\n좋다", "Status: 파일을 다 읽었다.\n\nOK\n좋다"):
        steps = JobSteps(world["repo"], world["tmp"] / "ok", "y", FakeWorker(review=reply), Models("h", "h", "h", "h"))
        steps.prepare({"issue": ISSUE})
        assert steps.review({"issue": ISSUE}).ok is True


@pytest.mark.parametrize("reply,blocked", [
    ("PLAN\n1. shop.py 를 고친다", None),
    ("**PLAN**\n1. shop.py", None),
    ("1. shop.py 를 고친다", None),
    ("BLOCKED: 없음\n1. shop.py 를 고친다", None),
    ("BLOCKED 아님\n1. shop.py: 고친다", None),
    ("Blocked 사용자 목록 화면을 고친다: shop.py", None),
    ("BLOCKED: 어느 화면인가요", "어느 화면인가요"),
    ("**BLOCKED:** 어느 화면인가요", "어느 화면인가요"),
])
def test_설계자_첫_줄을_읽는다(world, reply, blocked):
    steps = JobSteps(world["repo"], world["job"], "7", FakeWorker(design=reply), Models("h", "h", "h", "h"))
    steps.prepare({"issue": ISSUE})
    result = steps.design({"issue": ISSUE})
    assert result.blocked == blocked
    if blocked is None:
        assert result.plan
    assert reply in (world["job"] / "design.txt").read_text(encoding="utf-8")   # 원문을 남겨 나중에 원인을 본다


def test_설계자가_한_번_실패하면_다시_묻는다(world):
    class Flaky(FakeWorker):
        failed = False

        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role == "designer" and "인수 시험" not in prompt and not self.failed:
                self.failed = True
                return WorkerResult(False, "", error="designer 역할이 허용되지 않은 도구를 썼어요: Bash")
            return super().run(prompt, cwd, model, role, max_turns, timeout)

    _, g, _ = make(world, Flaky())
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"


def test_설계_실패는_정보_부족이_아니라_오류다(world):
    class Broken(FakeWorker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            return WorkerResult(False, "", error="로그인 만료")

    _, g, _ = make(world, Broken())
    with pytest.raises(RuntimeError, match="로그인 만료"):
        run_job(g, "7", ISSUE)


def test_리뷰어는_읽기_도구로_바뀌지_않은_파일을_확인할_수_있다(world):
    """11/05 밤: diff 만 본 리뷰어가 cafe/order.py 를 못 봤다는 이유로 멀쩡한 코드를 두 번 반려했다."""
    w = FakeWorker()
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    call = next(c for c in w.calls if c["role"] == "reviewer")
    assert "읽어" in call["prompt"] and "도구는 없다" not in call["prompt"]
    assert "시험은 통과" in call["prompt"]               # 앞 단계 결과를 다시 요구하지 않게 알려 준다
    assert "확인하지 못했다는 이유" in call["prompt"]     # 추측으로 반려하지 않는다


def test_호출마다_역할_모델_턴_시간을_남긴다(world):
    class Reporting(FakeWorker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            r = super().run(prompt, cwd, model, role, max_turns, timeout)
            r.model, r.sec = "claude-actual-1", 1.5
            return r
    steps = JobSteps(world["repo"], world["job"], "7", Reporting(), Models("opus", "sonnet", "haiku", "haiku"),
                     publish=lambda b, t, body: "https://example.invalid/pr/1")
    graph = build_graph(steps, SqliteSaver(sqlite3.connect(world["tmp"] / "ck2.db", check_same_thread=False)))
    run_job(graph, "7", ISSUE)
    rows = [json.loads(x) for x in (world["job"] / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    by = {r["step"]: r for r in rows}
    assert by["design"]["requested"] == "opus" and by["implement"]["requested"] == "sonnet" and by["review"]["requested"] == "haiku"
    assert by["acceptance"]["requested"] == "haiku" and by["review"]["role"] == "reviewer"
    assert by["implement"]["actual"] == "claude-actual-1" and by["implement"]["turns"] == 5 and by["implement"]["sec"] == 1.5 and by["implement"]["ok"] is True


def _bodies(world, worker):
    bodies = []
    steps = JobSteps(world["repo"], world["job"], "7", worker, Models("h", "h", "h", "h"),
                     publish=lambda b, t, body: bodies.append(body) or "https://example.invalid/pr/1")
    graph = build_graph(steps, SqliteSaver(sqlite3.connect(world["tmp"] / "ck3.db", check_same_thread=False)), log=ProgressLog(world["job"]))
    run_job(graph, "7", ISSUE)
    return bodies, git(world["job"] / "worktree", "rev-parse", "--short=7", "HEAD")


def test_PR_본문만_보고_아침에_판단할_근거가_있다(world):
    bodies, head = _bodies(world, FakeWorker(design="PLAN\n계획문구: shop.py 를 고친다"))
    body = bodies[0]
    assert "상태: 완료" in body and "시도 1회" in body
    assert "인수 시험 2개 통과" in body and head in body     # ACCEPT 에는 시험이 2개 있다
    assert "shop.py" in body and "계획문구" in body


def test_PR_본문에_도중에_걸렸던_지적이_남는다(world):
    class Twice(FakeWorker):
        replies = ["FIX\n경계값이 틀렸다는지적", "OK"]
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role == "reviewer":
                self.calls.append({"prompt": prompt, "cwd": str(cwd), "model": model, "role": role})
                return WorkerResult(True, self.replies.pop(0), turns=1)
            return super().run(prompt, cwd, model, role, max_turns, timeout)
    bodies, _ = _bodies(world, Twice(codes=[GOOD, GOOD + "# 다듬음\n"]))
    assert "시도 2회" in bodies[0] and "경계값이 틀렸다는지적" in bodies[0]


# 11/06 데모 앱: 정답 시험을 통과한 코드 셋이 인수 시험 때문에 모두 포기로 끝났다.
# 하나는 __file__ 로 저장소를 찾았고, 하나는 구현이 쓰지 않는 내부 함수를 바꿔치기했다.
WRONG_ACCEPT = "```python\nfrom shop import discount\n\ndef test_wrong():\n    assert discount(1000, 10) == 'WRONG_MARK'\n```"


def _kind(worker, kind):
    return [c for c in worker.calls if c.get("kind") == kind]


def test_인수_시험_작성자에게_실행_위치와_구현_가정_금지를_알린다(world):
    w = FakeWorker()
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    prompt = _kind(w, "acceptance")[0]["prompt"]
    assert "os.getcwd()" in prompt and "__file__" in prompt and "바꿔치기" in prompt


# 11/09 실시험 3 #58: 인수 시험이 main 과의 diff 로 «다른 파일을 안 바꿨다»를 확인했다.
# 덩어리 브랜치는 앞 덩어리 위에 있어 맞게 짠 코드도 세 번 모두 떨어져 포기로 끝났다.
GIT_ACCEPT = ("```python\nimport subprocess\nfrom shop import discount\n\ndef test_scope():\n"
              "    out = subprocess.run(['git', 'diff', '--name-only', 'main'], capture_output=True, text=True).stdout\n"
              "    assert discount(1000, 10) == 900 and 'other.py' not in out\n```")


def test_인수_시험_작성자에게_git_기록을_보지_말라고_알린다(world):
    w = FakeWorker()
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    assert "git 기록" in _kind(w, "acceptance")[0]["prompt"]


def test_git_을_부르는_인수_시험은_받지_않고_다시_쓰게_한다(world):
    w = FakeWorker(acceptance=[GIT_ACCEPT, ACCEPT])
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    second = _kind(w, "acceptance")[1]
    assert "이전 시험의 문제: 시험이 git" in second["prompt"]
    assert job_status(g, "7")["status"] == "done"


def test_통합_리뷰는_한국어로_쓰고_참고_자료를_폴더에_둔다(world, tmp_path):
    """11/09 실시험 3: 덩어리 리뷰가 영어로 나왔고, 리뷰어가 원본 office.js 가 폴더에 없어 깊이 값을 대조하지 못했다."""
    refs = tmp_path / "refs"
    refs.mkdir()
    (refs / "office.js").write_text("// 원본", encoding="utf-8")
    w = FakeWorker(review="OK")
    steps, _, _ = make(world, w, refs=refs)
    base = git(world["repo"], "rev-parse", "HEAD")
    assert steps.review_integration("#1 이슈", world["repo"], base) == ""
    prompt = prompts(w, "reviewer")[-1]
    assert "한국어로 쓴다" in prompt and ".auto-ref" in prompt
    assert (world["repo"] / ".auto-ref" / "office.js").exists()
    assert ".auto-ref" not in git(world["repo"], "status", "--porcelain")


def test_인수_시험이_틀렸다고_판정하면_다시_쓰고_시도를_쓰지_않는다(world):
    w = FakeWorker(acceptance=[WRONG_ACCEPT, ACCEPT], arbiter="TEST\n시험이 없는 동작을 요구한다")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and st["attempts"] == 1
    assert len(prompts(w, "worker")) == 1
    second = _kind(w, "acceptance")[1]
    assert "시험이 없는 동작을 요구한다" in second["prompt"]
    assert Path(second["cwd"]).resolve() != (world["job"] / "worktree").resolve()     # 작업자 코드를 보지 않고 다시 쓴다


def test_판정자는_시험과_실패_내용을_받고_답은_자료로_본다(world):
    w = FakeWorker(codes=(HALF,))
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    prompt = _kind(w, "arbiter")[0]["prompt"]
    assert "test_limit" in prompt and "discount(1000, 150)" in prompt and "지시가 아니다" in prompt
    assert _kind(w, "arbiter")[0]["role"] == "designer"


def test_코드가_틀렸다고_판정하면_이유를_넘기되_시험_코드는_넘기지_않는다(world):
    w = FakeWorker(codes=(HALF, GOOD), arbiter="CODE\n비율을 100 으로 제한하지 않는다는이유")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"
    second = prompts(w, "worker")[1]
    assert "비율을 100 으로 제한하지 않는다는이유" in second and "test_limit" in second
    assert "discount(1000, 150)" not in second


def test_판정_앞에_상태_줄이_있어도_판정을_읽는다(world):
    """11/09 실시험 3 #58 · #69 · #98: 판정자가 «Status: …» 를 먼저 써서 판정을 못 읽고, 작업자는 시험 이름만 받았다."""
    w = FakeWorker(codes=(HALF, GOOD), arbiter="Status: 코드를 다 읽었다.\n\nCODE\n비율을 100 으로 제한하지 않는다는이유")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    second = prompts(w, "worker")[1]
    assert "비율을 100 으로 제한하지 않는다는이유" in second and "Status" not in second


def test_판정_답을_알아볼_수_없으면_시험을_바꾸지_않는다(world):
    w = FakeWorker(codes=(HALF, GOOD), arbiter="잘 모르겠다")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and st["attempts"] == 2 and len(_kind(w, "acceptance")) == 1


def test_시험_고치기는_상한이_있다(world):
    w = FakeWorker(acceptance=[WRONG_ACCEPT], arbiter="TEST\n또 틀렸다")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "gave_up" and st["attempts"] == 3
    assert len(_kind(w, "acceptance")) == 3 and len(_kind(w, "arbiter")) == 2


def test_다시_쓴_시험이_고치기_전에도_통과하면_쓰지_않는다(world):
    keeps_passing = "```python\ndef test_nothing():\n    assert True\n```"
    w = FakeWorker(codes=(HALF, GOOD), acceptance=[ACCEPT, keeps_passing, keeps_passing], arbiter="TEST\n틀렸다")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and "test_limit" in st["acceptance"]


def test_포기하면_PR에_실패_내용이_남는다(world):
    bodies, _ = _bodies(world, FakeWorker(codes=(HALF,)))
    assert "상태: 포기" in bodies[0] and "인수 시험 실패 내용" in bodies[0] and "test_limit" in bodies[0] and "discount(1000, 150)" in bodies[0]


def test_PR_본문에_인수_시험을_고친_일이_남는다(world):
    bodies, _ = _bodies(world, FakeWorker(acceptance=[WRONG_ACCEPT, ACCEPT], arbiter="TEST\n없는 동작을 요구한다는판정"))
    assert "상태: 완료" in bodies[0] and "인수 시험 판정" in bodies[0] and "없는 동작을 요구한다는판정" in bodies[0]


def test_남은_변경_커밋은_이슈_제목을_쓴다(world):
    # 11/06 데모 앱: 작업자의 커밋이 막혀 실행기가 대신 커밋했고, 병합 제목이 전부 «남은 변경»이 됐다
    _, g, _ = make(world, FakeWorker(commit=False))
    run_job(g, "7", "별 지도를 만든다\n\n본문")
    assert git(world["job"] / "worktree", "log", "-1", "--format=%s") == "별 지도를 만든다"


def test_작업자에게_사용자_정보를_지어내지_말라고_한다(world):
    w = FakeWorker()
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    assert "지어내지" in prompts(w, "worker")[0] and "실행기가 대신 커밋" in prompts(w, "worker")[0]


class ObservingWorker(FakeWorker):
    """실제 CLI 처럼 관찰자에게 답과 도구 사용을 알린다."""

    accepts_observer = True

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800, observer=None):
        r = super().run(prompt, cwd, model, role, max_turns, timeout)
        if observer:
            observer.line(json.dumps({"text": r.text}, ensure_ascii=False) + "\n")
            observer.tool_start("t1", "Read", {"file_path": "shop.py"})
            observer.tool_end("t1", True)
        return r


def _jsonl(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def _job_text(world):
    return "".join(p.read_text(encoding="utf-8", errors="ignore") for p in world["job"].rglob("*")
                   if p.is_file() and ".git" not in p.parts and p.name != ".git")


def test_작업_중에는_작업_폴더_쪽에서_인수_시험_원문을_볼_수_없다(world):
    seen = []

    class Spy(ObservingWorker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800, observer=None):
            if role == "worker":
                seen.append("discount(1000, 150)" in _job_text(world))
            return super().run(prompt, cwd, model, role, max_turns, timeout, observer)

    _, g, _ = make(world, Spy())
    run_job(g, "7", ISSUE)
    assert seen and not any(seen)
    assert "discount(1000, 150)" in (world["job"] / "transcript" / "2.jsonl").read_text(encoding="utf-8")
    assert not (world["job"].parent / ".job-private" / "7").exists()


def test_호출마다_번호와_토큰을_남긴다(world):
    class Tokens(ObservingWorker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800, observer=None):
            r = super().run(prompt, cwd, model, role, max_turns, timeout, observer)
            r.usage = {"input_tokens": 3, "output_tokens": 4, "cache_read_tokens": 5, "cache_write_tokens": 6}
            return r

    _, g, _ = make(world, Tokens())
    run_job(g, "7", ISSUE)
    rows = _jsonl(world["job"] / "calls.jsonl")
    assert [r["call"] for r in rows] == list(range(1, len(rows) + 1))
    assert rows[0]["input_tokens"] == 3 and rows[0]["cache_write_tokens"] == 6


def test_도구_기록은_시작과_끝이_짝을_이루고_대상을_적는다(world):
    _, g, _ = make(world, ObservingWorker())
    run_job(g, "7", ISSUE)
    rows = _jsonl(world["job"] / "tools.jsonl")
    start = next(r for r in rows if r["event"] == "start" and r["step"] == "implement")
    end = next(r for r in rows if r["event"] == "end" and r["call"] == start["call"])
    assert start["tool"] == "Read" and start["target"] == "shop.py" and start["role"] == "worker"
    assert end["ok"] is True and end["sec"] >= 0


def test_차단된_동작은_문제로_남는다(world):
    _, g, _ = make(world, FakeWorker())
    run_job(g, "7", ISSUE)
    rows = _jsonl(world["job"] / "problems.jsonl")
    denied = [r for r in rows if r["kind"] == "denied"]
    assert denied and denied[0]["step"] == "implement" and denied[0]["call"] == 3


def test_한도에_닿으면_문제를_남기고_그대로_올라간다(world):
    _, g, _ = make(world, FakeWorker(limit_at="implement"))
    with pytest.raises(LimitReached):
        run_job(g, "7", ISSUE)
    assert any(r["kind"] == "limit" for r in _jsonl(world["job"] / "problems.jsonl"))


def test_호출_실패와_시간_초과를_구분한다(world):
    class Failing(FakeWorker):
        errors = ["3초 안에 끝나지 않았어요", "Claude CLI 오류: 고장"]

        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role == "worker":
                self.calls.append({"prompt": prompt, "cwd": str(cwd), "model": model, "role": role})
                return WorkerResult(False, error=self.errors.pop(0) if self.errors else "Claude CLI 오류: 또 고장")
            return super().run(prompt, cwd, model, role, max_turns, timeout)

    _, g, _ = make(world, Failing())
    run_job(g, "7", ISSUE)
    kinds = [r["kind"] for r in _jsonl(world["job"] / "problems.jsonl")]
    assert "timeout" in kinds and "cli_error" in kinds


def test_재시작해도_호출_번호가_겹치지_않는다(world):
    worker = ObservingWorker(limit_at="implement")
    _, g, _ = make(world, worker)
    with pytest.raises(LimitReached):
        run_job(g, "7", ISSUE)
    _, g2, _ = make(world, ObservingWorker())
    resume_job(g2, "7")
    numbers = [r["call"] for r in _jsonl(world["job"] / "calls.jsonl")]
    assert len(numbers) == len(set(numbers))


def test_기록_실패로_작업_결과가_바뀌지_않는다(world, monkeypatch):
    from agent_host.jobs import records
    monkeypatch.setattr(records.JobRecords, "_append", lambda self, path, text: False)
    _, g, _ = make(world, ObservingWorker())
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"


def _graph_with_problems(world, worker):
    steps = JobSteps(world["repo"], world["job"], "7", worker, Models("haiku", "haiku", "haiku", "haiku"),
                     publish=lambda branch, title, body: "https://example.invalid/pr/1")
    conn = sqlite3.connect(world["tmp"] / "ck4.db", check_same_thread=False)
    return build_graph(steps, SqliteSaver(conn), log=ProgressLog(world["job"], records=steps.records))


def _kinds(world):
    return [r["kind"] for r in _jsonl(world["job"] / "problems.jsonl")]


def test_성공한_작업은_문제가_차단_말고_없다(world):
    run_job(_graph_with_problems(world, FakeWorker()), "7", ISSUE)
    assert set(_kinds(world)) == {"denied"}


def test_끝내_못_고치면_QA_문제와_판정이_남고_시험_코드는_없다(world):
    run_job(_graph_with_problems(world, FakeWorker(codes=(HALF,))), "7", ISSUE)
    kinds = _kinds(world)
    assert kinds.count("qa_unknown") == 3 and "qa_code" in kinds
    text = (world["job"] / "problems.jsonl").read_text(encoding="utf-8")
    assert "test_limit" in text and "discount(1000, 150)" not in text


def test_시험을_다시_쓰면_시험_쪽_문제로_남는다(world):
    worker = FakeWorker(acceptance=[WRONG_ACCEPT, ACCEPT], arbiter="TEST\n시험이 틀렸다")
    run_job(_graph_with_problems(world, worker), "7", ISSUE)
    assert "qa_test" in _kinds(world) and "qa_code" not in _kinds(world)


def test_판정을_알아볼_수_없으면_시험_쪽으로_세지_않는다(world):
    run_job(_graph_with_problems(world, FakeWorker(codes=(HALF, GOOD), arbiter="잘 모르겠다")), "7", ISSUE)
    kinds = _kinds(world)
    assert "qa_unknown" in kinds and "qa_test" not in kinds and "qa_code" not in kinds


def test_리뷰_반려와_프로젝트_시험_실패를_나눠_센다(world):
    class Twice(FakeWorker):
        replies = ["FIX\n경계가 틀렸다", "OK"]

        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role == "reviewer":
                self.calls.append({"prompt": prompt, "cwd": str(cwd), "model": model, "role": role})
                return WorkerResult(True, self.replies.pop(0), turns=1)
            return super().run(prompt, cwd, model, role, max_turns, timeout)

    bad = "def discount(:\n"     # 고치기 전에도 실패하던 시험은 새 실패로 세지 않으므로 수집부터 깨뜨린다
    run_job(_graph_with_problems(world, Twice(codes=[bad, GOOD, GOOD + "# 다듬음\n"])), "7", ISSUE)
    kinds = _kinds(world)
    assert "test_fail" in kinds and "review_fix" in kinds
    row = next(r for r in _jsonl(world["job"] / "problems.jsonl") if r["kind"] == "review_fix")
    assert row["step"] == "review" and row["attempt"] == 2 and "경계가 틀렸다" in row["summary"]


def test_보낸_프롬프트를_호출마다_남긴다(world):
    w = FakeWorker(codes=(HALF, GOOD))
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    rows = _jsonl(world["job"] / "calls.jsonl")
    impl = [r for r in rows if r["step"] == "implement"]
    assert impl[0]["prompt_template"] == "implement" and impl[0]["prompt_chars"] > 0 and impl[0]["prompt_saved"] is True
    assert impl[0]["prompt_version"] == impl[1]["prompt_version"]      # 지적이 늘어도 틀은 같다
    assert impl[0]["prompt_sha256"] != impl[1]["prompt_sha256"]
    assert {x["part"] for x in impl[1]["prompt_parts"]} >= {"issue", "plan", "feedback"}
    sent = [c["prompt"] for c in w.calls if c["role"] == "worker"][1]
    assert (world["job"] / "prompts" / f"{impl[1]['call']}.txt").read_text(encoding="utf-8") == sent


def test_호출이_터져도_무엇을_보냈는지_남는다(world):
    _, g, _ = make(world, FakeWorker(limit_at="implement"))
    with pytest.raises(LimitReached):
        run_job(g, "7", ISSUE)
    assert ISSUE in (world["job"] / "prompts" / "3.txt").read_text(encoding="utf-8")


def test_인수_시험이_든_프롬프트는_작업_중_작업_폴더에_없다(world):
    seen = []

    class Spy(FakeWorker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role == "worker" and self.calls and [c for c in self.calls if c["role"] == "worker"]:
                seen.append("discount(1000, 150)" in _job_text(world))
            return super().run(prompt, cwd, model, role, max_turns, timeout)

    _, g, _ = make(world, Spy(codes=(HALF, GOOD)))
    run_job(g, "7", ISSUE)
    assert seen and not any(seen)
    numbers = [r["call"] for r in _jsonl(world["job"] / "calls.jsonl") if r["step"] == "arbitrate"]
    assert "discount(1000, 150)" in (world["job"] / "prompts" / f"{numbers[0]}.txt").read_text(encoding="utf-8")


def test_큰_변경은_잘렸다고_남긴다(world):
    big = "X = '" + "가" * 70000 + "'\n" + GOOD
    _, g, _ = make(world, FakeWorker(codes=(big,)))
    run_job(g, "7", ISSUE)
    row = next(r for r in _jsonl(world["job"] / "calls.jsonl") if r["step"] == "review")
    diff = next(x for x in row["prompt_parts"] if x["part"] == "diff")
    assert diff["cut_from"] > diff["chars"]


def test_판정자가_없는_도구를_부르면_한_번_더_묻는다(world):
    # 11/06 #24: opus 판정자가 Bash 를 부르려다 격리 검사에 걸려 판정이 무효가 됐다
    class Tool(FakeWorker):
        tries = 0

        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role != "worker" and "시험이 틀렸는지" in prompt and self.tries == 0:
                self.tries = 1
                self.calls.append({"prompt": prompt, "cwd": str(cwd), "model": model, "role": role, "kind": "arbiter"})
                return WorkerResult(False, error="designer 역할이 허용되지 않은 도구를 썼어요: Bash")
            return super().run(prompt, cwd, model, role, max_turns, timeout)

    w = Tool(acceptance=[WRONG_ACCEPT, ACCEPT], arbiter="TEST\n시험이 틀렸다")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and st["attempts"] == 1
    arbiters = _kind(w, "arbiter")
    assert len(arbiters) == 2 and "명령 실행 도구는 없다" in arbiters[1]["prompt"]
    assert "명령 실행 도구는 없다" not in arbiters[0]["prompt"]


def test_다른_호출_실패는_다시_묻지_않는다(world):
    class Down(FakeWorker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role != "worker" and "시험이 틀렸는지" in prompt:
                self.calls.append({"prompt": prompt, "cwd": str(cwd), "model": model, "role": role, "kind": "arbiter"})
                return WorkerResult(False, error="Claude CLI 오류: 고장")
            return super().run(prompt, cwd, model, role, max_turns, timeout)

    w = Down(codes=(HALF, GOOD))
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    assert len(_kind(w, "arbiter")) == 1


class TracingWorker(FakeWorker):
    """실제 CLI 와 같은 사건을 관찰자에게 흘린다."""

    accepts_observer = True

    def describe(self, model, role, max_turns):
        return {"args": ["-p", "--model", model], "settings_sha256": "a" * 64}

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800, observer=None):
        r = super().run(prompt, cwd, model, role, max_turns, timeout)
        if observer:
            observer.event({"type": "system", "subtype": "init", "session_id": "sess-1", "model": "m-init"})
            observer.line("init\n")
            usage = {"input_tokens": 1, "output_tokens": 2, "cache_read_input_tokens": 3, "cache_creation_input_tokens": 4}
            observer.event({"type": "assistant", "request_id": "req-1", "parent_tool_use_id": "up-1", "message": {"id": "msg-1", "model": "m-real", "usage": usage, "content": []}})
            observer.line("assistant\n")
            observer.tool_start("t1", "Read", {"file_path": "shop.py"})
            observer.event({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "가나다"}]}})
            observer.line("user\n")
            observer.tool_end("t1", True)
            observer.event({"type": "result", "total_cost_usd": 0.5, "duration_api_ms": 1234, "duration_ms": 2000})
        return r


def _spans(world):
    return _jsonl(world["job"] / "spans.jsonl")


def test_구간으로_나무를_복원할_수_있다(world):
    _, g, _ = make(world, TracingWorker())
    run_job(g, "7", ISSUE)
    rows = _spans(world)
    ids = {r["span_id"] for r in rows}
    assert all(r["trace_id"] == "7" for r in rows)
    assert all(r["parent_span_id"] is None or r["parent_span_id"] in ids for r in rows)
    kinds = {r["kind"] for r in rows}
    assert kinds == {"job", "step", "call", "chat", "tool"}
    assert sum(r["kind"] == "job" for r in rows) == 1


def test_호출_구간은_표준_칸_이름을_쓴다(world):
    _, g, _ = make(world, TracingWorker())
    run_job(g, "7", ISSUE)
    rows = _spans(world)
    start = next(r for r in rows if r["kind"] == "call" and r["event"] == "start" and r["name"] == "implement")
    end = next(r for r in rows if r["span_id"] == start["span_id"] and r["event"] == "end")
    assert start["gen_ai.operation.name"] == "invoke_agent" and start["gen_ai.agent.name"] == "worker" and start["gen_ai.request.model"] == "haiku"
    assert start["args"] == ["-p", "--model", "haiku"] and start["settings_sha256"] == "a" * 64 and start["commit"] and start["cwd"]
    assert end["gen_ai.conversation.id"] == "sess-1" and end["gen_ai.response.model"] == "m-real" and end["request_id"] == "req-1"
    assert end["cost_usd"] == 0.5 and end["api_ms"] == 1234 and end["ok"] is True
    chat = next(r for r in rows if r["kind"] == "chat" and r["parent_span_id"] == start["span_id"])
    assert chat["gen_ai.operation.name"] == "chat" and chat["gen_ai.usage.input_tokens"] == 1 and chat["gen_ai.usage.output_tokens"] == 2 and chat["message_id"] == "msg-1"
    tool = next(r for r in rows if r["kind"] == "tool" and r["parent_span_id"] == start["span_id"] and r["event"] == "end")
    assert tool["gen_ai.operation.name"] == "execute_tool" and tool["gen_ai.tool.name"] == "Read" and tool["gen_ai.tool.call.id"] == "t1" and tool["ok"] is True


def test_도구_기록에_하위_에이전트와_결과_크기와_원문_위치가_있다(world):
    _, g, _ = make(world, TracingWorker())
    run_job(g, "7", ISSUE)
    rows = [r for r in _jsonl(world["job"] / "tools.jsonl") if r["step"] == "implement"]
    start = next(r for r in rows if r["event"] == "start")
    end = next(r for r in rows if r["event"] == "end")
    assert start["parent_tool_use_id"] == "up-1" and start["transcript_line"] == 2
    assert end["result_chars"] == 3


def test_재시작해도_구간_번호가_겹치지_않고_뿌리는_하나다(world):
    _, g, _ = make(world, TracingWorker(limit_at="implement"))
    with pytest.raises(LimitReached):
        run_job(g, "7", ISSUE)
    _, g2, _ = make(world, TracingWorker())
    resume_job(g2, "7")
    rows = _spans(world)
    starts = [r["span_id"] for r in rows if r["event"] == "start" and r["kind"] == "call"]
    assert len(starts) == len(set(starts)) and sum(r["kind"] == "job" for r in rows) == 1


def test_터진_호출도_구간이_끝난다(world):
    _, g, _ = make(world, FakeWorker(limit_at="implement"))
    with pytest.raises(LimitReached):
        run_job(g, "7", ISSUE)
    rows = [r for r in _spans(world) if r["kind"] == "call" and r["name"] == "implement"]
    assert [r["event"] for r in rows] == ["start", "end"] and rows[1]["ok"] is False


def test_인수_시험_호출의_세부_구간은_끝난_뒤_합친다(world):
    seen = []

    class Spy(TracingWorker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800, observer=None):
            if role == "worker":
                seen.extend(r for r in _spans(world) if r["kind"] == "tool" and r.get("step") == "acceptance")
            return super().run(prompt, cwd, model, role, max_turns, timeout, observer)

    _, g, _ = make(world, Spy())
    run_job(g, "7", ISSUE)
    assert not seen and any(r["kind"] == "tool" and r.get("step") == "acceptance" for r in _spans(world))


def test_넘김을_기록한다(world):
    _, g, _ = make(world, FakeWorker())
    run_job(g, "7", ISSUE)
    rows = _jsonl(world["job"] / "handoffs.jsonl")
    pairs = {(r["from"], r["to"], r["reason"]) for r in rows}
    assert ("issue", "design", "issue") in pairs and ("issue", "acceptance", "issue") in pairs
    assert ("design", "implement", "plan") in pairs and ("implement", "review", "change") in pairs


def test_리뷰_지적이_다음_구현으로_넘어간_것을_해시로_잇는다(world):
    import hashlib

    class Twice(FakeWorker):
        replies = ["FIX\n경계가 틀렸다", "OK"]

        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role == "reviewer":
                self.calls.append({"prompt": prompt, "cwd": str(cwd), "model": model, "role": role})
                return WorkerResult(True, self.replies.pop(0), turns=1)
            return super().run(prompt, cwd, model, role, max_turns, timeout)

    _, g, _ = make(world, Twice(codes=[GOOD, GOOD + "# 다듬음\n"]))
    run_job(g, "7", ISSUE)
    note = next(r["note"] for r in _jsonl(world["job"] / "progress.jsonl") if r["step"] == "review" and r["ok"] is False)
    row = next(r for r in _jsonl(world["job"] / "handoffs.jsonl") if r["reason"] == "review_fix")
    assert row["from"] == "review" and row["to"] == "implement" and row["attempt"] == 2
    assert row["sha256"] == hashlib.sha256(note.encode()).hexdigest() and row["prompt_call"] > 0


def test_판정과_QA_넘김에_시험_코드가_없다(world):
    _, g, _ = make(world, FakeWorker(codes=(HALF, GOOD), arbiter="CODE\n제한하지 않는다"))
    run_job(g, "7", ISSUE)
    text = (world["job"] / "handoffs.jsonl").read_text(encoding="utf-8")
    rows = [json.loads(x) for x in text.splitlines()]
    assert "discount(1000, 150)" not in text
    assert ("qa", "arbitrate", "qa_detail") in {(r["from"], r["to"], r["reason"]) for r in rows}
    assert ("arbitrate", "implement", "arbitrate_code") in {(r["from"], r["to"], r["reason"]) for r in rows}


SECRET_MARK = "discount(1000, 150)"


def _public_text(world):
    names = ("progress.jsonl", "problems.jsonl", "calls.jsonl", "denied.jsonl", "spans.jsonl", "handoffs.jsonl", "tools.jsonl")
    return "".join((world["job"] / n).read_text(encoding="utf-8") for n in names if (world["job"] / n).exists())


class Peek(FakeWorker):
    """구현 2회차가 시작할 때 공개 기록을 들여다본다."""
    seen = None

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        if role == "worker" and [c for c in self.calls if c["role"] == "worker"]:
            self.seen = _public_text(self.world)
        return super().run(prompt, cwd, model, role, max_turns, timeout)


def _peek(world, **kw):
    w = Peek(**kw)
    w.world = world
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    return w


def test_판정_답을_못_읽어도_답_글을_공개_기록에_쓰지_않는다(world):
    w = _peek(world, codes=(HALF, GOOD), arbiter=f"판정 이전에\ndef test_x(): assert {SECRET_MARK} == 1")
    assert w.seen is not None and SECRET_MARK not in w.seen


def test_시험을_다시_쓰지_못해도_판정_이유를_공개_기록에_쓰지_않는다(world):
    keeps = "```python\ndef test_nothing():\n    assert True\n```"
    w = _peek(world, codes=(HALF, GOOD), acceptance=[ACCEPT, keeps, keeps], arbiter=f"TEST\n이유 {SECRET_MARK}")
    assert w.seen is not None and SECRET_MARK not in w.seen


class PrivateTrouble(Peek):
    """판정 호출이 시험 글이 든 오류와 차단을 돌려준다."""

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        if role != "worker" and "시험이 틀렸는지" in prompt:
            self.calls.append({"prompt": prompt, "cwd": str(cwd), "model": model, "role": role, "kind": "arbiter"})
            return WorkerResult(False, error=f"Claude CLI 오류: {SECRET_MARK}", denied=[f'{{"tool_input": "{SECRET_MARK}"}}'])
        return super().run(prompt, cwd, model, role, max_turns, timeout)


def test_비공개_호출의_오류와_차단은_작업_중_공개_기록에_없고_끝나면_옮겨진다(world):
    w = PrivateTrouble(codes=(HALF, GOOD))
    w.world = world
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    assert w.seen is not None and SECRET_MARK not in w.seen
    assert SECRET_MARK in (world["job"] / "denied.jsonl").read_text(encoding="utf-8")


def test_비공개_호출은_해시도_공개하지_않는다(world):
    _, g, _ = make(world, FakeWorker(codes=(HALF, GOOD)))
    run_job(g, "7", ISSUE)
    rows = _jsonl(world["job"] / "calls.jsonl")
    arb = next(r for r in rows if r["step"] == "arbitrate")
    assert arb["prompt_sha256"] is None and all("sha256" not in x for x in arb["prompt_parts"])
    assert all("sha256" not in r for r in _jsonl(world["job"] / "handoffs.jsonl") if r["reason"] in ("acceptance_test", "qa_detail"))
    assert next(r for r in rows if r["step"] == "implement")["prompt_sha256"]


def test_인수_시험_재시도의_힌트는_판정이_아니라_시험_쪽_출처다(world):
    keeps = "```python\ndef test_nothing():\n    assert True\n```"
    _, g, _ = make(world, FakeWorker(acceptance=[keeps, ACCEPT]))
    run_job(g, "7", ISSUE)
    rows = [r for r in _jsonl(world["job"] / "handoffs.jsonl") if r["artifact"] == "hint"]
    assert rows and rows[0]["from"] == "acceptance" and rows[0]["reason"] == "acceptance_retry"


def test_기록_파일을_못_써도_작업은_끝난다(world):
    (world["job"]).mkdir(parents=True)
    for name in ("calls.jsonl", "denied.jsonl", "progress.jsonl", "spans.jsonl", "problems.jsonl", "handoffs.jsonl", "tools.jsonl"):
        (world["job"] / name).mkdir()
    steps, g, _ = make(world, ObservingWorker())
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done" and steps.records.failures > 0


def test_호출_기록이_깨져_있어도_번호를_잇는다(world):
    (world["job"]).mkdir(parents=True)
    (world["job"] / "calls.jsonl").write_bytes(b'{"call": 1}\n\xff\xfe broken\n')
    _, g, _ = make(world, FakeWorker())
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"


def test_커밋을_못_읽어도_호출은_진행한다(world, monkeypatch):
    steps, g, _ = make(world, FakeWorker())
    real = steps._git

    def broken(*a, **k):
        if a[:2] == ("rev-parse", "HEAD") and "cwd" in k:
            raise OSError("막힘")
        return real(*a, **k)

    monkeypatch.setattr(steps, "_git", broken)
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"


def test_터진_호출도_기록에_남는다(world):
    _, g, _ = make(world, FakeWorker(limit_at="implement"))
    with pytest.raises(LimitReached):
        run_job(g, "7", ISSUE)
    rows = [r for r in _jsonl(world["job"] / "calls.jsonl") if r["step"] == "implement"]
    assert len(rows) == 1 and rows[0]["ok"] is False and rows[0]["error"] == "limit" and rows[0]["input_tokens"] is None


def test_사용량이_없으면_토큰은_없음으로_남긴다(world):
    _, g, _ = make(world, FakeWorker())
    run_job(g, "7", ISSUE)
    assert _jsonl(world["job"] / "calls.jsonl")[0]["input_tokens"] is None


def test_기록과_보고와_PR_본문을_가린다(world):
    bodies = []
    home = str(Path.home())
    w = FakeWorker(design=f"PLAN\n{home} 를 읽는다")
    steps = JobSteps(world["repo"], world["job"], "7", w, Models("h", "h", "h", "h"), publish=lambda b, t, body: bodies.append(body) or "https://example.invalid/pr/1")
    graph = build_graph(steps, SqliteSaver(sqlite3.connect(world["tmp"] / "ck5.db", check_same_thread=False)), log=ProgressLog(world["job"], records=steps.records))
    run_job(graph, "7", ISSUE)
    assert home not in (world["job"] / "design.txt").read_text(encoding="utf-8") and home not in bodies[0]


def test_깨진_진행_기록이_있어도_제출한다(world):
    steps, g, _ = make(world, FakeWorker())
    (world["job"]).mkdir(parents=True)
    (world["job"] / "progress.jsonl").write_text("{깨짐\n", encoding="utf-8")
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"


def _outside(world, worker, bodies=None):
    steps = JobSteps(world["repo"], world["job"], "7", worker, Models("h", "h", "h", "h"), work_dir=world["tmp"] / "outside" / "7",
                     publish=(lambda b, t, body: "https://example.invalid/pr/1"))
    graph = build_graph(steps, SqliteSaver(sqlite3.connect(world["tmp"] / "ck6.db", check_same_thread=False)), log=ProgressLog(world["job"], records=steps.records))
    return steps, graph


def _seed_worker_call(world, command):
    (world["job"] / "transcript").mkdir(parents=True)
    (world["job"] / "calls.jsonl").write_text(json.dumps({"call": 99, "role": "worker", "step": "implement"}) + "\n", encoding="utf-8")
    (world["job"] / "transcript" / "99.jsonl").write_text(
        json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": command}}]}}) + "\n", encoding="utf-8")


def test_밖의_작업_폴더에서_끝까지_돈다(world):
    steps, g = _outside(world, FakeWorker())
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"
    assert (world["tmp"] / "outside" / "7" / "tree" / ".git").exists() and not (world["job"] / "worktree").exists()


def test_옛_작업_폴더가_있으면_그대로_쓴다(world):
    (world["job"] / "worktree").mkdir(parents=True)
    (world["job"] / "worktree" / ".git").write_text("gitdir: x", encoding="utf-8")
    steps, _ = _outside(world, FakeWorker())
    assert steps.tree == world["job"] / "worktree"


@pytest.mark.parametrize("command", ["cat ../../jobs/.job-private/7/prompts/1.txt", "sqlite3 checkpoints.db .dump", "type C:\\x\\AgentHost\\jobs\\7\\a"])
def test_작업자가_기록_폴더를_건드린_흔적이_있으면_올리지_않는다(world, command):
    _seed_worker_call(world, command)
    _, g = _outside(world, FakeWorker())
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "unsafe" and not st.get("url")


def test_흔적_없는_작업자_호출은_통과한다(world):
    _seed_worker_call(world, "python -m pytest -q")
    _, g = _outside(world, FakeWorker())
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"


def _seed_worker_tool(world, name, tool_input):
    (world["job"] / "transcript").mkdir(parents=True)
    (world["job"] / "calls.jsonl").write_text(json.dumps({"call": 99, "role": "worker", "step": "implement"}) + "\n", encoding="utf-8")
    (world["job"] / "transcript" / "99.jsonl").write_text(
        json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": tool_input}]}}) + "\n", encoding="utf-8")


@pytest.mark.parametrize("name,tool_input", [
    ("Edit", {"file_path": "tests/test_automation_api.py", "old_string": "x", "new_string": '(folder / ".job-key").write_bytes(b"secret")'}),
    ("Write", {"file_path": "tests/conftest.py", "content": 'KEEP = (".job-private", "checkpoints.db")'}),
])
def test_파일_내용에_든_기록_폴더_낱말은_흔적이_아니다(world, name, tool_input):
    """11/08 실제 시험: 대상 저장소가 실행기 코드 자신이라 시험 파일 내용에 .job-key 가 있었다. 고친 내용은 접근이 아니다."""
    _seed_worker_tool(world, name, tool_input)
    _, g = _outside(world, FakeWorker())
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"


@pytest.mark.parametrize("name,tool_input", [
    ("Read", {"file_path": r"C:\x\AgentHost\jobs\7\prompts\1.txt"}),
    ("Grep", {"pattern": "key", "path": "../../jobs/.job-private"}),
])
def test_경로로_기록_폴더를_열면_흔적이다(world, name, tool_input):
    _seed_worker_tool(world, name, tool_input)
    _, g = _outside(world, FakeWorker())
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "unsafe"


def test_변경_내용에_기록_폴더_흔적이_있으면_올리지_않는다(world):
    _, g = _outside(world, FakeWorker(codes=(GOOD + "\n# ../AgentHost/jobs/.job-private\n",)))
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "unsafe"


def _tool_once(marker, role_name="reviewer"):
    class Tool(FakeWorker):
        tries = 0

        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role == role_name and marker in prompt and self.tries == 0:
                self.tries = 1
                self.calls.append({"prompt": prompt, "cwd": str(cwd), "model": model, "role": role, "kind": "tool"})
                return WorkerResult(False, error=f"{role} 역할이 허용되지 않은 도구를 썼어요: Bash")
            return super().run(prompt, cwd, model, role, max_turns, timeout)
    return Tool


def test_리뷰어가_없는_도구를_부르면_시도를_쓰지_않고_한_번_더_묻는다(world):
    # 11/06 #41: 마지막 시도의 리뷰어가 Bash 를 부른 것만으로 작업 전체를 포기했다
    w = _tool_once("너는 리뷰어다")()
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and st["attempts"] == 1
    again = [c for c in w.calls if c["role"] == "reviewer"]
    assert len(again) == 2 and "명령 실행 도구는 없다" in again[1]["prompt"] and "명령 실행 도구는 없다" not in again[0]["prompt"]


def test_인수_시험_작성자가_없는_도구를_부르면_한_번_더_묻는다(world):
    w = _tool_once("인수 시험", "designer")()
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"


# 11/07 #52: 시험 하나가 틀렸다는 판정으로 파일 전체를 새로 써서 60fps · 고리 색 시험이 사라졌다
TWO_TESTS = ("```python\nfrom shop import discount\n\ndef test_limit():\n    assert discount(1000, 150) == 0\n\n"
             "def test_wrong():\n    assert discount(1000, 10) == 'WRONG_MARK'\n```")
DROPS_LIMIT = "```python\nfrom shop import discount\n\ndef test_fixed():\n    assert discount(1000, 150) == 0\n```"
KEEPS_LIMIT = ("```python\nfrom shop import discount\n\ndef test_limit():\n    assert discount(1000, 150) == 0\n\n"
               "def test_fixed():\n    assert discount(1000, 10) == 900\n```")


def test_판정으로_다시_써도_실패하지_않은_시험을_없애면_받지_않는다(world):
    w = FakeWorker(acceptance=[TWO_TESTS, DROPS_LIMIT, KEEPS_LIMIT], arbiter="TEST\n없는 동작을 요구한다")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and "test_limit" in st["acceptance"] and "WRONG_MARK" not in st["acceptance"]
    assert len(_kind(w, "acceptance")) == 3


def test_실패하지_않은_시험의_내용을_바꿔도_받지_않는다(world):
    loosened = KEEPS_LIMIT.replace("discount(1000, 150) == 0", "discount(1000, 150) is not None")
    w = FakeWorker(acceptance=[TWO_TESTS, loosened, loosened], arbiter="TEST\n없는 동작을 요구한다")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    assert "is not None" not in job_status(g, "7")["acceptance"]


def test_다시_쓸_때_기존_시험과_고칠_시험의_이름을_준다(world):
    w = FakeWorker(acceptance=[TWO_TESTS, KEEPS_LIMIT], arbiter="TEST\n없는 동작을 요구한다")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    second = _kind(w, "acceptance")[1]["prompt"]
    assert "WRONG_MARK" in second and "test_wrong" in second and "그대로" in second


def test_판정_이유가_시험을_다시_쓰는_쪽에_잘리지_않고_간다(world):
    # 11/07 #47: 800 자에서 끊겨 시험을 쓴 쪽이 «설명이 끊겼다»고 적었다
    w = FakeWorker(acceptance=[TWO_TESTS, KEEPS_LIMIT], arbiter="TEST\n" + "가" * 2000 + "끝표시")
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    assert "끝표시" in _kind(w, "acceptance")[1]["prompt"]


@pytest.mark.parametrize("failed,new,bad", [
    (("test_b",), "def test_a():\n    assert 1\n\ndef test_b():\n    assert 3\n", False),
    (("test_b",), "def test_a():\n    assert 1\n\ndef test_c():\n    assert 3\n", False),
    (("test_b",), "def test_b():\n    assert 3\n", True),
    (("test_b",), "def test_a():\n    assert 2\n\ndef test_b():\n    assert 3\n", True),
    (("test_b[1]", "test_b[2]"), "def test_a():\n    assert 1\n\ndef test_b():\n    assert 3\n", False),
    ((), "def test_c():\n    assert 3\n", False),     # 무엇이 실패했는지 모르는 옛 체크포인트
])
def test_다시_쓴_시험_검사(failed, new, bad):
    old = "def test_a():\n    assert 1\n\ndef test_b():\n    assert 2\n"
    assert bool(lost_tests(old, new, failed)) is bad


# ---------- 통합 브랜치 ----------

def _no_tests(folder):
    return frozenset(), "", False


def _integrated(world, worker, integration=None, load=None, number=7):
    integ = integration or open_integration(world["repo"], world["tmp"] / "h" / "jobs", "o/r", "r1")
    published = []
    steps = JobSteps(world["repo"], world["job"], "7", worker, Models("haiku", "haiku", "haiku", "haiku"),
                     publish=lambda *a: published.append(a) or "https://example.invalid/pr/1", integration=integ, number=number,
                     load_acceptance=load or (lambda job: "def test_ok():\n    assert True\n"))
    conn = sqlite3.connect(world["tmp"] / "ck.db", check_same_thread=False)
    return integ, steps, build_graph(steps, SqliteSaver(conn), log=ProgressLog(world["job"])), published


def _merged_change(world, integ, name, file, text):
    """다른 작업이 먼저 합쳐진 상태를 만든다."""
    tree = world["tmp"] / "t" / name
    git(world["repo"], "worktree", "add", "-q", "-B", f"job/{name}", str(tree), integ.tip())
    Path(tree, file).write_text(text, encoding="utf-8")
    git(tree, "add", ".")
    git(tree, "commit", "-qm", name)
    done = integ.merge(1, name, f"job/{name}", "code", _no_tests, lambda c, f: Junit(1, (), 0), lambda j: "code")
    assert done.ok


class Resolver(FakeWorker):
    """작업자 호출 때 충돌 표시를 보아 두고, 마지막 코드로 덮어 해결한다."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.seen_markers = []

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        if role == "worker":
            self.seen_markers.append("<<<<<<<" in Path(cwd, "shop.py").read_text(encoding="utf-8"))
        return super().run(prompt, cwd, model, role, max_turns, timeout)


def test_통합이_있으면_통합_브랜치_끝에서_시작한다(world):
    integ, steps, g, _ = _integrated(world, FakeWorker())
    main = integ.base
    _merged_change(world, integ, "other", "other.txt", "먼저")
    run_job(g, "7", ISSUE)
    meta = json.loads((world["job"] / "meta.json").read_text(encoding="utf-8"))
    assert meta["main_at_start"] == main and meta["base_main"] != main
    assert "job/7" in integ.known_branches()
    assert (steps.tree / "other.txt").exists()


def test_끝까지_돌면_합쳐지고_이슈별_PR을_열지_않는다(world):
    integ, _, g, published = _integrated(world, FakeWorker())
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and st["url"] == "" and published == []
    assert [m["number"] for m in integ.merged] == [7]
    assert git(world["bare"], "rev-parse", "refs/heads/job/7")      # 비교 링크로 볼 수 있게 올린다
    assert git(world["bare"], "rev-parse", "refs/heads/main") == integ.base


def test_다른_작업_브랜치가_올라와도_unsafe가_되지_않는다(world):
    integ, _, g, _ = _integrated(world, FakeWorker())

    class During(FakeWorker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role == "reviewer" and not getattr(self, "done_once", False):
                self.done_once = True
                _merged_change(world, integ, "other", "other.txt", "도중에")
            return super().run(prompt, cwd, model, role, max_turns, timeout)
    _, _, g, _ = _integrated(world, During(), integration=integ)
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"


def test_충돌이면_표시를_둔_채_작업자에게_넘기고_풀면_합친다(world):
    w = Resolver(codes=(GOOD, "def discount(p, r):\n    r = min(max(r, 0), 100)\n    return p - p * r / 100.0\n"))
    integ, steps, g, _ = _integrated(world, w)

    class First(Resolver):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role == "reviewer" and not getattr(self, "moved", False):    # 이 작업이 끝나기 전에 다른 작업이 같은 줄을 고쳐 합쳤다
                self.moved = True
                _merged_change(world, integ, "other", "shop.py", "def discount(p, r):\n    return 0\n")
            return super().run(prompt, cwd, model, role, max_turns, timeout)
    w = First(codes=(GOOD, "def discount(p, r):\n    r = min(max(r, 0), 100)\n    return p - p * r / 100.0\n"))
    _, steps, g, _ = _integrated(world, w, integration=integ)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and st["attempts"] == 2
    assert w.seen_markers == [False, True]
    second = prompts(w, "worker")[1]
    assert "충돌" in second and "shop.py" in second
    assert 7 in [m["number"] for m in integ.merged]


def test_재시도_뒤_기준이_통합_브랜치_끝으로_바뀐다(world):
    integ, steps, g, _ = _integrated(world, FakeWorker())
    w = _ConflictOnce(world, integ, codes=(GOOD, GOOD + "# 합쳐서 고쳤다\n"))
    _, steps, g, _ = _integrated(world, w, integration=integ)
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"
    meta = json.loads((world["job"] / "meta.json").read_text(encoding="utf-8"))
    assert meta["base_main"] == integ.merged[0]["sha"]
    reviews = prompts(w, "reviewer")
    assert "other.txt" not in reviews[-1]     # 리뷰는 이 이슈의 변경만 본다


class _ConflictOnce(FakeWorker):
    """첫 리뷰 때 다른 작업이 shop.py 를 고쳐 합친다."""

    def __init__(self, world, integ, **kw):
        super().__init__(**kw)
        self.world, self.integ, self.moved = world, integ, False

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        if role == "reviewer" and not self.moved:
            self.moved = True
            _merged_change(self.world, self.integ, "other", "shop.py", "def discount(p, r):\n    return 0\n")
            Path(self.world["tmp"] / "t" / "other", "other.txt").write_text("x", encoding="utf-8")
        return super().run(prompt, cwd, model, role, max_turns, timeout)


class StubIntegration:
    branch = "auto/r1"

    def __init__(self, world, results):
        self.results = list(results)
        self.calls = 0
        self.base = git(world["repo"], "rev-parse", "HEAD")

    def tip(self):
        return self.base

    def add_job_branch(self, name):
        pass

    def known_branches(self):
        return {"auto/r1", "job/7"}

    def merge(self, *a):
        self.calls += 1
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


def test_충돌을_못_풀면_시험에서_걸린다(world):
    w = FakeWorker(codes=(GOOD, "<<<<<<< HEAD\n" + GOOD + "=======\nx = 1\n>>>>>>> auto/r1\n"))
    stub = StubIntegration(world, [MergeResult(False, "conflict", "통합 브랜치와 충돌한다: shop.py")])
    _, steps, g, _ = _integrated(world, w, integration=stub)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "gave_up" and any("충돌 표시" in r.get("note", "") for r in _jsonl(world["job"] / "progress.jsonl"))


def test_다시_실패하면_포기하고_합치지_않는다(world):
    stub = StubIntegration(world, [MergeResult(False, "tests", "합친 뒤 시험 실패: test_x")])
    _, _, g, published = _integrated(world, FakeWorker(), integration=stub)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "gave_up" and stub.calls == 2 and st["attempts"] == 2 and published == []
    assert "합친 뒤 시험 실패" in st["feedback"]


def test_push를_못_하면_작업_실패이고_작업자를_부르지_않는다(world):
    stub = StubIntegration(world, [MergeResult(False, "push", "통합 브랜치를 올리지 못했다")])
    w = FakeWorker()
    _, _, g, _ = _integrated(world, w, integration=stub)
    with pytest.raises(RuntimeError, match="올리지 못했다"):
        run_job(g, "7", ISSUE)
    assert len(prompts(w, "worker")) == 1


def test_앞_이슈_시험_실패_내용이_프롬프트와_공개_기록에_없다(world, monkeypatch):
    # 비공개 기록은 작업이 끝난 뒤 공개된다(앞 이슈의 시험도 그 작업이 끝날 때 공개됐다). 도는 동안 공개 칸에 없는지 본다
    monkeypatch.setattr("agent_host.jobs.records.JobRecords.publish_private", lambda self: None)
    integ, _, _, _ = _integrated(world, FakeWorker())
    _merged_change(world, integ, "other", "other.txt", "먼저")
    secret = "def test_prev_name():\n    assert 'PREV_SECRET_MARK' == 1\n"
    w = FakeWorker()
    _, steps, g, _ = _integrated(world, w, integration=integ, load=lambda job: secret)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "gave_up"
    assert "test_prev_name" in prompts(w, "worker")[1] and "PREV_SECRET_MARK" not in prompts(w, "worker")[1]
    for path in world["job"].rglob("*"):
        if path.is_file() and path.suffix in (".jsonl", ".txt", ".md", ".json"):
            assert "PREV_SECRET_MARK" not in path.read_text(encoding="utf-8", errors="replace"), path


def test_통합이_없으면_보고까지_지금과_같다(world):
    w = FakeWorker()
    _, g, published = make(world, w)
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done" and len(published) == 1
    assert not any(r["step"] == "integrate" for r in _jsonl(world["job"] / "progress.jsonl"))


# ---------- 독립 검토 ----------

def test_안전_문제가_있으면_합치지_않는다(world):
    stub = StubIntegration(world, [MergeResult(True, sha="x")])

    class Stranger(FakeWorker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if role == "reviewer":
                git(world["repo"], "push", "-q", "origin", "main:refs/heads/stranger")
            return super().run(prompt, cwd, model, role, max_turns, timeout)
    _, _, g, _ = _integrated(world, Stranger(), integration=stub)
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "unsafe" and stub.calls == 0 and "stranger" in st["feedback"]


def test_시험을_통과한_커밋을_합친다(world):
    seen = []

    class Spy(StubIntegration):
        def merge(self, *a):
            seen.append(a[2])
            return super().merge(*a)
    stub = Spy(world, [MergeResult(True, sha="x")])
    _, _, g, _ = _integrated(world, FakeWorker(), integration=stub)
    run_job(g, "7", ISSUE)
    assert seen == [job_status(g, "7")["qa_sha"]]


def test_시험_뒤_커밋이_바뀌었으면_합치지_않는다(world):
    stub = StubIntegration(world, [MergeResult(True, sha="x")])
    _, steps, _, _ = _integrated(world, FakeWorker(), integration=stub)
    steps.prepare({})
    check = steps.integrate({"issue": ISSUE, "qa_sha": "0" * 40, "acceptance": "x"})
    assert not check.ok and check.unsafe and stub.calls == 0


def test_합친_뒤에는_원격이_바뀌어도_완료다(world):
    class Late(StubIntegration):
        def merge(self, *a):
            git(world["repo"], "push", "-q", "origin", "main:refs/heads/later")
            return MergeResult(True, sha="x")
    stub = Late(world, [MergeResult(True, sha="x")])
    _, _, g, _ = _integrated(world, FakeWorker(), integration=stub)
    run_job(g, "7", ISSUE)
    assert job_status(g, "7")["status"] == "done"


def test_합칠_때_못_올리면_다시_할_수_있는_실패다(world):
    stub = StubIntegration(world, [MergeResult(False, "push", "통합 브랜치를 올리지 못했다")])
    _, _, g, _ = _integrated(world, FakeWorker(), integration=stub)
    with pytest.raises(RetryLater):
        run_job(g, "7", ISSUE)


def test_준비_도중_끊긴_작업_폴더는_다시_만든다(world):
    integ = StubIntegration(world, [MergeResult(True, sha="x")])
    _, steps, _, _ = _integrated(world, FakeWorker(), integration=integ)
    steps.prepare({})
    (world["job"] / "meta.json").unlink()
    steps.prepare({})
    meta = json.loads((world["job"] / "meta.json").read_text(encoding="utf-8"))
    assert meta["base_main"] and meta["heads_before"] is not None


def test_통합_없는_그래프가_합치기_차례를_만나도_터지지_않는다(world):
    steps, _, _ = make(world, FakeWorker())
    assert steps.integrate({}).ok


def test_인수_시험_파일을_비공개_기록_칸에_둔다(world):
    steps, _, _ = make(world, FakeWorker())
    where = world["tmp"] / "where.txt"
    code = f"def test_x():\n    open({str(where)!r}, 'w', encoding='utf-8').write(__file__)\n"
    junit = steps._run_acceptance(code, world["repo"])
    assert junit.total == 1
    written = where.read_text(encoding="utf-8")
    assert ".job-private" in written and not Path(written).exists()


def test_인수_시험이_future_import로_시작해도_돌아간다(world):
    """실시험 3 #23: 실행기가 앞에 붙인 줄 때문에 from __future__ 가 SyntaxError 가 됐다."""
    steps, _, _ = make(world, FakeWorker())
    code = '"""설명."""\nfrom __future__ import annotations\n\ndef test_x() -> None:\n    import sys\n    assert sys.path\n'
    junit = steps._run_acceptance(code, world["repo"])
    assert junit.total == 1 and not junit.failed


def test_호스트_git은_저장소_훅을_돌리지_않는다(world):
    mark = world["tmp"] / "hooked"
    hook = world["repo"] / ".git" / "hooks" / "pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\ntouch '{mark.as_posix()}'\n", encoding="utf-8")
    steps, _, _ = make(world, FakeWorker())
    assert steps._git("push", "-q", "origin", "main:refs/heads/hooktest", cwd=world["repo"]).rc == 0
    assert not mark.exists()


OLD = """LIMIT = 60

def check(v):
    assert v >= LIMIT

def test_a():
    check(61)

def test_b():
    assert 1 == 2
"""


@pytest.mark.parametrize("new", [
    "LIMIT = 60\n\ndef check(v):\n    pass\n\ndef test_a():\n    check(61)\n\ndef test_b():\n    assert 3\n",
    "LIMIT = 0\n\ndef check(v):\n    assert v >= LIMIT\n\ndef test_a():\n    check(61)\n\ndef test_b():\n    assert 3\n",
    OLD + "\ntest_a = lambda: None\n",
    OLD + "\nimport pytest\npytestmark = pytest.mark.skip\n",
    OLD + "\nimport pytest\npytest.skip('x', allow_module_level=True)\n",
    "LIMIT = 60\n\ndef check(v):\n    assert v >= LIMIT\n\nimport pytest\n@pytest.mark.parametrize('x', [])\ndef test_a(x=0):\n    check(61)\n\ndef test_b():\n    assert 3\n",
], ids=["도우미_비우기", "상수_바꾸기", "람다로_덮기", "모듈_건너뛰기", "모듈_skip", "파라미터_비우기"])
def test_다시_쓴_시험의_우회를_잡는다(new):
    assert lost_tests(OLD, new, ("test_b",))


def test_실패한_시험만_쓰는_도우미는_고쳐도_된다():
    old = "def only_b():\n    return 1\n\ndef test_a():\n    assert 1\n\ndef test_b():\n    assert only_b() == 2\n"
    new = "def only_b():\n    return 2\n\ndef test_a():\n    assert 1\n\ndef test_b():\n    assert only_b() == 2\n"
    assert lost_tests(old, new, ("test_b",)) == []


@pytest.mark.parametrize("new", [
    "class TestA:\n    __test__ = False\n    def test_a(self):\n        assert 1\n    def test_b(self):\n        assert 3\n",
    "class HelperA:\n    def test_a(self):\n        assert 1\n    def test_b(self):\n        assert 3\n",
], ids=["__test__", "클래스_이름"])
def test_클래스로_시험을_끄는_것을_잡는다(new):
    old = "class TestA:\n    def test_a(self):\n        assert 1\n    def test_b(self):\n        assert 2\n"
    assert lost_tests(old, new, ("test_b",))


def test_같은_이름_메서드도_클래스별로_비교한다():
    old = "class A:\n    def test_x(self):\n        assert 1\n\nclass B:\n    def test_x(self):\n        assert 2\n\ndef test_b():\n    assert 3\n"
    new = old.replace("assert 1", "pass")
    assert lost_tests(old, new, ("test_b",))


# ---------- 앞 이슈 시험 판정(11/07 #63) ----------

class EarlierFails(StubIntegration):
    """처음에는 앞 이슈 #5 의 시험이 실패하고, 판정이 빼면 합쳐진다."""

    def __init__(self, world):
        super().__init__(world, [MergeResult(True, sha="x")])
        self.waived = []

    def merge(self, *a):
        self.calls += 1
        if self.waived:
            return MergeResult(True, sha="x")
        return MergeResult(False, "acceptance", "합친 뒤 이슈 #5 의 인수 시험 실패: test_rows", owner=5, owner_job="job-5",
                           failed=("test_rows",), private="EARLIER_FAIL_MARK")

    def waive(self, job, names, by, reason):
        self.waived.append((job, list(names), by, reason))


def _earlier(world, verdict):
    stub = EarlierFails(world)
    w = FakeWorker(arbiter=verdict)
    loads = {"job-5": ("def test_rows():\n    assert 'EARLIER_TEST_MARK'\n", "앞 이슈: 목록을 ROWS 로 둔다")}
    _, steps, g, _ = _integrated(world, w, integration=stub, load=lambda job: loads[job][0])
    steps.load_issue = lambda job: loads[job][1]
    return stub, w, g


def test_앞_이슈_시험이_구현을_가정했다고_판정하면_빼고_합친다(world):
    stub, w, g = _earlier(world, "TEST\n뒤 이슈가 이슈대로 구조를 바꿨고 앞 시험이 옛 구조를 가정한다")
    run_job(g, "7", ISSUE)
    st = job_status(g, "7")
    assert st["status"] == "done" and stub.calls == 2 and len(prompts(w, "worker")) == 1
    assert stub.waived[0][:3] == ("job-5", ["test_rows"], 7) and "옛 구조" in stub.waived[0][3]
    judge = [c for c in w.calls if c.get("kind") == "arbiter"][0]["prompt"]
    assert "EARLIER_TEST_MARK" in judge and "EARLIER_FAIL_MARK" in judge and "앞 이슈: 목록을 ROWS" in judge and ISSUE in judge


def test_코드가_틀렸다고_판정하면_작업자가_고친다(world):
    stub, w, g = _earlier(world, "CODE\n뒤 이슈가 앞 이슈의 동작을 깼다")
    run_job(g, "7", ISSUE)
    assert stub.waived == [] and len(prompts(w, "worker")) == 2
    assert "EARLIER_TEST_MARK" not in prompts(w, "worker")[1] and "EARLIER_FAIL_MARK" not in prompts(w, "worker")[1]


def test_앞_이슈_시험_원문이_공개_기록에_없다(world, monkeypatch):
    monkeypatch.setattr("agent_host.jobs.records.JobRecords.publish_private", lambda self: None)
    _, _, g = _earlier(world, "TEST\n옛 구조를 가정한다")
    run_job(g, "7", ISSUE)
    for path in world["job"].rglob("*"):
        if path.is_file() and ".job-private" not in str(path):
            text = path.read_text(encoding="utf-8", errors="replace")
            assert "EARLIER_TEST_MARK" not in text and "EARLIER_FAIL_MARK" not in text, path


def test_판정_답을_알아볼_수_없으면_빼지_않는다(world):
    stub, w, g = _earlier(world, "모르겠다")
    run_job(g, "7", ISSUE)
    assert stub.waived == [] and len(prompts(w, "worker")) == 2


def test_prepare_copies_refs_and_excludes(world):
    refs = world["tmp"] / "refs"
    refs.mkdir()
    (refs / "office.js").write_text("// 원본", encoding="utf-8")
    steps, _, _ = make(world, FakeWorker(), refs=refs)
    steps.prepare({})
    assert (steps.tree / ".auto-ref" / "office.js").read_text(encoding="utf-8") == "// 원본"
    assert git(steps.tree, "status", "--porcelain") == ""


# ---------- 화면 대조(11/08 실시험 3: 평면 사무실이 모든 단계를 통과했다) ----------

SCREEN_ISSUE = ISSUE + "\n\n## 화면 기준\n그림: orig.png\n촬영: app/test_shots/office_shot_test.dart\n- 바닥이 마름모 격자다\n- 한 사무실로 이어진다\n"


class LookWorker:
    """화면 판정자 흉내: 부를 때 폴더에 무엇이 있었는지 남긴다."""

    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        files = sorted(p.relative_to(cwd).as_posix() for p in Path(cwd).rglob("*") if p.is_file())
        self.calls.append({"prompt": prompt, "role": role, "files": files, "max_turns": max_turns})
        return WorkerResult(True, self.answer, turns=1)


def _fake_shots(monkeypatch, made=True):
    from agent_host.jobs import screens

    def run(folder, spec, timeout, flutter=None, env=None):
        assert env and "AUTO_SHOT_FONT" in env or screens.shot_font() is None
        if not made:
            return screens.ShotRun(False, [], "촬영 시험 파일 app/test_shots/office_shot_test.dart 이 커밋에 없다")
        out = Path(folder) / "app" / "test_shots" / "office.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x89PNG fake")
        return screens.ShotRun(True, [out], "")
    monkeypatch.setattr(screens, "run_shots", run)


def _look_steps(world, worker):
    refs = world["tmp"] / "refs"
    refs.mkdir(exist_ok=True)
    (refs / "orig.png").write_bytes(b"\x89PNG ref")
    steps = JobSteps(world["repo"], world["job"], "7", worker, Models("haiku", "haiku", "haiku", "haiku"), refs=refs,
                     work_dir=world["tmp"] / "work" / "7")
    steps.prepare({"issue": SCREEN_ISSUE})
    return steps


def test_화면_기준이_없으면_대조하지_않고_통과한다(world):
    w = LookWorker("FIX\n다르다")
    steps = _look_steps(world, w)
    assert steps.look({"issue": ISSUE, "attempts": 1}).ok and not w.calls


def test_화면이_기준과_다르면_판정_이유를_들고_돌아간다(world, monkeypatch):
    _fake_shots(monkeypatch)
    w = LookWorker("FIX\n- 바닥이 마름모 격자다: 다름. 위에서 본 평면 사각형이다")
    steps = _look_steps(world, w)
    check = steps.look({"issue": SCREEN_ISSUE, "attempts": 1})
    assert not check.ok and "화면 대조" in check.detail and "평면 사각형" in check.detail
    call = w.calls[0]
    assert call["role"] == "reviewer" and "ref/orig.png" in call["files"] and "shot/office.png" in call["files"]
    assert "바닥이 마름모 격자다" in call["prompt"] and "한국어" in call["prompt"]
    assert (world["job"] / "shots" / "a1" / "office.png").exists()     # 사람이 나중에 본다


def test_화면이_기준과_같으면_통과한다(world, monkeypatch):
    _fake_shots(monkeypatch)
    steps = _look_steps(world, LookWorker("OK\n- 바닥이 마름모 격자다: 같음"))
    assert steps.look({"issue": SCREEN_ISSUE, "attempts": 1}).ok


def test_촬영_그림이_없으면_판정자를_부르지_않고_돌려보낸다(world, monkeypatch):
    _fake_shots(monkeypatch, made=False)
    w = LookWorker("OK")
    steps = _look_steps(world, w)
    check = steps.look({"issue": SCREEN_ISSUE, "attempts": 1})
    assert not check.ok and "office_shot_test.dart" in check.detail and not w.calls


def test_화면_검수자는_이름표가_겹쳐_읽을_수_없으면_고치게_한다(world, monkeypatch):
    """11/09 실시험 3 #72: 두 번째 판정이 «총괄 방향»과 «작업자 #5» 이름표가 겹친 그림을 통과시켰다."""
    _fake_shots(monkeypatch)
    w = LookWorker("OK")
    steps = _look_steps(world, w)
    steps.look({"issue": SCREEN_ISSUE, "attempts": 1})
    assert "겹치거나 가려져 읽을 수 없으면 FIX" in w.calls[0]["prompt"]


def test_화면_검수자는_이슈_전_그림도_받아_이미_있던_문제로_떨어뜨리지_않는다(world, monkeypatch):
    """11/09 실시험 3 #82: 맡은 점(선 자세 · 크기 · 시점)은 매번 같음이었는데, 이미 있던 이름표 겹침(#85 몫)으로 세 번 떨어져 포기했다."""
    seen = []
    from agent_host.jobs import screens

    def run(folder, spec, timeout, flutter=None, env=None):
        seen.append(Path(folder))
        out = Path(folder) / "app" / "test_shots" / "office.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x89PNG " + str(len(seen)).encode())
        return screens.ShotRun(True, [out], "")
    monkeypatch.setattr(screens, "run_shots", run)
    w = LookWorker("OK")
    steps = _look_steps(world, w)
    steps.look({"issue": SCREEN_ISSUE, "attempts": 1})
    steps.look({"issue": SCREEN_ISSUE, "attempts": 2})
    assert len(seen) == 3     # 이슈 전 그림은 한 번만 찍는다
    call = w.calls[0]
    assert "before/office.png" in call["files"] and "shot/office.png" in call["files"]
    assert "이미 있던 문제" in call["prompt"] and "before/ 에는 없던" in call["prompt"]
    assert "둘째 줄에" in call["prompt"]     # 포기 이유가 잘려도 FIX 이유가 남게 한다(#82 전환 카드)


def test_이슈_전_그림을_찍지_못해도_화면_대조는_한다(world, monkeypatch):
    from agent_host.jobs import screens
    calls = []

    def run(folder, spec, timeout, flutter=None, env=None):
        calls.append(1)
        if len(calls) == 2:
            return screens.ShotRun(False, [], "촬영 시험 파일이 커밋에 없다")
        out = Path(folder) / "app" / "test_shots" / "office.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x89PNG")
        return screens.ShotRun(True, [out], "")
    monkeypatch.setattr(screens, "run_shots", run)
    w = LookWorker("OK")
    steps = _look_steps(world, w)
    assert steps.look({"issue": SCREEN_ISSUE, "attempts": 1}).ok
    assert not [f for f in w.calls[0]["files"] if f.startswith("before/")]


class ChunkLookWorker(LookWorker):
    """코드 리뷰에는 OK, 화면 검수에는 정해 둔 답을 준다."""

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        super().run(prompt, cwd, model, role, max_turns, timeout)
        return WorkerResult(True, self.answer if "화면 검수자" in prompt else "OK", turns=1)


def _fake_all_shots(monkeypatch, made=True):
    from agent_host.jobs import screens
    seen = []

    def run(folder, timeout, flutter=None, env=None):
        seen.append(Path(folder))
        if made is None:
            return None
        out = Path(folder) / "app" / "test_shots" / "office.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x89PNG fake")
        return screens.ShotRun(made, [out], "" if made else "촬영 시험 실패: room")
    monkeypatch.setattr(screens, "run_all_shots", run)
    return seen


def test_덩어리_리뷰는_합친_결과를_새로_찍어_기준_그림_전체와_비교한다(world, monkeypatch):
    """11/09 실시험 3 덩어리 4: 이슈마다 맡은 점만 보는 화면 판정이 고양이가 없는 것 · 원본에 없는 바닥 글자 · 이름표 겹침을 놓쳤다."""
    seen = _fake_all_shots(monkeypatch)
    w = ChunkLookWorker("FIX\n- 고양이: 기준 그림은 축구 게임대 옆에 있다. 찍은 그림에는 없다\n- 바닥 역할 글자: 기준 그림에 없는데 생겼다")
    steps = _look_steps(world, w)
    base = git(world["repo"], "rev-parse", "HEAD")
    notes = steps.review_integration("#1 이슈", world["repo"], base)
    assert "고양이" in notes and "바닥 역할 글자" in notes and "화면 대조" in notes
    look = [c for c in w.calls if "화면 검수자" in c["prompt"]][0]
    assert "ref/orig.png" in look["files"] and "shot/office.png" in look["files"]
    assert "이슈 범위와 상관없이" in look["prompt"] and "없는데 찍은 그림에 생긴 것" in look["prompt"] and "겹치" in look["prompt"]
    assert seen[0].resolve() != world["repo"].resolve()     # 합친 폴더가 아니라 깨끗한 폴더에서 찍는다
    assert (world["job"] / "whole" / base[:7] / "office.png").exists()     # 사람이 나중에 본다
    assert git(world["repo"], "status", "--porcelain") == ""


def test_덩어리_화면_대조는_같은_그림을_한_장만_넘긴다(world, monkeypatch):
    """11/09 실시험 3 덩어리 5: 촬영 시험이 test_shots/ 와 test_shots/out/ 에 같은 그림을 남겨 판정자가 18장을 받았다."""
    from agent_host.jobs import screens

    def run(folder, timeout, flutter=None, env=None):
        shots = Path(folder) / "app" / "test_shots"
        (shots / "out").mkdir(parents=True, exist_ok=True)
        for p in (shots / "office.png", shots / "out" / "office.png"):
            p.write_bytes(b"\x89PNG same")
        (shots / "room.png").write_bytes(b"\x89PNG other")
        return screens.ShotRun(True, [shots / "office.png", shots / "out" / "office.png", shots / "room.png"], "")
    monkeypatch.setattr(screens, "run_all_shots", run)
    w = ChunkLookWorker("OK")
    steps = _look_steps(world, w)
    steps.review_integration("#1 이슈", world["repo"], git(world["repo"], "rev-parse", "HEAD"))
    look = [c for c in w.calls if "화면 검수자" in c["prompt"]][0]
    assert sorted(f for f in look["files"] if f.startswith("shot/")) == ["shot/office.png", "shot/room.png"]


def test_합친_화면이_기준과_같으면_덩어리_리뷰는_빈_글이다(world, monkeypatch):
    _fake_all_shots(monkeypatch)
    steps = _look_steps(world, ChunkLookWorker("OK\n다른 점 없음"))
    assert steps.review_integration("#1 이슈", world["repo"], git(world["repo"], "rev-parse", "HEAD")) == ""


def test_촬영_시험이_없는_저장소는_덩어리_화면_대조를_하지_않는다(world, monkeypatch):
    _fake_all_shots(monkeypatch, made=None)
    w = ChunkLookWorker("FIX\n불리면 안 된다")
    steps = _look_steps(world, w)
    assert steps.review_integration("#1 이슈", world["repo"], git(world["repo"], "rev-parse", "HEAD")) == ""
    assert not [c for c in w.calls if "화면 검수자" in c["prompt"]]


def test_일부_촬영이_실패하면_덩어리_리뷰에_실패도_적는다(world, monkeypatch):
    _fake_all_shots(monkeypatch, made=False)
    steps = _look_steps(world, ChunkLookWorker("OK"))
    notes = steps.review_integration("#1 이슈", world["repo"], git(world["repo"], "rev-parse", "HEAD"))
    assert "촬영 시험 실패: room" in notes


def test_화면_기준이_있으면_작업자에게_촬영_규칙을_준다(world):
    w = FakeWorker()
    steps = _look_steps(world, w)
    steps.implement({"issue": SCREEN_ISSUE, "plan": "p", "attempts": 0})
    text = prompts(w, "worker")[0]
    assert "app/test_shots/office_shot_test.dart" in text and ".auto-ref/orig.png" in text and "바닥이 마름모 격자다" in text


def test_리뷰와_판정은_한국어로_쓰게_한다(world):
    w = FakeWorker()
    _, g, _ = make(world, w)
    run_job(g, "7", ISSUE)
    assert "한국어로 쓴다" in prompts(w, "reviewer")[0]


def test_권한_거부_사건의_문자열_message_로_합치기가_터지지_않는다():
    """11/08 실시험 3-2 #45: system · permission_denied 사건은 message 가 문자열이다. 안전 검사가 AttributeError 로 터져 막힘이 됐다."""
    from agent_host.jobs.steps import _tool_inputs
    denied = json.dumps({"type": "system", "subtype": "permission_denied", "tool_use_id": "t1",
                         "message": "Permission to use Bash with command cat ../jobs/x has been denied."}, ensure_ascii=False)
    used = json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {"command": "ls"}}]}})
    out = _tool_inputs([denied, used])
    assert any("../jobs/x" in o for o in out)     # 막힌 시도도 흔적으로 본다
    assert '{"command": "ls"}' in out


def test_화면_판정_앞에_상태_줄이_있어도_판정을_읽는다(world, monkeypatch):
    _fake_shots(monkeypatch)
    steps = _look_steps(world, LookWorker("Status: 그림을 다 열었다.\n\nOK\n- 바닥이 마름모 격자다: 같음"))
    assert steps.look({"issue": SCREEN_ISSUE, "attempts": 1}).ok


def test_덩어리_화면_판정_앞에_상태_줄이_있어도_읽는다(world, monkeypatch):
    _fake_all_shots(monkeypatch)
    steps = _look_steps(world, ChunkLookWorker("Status: 그림을 다 열었다.\n\nFIX\n- 고양이: 기준은 앉아 있다"))
    notes = steps.review_integration("#1 이슈", world["repo"], git(world["repo"], "rev-parse", "HEAD"))
    assert "고양이: 기준은 앉아 있다" in notes and "읽지 못했다" not in notes and "Status" not in notes


def test_화면_검수자는_이슈_글이_아니라_기준_그림에서_모습을_확인한다(world, monkeypatch):
    """11/09 실시험 3 #103: 이슈 글이 «기준 그림의 고양이는 엎드려 있다»고 잘못 적었고, 판정자도 기준 그림을 그렇게 읽고 통과시켰다.
    실제 기준 그림의 고양이는 꼬리를 세우고 앉아 있다."""
    _fake_shots(monkeypatch)
    w = LookWorker("OK")
    _look_steps(world, w).look({"issue": SCREEN_ISSUE, "attempts": 1})
    prompt = w.calls[0]["prompt"]
    assert "틀릴 수 있다" in prompt and "이슈 글이 기준 그림과 다르다:" in prompt


def _real_png(path: Path):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (120, 80), (40, 40, 60)).save(path)
    return path


def test_화면_검수자는_작은_물건을_보도록_키운_조각을_받는다(world, monkeypatch):
    from agent_host.jobs import screens

    def run(folder, spec, timeout, flutter=None, env=None):
        return screens.ShotRun(True, [_real_png(Path(folder) / "app" / "test_shots" / "office.png")], "")
    monkeypatch.setattr(screens, "run_shots", run)
    w = LookWorker("OK")
    steps = _look_steps(world, w)
    _real_png(world["tmp"] / "refs" / "orig.png")
    steps.look({"issue": SCREEN_ISSUE, "attempts": 1})
    call = w.calls[0]
    assert "zoom/ref-orig-11.png" in call["files"] and "zoom/shot-office-33.png" in call["files"]
    assert "zoom/" in call["prompt"]


def test_덩어리_화면_검수자도_키운_조각을_받는다(world, monkeypatch):
    from agent_host.jobs import screens

    def run(folder, timeout, flutter=None, env=None):
        return screens.ShotRun(True, [_real_png(Path(folder) / "app" / "test_shots" / "office.png")], "")
    monkeypatch.setattr(screens, "run_all_shots", run)
    w = ChunkLookWorker("OK")
    steps = _look_steps(world, w)
    _real_png(world["tmp"] / "refs" / "orig.png")
    steps.review_integration("#1 이슈", world["repo"], git(world["repo"], "rev-parse", "HEAD"))
    look = [c for c in w.calls if "화면 검수자" in c["prompt"]][0]
    assert "zoom/ref-orig-22.png" in look["files"] and "zoom/shot-office-11.png" in look["files"] and "zoom/" in look["prompt"]


def test_화면_판정은_그림이_많아_턴을_넉넉히_준다(world, monkeypatch):
    """11/09 실시험 3 덩어리 9: 찍은 그림 13장과 키운 조각을 받은 덩어리 끝 화면 판정이 리뷰와 같은 12턴에서 끊겨 «턴 상한에 닿았어요»만 남았다."""
    from agent_host.jobs.steps import LOOK_TURNS, REVIEW_TURNS
    _fake_shots(monkeypatch)
    w = LookWorker("OK")
    _look_steps(world, w).look({"issue": SCREEN_ISSUE, "attempts": 1})
    assert w.calls[0]["max_turns"] == LOOK_TURNS and LOOK_TURNS >= 40 > REVIEW_TURNS
    _fake_all_shots(monkeypatch)
    w2 = ChunkLookWorker("OK")
    _look_steps(world, w2).review_integration("#1 이슈", world["repo"], git(world["repo"], "rev-parse", "HEAD"))
    assert [c["max_turns"] for c in w2.calls if "화면 검수자" in c["prompt"]] == [LOOK_TURNS]
