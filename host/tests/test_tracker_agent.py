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

    def create_item(self, title, body, labels=()):
        if self.fail:
            raise TrackerError("GitHub: 토큰에 권한이 없다")
        self.made.append((title, body))
        self.labels = tuple(labels)
        return Item("#9", title, "u9")

    def comment(self, ref, body):
        self.comments.append((ref, body))
        return f"c-{ref}"

    def similar_items(self, text, limit=3):
        return []


class FakeWorkspace(Workspace):
    """현우(말한 사람)와 지수가 같은 가짜 도구를 쓰는 것처럼, 서연은 토큰이 없는 것처럼 꾸민다."""

    def __init__(self, store, tracker, others=()):
        super().__init__(store)
        self._tracker, self.others = tracker, list(others)

    def tracker(self, project, account_id):
        if self._tracker is None:
            raise TrackerError("현우의 작업 도구: 이 프로젝트는 작업 보관소에 연결되지 않았다")
        return self._tracker

    def connection(self, project, account_id):
        return {"tracker": "github", "target": "o/r"} if self._tracker else {"tracker": "none", "target": ""}

    def team_trackers(self, project):
        mine = [({"name": "현우", "tracker": "github", "target": "o/r"}, self._tracker)] if self._tracker else []
        return mine + self.others


@pytest.fixture
def setup(tmp_path):
    store = Store(tmp_path / "host.db")
    store.ensure_demo()
    project = store.create_project("쇼핑앱", "", ["jisoo", "hyunwoo"], "non_dev")

    def ctx(tracker=FakeTracker(), project=project, others=(), author="hyunwoo"):
        return ToolContext(settings={}, state={}, project=project, author=author,
                           services=FakeWorkspace(store, tracker, others))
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
    assert out["table"]["rows"] == [["#3", "로그인 버튼", "열림", "아직 끝나지 않음", "u3"]]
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
    assert ["현우의 GitHub 저장소 o/r", "새 항목"] in look["table"]["rows"]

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
    assert tracker.comments == [("#3", "절반 했어요")] and ["현우의 GitHub 저장소 o/r", "c-#3"] in out["table"]["rows"]


def test_진행_보고_항목_번호만_적으면_샵을_붙여_댓글로(setup):
    _, _, ctx = setup
    tracker = FakeTracker()
    run("send_progress_report", ctx(tracker), plain="절반 했어요", ref="12")
    assert tracker.comments == [("#12", "절반 했어요")]


@pytest.mark.parametrize("ref", ["GitHub demo/shopping-app", "demo/shopping-app", "https://github.com/o/r/issues/3", "쇼핑앱"])
def test_진행_보고_ref_가_항목_번호가_아니면_새_항목으로(setup, ref):
    """10/27 지시문 녹화: 모델이 ref 에 저장소 이름(«GitHub demo/shopping-app»)을 넣어 댓글이 실패하고 GitHub 에 남지 않았다."""
    _, _, ctx = setup
    tracker = FakeTracker()
    look = preview("send_progress_report", ctx(tracker), plain="절반 했어요", ref=ref)
    assert ["현우의 GitHub 저장소 o/r", "새 항목"] in look["table"]["rows"]
    run("send_progress_report", ctx(tracker), plain="절반 했어요", ref=ref)
    assert tracker.comments == [] and len(tracker.made) == 1


@pytest.mark.parametrize("ref", ["#3", "SHOP-3", "1729.000100", "1f3a5c7e9b2d4f6a8c0e1a3b5d7f9a1c"])
def test_진행_보고_ref_는_도구마다의_항목_모양을_받는다(setup, ref):
    _, _, ctx = setup
    tracker = FakeTracker()
    run("send_progress_report", ctx(tracker), plain="절반 했어요", ref=ref)
    assert tracker.comments == [(ref, "절반 했어요")]


def test_진행_보고_ref_설명은_저장소_이름을_넣지_말라고_한다():
    doc = spec("send_progress_report").description
    assert "저장소 이름" in doc and "비운다" in doc


