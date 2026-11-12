"""밤 일괄 실행 명령의 작업 실행 함수: 새 작업과 멈췄던 작업을 구분한다."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from agent_host.jobs import __main__ as cli
from agent_host.jobs.__main__ import end_status, job_id_for, link_issue, make_night_runner, open_graph, repo_slug
from agent_host.jobs.graph import decide
from agent_host.jobs.cli_worker import LimitReached, WorkerResult
from agent_host.jobs.steps import Models

ACCEPT = "```python\nfrom m import v\n\ndef test_v():\n    assert v() == 2\n```"


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()


class Worker:
    def __init__(self, limit_once=False, blocked=False):
        self.limit_once, self.blocked, self.calls = limit_once, blocked, []

    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        self.calls.append(role)
        self.cwds = [*getattr(self, "cwds", []), Path(cwd)]
        if role == "designer":
            if self.blocked:
                return WorkerResult(True, "BLOCKED: 모르겠다")
            return WorkerResult(True, ACCEPT if "인수 시험" in prompt else "계획")
        if role == "reviewer":
            return WorkerResult(True, "OK")
        if self.limit_once:
            self.limit_once = False
            raise LimitReached(123)
        Path(cwd, "m.py").write_text("def v():\n    return 2\n", encoding="utf-8")
        return WorkerResult(True, "고침")


@pytest.fixture
def repo(tmp_path):
    bare, repo = tmp_path / "r.git", tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "p")
    git(repo, "config", "user.email", "p@example.invalid")
    git(repo, "remote", "add", "origin", str(bare))
    (repo / "m.py").write_text("def v():\n    return 1\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "start")
    git(repo, "push", "-q", "origin", "main")
    return repo


MODELS = Models("haiku", "haiku", "haiku", "haiku")
ITEM = {"number": 5, "title": "t", "text": "t\n\n값을 2로", "approved_at": "2026-11-05T10:00:00Z"}


def test_새_이슈를_돌려_끝_상태를_돌려준다(repo, tmp_path):
    run = make_night_runner(repo, MODELS, tmp_path / "jobs", worker=Worker())
    assert run(ITEM)["status"] == "done"
    job = job_id_for(ITEM, "")
    assert git(tmp_path / "job-work" / job / "tree", "branch", "--show-current") == f"job/{job}"


def test_정보_부족을_돌려준다(repo, tmp_path):
    r = make_night_runner(repo, MODELS, tmp_path / "jobs", worker=Worker(blocked=True))(ITEM)
    assert r["status"] == "needs_info" and "모르겠다" in r["detail"]


def test_한도로_멈췄던_작업은_처음부터_하지_않고_이어_간다(repo, tmp_path):
    w = Worker(limit_once=True)
    run = make_night_runner(repo, MODELS, tmp_path / "jobs", worker=w)
    with pytest.raises(LimitReached):
        run(ITEM)
    designs = w.calls.count("designer")
    assert run(ITEM)["status"] == "done"
    assert w.calls.count("designer") == designs


def test_답을_적고_다시_승인하면_새로_돈다(repo, tmp_path):
    w = Worker(blocked=True)
    run = make_night_runner(repo, MODELS, tmp_path / "jobs", worker=w)
    assert run(ITEM)["status"] == "needs_info"
    w.blocked = False
    again = {**ITEM, "text": "t\n\n값을 2로. 답: 설정 화면", "approved_at": "2026-11-05T12:00:00Z"}
    assert run(again)["status"] == "done"


def test_끝난_뒤_같은_승인으로_다시_불러도_일을_반복하지_않는다(repo, tmp_path):
    w = Worker()
    run = make_night_runner(repo, MODELS, tmp_path / "jobs", worker=w)
    assert run(ITEM)["status"] == "done"
    count = len(w.calls)
    assert run(ITEM)["status"] == "done" and len(w.calls) == count


def test_저장소가_다르면_같은_번호도_다른_작업이다():
    assert job_id_for(ITEM, "a/x") != job_id_for(ITEM, "b/x")


def test_원격_주소에서_저장소_이름을_읽는다(tmp_path):
    (tmp_path / "w").mkdir()
    git(tmp_path / "w", "init", "-q")
    git(tmp_path / "w", "remote", "add", "origin", "https://github.com/alsgur3667/wanted_3_pj.git")
    assert repo_slug(tmp_path / "w") == "alsgur3667/wanted_3_pj"


def test_아침_승인_명령은_PR_초안을_푼다(repo, tmp_path, monkeypatch):
    # 11/06 데모 앱: decide approve 가 끝났는데 PR 이 초안 그대로였다
    home = tmp_path / "jobs"
    monkeypatch.setenv("AGENT_JOBS_DIR", str(home))
    readied = []
    monkeypatch.setattr(cli, "gh_ready", lambda folder: lambda branch: readied.append(branch))
    make_night_runner(repo, MODELS, home, worker=Worker())(ITEM)
    job = job_id_for(ITEM, "")
    assert cli.main(["decide", job, "approve", "--repo", str(repo)]) == 0
    assert readied == [f"job/{job}"]


def test_완료한_PR은_병합하면_이슈를_닫는다():
    publish = link_issue(lambda branch, title, body: body, 5)
    assert publish("b", "t", "상태: 완료\n시도 1회").startswith("Closes #5\n\n상태: 완료")


def test_완료가_아닌_PR은_이슈를_닫지_않는다():
    publish = link_issue(lambda branch, title, body: body, 5)
    body = publish("b", "t", "상태: 포기\n시도 3회")
    assert body.startswith("관련 이슈: #5\n\n상태: 포기") and "Closes" not in body


@pytest.mark.parametrize("message,kind", [("git 실패: 잠김", "git_error"), ("gh 실패: 502", "github_error"), ("원격 main 을 가져오지 못했다", "git_error"), ("알 수 없음", "crash")])
def test_작업이_터지면_문제를_남기고_그대로_올린다(repo, tmp_path, monkeypatch, message, kind):
    home = tmp_path / "jobs"
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError(message))
    monkeypatch.setattr(cli, "run_job", boom)
    with pytest.raises(RuntimeError):
        make_night_runner(repo, MODELS, home, worker=Worker())(ITEM)
    rows = [json.loads(x) for x in (home / job_id_for(ITEM, "") / "problems.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["kind"] == kind and message in rows[-1]["summary"]


def test_한도는_터진_것으로_세지_않는다(repo, tmp_path, monkeypatch):
    home = tmp_path / "jobs"
    monkeypatch.setattr(cli, "run_job", lambda *a, **k: (_ for _ in ()).throw(LimitReached(1)))
    with pytest.raises(LimitReached):
        make_night_runner(repo, MODELS, home, worker=Worker())(ITEM)
    assert not (home / job_id_for(ITEM, "") / "problems.jsonl").exists()


def test_실행_기록에_작업을_잇는다(repo, tmp_path):
    from agent_host.jobs.records import Masker, RunRecords
    run = RunRecords(tmp_path / "jobs", "r1", Masker([]))
    run.start("o/r", {}, "", "")
    make_night_runner(repo, MODELS, tmp_path / "jobs", worker=Worker(), run_records=run)(ITEM)
    data = json.loads((tmp_path / "jobs" / "runs" / "r1" / "run.json").read_text(encoding="utf-8"))
    assert data["jobs"] == {str(ITEM["number"]): job_id_for(ITEM, "")}


def test_실행_번호는_시각과_임의_글자다():
    assert re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{4}", cli.new_run_id())


def test_남은_이슈가_있으면_끝이_아니라_멈춘_실행이다():
    assert end_status({"limit_reset_at": None, "stopped": "", "left": []}) == "done"
    assert end_status({"limit_reset_at": None, "stopped": "", "left": [3]}) == "stopped"
    assert end_status({"limit_reset_at": 1, "stopped": "", "left": []}) == "stopped"
    assert end_status({"limit_reset_at": None, "stopped": "연속 실패", "left": []}) == "stopped"


def test_모든_호출이_기록_폴더_밖에서_돈다(repo, tmp_path):
    w = Worker()
    home = tmp_path / "jobs"
    make_night_runner(repo, MODELS, home, worker=w)(ITEM)
    assert w.cwds and not any(c.resolve().is_relative_to(home.resolve()) for c in w.cwds)


def test_체크포인트와_비공개_기록에_시험_글이_평문으로_없다(repo, tmp_path):
    home = tmp_path / "jobs"
    with pytest.raises(LimitReached):
        make_night_runner(repo, MODELS, home, worker=Worker(limit_once=True))(ITEM)
    private = [p for p in (home / ".job-private").rglob("*") if p.is_file()]
    assert private
    raw = b"".join(p.read_bytes() for p in [*private, *home.glob("checkpoints.db*")])
    assert b"def test_" not in raw and "인수".encode() not in raw


def test_암호화한_체크포인트로_이어_간다(repo, tmp_path):
    home, w = tmp_path / "jobs", Worker(limit_once=True)
    with pytest.raises(LimitReached):
        make_night_runner(repo, MODELS, home, worker=w)(ITEM)
    designs = w.calls.count("designer")
    assert make_night_runner(repo, MODELS, home, worker=w)(ITEM)["status"] == "done"
    assert w.calls.count("designer") == designs


def test_승인하면_작업_폴더를_치운다(repo, tmp_path):
    home = tmp_path / "jobs"
    job = job_id_for(ITEM, "")
    make_night_runner(repo, MODELS, home, worker=Worker())(ITEM)
    graph, _ = open_graph(job, repo, MODELS, None, home=home, worker=Worker())
    decide(graph, job, "approve")
    assert not (tmp_path / "job-work" / job).exists()


def test_auto_명령은_night_과_같은_함수다(monkeypatch, tmp_path):
    import agent_host.jobs.__main__ as cli
    seen = []
    monkeypatch.setattr(cli, "night", lambda a, models: seen.append((a.cmd, a.github)) or 0)
    assert cli.main(["auto", "--repo", str(tmp_path), "--github", "o/r"]) == 0
    assert cli.main(["night", "--repo", str(tmp_path), "--github", "o/r"]) == 0
    assert seen == [("auto", "o/r"), ("night", "o/r")]


def test_사람이_읽는_글자에_옛_이름이_없다():
    root = Path(__file__).resolve().parent.parent / "agent_host" / "jobs"
    for name in ("queue.py", "__main__.py"):
        for line in (root / name).read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith(("#", '"""')):
                continue
            assert "밤샘" not in line, line


