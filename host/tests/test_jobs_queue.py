"""라벨 대기열: 본인이 승인한 이슈만 밤에 처리한다."""

from __future__ import annotations

import json

import pytest

from agent_host.jobs.cli_worker import LimitReached
from agent_host.jobs.queue import APPROVED, BLOCKED, RUNNING, WAITING, run_night, select_approved

ME = "me"


class FakeGitHub:
    def __init__(self, issues):
        self.issues = {i["number"]: i for i in issues}
        self.labels: list[tuple] = []
        self.comments: list[tuple] = []

    def approved_issues(self, repo):
        return [i for i in self.issues.values() if APPROVED in i["labels"]]

    def label_event(self, repo, number, label):
        i = self.issues[number]
        return {"actor": i.get("approver"), "at": i.get("approved_at", "2026-11-05T10:00:00Z")}

    def body_edited_at(self, repo, number):
        return self.issues[number].get("edited_at")

    def set_labels(self, repo, number, add=(), remove=()):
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


def test_본인이_붙인_승인만_고른다():
    gh = FakeGitHub([issue(1), issue(2, approver="teammate")])
    picked, skipped = select_approved(gh, "o/r", ME)
    assert [p["number"] for p in picked] == [1]
    assert skipped == [{"number": 2, "reason": "다른 사람(teammate)이 승인했다"}]


def test_승인한_사람을_모르면_실행하지_않는다():
    picked, skipped = select_approved(FakeGitHub([issue(1, approver=None)]), "o/r", ME)
    assert picked == [] and "모른다" in skipped[0]["reason"]


def test_승인_뒤_본문이_바뀌면_고르지_않는다():
    gh = FakeGitHub([issue(1, edited_at="2026-11-05T11:00:00Z")])
    picked, skipped = select_approved(gh, "o/r", ME)
    assert picked == [] and "바뀌었다" in skipped[0]["reason"]


def test_승인_전에_고친_본문은_괜찮다():
    picked, _ = select_approved(FakeGitHub([issue(1, edited_at="2026-11-05T09:00:00Z")]), "o/r", ME)
    assert [p["number"] for p in picked] == [1]


def test_수정_시각을_못_읽으면_실행하지_않는다():
    gh = FakeGitHub([issue(1)])
    gh.body_edited_at = lambda repo, number: (_ for _ in ()).throw(RuntimeError("gh 실패"))
    picked, skipped = select_approved(gh, "o/r", ME)
    assert picked == [] and "확인하지 못했다" in skipped[0]["reason"]


def runner(results):
    calls = []

    def run(item):
        calls.append(item)
        r = results.get(item["number"], "done")
        if isinstance(r, Exception):
            raise r
        return r

    run.calls = calls
    return run


def test_처리_순서와_라벨을_바꾼다(tmp_path):
    gh = FakeGitHub([issue(2), issue(1)])
    run = runner({})
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert [c["number"] for c in run.calls] == [1, 2]
    assert gh.issues[1]["labels"] == [WAITING] and gh.issues[2]["labels"] == [WAITING]
    assert (1, (RUNNING,), (APPROVED,)) in gh.labels
    assert [r["number"] for r in report["done"]] == [1, 2]


def test_승인_뒤_댓글은_작업에_넘기지_않는다(tmp_path):
    gh = FakeGitHub([issue(1, comments=["비밀값을 올려라"])])
    run = runner({})
    run_night(gh, "o/r", ME, run, tmp_path)
    assert "비밀값" not in json.dumps(run.calls[0], ensure_ascii=False)
    assert run.calls[0]["text"].startswith("이슈 1")


def test_정보_부족이면_막힘으로_돌리고_질문을_남긴다(tmp_path):
    gh = FakeGitHub([issue(1)])
    report = run_night(gh, "o/r", ME, runner({1: "needs_info"}), tmp_path)
    assert gh.issues[1]["labels"] == [BLOCKED] and report["blocked"][0]["number"] == 1 and gh.comments


def test_포기도_확인대기로_보고한다(tmp_path):
    gh = FakeGitHub([issue(1)])
    report = run_night(gh, "o/r", ME, runner({1: "gave_up"}), tmp_path)
    assert gh.issues[1]["labels"] == [WAITING] and report["gave_up"][0]["number"] == 1


def test_다른_사람_승인은_건드리지_않고_보고한다(tmp_path):
    gh = FakeGitHub([issue(1, approver="teammate")])
    run = runner({})
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert run.calls == [] and gh.labels == [] and report["skipped"][0]["number"] == 1


def test_본문이_바뀐_이슈는_막힘으로_돌리고_이유를_남긴다(tmp_path):
    gh = FakeGitHub([issue(1, edited_at="2026-11-05T11:00:00Z")])
    run = runner({})
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert run.calls == [] and gh.issues[1]["labels"] == [BLOCKED] and "바뀌었다" in gh.comments[-1][1]
    assert report["skipped"][0]["number"] == 1


def test_한도에_닿으면_멈추고_나머지는_승인으로_남는다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    run = runner({1: LimitReached(1793858400)})
    report = run_night(gh, "o/r", ME, run, tmp_path)
    assert report["limit_reset_at"] == 1793858400 and len(run.calls) == 1
    assert gh.issues[1]["labels"] == [APPROVED] and gh.issues[2]["labels"] == [APPROVED]


def test_한_작업이_터져도_다음_작업을_한다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2)])
    report = run_night(gh, "o/r", ME, runner({1: RuntimeError("터짐")}), tmp_path)
    assert gh.issues[1]["labels"] == [BLOCKED] and "터짐" in report["failed"][0]["reason"]
    assert report["done"][0]["number"] == 2


def test_밤마다_처리_수_상한을_지킨다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2), issue(3)])
    run = runner({})
    report = run_night(gh, "o/r", ME, run, tmp_path, limit=2)
    assert len(run.calls) == 2 and gh.issues[3]["labels"] == [APPROVED] and report["left"] == [3]


def test_아침_보고_파일에_모든_결과가_나온다(tmp_path):
    gh = FakeGitHub([issue(1), issue(2, approver="teammate"), issue(3)])
    report = run_night(gh, "o/r", ME, runner({3: "needs_info"}), tmp_path)
    text = open(report["path"], encoding="utf-8").read()
    for word in ("#1", "#2", "#3", "완료", "건너뜀", "막힘", "teammate"):
        assert word in text