def test_보관소가_없거나_실패해도_채널에는_남긴다(setup):
    store, project, ctx = setup
    out = run("send_progress_report", ctx(tracker=None), plain="첫 보고")
    assert ["작업 도구", "고른 사람이 없다 — 채널에만 남김"] in out["table"]["rows"]
    out = run("send_progress_report", ctx(tracker=FakeTracker(fail=True)), plain="둘째 보고")
    assert any("남기지 못함" in r[1] for r in out["table"]["rows"])
    assert len(progress(store, project)) == 2


def test_진행_보고는_팀원들이_고른_다른_도구에도_새_항목으로(setup):
    _, _, ctx = setup
    mine, notion = FakeTracker(), FakeTracker()
    notion.where = lambda: "Notion 데이터베이스 db…"
    others = [({"name": "지수", "tracker": "notion", "target": "db"}, notion),
              ({"name": "서연", "tracker": "slack", "target": "C1"}, TrackerError("Slack 토큰이 없다"))]
    look = preview("send_progress_report", ctx(mine, others=others), plain="다 됐어요", ref="#3")
    assert look["table"]["rows"][1:] == [["현우의 GitHub 저장소 o/r", "#3 댓글"], ["지수의 Notion 데이터베이스 db…", "새 항목"],
                                         ["서연의 도구", "남기지 않음 — Slack 토큰이 없다"]]
    run("send_progress_report", ctx(mine, others=others), plain="다 됐어요", ref="#3")
    assert mine.comments == [("#3", "다 됐어요")] and len(notion.made) == 1 and mine.made == []


class SearchTracker(FakeTracker):
    def search_items(self, query, limit=10):
        self.query = query
        return [Item("#2", "쿠폰을 쓰면 배송비까지 할인됨", "u2", "닫힘")]


def test_비슷한_항목_찾기는_승인_없이_닫힌_것까지(setup):
    _, _, ctx = setup
    assert not spec("search_tasks").requires_approval
    tracker = SearchTracker()
    out = run("search_tasks", ctx(tracker=tracker), query="쿠폰")
    assert tracker.query == "쿠폰"
    assert out["table"]["rows"] == [["#2", "쿠폰을 쓰면 배송비까지 할인됨", "닫힘", "끝남", "", "u2"]]
    assert "«쿠폰»" in out["summary"]


def test_찾기가_안_되는_도구는_이유를(setup):
    _, _, ctx = setup

    class NoSearch(FakeTracker):
        def search_items(self, query, limit=10):
            raise TrackerError("Jira: 찾기는 아직 GitHub만 된다")

    with pytest.raises(ToolError, match="아직 GitHub만"):
        run("search_tasks", ctx(tracker=NoSearch()), query="쿠폰")


def test_할_일_만들기_전에_비슷한_것을_찾으라고_적혀_있다():
    assert "search_tasks" in spec("create_task").description


def test_할_일_미리보기에_비슷한_항목을_같이_보여_준다(setup):
    _, _, ctx = setup

    class Similar(FakeTracker):
        def similar_items(self, text, limit=3):
            self.text = text
            return [Item("#2", "쿠폰을 쓰면 배송비까지 할인됨", "u2", "닫힘")]

    tracker = Similar()
    out = preview("create_task", ctx(tracker), title="쿠폰 적용 시 금액 오류", body="5,000원 쿠폰인데 10,000원이 빠짐")
    assert tracker.text == "쿠폰 적용 시 금액 오류"
    assert ["비슷한 항목", "#2 쿠폰을 쓰면 배송비까지 할인됨 (닫힘) u2"] in out["table"]["rows"]
    assert "비슷한 항목 1개" in out["summary"] and tracker.made == []