# ---------- 통합 브랜치로 돌리기 ----------

class LimitOnce(Worker):
    def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
        if role == "worker" and self.limit_once:
            self.limit_once = False
            raise LimitReached(4 * 10 ** 9)     # until 보다 한참 뒤라 실행을 끝낸다
        return super().run(prompt, cwd, model, role, max_turns, timeout)


class Github:
    """이슈 둘이 승인된 GitHub. 라벨은 실제처럼 바뀐다."""

    def __init__(self, numbers=(1, 2)):
        self.issues = {n: {"number": n, "title": f"이슈 {n}", "body": "값을 2로", "labels": ["ai:승인"]} for n in numbers}
        self.comments = []

    def me(self):
        return "me"

    def ensure_labels(self, repo, names):
        pass

    def approved_issues(self, repo):
        return [i for i in self.issues.values() if "ai:승인" in i["labels"]]

    def issue(self, repo, number):
        return self.issues[number]

    def label_event(self, repo, number, label):
        return {"actor": "me", "at": "2026-11-05T10:00:00Z"}

    def content_edited_at(self, repo, number):
        return None

    def set_labels(self, repo, number, add=(), remove=()):
        labels = self.issues[number]["labels"]
        for x in remove:
            if x in labels:
                labels.remove(x)
        labels.extend(add)

    def comment(self, repo, number, text):
        self.comments.append((number, text))


