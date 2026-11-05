"""밤샘 작업 흐름: 준비 → 설계 → 인수 시험 작성 → 구현 → 시험 → 리뷰 → QA → 보고 → 확인 대기.

시험 · 리뷰 · QA 가 걸리면 지적을 들고 구현으로 돌아간다. 상한에 닿으면 포기를 보고한다.
단계마다 체크포인트가 남아, 도중에 죽어도 같은 작업 번호로 이어 가면 끝난 단계를 다시 하지 않는다.
모델 · 프로세스는 Steps 뒤에 숨겨 이 파일은 흐름만 안다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from agent_host.jobs.progress import ProgressLog

MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class Check:
    ok: bool
    detail: str = ""


@dataclass(frozen=True)
class Design:
    plan: str
    blocked: str | None = None    # 정보가 모자라 구현할 수 없는 이유


class JobState(TypedDict, total=False):
    issue: str
    plan: str
    attempts: int
    feedback: str
    last_ok: bool
    status: str      # running · done · gave_up · needs_info
    report: str
    decision: str    # approve · fix · discard


class Steps(Protocol):
    def prepare(self, state: JobState) -> None: ...
    def design(self, state: JobState) -> Design: ...
    def write_acceptance(self, state: JobState) -> None: ...
    def implement(self, state: JobState) -> None: ...
    def run_tests(self, state: JobState) -> Check: ...
    def review(self, state: JobState) -> Check: ...
    def run_acceptance(self, state: JobState) -> Check: ...
    def submit(self, state: JobState) -> str: ...


def build_graph(steps: Steps, checkpointer, max_attempts: int = MAX_ATTEMPTS, log: ProgressLog | None = None):
    def record(step: str, state: JobState, **kw: Any) -> None:
        if log:
            log.add(step, state.get("attempts", 0), **kw)

    def prepare(state: JobState) -> dict:
        steps.prepare(state)
        record("prepare", state)
        return {"status": "running", "attempts": 0, "feedback": ""}

    def design(state: JobState) -> dict:
        result = steps.design(state)
        record("design", state, note=result.blocked or "", ok=result.blocked is None)
        if result.blocked:
            return {"plan": result.plan, "status": "needs_info", "feedback": result.blocked}
        return {"plan": result.plan}

    def acceptance(state: JobState) -> dict:
        steps.write_acceptance(state)
        record("acceptance", state)
        return {}

    def implement(state: JobState) -> dict:
        steps.implement(state)
        attempts = state.get("attempts", 0) + 1
        record("implement", {**state, "attempts": attempts}, note=state.get("feedback") or "")
        return {"attempts": attempts}

    def checking(name: str, run):
        def node(state: JobState) -> dict:
            result = run(state)
            record(name, state, ok=result.ok, note=result.detail)
            return {"last_ok": result.ok, "feedback": result.detail}
        return node

    def give_up(state: JobState) -> dict:
        record("give_up", state, ok=False, note=state.get("feedback") or "")
        return {"status": "gave_up"}

    def report(state: JobState) -> dict:
        status = "done" if state.get("status") == "running" else state["status"]
        text = steps.submit({**state, "status": status})
        record("submit", state, note=status)
        return {"status": status, "report": text}

    def wait_for_person(state: JobState) -> dict:
        return {"decision": interrupt({"status": state.get("status"), "report": state.get("report")})}

    def after_design(state: JobState) -> str:
        return "report" if state.get("status") == "needs_info" else "acceptance"

    def after_check(next_step: str):
        def route(state: JobState) -> str:
            if state.get("last_ok"):
                return next_step
            return "implement" if state.get("attempts", 0) < max_attempts else "give_up"
        return route

    g = StateGraph(JobState)
    g.add_node("prepare", prepare)
    g.add_node("design", design)
    g.add_node("acceptance", acceptance)
    g.add_node("implement", implement)
    g.add_node("test", checking("test", steps.run_tests))
    g.add_node("review", checking("review", steps.review))
    g.add_node("qa", checking("qa", steps.run_acceptance))
    g.add_node("give_up", give_up)
    g.add_node("report", report)
    g.add_node("wait_for_person", wait_for_person)
    g.add_edge(START, "prepare")
    g.add_edge("prepare", "design")
    g.add_conditional_edges("design", after_design, ["acceptance", "report"])
    g.add_edge("acceptance", "implement")
    g.add_edge("implement", "test")
    g.add_conditional_edges("test", after_check("review"), ["review", "implement", "give_up"])
    g.add_conditional_edges("review", after_check("qa"), ["qa", "implement", "give_up"])
    g.add_conditional_edges("qa", after_check("report"), ["report", "implement", "give_up"])
    g.add_edge("give_up", "report")
    g.add_edge("report", "wait_for_person")
    g.add_edge("wait_for_person", END)
    return g.compile(checkpointer=checkpointer)


def _config(job_id: str) -> dict:
    return {"configurable": {"thread_id": str(job_id)}}


def run_job(graph, job_id: str, issue: str) -> None:
    graph.invoke({"issue": issue}, _config(job_id))


def resume_job(graph, job_id: str) -> None:
    """도중에 멈춘 작업을 마지막 체크포인트부터 이어 간다."""
    graph.invoke(None, _config(job_id))


def decide(graph, job_id: str, answer: str) -> None:
    graph.invoke(Command(resume=answer), _config(job_id))


def job_status(graph, job_id: str) -> dict:
    state = graph.get_state(_config(job_id))
    waiting = any(task.interrupts for task in state.tasks)
    return {**state.values, "waiting": waiting, "next": list(state.next)}