def test_비슷한_항목을_못_찾아도_미리보기는_보인다(setup):
    _, _, ctx = setup

    class Broken(FakeTracker):
        def similar_items(self, text, limit=3):
            raise TrackerError("Jira: 찾기는 아직 GitHub만 된다")

    rows = preview("create_task", ctx(Broken()), title="a", body="b")["table"]["rows"]
    assert rows[-1] == ["비슷한 항목", "찾지 못함 — Jira: 찾기는 아직 GitHub만 된다"]
    rows = preview("create_task", ctx(FakeTracker()), title="a", body="b")["table"]["rows"]
    assert rows[-1] == ["비슷한 항목", "없음"]


class PullTracker(FakeTracker):
    def list_pulls(self, limit=10):
        return [Item("#10", "주문 내역 정렬 옵션", "p10", "리뷰 대기")]


def test_열린_PR_보기는_승인_없이_리뷰_대기를_보인다(setup):
    _, _, ctx = setup
    assert not spec("list_pulls").requires_approval
    out = run("list_pulls", ctx(tracker=PullTracker()))
    assert out["table"]["rows"] == [["#10", "주문 내역 정렬 옵션", "리뷰 대기", "검토 기다림", "p10"]] and "PR" in out["summary"]


# ---------- 회의록 저장(회의 서기) ----------

def test_save_minutes_needs_approval():
    assert spec("save_minutes").requires_approval


def test_save_minutes_creates_issue_with_prefix_and_label(setup):
    _, _, ctx = setup
    tracker = FakeTracker()
    out = run("save_minutes", ctx(tracker), title="10/28 쿠폰 회의", body="결정: 쿠폰은 한 장만 [03:30]")
    assert tracker.made == [("[회의록] 10/28 쿠폰 회의", "결정: 쿠폰은 한 장만 [03:30]")]
    assert tracker.labels == ("회의록",)
    assert "#9" in out["summary"]


def test_save_minutes_rejects_unknown_where(setup):
    _, _, ctx = setup
    with pytest.raises(ToolError, match=r"회의록은 지금 이슈\(issue\)로만 남긴다"):
        run("save_minutes", ctx(), title="a", body="b", where="pr")


def test_save_minutes_preview_shows_where(setup):
    _, _, ctx = setup
    tracker = FakeTracker()
    rows = preview("save_minutes", ctx(tracker), title="10/28 쿠폰 회의", body="결정: …")["table"]["rows"]
    assert ["저장 위치", "이슈"] in rows
    assert tracker.made == []


def test_save_minutes_does_not_double_prefix(setup):
    _, _, ctx = setup
    tracker = FakeTracker()
    run("save_minutes", ctx(tracker), title="[회의록] 10/27 쿠폰 회의", body="결정: …")
    assert tracker.made[0][0] == "[회의록] 10/27 쿠폰 회의"


# ---------- 회의록 결정 · 보류 중복 빼기(10/27 #36 · #40) ----------

def test_dedupe_removes_held_item_from_decisions():
    from agents.tracker.agent import dedupe_minutes

    body = ("## 결정\n- 결제하기 버튼은 화면 하단에 고정한다. [00:00]\n"
            "- 다크모드는 이번 범위에서 제외하고 나중에 따로 논의한다. [01:22]\n\n"
            "## 보류\n- 다크모드는 나중에 따로 논의한다. [01:22]\n")
    out = dedupe_minutes(body)
    assert "결제하기 버튼" in out and out.count("다크모드") == 1
    assert out.index("다크모드") > out.index("## 보류")


def test_dedupe_plain_headers_and_empty_decisions():
    from agents.tracker.agent import dedupe_minutes

    body = ("결정\n- 쿠폰 여러 장 화면(8번 이슈)은 보류된 상태이므로 작업에서 제외한다. [00:25]\n\n"
            "보류\n- 쿠폰 여러 장 화면(8번 이슈)은 보류한다. [00:25]\n")
    out = dedupe_minutes(body)
    assert out.count("8번 이슈") == 1
    assert "결정\n- 없음" in out