@pytest.fixture
def auto(repo, tmp_path, monkeypatch):
    import agent_host.jobs.__main__ as cli
    home = tmp_path / "w" / "jobs"
    world = {"cli": cli, "home": home, "gh": Github(), "prs": [], "worker": Worker(), "repo": repo, "bare": tmp_path / "r.git"}
    monkeypatch.setenv("AGENT_JOBS_DIR", str(home))
    monkeypatch.setattr(cli, "GhCli", lambda: world["gh"])
    monkeypatch.setattr(cli, "repo_slug", lambda path: "o/r")
    monkeypatch.setattr(cli, "CliWorker", lambda **kw: world["worker"])
    monkeypatch.setattr(cli, "gh_integration_pr", lambda path: lambda branch, title, body: world["prs"].append((branch, title, body)) or "https://example.invalid/pull/1")
    world["args"] = ["auto", "--repo", str(repo), "--github", "o/r", "--publish", "--parallel", "2"]
    return world


def test_auto가_통합_브랜치로_돌고_이슈별_PR을_열지_않는다(auto):
    assert auto["cli"].main(auto["args"]) == 0
    assert len(auto["prs"]) == 1 and auto["prs"][0][0].startswith("auto/")
    body = auto["prs"][0][2]
    assert "Closes #1" in body and "Closes #2" in body
    assert git(auto["bare"], "rev-parse", f"refs/heads/{auto['prs'][0][0]}")
    assert any("example.invalid/pull/1" in text for n, text in auto["gh"].comments if n == 1)     # 합친 이슈에 PR 주소를 남긴다
    assert "ai:확인대기" in auto["gh"].issues[1]["labels"]


