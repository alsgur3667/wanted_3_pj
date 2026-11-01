"""회의 정리 결과는 구성원이 고른 도구마다 남긴다 — 개발자는 GitHub 를, 비개발자는 Notion 을 본다(11/01).
GitHub 에 먼저 만들고, Notion 의 회의록 · 할 일에는 짝이 되는 GitHub 이슈 링크를 넣는다."""

from __future__ import annotations

from agent_host.spec import ToolContext
from agent_host.trackers import Item, TrackerError
from test_tracker_agent import DRAFT, DRAFT_TRANSCRIPT, FakeTracker, FakeWorkspace, preview, run, setup  # noqa: F401


class NotionFake(FakeTracker):
    def where(self):
        return "Notion 데이터베이스 2f1c9a8b…"

    def create_item(self, title, body, labels=()):
        if self.fail:
            raise TrackerError("Notion: 토큰이 틀렸거나 만료됐다")
        self.made.append((title, body))
        return Item(f"page-{len(self.made)}", title, f"https://notion.so/p{len(self.made)}")


class Numbered(FakeTracker):
    """GitHub 처럼 만들 때마다 번호가 하나씩 는다."""

    def create_item(self, title, body, labels=()):
        if self.fail:
            raise TrackerError("GitHub: 토큰에 권한이 없다")
        self.made.append((title, body))
        n = 8 + len(self.made)
        return Item(f"#{n}", title, f"https://github.com/o/r/issues/{n}")


def both(setup, github, notion, author="jisoo", turn=True):
    store, project, _ = setup
    jisoo = {"name": "지수", "role": "non_dev", "tracker": "notion", "target": "db"}
    # 말한 사람(지수)이 앞에 있어도 GitHub(개발자)에 먼저 만든다
    services = FakeWorkspace(store, github, others=[(jisoo, notion)])
    services.team_trackers = lambda project: [(jisoo, notion),
                                              ({"name": "현우", "role": "dev", "tracker": "github", "target": "o/r"}, github)]
    return ToolContext(settings={}, state={}, project=project, author=author, services=services,
                       turn={"transcript": DRAFT_TRANSCRIPT, "duration": 30} if turn else None)


def test_정해진_칸_회의록은_GitHub_와_Notion_둘_다에_남는다(setup):
    github, notion = Numbered(), NotionFake()
    ctx = both(setup, github, notion)
    look = preview("draft_minutes", ctx, minutes=DRAFT)
    assert github.made == [] and notion.made == []
    assert "현우의 GitHub 저장소 o/r" in look["summary"] and "지수의 Notion" in look["summary"]

    out = run("draft_minutes", ctx, minutes=DRAFT)
    assert [t for t, _ in github.made] == ["[회의록] 쿠폰 회의", "PR 올리기", "안내 문구 보내기"]
    assert [t for t, _ in notion.made] == ["[회의록] 쿠폰 회의", "PR 올리기", "안내 문구 보내기"]
    assert "회의록 #9" in github.made[1][1]                                   # GitHub 쪽은 지금과 같다
    assert "https://github.com/o/r/issues/9" in notion.made[0][1]             # Notion 회의록에 GitHub 회의록 링크
    assert "https://github.com/o/r/issues/10" in notion.made[1][1]            # 할 일마다 짝 이슈 링크
    assert "https://github.com/o/r/issues/11" in notion.made[2][1]
    assert "현우의 GitHub" in out["summary"] and "지수의 Notion" in out["summary"]


def test_한쪽이_실패해도_다른_쪽은_남기고_실패를_따로_알린다(setup):
    github, notion = Numbered(), NotionFake(fail=True)
    out = run("draft_minutes", both(setup, github, notion), minutes=DRAFT)
    assert len(github.made) == 3 and notion.made == []
    assert "지수의 Notion" in out["summary"] and "남기지 못" in out["summary"]
    assert "남기지 못함" in str(out["table"]["rows"])


def test_GitHub_가_실패해도_Notion_에는_남긴다(setup):
    github, notion = Numbered(fail=True), NotionFake()
    out = run("draft_minutes", both(setup, github, notion), minutes=DRAFT)
    assert [t for t, _ in notion.made][0] == "[회의록] 쿠폰 회의" and len(notion.made) == 3
    assert "현우의 GitHub" in out["summary"] and "남기지 못" in out["summary"]


def test_글_회의록도_두_곳에_남는다(setup):
    github, notion = Numbered(), NotionFake()
    ctx = both(setup, github, notion, turn=False)
    look = preview("save_minutes", ctx, title="10/28 쿠폰 회의", body="결정: 쿠폰은 한 장만 [03:30]")
    assert ["저장 위치", "이슈"] in look["table"]["rows"] and "지수의 Notion" in look["summary"]
    out = run("save_minutes", ctx, title="10/28 쿠폰 회의", body="결정: 쿠폰은 한 장만 [03:30]")
    assert github.made == [("[회의록] 10/28 쿠폰 회의", "결정: 쿠폰은 한 장만 [03:30]")]
    assert notion.made[0][0] == "[회의록] 10/28 쿠폰 회의" and "https://github.com/o/r/issues/9" in notion.made[0][1]
    assert "#9" in out["summary"] and "지수의 Notion" in out["summary"]