def test_dedupe_keeps_different_items():
    from agents.tracker.agent import dedupe_minutes

    body = ("## 결정\n- 쿠폰은 한 장만 적용한다. 두 번째 쿠폰을 고르면 앞에 선택한 쿠폰이 빠진다. [00:28]\n"
            "- 금요일 정기 배포에 포함한다. [00:28]\n\n## 보류\n- 쿠폰 여러 장 사용 가능 여부는 다음 달에 다시 논의한다. [00:28]\n")
    assert dedupe_minutes(body) == body


def test_save_minutes_saves_deduped_body(setup):
    _, _, ctx = setup
    tracker = FakeTracker()
    run("save_minutes", ctx(tracker), title="리뷰", body="## 결정\n- 다크모드는 나중에 논의한다.\n\n## 보류\n- 다크모드는 나중에 논의한다.\n")
    assert tracker.made[0][1].count("다크모드") == 1


# ---------- 정해진 칸 회의록(draft_minutes, 구조화 설계) ----------

DRAFT_TRANSCRIPT = ("[00:00] 화자 1: 쿠폰은 한 장만 쓰는 걸로 정할게요.\n"
                    "[00:10] 화자 2: 내일 오전까지 PR 올리겠습니다.\n[00:20] 화자 1: 저는 고객센터에 안내 문구를 보낼게요.")
DRAFT = {"title": "쿠폰 회의", "background": ["문의 3건"],
         "speakers": [{"speaker": 1, "role": "기획", "how": "role", "evidence": "안내 문구"},
                      {"speaker": 2, "role": "개발", "how": "role", "evidence": "PR"}],
         "items": [{"kind": "결정", "text": "쿠폰은 한 장만", "speaker": 1, "quote": "쿠폰은 한 장만 쓰는 걸로", "time": "00:00"},
                   {"kind": "할 일", "text": "PR 올리기", "speaker": 2, "due": "내일 오전", "quote": "PR 올리겠습니다",
                    "time": "00:10"},
                   {"kind": "할 일", "text": "안내 문구 보내기", "speaker": 1, "quote": "안내 문구를 보낼게요", "time": "00:20"}]}


def draft_ctx(setup, tracker, turn=None):
    store, project, _ = setup
    return ToolContext(settings={}, state={}, project=project, author="hyunwoo",
                       services=FakeWorkspace(store, tracker), turn={"transcript": DRAFT_TRANSCRIPT, "duration": 30}
                       if turn is None else turn)


def test_draft_minutes_one_card_creates_minutes_then_tasks_with_number(setup):
    assert spec("draft_minutes").requires_approval
    tracker = FakeTracker()
    ctx = draft_ctx(setup, tracker)
    rows = preview("draft_minutes", ctx, minutes=DRAFT)["table"]["rows"]
    assert tracker.made == [] and any("PR 올리기" in " ".join(r) for r in rows)
    out = run("draft_minutes", ctx, minutes=DRAFT)
    titles = [t for t, _ in tracker.made]
    assert titles[0] == "[회의록] 쿠폰 회의" and titles[1:] == ["PR 올리기", "안내 문구 보내기"]
    assert all("회의록 #9" in body for _, body in tracker.made[1:])
    assert "할 일(업무별)" in tracker.made[0][1] and "#9" in out["summary"]


def test_draft_minutes_bad_json_returns_what_is_wrong(setup):
    ctx = draft_ctx(setup, FakeTracker())
    with pytest.raises(ToolError, match="kind"):
        preview("draft_minutes", ctx, minutes={**DRAFT, "items": [{"kind": "결론", "text": "x"}]})


def test_draft_minutes_second_failure_points_to_save_minutes(setup):
    ctx = draft_ctx(setup, FakeTracker())
    for _ in range(2):
        with pytest.raises(ToolError) as e:
            preview("draft_minutes", ctx, minutes={"items": None})
    assert "tracker__save_minutes" in str(e.value)


def test_no_tasks_creates_only_minutes(setup):
    tracker = FakeTracker()
    run("draft_minutes", draft_ctx(setup, tracker), minutes={**DRAFT, "items": DRAFT["items"][:1]})
    assert len(tracker.made) == 1 and "할 일(업무별)\n- 없음" in tracker.made[0][1]