def test_고른_이슈만_돌고_승인_라벨_이슈는_돌지_않는다(auto):
    from types import SimpleNamespace
    from agent_host.jobs.direction import body_hash
    from agent_host.jobs.integration import state_path
    cli, gh = auto["cli"], auto["gh"]
    a = SimpleNamespace(repo=auto["repo"], github="o/r", publish=True, limit=10, until_hours=1, test_cmd=None, parallel=1)
    pick = [{"number": 1, "title": "이슈 1", "body_hash": body_hash(gh.issues[1]["body"]), "approved_at": "q-1"}]
    models = cli.Models("haiku", "haiku", "haiku", "haiku")
    code, report = cli._night_locked(a, models, gh, auto["home"], "o/r", {}, chosen=pick, owner="q-1")
    assert code == 0 and [d["number"] for d in report["done"]] == [1]
    assert "ai:승인" in gh.issues[2]["labels"] and "ai:승인" not in gh.issues[1]["labels"]
    assert state_path(auto["home"], "o/r", "q-1").exists() and not state_path(auto["home"], "o/r").exists()


def test_실행_기록에_통합_진행이_남는다(auto):
    auto["cli"].main(auto["args"])
    runs = list((auto["home"] / "runs").glob("*/run.json"))
    data = json.loads(runs[0].read_text(encoding="utf-8"))
    assert sorted(data["integration"]["merged"]) == [1, 2] and data["integration"]["pr"].startswith("https://")
    assert [r["number"] for r in data["plan"]] == [1, 2]


def test_같은_저장소에_두_번째_실행은_거절한다(auto, capsys):
    from agent_host.jobs.integration import run_lock
    with run_lock(auto["home"], "o/r"):
        assert auto["cli"].main(auto["args"]) == 2
    assert "돌고 있다" in capsys.readouterr().out and auto["worker"].calls == []


def test_끊긴_실행을_다시_켜면_같은_통합_브랜치를_잇는다(auto):
    auto["gh"] = Github(numbers=(1,))
    auto["worker"] = LimitOnce(limit_once=True)
    assert auto["cli"].main(auto["args"]) == auto["cli"].EXIT_LIMIT
    assert auto["prs"] == []
    first = json.loads((auto["home"] / "integration" / "o--r.json").read_text(encoding="utf-8"))["branch"]
    assert auto["cli"].main(auto["args"]) == 0
    assert [pr[0] for pr in auto["prs"]] == [first]
    assert "이슈 1" in auto["prs"][0][2]     # 11/07: 앞 실행에서 합친 이슈의 제목이 비어 통합 리뷰가 이슈를 알 수 없었다


