"""밤샘 작업 그래프: 단계 · 되돌림 · 재개 · 확인 대기. 모델 없이 가짜 단계로 시험한다."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver

from agent_host.jobs.graph import Arbitration, Check, Design, build_graph, decide, job_status, resume_job, run_job
from agent_host.jobs.progress import ProgressLog


class Steps:
    """대본대로 답하는 단계. 부른 순서를 기록한다."""

    def __init__(self, tests=(True,), reviews=(True,), qas=(True,), blocked=None, crash_at=None):
        self.tests, self.reviews, self.qas = list(tests), list(reviews), list(qas)
        self.blocked, self.crash_at = blocked, crash_at
        self.calls: list[str] = []
        self.feedback: list[str] = []
        self.plans: list[str] = []
        self.reported: list[str] = []

    def _hit(self, name):
        if self.crash_at == name:
            self.crash_at = None
            raise RuntimeError("재부팅 흉내")
        self.calls.append(name)

    def _next(self, values):
        return values.pop(0) if len(values) > 1 else values[0]

    def prepare(self, state):
        self._hit("prepare")

    def design(self, state):
        self._hit("design")
        return Design("계획 본문", self.blocked)

    def write_acceptance(self, state):
        self._hit("acceptance")

    def arbitrate(self, state):
        self._hit("arbitrate")
        return Arbitration()

    def implement(self, state):
        self._hit("implement")
        self.feedback.append(state.get("feedback") or "")
        self.plans.append(state.get("plan") or "")

    def run_tests(self, state):
        self._hit("test")
        ok = self._next(self.tests)
        return Check(ok, "" if ok else "test_a 실패")

    def review(self, state):
        self._hit("review")
        ok = self._next(self.reviews)
        return Check(ok, "" if ok else "시험을 지웠다")

    def run_acceptance(self, state):
        self._hit("qa")
        ok = self._next(self.qas)
        return Check(ok, "" if ok else "QA 실패: test_limit")

    def finish(self, state, answer):
        self.finished = answer

    def submit(self, state):
        self._hit("submit")
        self.reported.append(state["status"])
        return f"보고:{state['status']}"


@pytest.fixture
def make(tmp_path):
    conn = sqlite3.connect(tmp_path / "ck.db", check_same_thread=False)
    yield lambda steps, **kw: build_graph(steps, SqliteSaver(conn), **kw)
    conn.close()


def test_모두_통과하면_차례로_돌고_확인을_기다린다(make):
    s = Steps()
    g = make(s)
    run_job(g, "1", "이슈")
    assert s.calls == ["prepare", "design", "acceptance", "implement", "test", "review", "qa", "submit"]
    st = job_status(g, "1")
    assert st["waiting"] is True and st["status"] == "done" and st["report"] == "보고:done"


def test_확인하기_전에는_끝나지_않고_답하면_끝난다(make):
    g = make(Steps())
    run_job(g, "1", "이슈")
    assert job_status(g, "1")["waiting"] is True
    decide(g, "1", "approve")
    st = job_status(g, "1")
    assert st["waiting"] is False and st["decision"] == "approve"


def test_시험이_실패하면_지적을_들고_구현으로_돌아간다(make):
    s = Steps(tests=(False, True))
    run_job(make(s), "1", "이슈")
    assert s.calls.count("implement") == 2 and s.feedback == ["", "test_a 실패"]
    assert s.reported == ["done"]


def test_리뷰가_걸리면_지적을_넘긴다(make):
    s = Steps(reviews=(False, True))
    run_job(make(s), "1", "이슈")
    assert s.feedback == ["", "시험을 지웠다"] and s.calls.count("test") == 2


def test_QA가_걸리면_구현으로_돌아가고_다시_시험부터_한다(make):
    s = Steps(qas=(False, True))
    run_job(make(s), "1", "이슈")
    assert s.feedback == ["", "QA 실패: test_limit"]
    assert s.calls[-5:] == ["implement", "test", "review", "qa", "submit"]


def test_통과하면_앞의_지적을_지운다(make):
    s = Steps(tests=(False, True), qas=(False, True))
    run_job(make(s), "1", "이슈")
    assert s.feedback == ["", "test_a 실패", "QA 실패: test_limit"]


def test_상한에_닿으면_포기를_보고하고_이유를_남긴다(make):
    s = Steps(tests=(False,))
    g = make(s, max_attempts=3)
    run_job(g, "1", "이슈")
    assert s.calls.count("implement") == 3 and s.reported == ["gave_up"]
    st = job_status(g, "1")
    assert st["status"] == "gave_up" and st["feedback"] == "test_a 실패" and st["waiting"] is True


def test_설계자가_막히면_구현하지_않고_보고한다(make):
    s = Steps(blocked="어느 화면인지 모르겠다")
    g = make(s)
    run_job(g, "1", "이슈")
    assert "implement" not in s.calls and "acceptance" not in s.calls and s.reported == ["needs_info"]
    assert job_status(g, "1")["feedback"] == "어느 화면인지 모르겠다"


def test_계획을_작업자에게_넘긴다(make):
    s = Steps()
    run_job(make(s), "1", "이슈")
    assert s.plans == ["계획 본문"]


@pytest.mark.parametrize("where,before", [("review", "implement"), ("implement", "design"), ("qa", "review")])
def test_죽었다_켜도_끝난_단계를_다시_하지_않는다(make, where, before):
    s = Steps(crash_at=where)
    g = make(s)
    with pytest.raises(RuntimeError):
        run_job(g, "1", "이슈")
    done = list(s.calls)
    assert before in done and where not in done
    again = make(s)                       # 프로세스가 다시 뜬 것처럼 그래프를 새로 만든다
    resume_job(again, "1")
    assert s.calls == done + s.calls[len(done):] and s.calls.count(before) == 1
    assert s.calls[-1] == "submit" and job_status(again, "1")["waiting"] is True


def test_작업끼리_섞이지_않는다(make):
    s = Steps()
    g = make(s)
    run_job(g, "1", "하나")
    run_job(g, "2", "둘")
    assert job_status(g, "1")["issue"] == "하나" and job_status(g, "2")["issue"] == "둘"


def test_진행_기록에_단계마다_한_줄이_남는다(tmp_path):
    log = ProgressLog(tmp_path / "jobs" / "7")
    log.add("implement", 1, note="첫 시도", turns=5, sec=3.5)
    log.add("test", 1, ok=False)
    rows = [json.loads(line) for line in Path(log.path).read_text(encoding="utf-8").splitlines()]
    assert rows[0]["step"] == "implement" and rows[0]["attempt"] == 1 and rows[0]["turns"] == 5 and "at" in rows[0]
    assert rows[1]["ok"] is False


def test_그래프가_진행_기록을_남긴다(make, tmp_path):
    log = ProgressLog(tmp_path / "job")
    s = Steps(tests=(False, True))
    run_job(make(s, log=log), "1", "이슈")
    rows = [json.loads(line) for line in Path(log.path).read_text(encoding="utf-8").splitlines()]
    assert [r["step"] for r in rows][:5] == ["prepare", "design", "acceptance", "implement", "test"]
    tests = [r for r in rows if r["step"] == "test"]
    assert tests[0]["ok"] is False and tests[0]["attempt"] == 1 and tests[1]["attempt"] == 2 and tests[1]["ok"] is True


class MergingSteps(Steps):
    """합치기 결과를 대본대로 돌려준다."""
    integrating = True

    def __init__(self, merges=(True,), **kw):
        super().__init__(**kw)
        self.merges = list(merges)

    def integrate(self, state):
        self._hit("integrate")
        ok = self._next(self.merges)
        return Check(ok, "" if ok else "합치기 실패: 충돌")


def _merging(tmp_path, steps):
    return build_graph(steps, SqliteSaver(sqlite3.connect(tmp_path / "m.db", check_same_thread=False)), log=ProgressLog(tmp_path / "j"))


def test_QA를_통과하면_합치고_보고한다(tmp_path):
    steps = MergingSteps()
    g = _merging(tmp_path, steps)
    run_job(g, "1", "이슈")
    assert steps.calls[-3:] == ["qa", "integrate", "submit"]
    assert job_status(g, "1")["status"] == "done"


def test_통합이_없으면_합치기를_거치지_않는다(tmp_path):
    steps = Steps()
    g = _merging(tmp_path, steps)
    run_job(g, "1", "이슈")
    assert "integrate" not in steps.calls and job_status(g, "1")["status"] == "done"


def test_합치기_실패는_한_번만_구현으로_돌아간다(tmp_path):
    steps = MergingSteps(merges=(False, True))
    g = _merging(tmp_path, steps)
    run_job(g, "1", "이슈")
    st = job_status(g, "1")
    assert st["status"] == "done" and st["attempts"] == 2 and steps.calls.count("integrate") == 2
    assert steps.feedback[-1] == "합치기 실패: 충돌"


def test_다시_실패하면_포기한다(tmp_path):
    steps = MergingSteps(merges=(False,))
    g = _merging(tmp_path, steps)
    run_job(g, "1", "이슈")
    st = job_status(g, "1")
    assert st["status"] == "gave_up" and steps.calls.count("integrate") == 2 and steps.calls.count("implement") == 2


def test_시도를_다_썼어도_합치기_재시도는_한_번_한다(tmp_path):
    steps = MergingSteps(merges=(False, True), tests=(False, False, True))
    g = _merging(tmp_path, steps)
    run_job(g, "1", "이슈")
    st = job_status(g, "1")
    assert st["status"] == "done" and st["attempts"] == 4


def test_합치기_뒤에_끊겨도_다시_합치지_않는다(tmp_path):
    steps = MergingSteps(crash_at="submit")
    g = _merging(tmp_path, steps)
    with pytest.raises(RuntimeError):
        run_job(g, "1", "이슈")
    resume_job(g, "1")
    assert steps.calls.count("integrate") == 1 and job_status(g, "1")["status"] == "done"


def test_합치기_전_안전_문제면_고치러_가지_않고_보고한다(tmp_path):
    class Unsafe(MergingSteps):
        def integrate(self, state):
            self._hit("integrate")
            return Check(False, "안전 문제: 허락되지 않은 브랜치", unsafe=True)
    steps = Unsafe()
    g = _merging(tmp_path, steps)
    run_job(g, "1", "이슈")
    assert job_status(g, "1")["status"] == "unsafe" and steps.calls.count("implement") == 1


class LookingSteps(Steps):
    """화면 대조 단계가 있는 실행기(11/08 실시험 3)."""

    def __init__(self, looks=(True,), **kw):
        super().__init__(**kw)
        self.looks = list(looks)

    def look(self, state):
        self._hit("look")
        ok = self._next(self.looks)
        return Check(ok, "" if ok else "화면 대조 지적: 바닥이 평면이다")


def test_화면_대조는_리뷰_뒤_인수_시험_앞에_돈다(make):
    s = LookingSteps()
    run_job(make(s), "1", "이슈")
    assert s.calls == ["prepare", "design", "acceptance", "implement", "test", "review", "look", "qa", "submit"]


def test_화면이_다르면_지적을_들고_구현으로_돌아간다(make):
    s = LookingSteps(looks=(False, True))
    run_job(make(s), "1", "이슈")
    assert s.calls.count("implement") == 2 and s.feedback[1] == "화면 대조 지적: 바닥이 평면이다"
    assert s.reported == ["done"]


def test_마지막_시도에서_인수_시험이_처음_걸리면_한_번_더_고친다(make):
    """11/09 실시험 3 #74: 시도 1 · 2 를 화면 대조 지적에 쓰고, 시도 3 에서 처음 돈 QA 가 실패하자 고칠 기회 없이 포기했다.
    뒤 이슈 5개가 모두 건너뛰어졌다."""
    s = LookingSteps(looks=(False, False, True), qas=(False, True))
    run_job(make(s), "1", "이슈")
    assert s.calls.count("implement") == 4 and s.reported == ["done"]
    assert s.feedback[3] == "QA 실패: test_limit"


def test_늦은_재시도는_관문마다_한_번뿐이다(make):
    s = LookingSteps(looks=(False, False, True), qas=(False,))
    run_job(make(s), "1", "이슈")
    assert s.calls.count("implement") == 4 and s.calls.count("qa") == 2 and s.reported == ["gave_up"]


def test_앞에서_걸린_적_있는_관문은_마지막_시도에_다시_걸리면_포기한다(make):
    s = LookingSteps(looks=(False, True, False), qas=(False, True))
    run_job(make(s), "1", "이슈")
    assert s.calls.count("implement") == 3 and s.reported == ["gave_up"]


def test_화면이_끝까지_다르면_포기한다(make):
    s = LookingSteps(looks=(False,))
    run_job(make(s), "1", "이슈")
    assert s.calls.count("look") == 3 and s.reported == ["gave_up"]


def test_포기하면_다른_관문의_마지막_지적도_이유에_남긴다(make):
    """11/09 실시험 3 #98: 화면 대조는 «카드가 화이트보드를 덮게 넓혀라», 인수 시험은 «오른쪽 338px 를 비워라»로 반대를 요구했다.
    포기 이유에는 마지막 QA 실패만 남아 총괄이 이슈 글의 모순을 볼 수 없었다."""
    s = LookingSteps(looks=(True, False, True), qas=(False,))
    g = make(s)
    run_job(g, "1", "이슈")
    st = job_status(g, "1")
    assert st["status"] == "gave_up"
    assert st["feedback"].startswith("QA 실패: test_limit") and "화면 대조 지적: 바닥이 평면이다" in st["feedback"]


def test_한_관문만_걸려_포기하면_이유는_그_지적뿐이다(make):
    s = LookingSteps(looks=(False,))
    g = make(s)
    run_job(g, "1", "이슈")
    assert job_status(g, "1")["feedback"] == "화면 대조 지적: 바닥이 평면이다"