def test_draft_minutes_partial_failure_reports_what_was_made(setup):
    class Flaky(FakeTracker):
        def create_item(self, title, body, labels=()):
            if title == "안내 문구 보내기":
                raise TrackerError("GitHub: 응답 502")
            return super().create_item(title, body, labels)

    tracker = Flaky()
    out = run("draft_minutes", draft_ctx(setup, tracker), minutes=DRAFT)   # 회의록이 생겼으면 오류로 끝내지 않는다
    assert [t for t, _ in tracker.made] == ["[회의록] 쿠폰 회의", "PR 올리기"]
    assert "남기지 못함" in str(out["table"]["rows"]) and "create_task" in out["summary"]


# ---------- 비개발자에게 넘기는 말(10/27 직군별 답 품질: 비개발자 답에 «PR · 리뷰 대기»가 그대로 옮겨짐) ----------

def test_비개발자가_보는_PR_목록은_쉬운_말로(setup):
    _, _, ctx = setup
    out = run("list_pulls", ctx(tracker=PullTracker(), author="jisoo"))
    assert out["table"]["columns"] == ["일", "상태", "번호", "주소"]
    assert out["table"]["rows"] == [["주문 내역 정렬 옵션", "검토 기다림", "#10", "p10"]]
    assert "PR" not in out["summary"] and "코드 변경" in out["summary"]


def test_비개발자가_찾은_결과의_PR_상태도_쉬운_말로(setup):
    _, _, ctx = setup

    class Mixed(FakeTracker):
        def search_items(self, query, limit=10):
            return [Item("#9", "장바구니 합계", "u9", "PR 병합"), Item("#8", "쿠폰 여러 장", "u8", "열림 · 기능, 보류")]

    rows = run("search_tasks", ctx(tracker=Mixed(), author="jisoo"), query="쿠폰")["table"]["rows"]
    assert [r[1] for r in rows] == ["반영됨", "보류(일정 정해지지 않음)"]


def test_개발자가_보는_목록은_그대로(setup):
    _, _, ctx = setup
    out = run("list_pulls", ctx(tracker=PullTracker(), author="hyunwoo"))
    assert out["table"]["rows"][0][2] == "리뷰 대기" and out["table"]["columns"][0] == "PR"


def test_진행_보고의_쉬운_말_칸에_개발_용어가_있으면_돌려보낸다(setup):
    _, _, ctx = setup
    with pytest.raises(ToolError, match="PR.*머지|머지.*PR"):
        preview("send_progress_report", ctx(), plain="정렬 PR 을 머지했어요", detail="PR #10")


def test_진행_보고의_쉬운_말_칸에_함수_이름이_있으면_돌려보낸다(setup):
    _, _, ctx = setup
    with pytest.raises(ToolError, match=r"total\(\)"):
        preview("send_progress_report", ctx(), plain="total() 계산 순서를 고쳤어요")


def test_진행_보고_개발_메모에는_개발_용어를_써도_된다(setup):
    _, _, ctx = setup
    look = preview("send_progress_report", ctx(), plain="정렬 기능을 고쳐 검토를 받고 있어요", detail="PR #10 merge 대기")
    assert look["summary"] == "현우 님의 진행 보고를 팀에 알린다"


def test_찾기_결과_표에_본문_앞부분이_들어간다(setup):
    _, _, ctx = setup

    class Noted(FakeTracker):
        def search_items(self, query, limit=10):
            return [Item("#8", "쿠폰 여러 장", "u8", "열림 · 보류", note="10/20 회의에서 한 주문에 1장만으로 정했다")]

    out = run("search_tasks", ctx(tracker=Noted()), query="쿠폰")
    assert out["table"]["columns"] == ["항목", "제목", "상태", "쉬운 말", "내용", "주소"]
    assert out["table"]["rows"] == [["#8", "쿠폰 여러 장", "열림 · 보류", "보류(일정 정해지지 않음)", "10/20 회의에서 한 주문에 1장만으로 정했다", "u8"]]



