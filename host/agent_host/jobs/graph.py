"""자동화 작업 흐름: 준비 → 설계 → 인수 시험 작성 → 구현 → 시험 → 리뷰 → 화면 대조 → QA → (합치기) → 보고 → 확인 대기.

시험 · 리뷰 · 화면 대조 · QA 가 걸리면 지적을 들고 구현으로 돌아간다. 화면 대조는 이슈에 «## 화면 기준»이 있을 때만 한다(11/08). 상한에 닿으면 포기를 보고한다.
QA 가 걸리면 판정 단계가 시험과 코드 중 어느 쪽이 틀렸는지 본다. 시험이 틀렸으면 시도를 쓰지 않고 시험을 다시 써서 QA 를 다시 돈다.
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
MERGE_RETRIES = 1
LATE_ROUNDS = 2     # 시도를 다 쓴 뒤 처음 걸린 관문에 더 주는 횟수의 합
GATE_NOTE = 800     # 포기 이유에 붙이는 다른 관문 지적 하나의 길이


@dataclass(frozen=True)
class Check:
    ok: bool
    detail: str = ""
    sha: str = ""    # 통과한 커밋
    private: str = ""    # 시험 실패 내용. 시험 코드가 섞여 있어 작업자에게 넘기지 않는다
    failed: tuple[str, ...] = ()    # 실패한 시험 이름
    unsafe: bool = False    # 고쳐서 될 일이 아니다. 합치지 않고 사람에게 보고한다


@dataclass(frozen=True)
class Acceptance:
    code: str | None
    problem: str = ""


@dataclass(frozen=True)
class Arbitration:
    """QA 실패 판정. code 가 있으면 시험이 틀려서 다시 쓴 것이다."""
    code: str | None = None
    feedback: str = ""   # 작업자에게 넘길 말. 비면 지금 지적을 그대로 둔다
    note: str = ""       # 기록과 PR 에 남길 판정


@dataclass(frozen=True)
class Submission:
    report: str
    status: str
    url: str = ""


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
    status: str      # running · done · gave_up · needs_info · submit_failed · unsafe
    report: str
    decision: str    # approve · fix · discard
    acceptance: str  # 인수 시험 코드. 디스크에 두지 않는다
    qa_sha: str      # QA 를 통과한 커밋
    qa_detail: str   # 마지막 QA 실패 내용. 시험 코드가 섞여 있어 작업자에게 넘기지 않는다
    qa_failed: list[str]    # 마지막 QA 에서 실패한 시험 이름. 판정이 시험을 다시 쓸 때 이것만 고치게 한다
    repairs: int     # 인수 시험을 다시 쓴 횟수
    repaired: bool   # 방금 인수 시험을 다시 썼다
    merges: int      # 합치기에 실패한 횟수
    failed_gates: list[str]    # 한 번이라도 실패한 관문(test · review · look · qa)
    late_retry: bool # 방금 실패한 관문이 시도를 다 쓴 뒤 처음 실패했다. 한 번 더 고친다
    late_rounds: int # 시도 상한 뒤에 더 준 횟수
    gate_notes: dict # 관문 이름 → 그 관문의 마지막 실패 지적. 포기 이유에 함께 남긴다
    url: str


class Steps(Protocol):
    def prepare(self, state: JobState) -> None: ...
    def design(self, state: JobState) -> Design: ...
    def write_acceptance(self, state: JobState) -> Acceptance | None: ...
    def implement(self, state: JobState) -> str | None: ...
    def run_tests(self, state: JobState) -> Check: ...
    def review(self, state: JobState) -> Check: ...
    def look(self, state: JobState) -> Check: ...    # 없으면 건너뛴다
    def run_acceptance(self, state: JobState) -> Check: ...
    def integrate(self, state: JobState) -> Check: ...
    def arbitrate(self, state: JobState) -> Arbitration: ...
    def submit(self, state: JobState) -> Submission | str: ...
    def finish(self, state: JobState, answer: str) -> None: ...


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
        result = steps.write_acceptance(state)
        if result is not None and result.code is None:
            record("acceptance", state, ok=False, note=result.problem)
            return {"status": "needs_info", "feedback": result.problem}
        record("acceptance", state, ok=True)
        return {"acceptance": result.code} if result is not None else {}

    def implement(state: JobState) -> dict:
        failure = steps.implement(state)
        attempts = state.get("attempts", 0) + 1
        record("implement", {**state, "attempts": attempts}, note=failure or state.get("feedback") or "", ok=failure is None)
        return {"attempts": attempts, "last_ok": failure is None, "feedback": failure or state.get("feedback") or ""}

    def checking(name: str, run):
        def node(state: JobState) -> dict:
            result = run(state)
            record(name, state, ok=result.ok, note=result.detail)
            out = {"last_ok": result.ok, "feedback": result.detail, "qa_detail": result.private, "qa_failed": list(result.failed),
                   **({"qa_sha": result.sha} if result.sha else {}), "late_retry": False}
            if not result.ok:
                # 11/09 실시험 3 #74: 앞 관문에 시도를 다 쓰고 마지막에 처음 돈 QA 가 실패하자 고칠 기회 없이 포기했다.
                # 처음 걸린 관문은 시도를 다 썼어도 한 번은 고치게 한다(합치기 재시도와 같은 생각)
                seen = list(state.get("failed_gates") or [])
                late = (state.get("attempts", 0) >= max_attempts and name not in seen and state.get("late_rounds", 0) < LATE_ROUNDS)
                out.update(failed_gates=[*seen, name] if name not in seen else seen, late_retry=late,
                           late_rounds=state.get("late_rounds", 0) + (1 if late else 0),
                           gate_notes={**(state.get("gate_notes") or {}), name: (result.detail or "")[:GATE_NOTE]})
            return out
        return node

    def arbitrate(state: JobState) -> dict:
        result = steps.arbitrate(state)
        if result is None or (result.code is None and not result.note):    # 판정할 실패 내용이 없거나 상한에 닿았다
            return {"repaired": False}
        record("arbitrate", state, ok=result.code is not None, note=result.note)
        if result.code is not None:
            return {"acceptance": result.code, "repaired": True, "repairs": state.get("repairs", 0) + 1, "feedback": ""}
        return {"repaired": False, "feedback": result.feedback or state.get("feedback") or ""}

    def integrate(state: JobState) -> dict:
        result = steps.integrate(state)
        record("integrate", state, ok=result.ok, note=result.detail)
        if result.ok:
            return {"last_ok": True, "feedback": ""}
        if result.unsafe:
            return {"last_ok": False, "feedback": result.detail, "status": "unsafe"}
        return {"last_ok": False, "feedback": result.detail, "merges": state.get("merges", 0) + 1}

    def give_up(state: JobState) -> dict:
        # 11/09 실시험 3 #98: 화면 대조는 «넓혀라», 인수 시험은 «좁혀라»로 반대를 요구했는데 포기 이유에는 마지막 QA 실패만 남았다.
        # 총괄이 이슈 글의 모순을 보도록 다른 관문의 마지막 지적도 남긴다
        last = state.get("feedback") or ""
        others = [note for note in (state.get("gate_notes") or {}).values() if note and note[:200] not in last]
        feedback = last + ("\n\n다른 관문의 마지막 지적:\n" + "\n".join(f"- {n}" for n in others) if others else "")
        record("give_up", state, ok=False, note=feedback)
        return {"status": "gave_up", "feedback": feedback}

    def report(state: JobState) -> dict:
        status = "done" if state.get("status") == "running" else state["status"]
        result = steps.submit({**state, "status": status})
        if isinstance(result, str):
            result = Submission(result, status)
        record("submit", state, note=result.status)
        return {"status": result.status, "report": result.report, "url": result.url}

    def wait_for_person(state: JobState) -> dict:
        answer = interrupt({"status": state.get("status"), "report": state.get("report")})
        steps.finish(state, answer)
        record("decision", state, note=str(answer))
        return {"decision": answer}

    def after_design(state: JobState) -> str:
        return "report" if state.get("status") == "needs_info" else "acceptance"

    def after_acceptance(state: JobState) -> str:
        return "report" if state.get("status") == "needs_info" else "implement"

    def after_implement(state: JobState) -> str:
        if state.get("last_ok"):
            return "test"
        return "implement" if state.get("attempts", 0) < max_attempts else "give_up"

    def retry(state: JobState) -> str:
        return "implement" if state.get("attempts", 0) < max_attempts or state.get("late_retry") else "give_up"

    def after_arbitrate(state: JobState) -> str:
        if state.get("repaired"):
            return "qa"
        return retry(state)

    def after_check(next_step: str):
        def route(state: JobState) -> str:
            if state.get("last_ok"):
                return next_step
            return retry(state)
        return route

    def after_qa(state: JobState) -> str:
        if not state.get("last_ok"):
            return "arbitrate"
        return "integrate" if getattr(steps, "integrating", False) else "report"

    def after_integrate(state: JobState) -> str:
        if state.get("last_ok") or state.get("status") == "unsafe":
            return "report"
        # 인수 시험까지 통과한 작업을 충돌 하나로 버리지 않도록 시도를 다 썼어도 한 번은 고치게 한다
        return "implement" if state.get("merges", 0) <= MERGE_RETRIES else "give_up"

    g = StateGraph(JobState)
    g.add_node("prepare", prepare)
    g.add_node("design", design)
    g.add_node("acceptance", acceptance)
    g.add_node("implement", implement)
    g.add_node("test", checking("test", steps.run_tests))
    g.add_node("review", checking("review", steps.review))
    g.add_node("look", checking("look", getattr(steps, "look", None) or (lambda state: Check(True))))
    g.add_node("qa", checking("qa", steps.run_acceptance))
    g.add_node("arbitrate", arbitrate)
    g.add_node("integrate", integrate)
    g.add_node("give_up", give_up)
    g.add_node("report", report)
    g.add_node("wait_for_person", wait_for_person)
    g.add_edge(START, "prepare")
    g.add_edge("prepare", "design")
    g.add_conditional_edges("design", after_design, ["acceptance", "report"])
    g.add_conditional_edges("acceptance", after_acceptance, ["implement", "report"])
    g.add_conditional_edges("implement", after_implement, ["test", "implement", "give_up"])
    g.add_conditional_edges("test", after_check("review"), ["review", "implement", "give_up"])
    g.add_conditional_edges("review", after_check("look"), ["look", "implement", "give_up"])
    g.add_conditional_edges("look", after_check("qa"), ["qa", "implement", "give_up"])
    g.add_conditional_edges("qa", after_qa, ["report", "integrate", "arbitrate"])
    g.add_conditional_edges("integrate", after_integrate, ["report", "implement", "give_up"])
    g.add_conditional_edges("arbitrate", after_arbitrate, ["qa", "implement", "give_up"])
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
