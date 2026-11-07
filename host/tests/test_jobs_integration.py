"""통합 브랜치: 임시 원격과 실제 git 으로 시험한다. 모델은 부르지 않는다."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from agent_host.jobs.integration import IntegrationDiverged, RunLocked, finish_integration, open_integration, run_lock
from agent_host.jobs.steps import Junit

SLUG = "me/repo"


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()


def no_tests(folder):
    return frozenset(), "", False


def pass_acceptance(code, folder):
    return Junit(1, (), 0)


@pytest.fixture
def world(tmp_path):
    bare, repo = tmp_path / "r.git", tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "p")
    git(repo, "config", "user.email", "p@example.invalid")
    git(repo, "remote", "add", "origin", str(bare))
    (repo / "a.txt").write_text("처음\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "start")
    git(repo, "push", "-q", "origin", "main")
    return {"repo": repo, "bare": bare, "home": tmp_path / "x" / "jobs", "tmp": tmp_path}


def opened(world, run_id="r1", tests=no_tests):
    return open_integration(world["repo"], world["home"], SLUG, run_id, tests)


def job_branch(world, integ, name, file, text):
    """통합 브랜치 끝에서 갈라져 파일 하나를 고친 작업 브랜치."""
    tree = world["tmp"] / "t" / name
    branch = f"job/{name}"
    git(world["repo"], "worktree", "add", "-q", "-B", branch, str(tree), integ.tip())
    (tree / file).write_text(text, encoding="utf-8")
    git(tree, "add", ".")
    git(tree, "commit", "-qm", name)
    return branch


def merge(integ, number, job, branch, tests=no_tests, acceptance=pass_acceptance, load=lambda j: f"code-{j}"):
    return integ.merge(number, job, branch, f"code-{job}", tests, acceptance, load)


def state(world):
    return json.loads((world["home"] / "integration" / "me--repo.json").read_text(encoding="utf-8"))


def remote(world, name):
    return git(world["bare"], "rev-parse", f"refs/heads/{name}")


def test_처음_열면_main에서_브랜치를_만들어_올리고_기준_실패를_적는다(world):
    main = git(world["repo"], "rev-parse", "HEAD")
    integ = opened(world, tests=lambda f: (frozenset({"test_old"}), "", False))
    assert integ.branch == "auto/r1" and integ.base == main and integ.tip() == main
    assert remote(world, "auto/r1") == main
    assert state(world)["baseline_failed"] == ["test_old"]


def test_다시_열면_같은_브랜치를_잇는다(world):
    integ = opened(world)
    branch = job_branch(world, integ, "a", "b.txt", "b")
    assert merge(integ, 1, "a", branch).ok
    again = opened(world, "r2")
    assert again.branch == "auto/r1" and again.tip() == integ.tip() and [m["number"] for m in again.merged] == [1]


def test_PR을_연_기록이면_새_브랜치를_만든다(world):
    integ = opened(world)
    integ.mark_opened("https://example.invalid/pr/1")
    assert opened(world, "r2").branch == "auto/r2"


def test_원격_끝이_기록과_다르면_멈춘다(world):
    integ = opened(world)
    (world["repo"] / "h.txt").write_text("사람", encoding="utf-8")
    git(world["repo"], "add", ".")
    git(world["repo"], "commit", "-qm", "사람")
    git(world["repo"], "push", "-q", "origin", "main:refs/heads/auto/r1")
    with pytest.raises(IntegrationDiverged):
        opened(world, "r2")
    branch = job_branch(world, integ, "a", "b.txt", "b")
    with pytest.raises(IntegrationDiverged):
        merge(integ, 1, "a", branch)


def test_push_뒤_기록_전에_끊겼으면_합친_것으로_친다(world):
    integ = opened(world)
    branch = job_branch(world, integ, "a", "b.txt", "b")
    assert merge(integ, 1, "a", branch).ok
    data = state(world)
    tip = data["tip"]
    data.update(tip=integ.base, merged=[], pending={"number": 1, "job": "a", "sha": tip})   # 기록을 쓰기 전 상태로 되돌린다
    (world["home"] / "integration" / "me--repo.json").write_text(json.dumps(data), encoding="utf-8")
    again = opened(world, "r2")
    assert again.tip() == tip and [m["job"] for m in again.merged] == ["a"]
    assert state(world)["pending"] is None


def test_push_전에_끊겼으면_합치지_않은_것으로_친다(world):
    integ = opened(world)
    data = state(world)
    data["pending"] = {"number": 1, "job": "a", "sha": "0" * 40}
    (world["home"] / "integration" / "me--repo.json").write_text(json.dumps(data), encoding="utf-8")
    again = opened(world, "r2")
    assert again.tip() == integ.base and again.merged == [] and state(world)["pending"] is None


def test_충돌없이_두_작업을_합치면_이슈별_합치기_커밋이_남는다(world):
    integ = opened(world)
    a = job_branch(world, integ, "a", "b.txt", "b")
    c = job_branch(world, integ, "c", "c.txt", "c")
    assert merge(integ, 1, "a", a).ok
    start = integ.tip()
    result = merge(integ, 2, "c", c)
    assert result.ok and result.sha == integ.tip() == remote(world, "auto/r1")
    parents = git(world["bare"], "rev-list", "--parents", "-n", "1", integ.tip()).split()
    assert len(parents) == 3 and parents[1] == start     # 첫 부모가 통합 브랜치다
    assert "#2" in git(world["bare"], "log", "-1", "--format=%s", integ.tip())


def test_같은_작업을_다시_합쳐도_한_번만_합친다(world):
    integ = opened(world)
    a = job_branch(world, integ, "a", "b.txt", "b")
    first = merge(integ, 1, "a", a)
    second = merge(integ, 1, "a", a)
    assert second.ok and second.sha == first.sha and len(integ.merged) == 1


def test_충돌이면_통합_브랜치가_그대로다(world):
    integ = opened(world)
    a = job_branch(world, integ, "a", "a.txt", "하나\n")
    c = job_branch(world, integ, "c", "a.txt", "둘\n")
    assert merge(integ, 1, "a", a).ok
    tip = integ.tip()
    result = merge(integ, 2, "c", c)
    assert not result.ok and result.kind == "conflict" and "a.txt" in result.detail
    assert integ.tip() == tip == remote(world, "auto/r1") and len(integ.merged) == 1
    b = job_branch(world, integ, "b", "z.txt", "z")     # 합칠 폴더가 다음 작업에 쓸 수 있는 상태다
    assert merge(integ, 3, "b", b).ok


def test_기준에_없던_시험_실패면_합치지_않는다(world):
    integ = opened(world)
    a = job_branch(world, integ, "a", "b.txt", "b")
    result = merge(integ, 1, "a", a, tests=lambda f: (frozenset({"test_new"}), "끝부분", False))
    assert not result.ok and result.kind == "tests" and "test_new" in result.detail
    assert integ.tip() == integ.base == remote(world, "auto/r1") and integ.merged == []


def test_기준에_있던_실패는_막지_않는다(world):
    integ = opened(world, tests=lambda f: (frozenset({"test_old"}), "", False))
    a = job_branch(world, integ, "a", "b.txt", "b")
    assert merge(integ, 1, "a", a, tests=lambda f: (frozenset({"test_old"}), "", False)).ok


def test_시험_시간_초과면_합치지_않는다(world):
    integ = opened(world)
    a = job_branch(world, integ, "a", "b.txt", "b")
    result = merge(integ, 1, "a", a, tests=lambda f: (frozenset(), "", True))
    assert not result.ok and result.kind == "tests"


def test_앞_이슈_인수_시험이_깨지면_합치지_않고_내용을_숨긴다(world):
    integ = opened(world)
    a = job_branch(world, integ, "a", "b.txt", "b")
    c = job_branch(world, integ, "c", "c.txt", "c")
    assert merge(integ, 1, "a", a).ok
    seen = []

    def acceptance(code, folder):
        seen.append(code)
        return Junit(2, ("test_secret_name",), 0, details="비밀 시험 코드") if code == "code-a" else Junit(1, (), 0)

    tip = integ.tip()
    result = merge(integ, 2, "c", c, acceptance=acceptance)
    assert seen == ["code-c", "code-a"]
    assert not result.ok and result.kind == "acceptance" and "#1" in result.detail and "test_secret_name" in result.detail
    assert "비밀 시험 코드" not in result.detail and integ.tip() == tip


@pytest.mark.parametrize("bad", [None, Junit(0, (), 0), Junit(1, (), 1), Junit(0, (), 0, readable=False)])
def test_인수_시험을_확인하지_못하면_합치지_않는다(world, bad):
    integ = opened(world)
    a = job_branch(world, integ, "a", "b.txt", "b")
    result = merge(integ, 1, "a", a, acceptance=lambda code, folder: bad)
    assert not result.ok and result.kind == "acceptance"


def test_시험은_합친_폴더에서_돈다(world):
    integ = opened(world)
    a = job_branch(world, integ, "a", "b.txt", "내용")
    seen = []
    merge(integ, 1, "a", a, tests=lambda f: seen.append((Path(f) / "b.txt").read_text(encoding="utf-8")) or (frozenset(), "", False))
    assert seen == ["내용"]


def test_앞선_시험이_남긴_파일이_다음_합치기에_남지_않는다(world):
    integ = opened(world)
    a = job_branch(world, integ, "a", "b.txt", "b")
    c = job_branch(world, integ, "c", "c.txt", "c")

    def dirty(folder):
        (Path(folder) / "left.txt").write_text("찌꺼기", encoding="utf-8")
        return frozenset(), "", False
    merge(integ, 1, "a", a, tests=dirty)
    seen = []
    merge(integ, 2, "c", c, tests=lambda f: seen.append((Path(f) / "left.txt").exists()) or (frozenset(), "", False))
    assert seen == [False]


def test_push_실패면_기록과_통합_브랜치가_그대로고_잠금이_풀린다(world, monkeypatch):
    integ = opened(world)
    a = job_branch(world, integ, "a", "b.txt", "b")
    hooks = world["bare"] / "hooks"
    (hooks / "pre-receive").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    tip = integ.tip()
    result = merge(integ, 1, "a", a)
    assert not result.ok and result.kind == "push"
    assert integ.tip() == tip and integ.merged == [] and state(world)["pending"] is None
    (hooks / "pre-receive").unlink()
    assert merge(integ, 1, "a", a).ok     # 잠금이 풀렸고 다시 할 수 있다


def test_동시에_합쳐도_차례로_되고_둘_다_남는다(world):
    integ = opened(world)
    branches = [(i, f"j{i}", job_branch(world, integ, f"j{i}", f"f{i}.txt", str(i))) for i in range(4)]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda x: merge(integ, x[0], x[1], x[2]), branches))
    assert all(r.ok for r in results)
    assert len(integ.merged) == 4 and remote(world, "auto/r1") == integ.tip()
    names = git(world["bare"], "ls-tree", "--name-only", integ.tip()).split()
    assert {"f0.txt", "f1.txt", "f2.txt", "f3.txt"} <= set(names)


def test_작업_브랜치와_통합_브랜치를_허용_목록으로_준다(world):
    integ = opened(world)
    integ.add_job_branch("job/a")
    assert integ.known_branches() == {"auto/r1", "job/a"}
    assert opened(world, "r2").known_branches() == {"auto/r1", "job/a"}


def test_합친_뒤에도_사용자_작업_폴더는_그대로다(world):
    before = git(world["repo"], "rev-parse", "--abbrev-ref", "HEAD")
    integ = opened(world)
    a = job_branch(world, integ, "a", "b.txt", "b")
    merge(integ, 1, "a", a)
    assert git(world["repo"], "rev-parse", "--abbrev-ref", "HEAD") == before
    assert not (world["repo"] / "b.txt").exists()
    assert remote(world, "main") == integ.base


def test_살아_있는_실행의_잠금은_거절한다(world):
    with run_lock(world["home"], SLUG):
        with pytest.raises(RunLocked):
            with run_lock(world["home"], SLUG):
                pass


def test_잠금은_끝나면_풀린다(world):
    with run_lock(world["home"], SLUG):
        pass
    with run_lock(world["home"], SLUG):
        pass


def test_죽은_실행의_잠금은_넘겨받는다(world):
    path = world["home"] / "integration" / "me--repo.lock"
    path.parent.mkdir(parents=True)
    done = subprocess.run(["cmd", "/c", "exit 0"] if os.name == "nt" else ["true"])
    assert done.returncode == 0
    path.write_text(json.dumps({"pid": 999999, "started": 1}), encoding="utf-8")
    with run_lock(world["home"], SLUG):
        assert json.loads(path.read_text(encoding="utf-8"))["pid"] == os.getpid()


def test_잠금_파일이_깨졌으면_넘겨받는다(world):
    path = world["home"] / "integration" / "me--repo.lock"
    path.parent.mkdir(parents=True)
    path.write_text("깨짐", encoding="utf-8")
    with run_lock(world["home"], SLUG):
        pass


def test_다른_저장소의_잠금은_서로_막지_않는다(world):
    with run_lock(world["home"], SLUG):
        with run_lock(world["home"], "me/other"):
            pass


def test_스레드_잠금과_무관하게_같은_프로세스도_두번째를_거절한다(world):
    errors = []

    def second():
        try:
            with run_lock(world["home"], SLUG):
                pass
        except RunLocked as e:
            errors.append(e)
    with run_lock(world["home"], SLUG):
        t = threading.Thread(target=second)
        t.start()
        t.join()
    assert errors


# ---------- 끝내기 ----------

ISSUES = [{"number": 1, "title": "첫 이슈"}, {"number": 2, "title": "둘째 이슈"}]


def _two_merged(world, tests=no_tests):
    integ = opened(world, tests=tests)
    a = job_branch(world, integ, "a", "b.txt", "b")
    c = job_branch(world, integ, "c", "c.txt", "c")
    assert merge(integ, 1, "a", a, tests=tests).ok and merge(integ, 2, "c", c, tests=tests).ok
    return integ


def _finish(integ, left=(), tests=no_tests, acceptance=pass_acceptance, load=lambda j: f"code-{j}", review=lambda text, folder: "", publish=None, issues=ISSUES):
    bodies = []

    def default(branch, title, body):
        bodies.append((branch, title, body))
        return "https://example.invalid/pull/9"
    result = finish_integration(integ, list(issues), list(left), tests, acceptance, load, review, publish or default)
    return result, bodies


def test_끝내면_최종_시험과_리뷰_뒤_초안_PR_하나를_연다(world):
    integ = _two_merged(world)
    order = []
    result, bodies = _finish(integ, tests=lambda f: order.append("test") or (frozenset(), "", False), review=lambda t, f: order.append("review") or "")
    assert order == ["test", "review"] and len(bodies) == 1 and bodies[0][0] == "auto/r1"
    assert result["url"] == "https://example.invalid/pull/9" and result["final_failed"] == [] and not result["main_conflict"]
    assert state(world)["state"] == "opened" and state(world)["pr"] == result["url"]
    assert not (world["home"].parent / "job-work" / "r1" / "integration").exists()


def test_PR_본문에_Closes와_못_합친_이유와_비교_링크가_있다(world):
    integ = _two_merged(world)
    _, bodies = _finish(integ, left=[{"number": 3, "title": "셋째", "reason": "앞 이슈 #9 이 완료되지 않았다"}])
    body = bodies[0][2]
    assert "Closes #1" in body and "Closes #2" in body and "Closes #3" not in body
    assert "#3" in body and "앞 이슈 #9" in body
    assert f"/{SLUG}/compare/{integ.merged[1]['sha'][:0]}" in body and integ.merged[1]["sha"] in body


def test_최종_시험_실패와_리뷰_지적이_맨_위에_있다(world):
    integ = _two_merged(world)
    result, bodies = _finish(integ, tests=lambda f: (frozenset({"test_final"}), "끝", False), review=lambda t, f: "도움말 표에 N 키가 없다")
    body = bodies[0][2]
    assert result["final_failed"] and result["review"] == "도움말 표에 N 키가 없다"
    assert body.index("test_final") < body.index("Closes #1") and body.index("N 키") < body.index("Closes #1")
    assert "확인 필요" in body.splitlines()[0]
    assert "## 통합 리뷰" in body and "- 통합 리뷰" not in body     # 여러 줄 지적이 목록 한 칸에 들어가 깨지지 않게 한다


def test_최종_인수_시험_실패는_이름만_적는다(world):
    integ = _two_merged(world)
    bad = lambda code, folder: Junit(1, ("test_name",), 0, details="비밀 코드") if code == "code-a" else Junit(1, (), 0)
    result, bodies = _finish(integ, acceptance=bad)
    assert "test_name" in bodies[0][2] and "비밀 코드" not in bodies[0][2] and "#1" in result["final_failed"][0]


def test_합친_이슈가_없으면_PR을_열지_않고_다음은_새_브랜치다(world):
    integ = opened(world)
    result, bodies = _finish(integ, left=[{"number": 1, "title": "x", "reason": "포기"}], issues=[])
    assert bodies == [] and result["url"] == ""
    assert opened(world, "r2").branch == "auto/r2"


def _advance_main(world, file, text):
    (world["repo"] / file).write_text(text, encoding="utf-8")
    git(world["repo"], "add", ".")
    git(world["repo"], "commit", "-qm", "팀원 병합")
    git(world["repo"], "push", "-q", "origin", "main")


def test_main이_바뀌었으면_합쳐_올린다(world):
    integ = _two_merged(world)
    _advance_main(world, "team.txt", "팀원")
    result, _ = _finish(integ)
    assert not result["main_conflict"]
    assert "team.txt" in git(world["bare"], "ls-tree", "--name-only", remote(world, "auto/r1")).split()
    assert state(world)["tip"] == remote(world, "auto/r1")


def test_main과_충돌하면_합치지_않고_본문에_적는다(world):
    integ = opened(world)
    a = job_branch(world, integ, "a", "a.txt", "하나\n")
    assert merge(integ, 1, "a", a).ok
    tip = integ.tip()
    _advance_main(world, "a.txt", "팀원\n")
    result, bodies = _finish(integ, issues=ISSUES[:1])
    assert result["main_conflict"] and remote(world, "auto/r1") == tip
    assert "main" in bodies[0][2] and bodies[0][2].index("main") < bodies[0][2].index("Closes #1")


def test_병합하지_않는다(world):
    integ = _two_merged(world)
    main = remote(world, "main")
    _finish(integ)
    assert remote(world, "main") == main


def test_리뷰가_터져도_PR을_열고_못_읽었다고_남긴다(world):
    integ = _two_merged(world)

    def bad(text, folder):
        raise RuntimeError("호출 실패")
    result, bodies = _finish(integ, review=bad)
    assert "통합 리뷰를 하지 못했다" in result["review"] and len(bodies) == 1


def test_PR을_못_열면_다음_실행이_다시_연다(world):
    integ = _two_merged(world)
    result, _ = _finish(integ, publish=lambda *a: "(PR 을 열지 못함: 끊김)")
    assert result["url"] == "" and "열지 못함" in result["error"]
    again = opened(world, "r2")
    assert again.branch == "auto/r1" and len(again.merged) == 2
    result, bodies = _finish(again)
    assert result["url"] and len(bodies) == 1


def test_합치는_동안_어느_이슈인지_알린다(world):
    integ = opened(world)
    seen = []
    integ.on_merge = seen.append
    a = job_branch(world, integ, "a", "b.txt", "b")
    merge(integ, 4, "a", a)
    assert seen == [4, None]