def test_비개발자_찾기_결과_내용_칸에서는_코드_이름이_든_문장을_뺀다(setup):
    """비개발자 진행 답변에 이슈 본문의 «`total()`이 배송비를 더한 뒤…»가 그대로 옮겨졌다(P-status-1 3번 모두, 10/28)."""
    _, _, ctx = setup

    class Noted(FakeTracker):
        def search_items(self, query, limit=10):
            return [Item("#2", "배송비 할인", "u2", "닫힘",
                         note="할인은 상품 금액에만 적용해야 한다. - 원인: `total()`이 배송비를 더한 뒤에 할인을 계산 - 수정: 배송비는 따로 더함")]

    jisoo = run("search_tasks", ctx(tracker=Noted(), author="jisoo"), query="쿠폰")["table"]
    note = dict(zip(jisoo["columns"], jisoo["rows"][0]))["내용"]
    assert "total()" not in note and "`" not in note
    assert "상품 금액에만" in note and "배송비는 따로 더함" in note
    hyunwoo = run("search_tasks", ctx(tracker=Noted(), author="hyunwoo"), query="쿠폰")["table"]
    assert "total()" in dict(zip(hyunwoo["columns"], hyunwoo["rows"][0]))["내용"]

# ---------- 이슈 본문 형식(10/28 A: 칸만 받고 본문은 코드가 형식으로) ----------

BUG = {"현상": "결제 버튼이 안 눌린다", "화면": "결제", "재현 방법": "1. 장바구니 2. 결제 누름", "근거": "결제 버튼이 안 눌려요"}


def test_할_일은_칸을_받아_기본_형식으로_만든다(setup):
    _, _, ctx = setup
    tracker = FakeTracker()
    look = preview("create_task", ctx(tracker), title="결제 버튼 반응 없음", kind="bug", fields=BUG)
    shown = dict(look["table"]["rows"])["내용"]
    assert "## 재현 방법\n1. 장바구니 2. 결제 누름" in shown and "## 빈도\n확인 필요" in shown   # 승인 카드에 본문 전체
    run("create_task", ctx(tracker), title="결제 버튼 반응 없음", kind="버그", fields=BUG)
    [(title, body)] = tracker.made
    assert body == shown and "- 요청한 사람: 현우" in body


def test_할_일_본문은_팀_형식을_따른다(setup):
    store, project, ctx = setup
    store.update_project(project["id"], name=project["name"], guide="", members=[m["id"] for m in project["members"]],
                         issue_format={"bug": "문제: {현상}\n우선순위: {우선순위}"})
    tracker = FakeTracker()
    run("create_task", ctx(tracker), title="결제", kind="bug", fields={"현상": "안 눌림"})
    assert tracker.made[0][1] == "문제: 안 눌림\n우선순위: 확인 필요"


def test_할_일_종류가_틀리면_돌려보낸다(setup):
    _, _, ctx = setup
    with pytest.raises(ToolError, match="bug · feature · design"):
        preview("create_task", ctx(FakeTracker()), title="x", kind="질문", fields={"현상": "y"})


def test_칸_없이_본문만_주면_그대로(setup):
    """회의록의 할 일을 다시 만들 때처럼 형식이 맞지 않는 일은 본문을 그대로 둔다."""
    _, _, ctx = setup
    tracker = FakeTracker()
    run("create_task", ctx(tracker), title="안내 문구 보내기", body="확인: 회의록 #9")
    assert tracker.made == [("안내 문구 보내기", "확인: 회의록 #9")]


def test_칸과_본문을_같이_주면_본문은_메모로_덧붙인다(setup):
    _, _, ctx = setup
    tracker = FakeTracker()
    run("create_task", ctx(tracker), title="결제", kind="bug", fields=BUG, body="#4 와 비슷하다")
    assert tracker.made[0][1].endswith("## 메모\n#4 와 비슷하다")


# ---------- 비개발자의 할 일: 개발자 도구에 이슈, 말한 사람 도구에 기록(10/29) ----------