def test_PR을_열기_전에_끊기면_다음_실행이_PR을_연다(auto, monkeypatch):
    def boom(path):
        def publish(*a):
            raise RuntimeError("gh 터짐")
        return publish
    good = auto["cli"].gh_integration_pr
    monkeypatch.setattr(auto["cli"], "gh_integration_pr", boom)
    auto["cli"].main(auto["args"])
    assert auto["prs"] == []
    monkeypatch.setattr(auto["cli"], "gh_integration_pr", good)
    auto["gh"].issues = {}
    assert auto["cli"].main(auto["args"]) == 0
    assert len(auto["prs"]) == 1 and "Closes #1" in auto["prs"][0][2]


def test_앞_이슈_순서를_받는다(auto):
    assert auto["cli"].main([*auto["args"], "--after", "2=1"]) == 0
    run = json.loads(next((auto["home"] / "runs").glob("*/run.json")).read_text(encoding="utf-8"))
    assert [r["after"] for r in run["plan"]] == [[], [1]]
    second = json.loads((auto["home"] / run["jobs"]["2"] / "meta.json").read_text(encoding="utf-8"))
    assert second["base_main"] != second["main_at_start"]      # 앞 이슈를 합친 끝에서 시작했다


@pytest.mark.parametrize("extra", [["--after", "x=1"], ["--parallel", "0"], ["--parallel", "4"]])
def test_잘못된_인자면_시작하지_않는다(auto, extra):
    assert auto["cli"].main([*auto["args"], *extra]) == 2
    assert auto["worker"].calls == []


def test_통합_리뷰는_설계_모델로_이슈와_변경을_받는다(auto):
    seen = []

    class Spy(Worker):
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800):
            if "이슈끼리" in prompt:
                seen.append((role, model, prompt))
                return WorkerResult(True, "FIX\n도움말 표에 N 키가 없다")
            return super().run(prompt, cwd, model, role, max_turns, timeout)
    auto["worker"] = Spy()
    auto["cli"].main([*auto["args"], "--designer-model", "opus"])
    assert len(seen) == 1 and seen[0][0] == "reviewer" and seen[0][1] == "opus" and "이슈 1" in seen[0][2] and "m.py" in seen[0][2]
    assert "값을 2로" in seen[0][2]     # 제목만으로는 요구를 알 수 없다
    assert "N 키" in auto["prs"][0][2]


def test_이슈가_없으면_통합_브랜치를_남기지_않는다(auto):
    auto["gh"] = Github(numbers=())
    assert auto["cli"].main(auto["args"]) == 0
    assert "auto/" not in git(auto["bare"], "for-each-ref", "refs/heads")
    assert json.loads((auto["home"] / "integration" / "o--r.json").read_text(encoding="utf-8"))["state"] == "empty"


def test_어긋난_통합_브랜치면_안내하고_끝낸다(auto, capsys):
    auto["cli"].main(auto["args"])
    path = auto["home"] / "integration" / "o--r.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(state="open", tip="0" * 40)
    path.write_text(json.dumps(data), encoding="utf-8")
    assert auto["cli"].main(auto["args"]) == 2
    out = capsys.readouterr().out
    assert "다르다" in out and "o--r.json" in out


def test_이미_열린_PR이_있으면_다시_열지_않는다(tmp_path, monkeypatch):
    import agent_host.jobs.__main__ as cli
    from agent_host.jobs.proc import CmdResult
    calls = []

    def fake(args, **kw):
        calls.append(args)
        return CmdResult(0, "https://example.invalid/pull/5\n", "")
    monkeypatch.setattr(cli, "run_cmd", fake)
    url = cli.gh_integration_pr(tmp_path)("auto/r1", "제목", "본문")
    assert url == "https://example.invalid/pull/5"
    assert not any("create" in a for a in calls)


def test_방향이_통합을_열어_둬도_밤_실행은_자기_브랜치로_돈다(auto, capsys):
    from agent_host.jobs.integration import open_integration
    open_integration(auto["repo"], auto["home"], "o/r", "r0", branch="auto/dir-x", owner="dir-x")
    assert auto["cli"].main(auto["args"]) == 0
    assert auto["prs"] and auto["prs"][0][0] != "auto/dir-x"
