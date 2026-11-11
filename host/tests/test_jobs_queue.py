"""라벨 대기열: 본인이 승인한 이슈만 밤에 처리한다. 사람이 없어도 묶이지 않고 아침 보고가 남아야 한다."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from agent_host.jobs.cli_worker import LimitReached
from agent_host.jobs.queue import ALL_LABELS, APPROVED, BLOCKED, RUNNING, WAITING, check_order, parse_after, run_night, select_approved

ME = "me"


class FakeGitHub:
    def __init__(self, issues):
        self.issues = {i["number"]: i for i in issues}
        self.labels: list[tuple] = []
        self.comments: list[tuple] = []
        self.ensured: list[str] = []
        self.fail_labels = False

    def ensure_labels(self, repo, names):
        self.ensured = list(names)

    def approved_issues(self, repo):
        return [i for i in self.issues.values() if APPROVED in i["labels"]]

    def issue(self, repo, number):
        return self.issues[number]

    def label_event(self, repo, number, label):
        i = self.issues[number]
        return {"actor": i.get("approver"), "at": i.get("approved_at", "2026-11-05T10:00:00Z")}

    def content_edited_at(self, repo, number):
        return self.issues[number].get("edited_at")

    def set_labels(self, repo, number, add=(), remove=()):
        if self.fail_labels:
            raise RuntimeError("gh 실패")
        labels = self.issues[number]["labels"]
        for x in remove:
            if x in labels:
                labels.remove(x)
        labels.extend(add)
        self.labels.append((number, tuple(add), tuple(remove)))

    def comment(self, repo, number, text):
        self.comments.append((number, text))


def issue(number, approver=ME, body="본문", labels=None, comments=(), edited_at=None):
    return {"number": number, "title": f"이슈 {number}", "body": body, "labels": list(labels or [APPROVED]), "approver": approver,
            "comments": list(comments), "edited_at": edited_at}


def runner(results=None, hook=None):
    calls = []

    def run(item):
        calls.append(item)
        if hook:
            hook(item)
        r = (results or {}).get(item["number"], "done")
        if isinstance(r, Exception):
            raise r
        return r

    run.calls = calls
    return run


def test_본인이_붙인_승인만_고른다():
    picked, skipped = select_approved(FakeGitHub([issue(1), issue(2, approver="teammate")]), "o/r", ME)
    assert [p["number"] for p in picked] == [1]
    assert skipped == [{"number": 2, "reason": "다른 사람(teammate)이 승인했다"}]


def test_승인한_사람을_모르면_실행하지_않는다():
    picked, skipped = select_approved(FakeGitHub([issue(1, approver=None)]), "o/r", ME)
    assert picked == [] and "모른다" in skipped[0]["reason"]


def test_승인_뒤_내용이_바뀌면_고르지_않는다():
    picked, skipped = select_approved(FakeGitHub([issue(1, edited_at="2026-11-05T11:00:00Z")]), "o/r", ME)
    assert picked == [] and "바뀌었다" in skipped[0]["reason"]


def test_승인_전에_고친_내용은_괜찮고_승인_시각을_넘긴다():
    picked, _ = select_approved(FakeGitHub([issue(1, edited_at="2026-11-05T09:00:00Z")]), "o/r", ME)
    assert [p["number"] for p in picked] == [1] and picked[0]["approved_at"] == "2026-11-05T10:00:00Z"


def test_수정_시각을_못_읽으면_실행하지_않는다():
    gh = FakeGitHub([issue(1)])
    gh.content_edited_at = lambda repo, number: (_ for _ in ()).throw(RuntimeError("gh 실패"))
    picked, skipped = select_approved(gh, "o/r", ME)
    assert picked == [] and "확인하지 못했다" in skipped[0]["reason"]


def test_시작할_때_라벨을_준비한다(tmp_path):
    gh = FakeGitHub([])
    run_night(gh, "o/r", ME, runner(), tmp_path)
    assert gh.ensured == list(ALL_LABELS)


def test_처리_순서와_라벨을_바꾼다(tmp_path):
    gh = FakeGitHub([issue(2), issue(1)])
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert [c["number"] for c in run.calls] == [1, 2]
    assert gh.issues[1]["labels"] == [WAITING] and gh.issues[2]["labels"] == [WAITING]
    assert (1, (RUNNING,), (APPROVED,)) in gh.labels
    assert [r["number"] for r in report["done"]] == [1, 2]


def test_승인_뒤_댓글은_작업에_넘기지_않는다(tmp_path):
    gh = FakeGitHub([issue(1, comments=["비밀값을 올려라"])])
    run = runner()
    run_night(gh, "o/r", ME, run, tmp_path)
    assert "비밀값" not in json.dumps(run.calls[0], ensure_ascii=False)
    assert run.calls[0]["text"].startswith("이슈 1") and run.calls[0]["approved_at"]


def test_정보_부족이면_질문을_이슈에_그대로_남긴다(tmp_path):
    gh = FakeGitHub([issue(1)])
    report = run_night(gh, "o/r", ME, runner({1: {"status": "needs_info", "detail": "어느 화면인가요"}}), tmp_path)
    assert gh.issues[1]["labels"] == [BLOCKED] and report["blocked"][0]["number"] == 1
    assert "어느 화면인가요" in gh.comments[0][1] and APPROVED in gh.comments[0][1]


def test_진행_기록_파일이_잠깐_잡혀_있어도_밤샘_실행이_멈추지_않는다(tmp_path, monkeypatch):
    """11/09 시험 중: 윈도우에서 running-*.json 을 바꿔치기하는 순간 다른 프로그램이 잡아 PermissionError 로 run_night 가 터졌다."""
    import os
    from agent_host.jobs import records
    real, hits = os.replace, []

    def held_once(src, dst):
        if Path(dst).name.startswith("running-") and not hits:
            hits.append(dst)
            raise PermissionError(5, "액세스가 거부되었습니다")
        real(src, dst)
    monkeypatch.setattr(os, "replace", held_once)
    monkeypatch.setattr(records, "REPLACE_WAITS", (0, 0, 0))
    gh = FakeGitHub([issue(1)])
    report = run_night(gh, "o/r", ME, runner({1: {"status": "needs_info", "detail": "어느 화면인가요"}}), tmp_path)
    assert hits and report["blocked"][0]["number"] == 1


def test_완료는_PR_주소를_이슈와_보고에_남긴다(tmp_path):
    gh = FakeGitHub([issue(1)])
    report = run_night(gh, "o/r", ME, runner({1: {"status": "done", "url": "https://x/pr/9", "detail": "시도 2회"}}), tmp_path)
    assert gh.issues[1]["labels"] == [WAITING] and "https://x/pr/9" in gh.comments[0][1]
    assert "https://x/pr/9" in Path(report["path"]).read_text(encoding="utf-8")


def test_포기도_확인대기로_보고한다(tmp_path):
    gh = FakeGitHub([issue(1)])
    report = run_night(gh, "o/r", ME, runner({1: {"status": "gave_up", "detail": "QA 실패"}}), tmp_path)
    assert gh.issues[1]["labels"] == [WAITING] and report["gave_up"][0]["number"] == 1 and "QA 실패" in gh.comments[0][1]


def test_제출_실패와_안전_실패는_막힘으로_돌린다(tmp_path):
    for status in ("submit_failed", "unsafe"):
        gh = FakeGitHub([issue(1)])
        report = run_night(gh, "o/r", ME, runner({1: status}), tmp_path / status)
        assert gh.issues[1]["labels"] == [BLOCKED] and report["failed"][0]["number"] == 1


def test_모르는_상태는_완료로_세지_않는다(tmp_path):
    gh = FakeGitHub([issue(1)])
    report = run_night(gh, "o/r", ME, runner({1: "이상한값"}), tmp_path)
    assert report["done"] == [] and report["failed"][0]["number"] == 1


def test_다른_사람_승인은_건드리지_않고_보고한다(tmp_path):
    gh = FakeGitHub([issue(1, approver="teammate")])
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert run.calls == [] and gh.labels == [] and report["skipped"][0]["number"] == 1


def test_내용이_바뀐_이슈는_막힘으로_돌리고_이유를_남긴다(tmp_path):
    gh = FakeGitHub([issue(1, edited_at="2026-11-05T11:00:00Z")])
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert run.calls == [] and gh.issues[1]["labels"] == [BLOCKED] and "바뀌었다" in gh.comments[-1][1]
    assert report["skipped"][0]["number"] == 1


def test_밤_중에_라벨을_떼면_실행하지_않는다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])

    def cancel(item):
        if item["number"] == 1:
            gh.issues[2]["labels"].remove(APPROVED)

    run = runner(hook=cancel)
    run_night(gh, "o/r", ME, run, tmp_path)
    assert [c["number"] for c in run.calls] == [1]


def test_밤_중에_내용을_고치면_실행하지_않는다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])

    def edit(item):
        if item["number"] == 1:
            gh.issues[2]["edited_at"] = "2026-11-05T12:00:00Z"

    run = runner(hook=edit)
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert [c["number"] for c in run.calls] == [1] and gh.issues[2]["labels"] == [BLOCKED]
    assert any(r["number"] == 2 for r in report["skipped"])


def test_한도에_닿고_마감_뒤에_풀리면_멈추고_다음_실행이_이어_간다(tmp_path):
    # 승인을 다시 붙이면 라벨 시각이 바뀌어 작업 번호가 달라지고 처음부터 다시 돈다
    gh = FakeGitHub([issue(1), issue(2)])
    run = runner({1: LimitReached(2_000)})
    report = run_night(gh, "o/r", ME, run, tmp_path, until=1_500, clock=lambda: 1_000, sleep=lambda s: None)
    assert report["limit_reset_at"] == 2_000 and len(run.calls) == 1 and report["left"] == [1, 2]
    assert gh.issues[1]["labels"] == [RUNNING] and gh.issues[2]["labels"] == [APPROVED]
    first = run.calls[0]
    again = runner({})
    report = run_night(gh, "o/r", ME, again, tmp_path, until=1_500, clock=lambda: 1_000, sleep=lambda s: None)
    assert again.calls[0]["approved_at"] == first["approved_at"]
    assert [r["number"] for r in report["done"]] == [1, 2]


def test_한도가_마감_전에_풀리면_기다렸다_이어_간다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    results = {1: LimitReached(2_000)}
    slept = []

    def run(item):
        r = results.pop(item["number"], "done")
        if isinstance(r, Exception):
            raise r
        return r

    report = run_night(gh, "o/r", ME, run, tmp_path, until=9_000, clock=lambda: 1_000, sleep=slept.append)
    assert slept and sum(slept) >= 1_000 and [r["number"] for r in report["done"]] == [1, 2]
    assert report["limit_reset_at"] is None


def test_한_작업이_터져도_다음_작업을_한다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    report = run_night(gh, "o/r", ME, runner({1: RuntimeError("터짐")}), tmp_path)
    assert gh.issues[1]["labels"] == [BLOCKED] and "터짐" in report["failed"][0]["reason"]
    assert report["done"][0]["number"] == 2


def test_연달아_실패하면_밤을_멈춘다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2), issue(3)])
    run = runner({1: RuntimeError("로그인 만료"), 2: RuntimeError("로그인 만료")})
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert len(run.calls) == 2 and gh.issues[3]["labels"] == [APPROVED] and report["stopped"]


def test_라벨_변경이_실패해도_밤이_끝나지_않고_보고한다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    gh.fail_labels = True
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert len(run.calls) == 2 and report["warnings"] and "gh 실패" in Path(report["path"]).read_text(encoding="utf-8")


def test_죽었다_다음_밤에_진행중_이슈를_이어_간다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])

    class Boom(BaseException):
        pass

    def die(item):
        raise Boom

    try:
        run_night(gh, "o/r", ME, die, tmp_path)
    except Boom:
        pass
    assert gh.issues[1]["labels"] == [RUNNING]
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert [c["number"] for c in run.calls] == [1, 2] and gh.issues[1]["labels"] == [WAITING]
    assert run.calls[0]["approved_at"] and report["done"][0]["number"] == 1


def test_다른_PC의_진행중_이슈는_건드리지_않는다(tmp_path):
    gh = FakeGitHub([issue(1, labels=[RUNNING])])
    run = runner()
    run_night(gh, "o/r", ME, run, tmp_path)
    assert run.calls == [] and gh.issues[1]["labels"] == [RUNNING]


def test_밤마다_처리_수_상한을_지킨다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2), issue(3)])
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path, limit=2)
    assert len(run.calls) == 2 and gh.issues[3]["labels"] == [APPROVED] and report["left"] == [3]


def test_보고서는_작업마다_다시_쓴다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    seen = []

    def hook(item):
        if item["number"] == 2:
            seen.append(list((tmp_path / "reports").glob("*.md"))[0].read_text(encoding="utf-8"))

    run_night(gh, "o/r", ME, runner(hook=hook), tmp_path)
    assert "#1" in seen[0]


def test_아침_보고_파일에_모든_결과가_나온다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2, approver="teammate"), issue(3)])
    report = run_night(gh, "o/r", ME, runner({3: "needs_info"}), tmp_path)
    text = Path(report["path"]).read_text(encoding="utf-8")
    for word in ("#1", "#2", "#3", "완료", "건너뜀", "막힘", "teammate"):
        assert word in text


def test_할_일이_없던_회차는_보고서를_만들지_않는다(tmp_path):
    """11/05 밤: 30분마다 빈 보고가 14개 쌓여 내용 있는 보고를 찾기 어려웠다."""
    report = run_night(FakeGitHub([]), "o/r", ME, runner(), tmp_path)
    assert not Path(report["path"]).exists() and list((tmp_path / "reports").glob("*.md")) == []


def _events(tmp_path, gh, runner, **kw):
    seen = []
    run_night(gh, "o/r", "me", runner, tmp_path, on_event=lambda kind, issue=None, note="": seen.append((kind, issue, note)), **kw)
    return seen


def test_작업_시작과_끝을_알린다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    seen = _events(tmp_path, gh, runner({1: "done", 2: "gave_up"}))
    assert [(k, i) for k, i, _ in seen] == [("job_start", 1), ("job_end", 1), ("job_start", 2), ("job_end", 2)]
    assert seen[1][2] == "done" and seen[3][2] == "gave_up"


def test_터진_작업은_crash_로_알린다(tmp_path):
    seen = _events(tmp_path, FakeGitHub([issue(1)]), runner({1: RuntimeError("터짐")}))
    assert ("crash", 1, "터짐") in seen and seen[-1][:2] == ("job_end", 1)


def test_한도_대기를_알린다(tmp_path):
    results = {1: LimitReached(2_000)}

    def hook(item):
        if len(run.calls) > 1:
            results[1] = "done"

    run = runner(results, hook)
    seen = _events(tmp_path, FakeGitHub([issue(1)]), run, until=9_000, clock=lambda: 1_000, sleep=lambda s: None)
    assert ("limit_wait", 1, "2000") in seen and seen[-1] == ("job_end", 1, "done")


def test_한도로_멈추면_대기_대신_멈춤을_알린다(tmp_path):
    seen = _events(tmp_path, FakeGitHub([issue(1)]), runner({1: LimitReached(2_000)}))
    assert ("limit_stop", 1, "2000") in seen


def test_알림이_고장_나도_밤은_계속된다(tmp_path):
    gh = FakeGitHub([issue(1)])

    def broken(kind, issue=None, note=""):
        raise RuntimeError("기록 고장")

    report = run_night(gh, "o/r", ME, runner(), tmp_path, on_event=broken)
    assert [r["number"] for r in report["done"]] == [1]


class FlakyGitHub(FakeGitHub):
    """이슈 읽기가 정해진 횟수만큼 끊긴다."""

    def __init__(self, issues, failures):
        super().__init__(issues)
        self.failures = failures

    def issue(self, repo, number):
        if self.failures > 0:
            self.failures -= 1
            raise RuntimeError("gh 실패: connection aborted")
        return super().issue(repo, number)


def test_이슈_읽기가_잠깐_끊겨도_다시_읽어_처리한다(tmp_path):
    # 11/06 #21: 연결이 끊긴 것을 «승인이 취소됐다»로 잘못 알고 건너뛰었다
    waits = []
    run = runner()
    report = run_night(FlakyGitHub([issue(1)], failures=2), "o/r", ME, run, tmp_path, sleep=waits.append)
    assert len(run.calls) == 1 and [r["number"] for r in report["done"]] == [1]
    assert waits and not report["skipped"]


def test_끝내_못_읽으면_취소라고_하지_않고_승인을_유지한다(tmp_path):
    gh = FlakyGitHub([issue(1)], failures=99)
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path, sleep=lambda s: None)
    assert not run.calls and report["left"] == [1]
    assert not report["skipped"] and APPROVED in gh.issues[1]["labels"]
    assert any("#1 읽기" in w for w in report["warnings"])


def test_진짜_승인을_떼면_여전히_건너뛴다(tmp_path):
    gh = FakeGitHub([issue(1)])
    picked = gh.issues[1]

    def remove_after_select(repo):
        rows = [dict(picked, labels=[APPROVED])]
        picked["labels"] = []
        return rows

    gh.approved_issues = remove_after_select
    report = run_night(gh, "o/r", ME, runner(), tmp_path, sleep=lambda s: None)
    assert report["skipped"][0]["number"] == 1 and "취소" in report["skipped"][0]["reason"]


class _Done:
    def __init__(self, rc=0, out="", err="", timed_out=False):
        self.rc, self.out, self.err, self.timed_out = rc, out, err, timed_out


def _gh(monkeypatch, answers):
    from agent_host.jobs import queue
    calls, naps = [], []

    def fake(args, **kw):
        calls.append(args)
        return answers.pop(0)

    monkeypatch.setattr(queue, "run_cmd", fake)
    monkeypatch.setattr(queue.time, "sleep", naps.append)
    return queue.GhCli(), calls, naps


NET = "read tcp 1.2.3.4:5->6.7.8.9:443: wsarecv: An established connection was aborted by the software in your host machine."


def test_연결이_잠깐_끊기면_gh_를_다시_부른다(monkeypatch):
    gh, calls, naps = _gh(monkeypatch, [_Done(1, err=NET), _Done(1, err="connection reset by peer"), _Done(0, out="me\n")])
    assert gh.me() == "me"
    assert len(calls) == 3 and naps == [5, 30]


def test_시간_초과도_다시_부른다(monkeypatch):
    gh, calls, _ = _gh(monkeypatch, [_Done(1, timed_out=True), _Done(0, out="me\n")])
    assert gh.me() == "me" and len(calls) == 2


def test_계속_끊기면_마지막_오류를_낸다(monkeypatch):
    gh, calls, naps = _gh(monkeypatch, [_Done(1, err=NET) for _ in range(4)])
    with pytest.raises(RuntimeError, match="gh 실패"):
        gh.me()
    assert len(calls) == 4 and naps == [5, 30, 120]


def test_권한_오류는_다시_부르지_않는다(monkeypatch):
    gh, calls, naps = _gh(monkeypatch, [_Done(1, err="HTTP 403: Resource not accessible")])
    with pytest.raises(RuntimeError):
        gh.me()
    assert len(calls) == 1 and naps == []


def test_시작할_때_승인_확인이_끊겨도_재시도로_넘어간다(monkeypatch):
    gh, calls, _ = _gh(monkeypatch, [_Done(1, err=NET), _Done(0, out="[]")])
    assert gh.approved_issues("o/r") == []


def test_댓글은_끊겨도_다시_보내지_않는다(monkeypatch):
    # 반영된 뒤 응답만 끊겼을 수 있다. 다시 보내면 같은 댓글이 둘이 된다
    gh, calls, naps = _gh(monkeypatch, [_Done(1, timed_out=True)])
    with pytest.raises(RuntimeError):
        gh.comment("me/repo", 7, "글")
    assert len(calls) == 1 and naps == []


def test_라벨은_여러_번_붙여도_같으니_다시_부른다(monkeypatch):
    gh, calls, _ = _gh(monkeypatch, [_Done(1, err=NET), _Done(0)])
    gh.set_labels("me/repo", 7, add=["a"], remove=["b"])
    assert len(calls) == 2


def test_EOF_는_낱말일_때만_끊김이다(monkeypatch):
    gh, calls, _ = _gh(monkeypatch, [_Done(1, err="HTTP 422: geofence rule failed")])
    with pytest.raises(RuntimeError):
        gh.me()
    assert len(calls) == 1
    gh, calls, _ = _gh(monkeypatch, [_Done(1, err="Post https://api.github.com: EOF"), _Done(0, out="me\n")])
    assert gh.me() == "me" and len(calls) == 2


# ---------- 동시 실행 ----------

def _tracked(results=None, hold=0.05):
    """동시에 몇 개가 돌았는지 잰다."""
    state = {"now": 0, "peak": 0, "order": [], "ended": []}
    lock = threading.Lock()

    def run(item):
        with lock:
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
            state["order"].append(item["number"])
        time.sleep(hold)
        with lock:
            state["now"] -= 1
            state["ended"].append(item["number"])
        r = (results or {}).get(item["number"], "done")
        if isinstance(r, Exception):
            raise r
        return r
    run.state = state
    return run


def test_동시_수를_넘지_않고_그만큼은_함께_돈다(tmp_path):
    gh = FakeGitHub([issue(i) for i in range(1, 7)])
    run = _tracked()
    report = run_night(gh, "o/r", ME, run, tmp_path, parallel=2)
    assert run.state["peak"] == 2 and len(report["done"]) == 6


def test_한_개씩이면_번호_순서대로_돈다(tmp_path):
    gh = FakeGitHub([issue(3), issue(1), issue(2)])
    run = _tracked()
    run_night(gh, "o/r", ME, run, tmp_path, parallel=1)
    assert run.state["peak"] == 1 and run.state["order"] == [1, 2, 3]


def test_앞_이슈가_끝나야_뒤_이슈를_시작한다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2), issue(3)])
    run = _tracked()
    run_night(gh, "o/r", ME, run, tmp_path, parallel=3, after={3: {2}, 2: {1}})
    assert run.state["order"] == [1, 2, 3] and run.state["peak"] == 1


def test_이미_합친_이슈에_기대면_바로_시작한다(tmp_path):
    gh = FakeGitHub([issue(2)])
    run = _tracked()
    report = run_night(gh, "o/r", ME, run, tmp_path, parallel=2, after={2: {1}}, merged={1})
    assert run.state["order"] == [2] and report["stopped"] == ""


def test_앞_이슈가_실패하면_뒤_이슈를_건너뛰고_무관한_이슈는_계속한다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2), issue(3), issue(4)])
    run = _tracked({1: "gave_up"})
    report = run_night(gh, "o/r", ME, run, tmp_path, parallel=2, after={2: {1}, 3: {2}})
    assert sorted(run.state["order"]) == [1, 4]
    assert {r["number"] for r in report["skipped"]} == {2, 3}
    assert all("앞 이슈" in r["reason"] for r in report["skipped"])
    assert [r["number"] for r in report["done"]] == [4]


def test_건너뛴_이슈는_승인_라벨을_그대로_둔다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    run_night(gh, "o/r", ME, _tracked({1: "gave_up"}), tmp_path, parallel=2, after={2: {1}})
    assert gh.issues[2]["labels"] == [APPROVED]
    assert not [c for c in gh.comments if c[0] == 2]


def test_건너뜀을_사건으로_남긴다(tmp_path):
    seen = []
    gh = FakeGitHub([issue(1), issue(2)])
    run_night(gh, "o/r", ME, _tracked({1: "gave_up"}), tmp_path, parallel=2, after={2: {1}}, on_event=lambda *a: seen.append(a))
    assert any(e[0] == "job_skipped" and e[1] == 2 for e in seen)


def test_한도에_닿으면_새_작업을_시작하지_않고_돌던_작업을_기다린다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2), issue(3)])
    started = []
    release = threading.Event()

    def run(item):
        started.append(item["number"])
        if item["number"] == 1:
            raise LimitReached(2_000)
        release.wait(2)
        return "done"

    def later_release():
        time.sleep(0.2)
        assert 3 not in started     # 한도 뒤에 새로 시작하지 않았다
        release.set()
    threading.Thread(target=later_release).start()
    report = run_night(gh, "o/r", ME, run, tmp_path, parallel=2)
    assert started == [1, 2] and [r["number"] for r in report["done"]] == [2]
    assert report["limit_reset_at"] == 2_000 and report["left"] == [1, 3]
    assert RUNNING in gh.issues[1]["labels"]    # 다음 실행이 이어 간다


def test_한도가_풀리면_멈춘_작업부터_잇는다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2), issue(3)])
    order = []
    tries = {"n": 0}
    waits = []

    def run(item):
        order.append(item["number"])
        if item["number"] == 1 and tries["n"] == 0:
            tries["n"] = 1
            raise LimitReached(2_000)
        return "done"
    report = run_night(gh, "o/r", ME, run, tmp_path, parallel=1, until=9_000, clock=lambda: 1_000, sleep=waits.append)
    assert order == [1, 1, 2, 3] and waits == [1_060] and len(report["done"]) == 3


def test_한도_대기가_until을_넘으면_끝낸다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    waits = []
    report = run_night(gh, "o/r", ME, runner({1: LimitReached(9_000)}), tmp_path, parallel=2, until=5_000, clock=lambda: 1_000, sleep=waits.append)
    assert waits == [] and report["limit_reset_at"] == 9_000


def test_두_번_연속_실패면_새_작업을_멈추고_돌던_작업은_끝낸다(tmp_path):
    gh = FakeGitHub([issue(i) for i in range(1, 6)])
    run = _tracked({1: RuntimeError("로그인 만료"), 2: RuntimeError("로그인 만료")}, hold=0.05)
    report = run_night(gh, "o/r", ME, run, tmp_path, parallel=2)
    assert sorted(run.state["order"]) == [1, 2] or 3 in run.state["order"]
    assert report["stopped"] and len(run.state["ended"]) == len(run.state["order"])
    assert 5 in report["left"]


def test_작업_스레드의_예상밖_예외는_그_작업만_실패다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    report = run_night(gh, "o/r", ME, _tracked({1: KeyError("x")}), tmp_path, parallel=2)
    assert [r["number"] for r in report["failed"]] == [1] and [r["number"] for r in report["done"]] == [2]
    assert BLOCKED in gh.issues[1]["labels"]


def test_통합_브랜치가_어긋나면_새_작업을_시작하지_않는다(tmp_path):
    from agent_host.jobs.integration import IntegrationDiverged
    gh = FakeGitHub([issue(1), issue(2), issue(3)])
    run = _tracked({1: IntegrationDiverged("원격 끝이 다르다")})
    report = run_night(gh, "o/r", ME, run, tmp_path, parallel=1)
    assert "원격 끝이 다르다" in report["stopped"] and run.state["order"] == [1] and report["left"] == [1, 2, 3]


def test_라벨과_running_json은_스케줄러_스레드만_쓴다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2), issue(3)])
    seen = set()
    real = gh.set_labels

    def spy(*a, **k):
        seen.add(threading.current_thread())
        return real(*a, **k)
    gh.set_labels = spy
    run_night(gh, "o/r", ME, _tracked(), tmp_path, parallel=3)
    assert seen == {threading.current_thread()}


def test_순서가_틀리면_아무것도_시작하지_않는다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    run = _tracked()
    report = run_night(gh, "o/r", ME, run, tmp_path, parallel=2, after={1: {2}, 2: {1}})
    assert run.state["order"] == [] and "순환" in report["stopped"]
    assert gh.issues[1]["labels"] == [APPROVED]


@pytest.mark.parametrize("values,want", [
    ([], {}),
    (["36=35"], {36: {35}}),
    (["37=35,36", "36=35"], {37: {35, 36}, 36: {35}}),
    (["37=35", "37=36"], {37: {35, 36}}),
])
def test_parse_after_형식(values, want):
    assert parse_after(values) == want


@pytest.mark.parametrize("bad", ["36", "=35", "36=", "a=1", "36=b", "36=35,", "36=36"])
def test_parse_after_틀린_형식(bad):
    with pytest.raises(ValueError):
        parse_after([bad])


def test_check_order():
    assert check_order({2: {1}}, {1, 2}, set()) is None
    assert check_order({2: {1}}, {2}, {1}) is None
    assert check_order({2: {9}}, {1, 2}, set()) is None     # 맡지 않은 앞 이슈는 그 이슈만 건너뛴다
    assert "순환" in check_order({1: {2}, 2: {3}, 3: {1}}, {1, 2, 3}, set())
    assert check_order({9: {1}}, {1}, set()) is None      # 맡지 않은 이슈의 순서는 쓰이지 않는다


def test_일시_실패는_맡은_기록을_두고_다음_실행이_잇는다(tmp_path):
    from agent_host.jobs.integration import RetryLater
    gh = FakeGitHub([issue(1), issue(2), issue(3)])
    report = run_night(gh, "o/r", ME, _tracked({1: RetryLater("원격이 끊겼다")}), tmp_path, parallel=1, after={2: {1}})
    assert report["left"] == [1] and report["failed"] == [] and RUNNING in gh.issues[1]["labels"]
    assert [r["number"] for r in report["skipped"]] == [2] and [r["number"] for r in report["done"]] == [3]
    assert any(r["number"] == 1 for r in _recover(tmp_path, gh))


def _recover(tmp_path, gh):
    picked = []
    run_night(gh, "o/r", ME, lambda job: picked.append(job) or "done", tmp_path)
    return picked


def test_어긋나면_맡은_기록을_둔다(tmp_path):
    from agent_host.jobs.integration import IntegrationDiverged
    gh = FakeGitHub([issue(1)])
    report = run_night(gh, "o/r", ME, _tracked({1: IntegrationDiverged("다르다")}), tmp_path, parallel=1)
    assert report["left"] == [1] and RUNNING in gh.issues[1]["labels"] and report["failed"] == []


def test_맡지_않은_앞_이슈면_그_이슈만_건너뛰고_나머지는_돈다(tmp_path):
    # 독립 검토: 다음 실행에서 앞 이슈가 승인 목록에 없으면 무관한 이슈까지 하나도 시작하지 않았다
    gh = FakeGitHub([issue(36), issue(40)])
    run = _tracked()
    report = run_night(gh, "o/r", ME, run, tmp_path, parallel=2, after={36: {35}})
    assert run.state["order"] == [40] and [r["number"] for r in report["skipped"]] == [36]
    assert report["stopped"] == "" and "#35" in report["skipped"][0]["reason"]
    assert gh.issues[36]["labels"] == [APPROVED]


def test_맡은_기록은_저장소별이다(tmp_path):
    # 독립 검토: 다른 저장소의 #7 본문이 이 저장소에서 돌았다
    a = FakeGitHub([issue(7, body="A 저장소")])
    run_night(a, "o/a", ME, runner({7: LimitReached(2_000)}), tmp_path)
    b = FakeGitHub([issue(7, body="B 저장소", labels=[RUNNING])])
    picked = []
    run_night(b, "o/b", ME, lambda job: picked.append(job) or "done", tmp_path)
    assert picked == []
    again = []
    run_night(a, "o/a", ME, lambda job: again.append(job) or "done", tmp_path)
    assert "A 저장소" in again[0]["text"]


# ---------- 11/08 방향: 방향 기록에서 고른 이슈 ----------

from agent_host.jobs.direction import body_hash  # noqa: E402
from agent_host.jobs.queue import DIRECTION  # noqa: E402


def chosen_issue(number, body="본문"):
    return {**issue(number, labels=[DIRECTION], body=body), "approver": None}


def chosen(gh, *numbers):
    return [{"number": n, "title": gh.issues[n]["title"], "body_hash": body_hash(gh.issues[n]["body"]), "approved_at": "dir-1"} for n in numbers]


def test_chosen_skips_label_selection(tmp_path):
    gh = FakeGitHub([chosen_issue(1), chosen_issue(2), issue(3)])
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path, chosen=chosen(gh, 1, 2))
    assert [c["number"] for c in run.calls] == [1, 2]
    assert [r["number"] for r in report["done"]] == [1, 2]
    assert (1, (RUNNING,), (DIRECTION,)) in gh.labels
    assert run.calls[0]["approved_at"] == "dir-1"


def test_맡긴_이슈는_시작할_때_승인_라벨을_떼고_진행중을_붙인다(tmp_path):
    gh = FakeGitHub([issue(68), issue(69)])
    run = runner()
    run_night(gh, "o/r", ME, run, tmp_path, chosen=chosen(gh, 68), chosen_label=APPROVED)
    assert [c["number"] for c in run.calls] == [68]
    assert (68, (RUNNING,), (APPROVED,)) in gh.labels


def test_chosen_body_change_skips_only_that_issue(tmp_path):
    gh = FakeGitHub([chosen_issue(1), chosen_issue(2)])
    picks = chosen(gh, 1, 2)
    gh.issues[1]["body"] = "누가 고침"
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path, chosen=picks)
    assert [c["number"] for c in run.calls] == [2]
    assert report["skipped"][0]["number"] == 1 and report["skipped"][0]["reason"] == "본문이 바뀌었다"
    assert not [x for x in gh.labels if x[0] == 1]


def test_stop_request_prevents_new_issue(tmp_path):
    gh = FakeGitHub([chosen_issue(1), chosen_issue(2)])
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path, chosen=chosen(gh, 1, 2), should_stop=lambda: True)
    assert run.calls == [] and sorted(report["left"]) == [1, 2]


def test_chosen_drops_recovered_issue(tmp_path):
    gh = FakeGitHub([chosen_issue(1)])
    picks = chosen(gh, 1)
    gh.issues[1]["labels"] = [RUNNING]
    (tmp_path / "running-o--r.json").write_text(json.dumps({"1": {"number": 1, "title": "이슈 1", "text": "이슈 1\n\n본문", "approved_at": "dir-1"}}), encoding="utf-8")
    run = runner()
    run_night(gh, "o/r", ME, run, tmp_path, chosen=picks)
    assert [c["number"] for c in run.calls] == [1]


def test_chosen_does_not_recover_other_runs_issue(tmp_path):
    gh = FakeGitHub([chosen_issue(1), issue(77, labels=[RUNNING])])
    (tmp_path / "running-o--r.json").write_text(json.dumps({"77": {"number": 77, "title": "이슈 77", "text": "x", "approved_at": "t"}}), encoding="utf-8")
    run = runner()
    run_night(gh, "o/r", ME, run, tmp_path, chosen=chosen(gh, 1))
    assert [c["number"] for c in run.calls] == [1]
    assert "77" in json.loads((tmp_path / "running-o--r.json").read_text(encoding="utf-8"))


def test_stop_during_limit_wait_does_not_restart(tmp_path):
    gh = FakeGitHub([chosen_issue(1)])
    stop = {"now": False}

    def nap(sec):
        stop["now"] = True     # 자는 동안 사람이 멈춤을 눌렀다
    run = runner({1: LimitReached(2_000)})
    report = run_night(gh, "o/r", ME, run, tmp_path, chosen=chosen(gh, 1), until=float("inf"), clock=lambda: 1_000, sleep=nap,
                       should_stop=lambda: stop["now"])
    assert len(run.calls) == 1 and report["left"] == [1]


def test_맡긴_이슈가_승인_라벨을_잃었으면_다른_실행이_맡은_것으로_보고_건너뛴다(tmp_path):
    gh = FakeGitHub([issue(68, labels=[RUNNING]), issue(69)])
    run = runner()
    report = run_night(gh, "o/r", ME, run, tmp_path, chosen=chosen(gh, 68, 69), chosen_label=APPROVED)
    assert [c["number"] for c in run.calls] == [69]
    assert report["skipped"][0]["number"] == 68 and "맡았다" in report["skipped"][0]["reason"]