class NamedTracker(FakeTracker):
    def __init__(self, where, key="#9", fail=False):
        super().__init__(fail)
        self._where, self.key = where, key

    def where(self):
        return self._where

    def create_item(self, title, body, labels=()):
        if self.fail:
            raise TrackerError(f"{self._where}: 토큰에 권한이 없다")
        self.made.append((title, body))
        return Item(self.key, title, f"u{self.key}")


class PerPersonWorkspace(Workspace):
    """사람마다 다른 도구: 지수 Notion, 현우 GitHub. tools 에 없는 사람은 연결 안 함."""

    def __init__(self, store, tools):
        super().__init__(store)
        self.tools = tools   # 계정 → (종류, 대상, 도구)

    def connection(self, project, account_id):
        kind, target, _ = self.tools.get(account_id, ("none", "", None))
        return {"tracker": kind, "target": target}

    def tracker(self, project, account_id):
        if account_id not in self.tools:
            raise TrackerError("연결되지 않았다")
        return self.tools[account_id][2]


def people(setup, tools, author="jisoo"):
    store, project, _ = setup
    project = {**project, "members": [{**m, **dict(zip(("tracker", "target"), tools.get(m["id"], ("none", "", None))[:2]))}
                                      for m in project["members"]]}
    return ToolContext(settings={}, state={}, project=project, author=author, services=PerPersonWorkspace(store, tools))


def test_비개발자의_할_일은_개발자_도구에_이슈로_말한_사람_도구에는_기록으로(setup):
    github, notion = NamedTracker("GitHub 저장소 o/r", "#123"), NamedTracker("Notion 데이터베이스 db1", "p-1")
    ctx = people(setup, {"jisoo": ("notion", "db1", notion), "hyunwoo": ("github", "o/r", github)})

    look = preview("create_task", ctx, title="쿠폰 금액 오류", body="5,000원 쿠폰인데 10,000원이 빠짐")
    assert "현우의 GitHub 저장소 o/r" in look["summary"] and "지수의 Notion 데이터베이스 db1" in look["summary"]
    assert github.made == [] and notion.made == []

    out = run("create_task", ctx, title="쿠폰 금액 오류", body="5,000원 쿠폰인데 10,000원이 빠짐")
    assert github.made == [("쿠폰 금액 오류", "5,000원 쿠폰인데 10,000원이 빠짐")]
    [(title, record)] = notion.made
    assert title == "쿠폰 금액 오류" and "#123" in record and "u#123" in record and "10,000원" in record
    assert "#123" in out["summary"] and "지수의 Notion 데이터베이스 db1" in out["summary"]
    assert ["지수의 Notion 데이터베이스 db1", "p-1 up-1"] in out["table"]["rows"]


def test_기록을_못_남겨도_이슈는_남고_못_남긴_것을_먼저_말한다(setup):
    github, notion = NamedTracker("GitHub 저장소 o/r", "#123"), NamedTracker("Notion 데이터베이스 db1", fail=True)
    ctx = people(setup, {"jisoo": ("notion", "db1", notion), "hyunwoo": ("github", "o/r", github)})
    out = run("create_task", ctx, title="쿠폰 금액 오류", body="본문")
    assert len(github.made) == 1 and out["summary"].startswith("일부 남기지 못했다")
    assert "#123" in out["summary"] and "남기지 못함" in str(out["table"]["rows"])


def test_말한_사람이_도구를_고르지_않았으면_이슈만(setup):
    github = NamedTracker("GitHub 저장소 o/r", "#123")
    ctx = people(setup, {"hyunwoo": ("github", "o/r", github)})
    out = run("create_task", ctx, title="쿠폰 금액 오류", body="본문")
    assert len(github.made) == 1 and "기록" not in out["summary"]


