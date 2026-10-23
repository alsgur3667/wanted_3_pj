"""작업 보관소 담당: 목록 · 할 일 만들기(승인) · 진행 보고(승인, 통역)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_host.project import Workspace
from agent_host.registry import load_agents
from agent_host.spec import ToolContext, ToolError
from agent_host.store import Store
from agent_host.trackers import Item, TrackerError

REG = load_agents(Path(__file__).resolve().parent.parent / "agents")


def spec(name):
    return REG.find_tool(f"tracker__{name}")[1]


def run(name, ctx, **kw):
    s = spec(name)
    return s.func(ctx, **dict(s.args_model(**kw)))


def preview(name, ctx, **kw):
    s = spec(name)
    return s.preview(ctx, **dict(s.args_model(**kw)))


class FakeTracker:
    def __init__(self, fail=False):
        self.fail, self.made, self.comments = fail, [], []

    def where(self):
        return "GitHub 저장소 o/r"

    def list_items(self, limit=10):
        return [Item("#3", "로그인 버튼", "u3", "열림")]

    def create_item(self, title, body):
        if self.fail:
            raise TrackerError("GitHub: 토큰에 권한이 없다")
        self.made.append((title, body))
        return Item("#9", title, "u9")

    def comment(self, ref, body):
        self.comments.append((ref, body))
        return f"c-{ref}"


class FakeWorkspace(Workspace):
    def __init__(self, store, tracker):
        super().__init__(store)
        self._tracker = tracker

    def tracker(self, project):
        if self._tracker is None:
            raise TrackerError("이 프로젝트는 작업 보관소에 연결되지 않았다")
        return self._tracker


@pytest.fixture
def setup(tmp_path):
    store = Store(tmp_path / "host.db")
    store.ensure_demo()
    project = store.create_project("쇼핑앱", "github", "o/r", "", ["jisoo", "hyunwoo"], "non_dev")

    def ctx(tracker=FakeTracker(), project=project):
        return ToolContext(settings={}, state={}, project=project, author="hyunwoo",
                           services=FakeWorkspace(store, tracker))
    return store, project, ctx


def progress(store, project):
    return store.messages(store.find_channel(project["id"], "진행")["id"])


def test_쓰는_도구는_승인이_필요하다():
    assert not spec("list_tasks").requires_approval
    assert spec("create_task").requires_approval and spec("send_progress_report").requires_approval


def test_프로젝트_밖에서는_쓸_수_없다():
    with pytest.raises(ToolError, match="프로젝트 채널에서만"):
        run("list_tasks", ToolContext(settings={}, state={}))


def test_목록(setup):
    _, _, ctx = setup
    out = run("list_tasks", ctx())
    assert out["table"]["rows"] == [["#3", "로그인 버튼", "열림", "u3"]]
    with pytest.raises(ToolError, match="연결되지 않았다"):
        run("list_tasks", ctx(tracker=None))


def test_할_일_만들기는_미리보기에서_아무것도_쓰지_않는다(setup):
    _, _, ctx = setup
    tracker = FakeTracker()
    out = preview("create_task", ctx(tracker), title="결제 오류", body="재현: 카드 결제")
    assert "GitHub 저장소 o/r" in out["summary"] and tracker.made == []
    made = run("create_task", ctx(tracker), title="결제 오류", body="재현: 카드 결제")
    assert tracker.made == [("결제 오류", "재현: 카드 결제")] and "#9" in made["summary"]


def test_진행_보고는_진행_채널에_쉬운_말로_보관소에는_메모까지(setup):
    store, project, ctx = setup
    tracker = FakeTracker()
    look = preview("send_progress_report", ctx(tracker), plain="로그인 문제를 고쳤어요", detail="PR #12")
    assert look["summary"] == "현우 님의 진행 보고를 팀에 알린다" and progress(store, project) == []
    assert ["보관소", "GitHub 저장소 o/r에 새 항목"] in look["table"]["rows"]

    run("send_progress_report", ctx(tracker), plain="로그인 문제를 고쳤어요", detail="PR #12")
    [message] = progress(store, project)
    assert message["role"] == "assistant" and message["report_by"] == "hyunwoo"
    assert message["content"].startswith("📣 현우 님 진행 보고") and "로그인 문제를 고쳤어요" in message["content"]
    title, body = tracker.made[0]
    assert title.startswith("진행 보고 — 현우") and body.endswith("개발 메모:\nPR #12")


def test_항목을_주면_그_항목에_댓글로(setup):
    _, _, ctx = setup
    tracker = FakeTracker()
    out = run("send_progress_report", ctx(tracker), plain="절반 했어요", ref="#3")
    assert tracker.comments == [("#3", "절반 했어요")] and ["보관소", "c-#3"] in out["table"]["rows"]


def test_보관소가_없거나_실패해도_채널에는_남긴다(setup):
    store, project, ctx = setup
    out = run("send_progress_report", ctx(tracker=None), plain="첫 보고")
    assert ["보관소", "연결 안 됨 — 채널에만 남김"] in out["table"]["rows"]
    out = run("send_progress_report", ctx(tracker=FakeTracker(fail=True)), plain="둘째 보고")
    assert any("남기지 못함" in r[1] for r in out["table"]["rows"])
    assert len(progress(store, project)) == 2
