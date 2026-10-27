"""직군별 진행 답변(10/27 강사 피드백): 상태를 쉬운 말로 바꾸는 일은 모델이 아니라 코드가 한다."""

from __future__ import annotations

import pytest

from agent_host.flow import NODES
from agent_host.trackers import Item
from test_tracker_agent import FakeTracker, progress, run, setup  # noqa: F401  (setup 은 fixture)

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("tracker_agent", Path(__file__).resolve().parent.parent / "agents" / "tracker" / "agent.py")
tracker_agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tracker_agent)
plain_state = tracker_agent.plain_state


@pytest.mark.parametrize("state, plain", [
    ("닫힘", "끝남"),
    ("닫힘 · 버그", "끝남"),
    ("열림", "아직 끝나지 않음"),
    ("열림 · 기능, 보류", "보류(일정 정해지지 않음)"),
    ("PR 병합", "반영됨"),
    ("PR 닫힘", "반영하지 않고 닫힘"),
    ("리뷰 대기", "검토 기다림"),
    ("PR 열림", "검토 기다림"),
    ("작성 중", "작성 중"),
    ("Done", "끝남"), ("완료", "끝남"),
    ("In Progress", "진행 중"), ("진행 중", "진행 중"),
    ("To Do", "아직 시작 전"), ("해야 할 일", "아직 시작 전"),
    ("", "상태 확인 필요"),
    ("Blocked", "Blocked"),          # 모르는 상태는 지어내지 않고 그대로
])
def test_상태를_쉬운_말로(state, plain):
    assert plain_state(state) == plain


class StateTracker(FakeTracker):
    def list_items(self, limit=10):
        return [Item("#2", "쿠폰을 쓰면 배송비까지 할인됨", "u2", "닫힘 · 버그"),
                Item("#8", "쿠폰 여러 장 같이 쓰기", "u8", "열림 · 기능, 보류")]


def test_개발자에게는_번호_원래_상태_쉬운_말을_모두(setup):
    _, _, ctx = setup   # 말한 사람: 현우(개발자)
    out = run("list_tasks", ctx(StateTracker()))
    assert out["table"]["columns"] == ["항목", "제목", "상태", "쉬운 말", "주소"]
    assert [r[3] for r in out["table"]["rows"]] == ["끝남", "보류(일정 정해지지 않음)"]


def test_비개발자에게는_원래_상태_칸을_넘기지_않는다(setup):
    store, project, ctx = setup
    c = ctx(StateTracker())
    c.author = "jisoo"
    out = run("list_tasks", c)
    assert out["table"]["columns"] == ["일", "상태", "번호", "주소"]
    assert out["table"]["rows"][0] == ["쿠폰을 쓰면 배송비까지 할인됨", "끝남", "#2", "u2"]
    assert "닫힘" not in str(out)


def test_진행_보고가_한_곳이라도_실패하면_요약이_먼저_말한다(setup):
    _, _, ctx = setup
    out = run("send_progress_report", ctx(tracker=FakeTracker(fail=True)), plain="둘째 보고")
    assert out["summary"].startswith("일부 남기지 못했다")
    ok = run("send_progress_report", ctx(tracker=FakeTracker()), plain="셋째 보고")
    assert ok["summary"] == "진행 보고를 #진행 채널과 팀원들의 작업 도구에 남겼다"


def test_진행_답변_지시문은_직군별_꼴을_정한다():
    node = NODES["status"]
    assert node.version >= 3
    assert "그대로 옮긴다" in node.prompt and "번호" in node.prompt
    assert "고쳐졌" not in node.prompt   # 금지 낱말을 예로 들면 작은 모델이 오히려 그 말을 쓴다(10/27 시험)