def test_개발자가_만들면_지금처럼_자기_도구에만(setup):
    github, notion = NamedTracker("GitHub 저장소 o/r", "#123"), NamedTracker("Notion 데이터베이스 db1", "p-1")
    ctx = people(setup, {"jisoo": ("notion", "db1", notion), "hyunwoo": ("github", "o/r", github)}, author="hyunwoo")
    run("create_task", ctx, title="정렬 옵션", body="본문")
    assert len(github.made) == 1 and notion.made == []


def test_같은_도구를_쓰면_기록을_따로_남기지_않는다(setup):
    github = NamedTracker("GitHub 저장소 o/r", "#123")
    ctx = people(setup, {"jisoo": ("github", "o/r", github), "hyunwoo": ("github", "o/r", github)})
    run("create_task", ctx, title="쿠폰 금액 오류", body="본문")
    assert len(github.made) == 1


# ---------- 비개발자의 진행 조회: 이슈가 있는 개발자 도구를 본다(10/30, #157 짝) ----------

class LookupTracker(NamedTracker):
    def list_items(self, limit=10):
        return [Item("#3", f"{self._where} 항목", "u3", "열림")]

    def search_items(self, query, limit=10):
        return [Item("#2", f"{self._where} 찾음", "u2", "닫힘")]

    def list_pulls(self, limit=10):
        return [Item("#10", f"{self._where} PR", "p10", "리뷰 대기")]


def test_lookup_tracker_는_이슈가_있는_곳(setup):
    github, notion = LookupTracker("GitHub 저장소 o/r"), LookupTracker("Notion 데이터베이스 db1")

    def where(tools, author):
        ctx = people(setup, tools, author)
        owner = ctx.services.issue_owner(ctx.project, author)
        return ctx.services.lookup_tracker(ctx.project, author), owner and owner["id"]

    both = {"jisoo": ("notion", "db1", notion), "hyunwoo": ("github", "o/r", github)}
    assert where(both, "jisoo") == (github, "hyunwoo")
    assert where(both, "hyunwoo") == (github, None)
    assert where({"jisoo": ("github", "o/r", github), "hyunwoo": ("github", "o/r", github)}, "jisoo") == (github, None)
    assert where({"jisoo": ("notion", "db1", notion)}, "jisoo") == (notion, None)


def test_비개발자의_진행_조회는_이슈가_있는_개발자_도구를_본다(setup):
    github, notion = LookupTracker("GitHub 저장소 o/r"), LookupTracker("Notion 데이터베이스 db1")
    ctx = people(setup, {"jisoo": ("notion", "db1", notion), "hyunwoo": ("github", "o/r", github)})
    for name, kw in [("list_tasks", {}), ("search_tasks", {"query": "쿠폰"}), ("list_pulls", {})]:
        out = run(name, ctx, **kw)
        assert "현우의 GitHub 저장소 o/r" in out["summary"], name
        assert "Notion" not in str(out), name


def test_개발자와_같은_도구를_쓰면_진행_조회는_지금처럼(setup):
    github = LookupTracker("GitHub 저장소 o/r")
    for author in ("hyunwoo", "jisoo"):
        ctx = people(setup, {"jisoo": ("github", "o/r", github), "hyunwoo": ("github", "o/r", github)}, author=author)
        out = run("list_tasks", ctx)
        assert out["summary"].startswith("GitHub 저장소 o/r") and "현우의" not in out["summary"], author


def test_목록에_진행_보고가_있으면_내용_칸을_붙인다(setup):
    """Qwen 이 «언제 고쳐져요?»에 목록 보기를 불러, 진행 보고의 «내일 고칠 예정»을 못 봤다(11/02 시연 10번)."""
    _, _, ctx = setup

    class WithReport(FakeTracker):
        def list_items(self, limit=10):
            return [Item("#74", "진행 보고 — 현우 11/02", "u74", "열림", "원인을 찾았습니다. 내일 고칠 예정입니다."),
                    Item("#69", "쿠폰 금액 이상", "u69", "열림")]

    out = run("list_tasks", ctx(WithReport()))
    assert "내용" in out["table"]["columns"]
    assert any("내일 고칠 예정" in str(cell) for cell in out["table"]["rows"][0])
