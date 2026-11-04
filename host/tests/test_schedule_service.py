"""홈 일정 패널의 화면 데이터 · 쉬운 제목 · 순서. 가짜 HTTP와 가짜 LLM으로 본다."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date

import pytest

from agent_host.llm import FakeLLM, TurnEnd
from agent_host.plainwords import report_jargon
from agent_host.project import Workspace
from agent_host.schedule_service import ScheduleService, _fallback_title, plain_milestone_name
from agent_host.store import Store
from agent_host.trackers import GitHubTracker, TrackerError

from tests.test_trackers import GH, FakeHttp

TODAY = date(2026, 11, 3)
MILESTONES = f"{GH}/milestones?state=open"


def _issue(number, title, state="open", labels=(), assignee=None, body=""):
    return {"number": number, "title": title, "body": body, "state": state, "html_url": f"u{number}",
            "labels": [{"name": x} for x in labels], "assignee": {"login": assignee} if assignee else None}


def _milestone(number, title, due_on, description=""):
    return {"number": number, "title": title, "description": description, "due_on": due_on, "html_url": f"m{number}"}


def _routes(milestones, issues_by_milestone, extra=None):
    routes = {("GET", MILESTONES): (200, milestones)}
    for number, issues in issues_by_milestone.items():
        routes[("GET", f"{GH}/issues?milestone={number}&")] = (200, issues)
    routes.update(extra or {})
    return routes


# 일정 1: 닫힘 3 · 열림 2 · PR 1 / 일정 2: 마감일 없음, 할 일 없음
ISSUES_1 = [
    _issue(11, "로그인 끝", "closed"), _issue(12, "회원가입 끝", "closed"), _issue(13, "장바구니 끝", "closed"),
    _issue(15, "`total()` 배송비 계산", labels=["우선 1"]),
    _issue(14, "#12 다음 쿠폰 금액 오류", assignee="hyunwoo"),
    {**_issue(16, "PR 고치기"), "pull_request": {}},
]
DEFAULT = _routes([_milestone(2, "v2.0", None), _milestone(1, "v1.2 결제 개선", "2026-11-10T07:00:00Z")],
                  {1: ISSUES_1, 2: []})


def service(tmp_path, script=()):
    return ScheduleService(Store(tmp_path / "host.db"), FakeLLM(list(script)))


def gh(routes=DEFAULT):
    return GitHubTracker("o/r", "tok", FakeHttp(routes))


def run(coro):
    return asyncio.run(coro)


def test_두_화면의_숫자가_같다(tmp_path):
    svc = service(tmp_path)
    dev = svc.view(gh(), "dev", TODAY)["milestones"]
    plain = svc.view(gh(), "non_dev", TODAY)["milestones"]
    first = [m for m in dev if m["number"] == 1][0]
    first_plain = [m for m in plain if m["number"] == 1][0]
    assert (first["closed"], first["total"], first["percent"]) == (3, 5, 60)
    assert (first_plain["closed"], first_plain["total"], first_plain["percent"]) == (3, 5, 60)
    assert first["title"] == "v1.2 결제 개선" and first["url"] == "m1"
    assert first["description"] == "" and first_plain["description"] == ""
    assert first["due_text"] == "11/10 마감 · D-7" and first["badge"] == "마감 7일 남음"
    assert [(i["number"], i["title"], i["assignee"], i["priority"]) for i in first["items"]] == [
        (15, "`total()` 배송비 계산", None, 1), (14, "#12 다음 쿠폰 금액 오류", "hyunwoo", None)]
    assert "status" not in first
    assert first_plain["status"] == "절반쯤 왔어요" and "url" not in first_plain
    assert [(i["number"], i["priority"]) for i in first_plain["items"]] == [(15, 1), (14, None)]


VERSION_IN_TEXT = r"(?<![\w.])v?\d+\.\d+"


def test_비개발자_화면에는_번호와_버전과_용어가_없다(tmp_path):
    routes = _routes(
        [_milestone(2, "v2.0", None), _milestone(1, "v1.2 결제 개선", "2026-11-10T07:00:00Z"),
         _milestone(3, "v3.1", None, "v3.1 출시\n자세한 내용"), _milestone(4, "1.0", None, "첫 공개 준비\n둘째 줄")],
        {1: ISSUES_1, 2: [], 3: [_issue(31, "PR 고치기"), _issue(32, "커밋 commit #4")], 4: []})
    result = service(tmp_path).view(gh(routes), "non_dev", TODAY)
    shown = []
    for m in result["milestones"]:
        shown += [m["title"], m["due_text"], m["badge"], m["status"]] + [i["title"] for i in m["items"]]
    for text in shown:
        assert not re.search(r"#\d", text), text
        assert not re.search(VERSION_IN_TEXT, text), text
        assert report_jargon(text) == [], text
    by_number = {m["number"]: m for m in result["milestones"]}
    assert [i["title"] for i in by_number[1]["items"]] == ["배송비 계산", "다음 쿠폰 금액 오류"]
    assert [i["title"] for i in by_number[3]["items"]] == ["코드 변경 고치기", "준비 중인 할 일"]
    # 이름 전체가 버전 번호: 설명 첫 줄을 쓰고, 그것도 안 되면 정해 둔 문구
    assert by_number[4]["title"] == "첫 공개 준비"
    assert by_number[2]["title"] == by_number[3]["title"] == "이름이 아직 없는 일정"


def test_대체_제목은_용어를_쉬운_말로_바꾸거나_지운다(tmp_path):
    routes = _routes([_milestone(1, "결제", None)],
                     {1: [_issue(1, "PR 고치기"), _issue(2, "리뷰 대기 중인 머지"), _issue(3, "PR")]})
    items = service(tmp_path).view(gh(routes), "non_dev", TODAY)["milestones"][0]["items"]
    assert [i["title"] for i in items] == ["코드 변경 고치기", "검토 기다림 중인 반영", "코드 변경"]
    routes = _routes([_milestone(1, "결제", None)], {1: [_issue(1, "브랜치 커밋 `x`")]})
    items = service(tmp_path).view(gh(routes), "non_dev", TODAY)["milestones"][0]["items"]
    assert items[0]["title"] == "준비 중인 할 일"
    assert all(report_jargon(i["title"]) == [] for i in items)


def test_마감일_없는_일정은_뒤에_오고_문구가_있다(tmp_path):
    svc = service(tmp_path)
    dev = svc.view(gh(), "dev", TODAY)["milestones"]
    plain = svc.view(gh(), "non_dev", TODAY)["milestones"]
    assert [m["number"] for m in dev] == [1, 2] and [m["number"] for m in plain] == [1, 2]
    assert (dev[1]["due_text"], dev[1]["badge"]) == ("마감일 없음", "진행 중")
    assert (plain[1]["due_text"], plain[1]["badge"]) == ("마감일이 아직 없어요", "진행 중")
    assert (plain[1]["title"], plain[1]["status"]) == ("이름이 아직 없는 일정", "이제 시작 단계예요")
    assert dev[1]["title"] == "v2.0"
    assert (dev[1]["closed"], dev[1]["total"], dev[1]["percent"], dev[1]["items"]) == (0, 0, 0, [])


def test_쉬운_제목은_용어가_없을_때만_저장한다(tmp_path):
    answer = '```json\n{"14": "쿠폰 금액 문제", "17": "PR 고치기"}\n```'
    issues = [_issue(14, "쿠폰 total() 오류"), _issue(17, "리뷰 반영")]
    routes = _routes([_milestone(1, "결제", None)], {1: issues})
    llm = FakeLLM([TurnEnd(answer)])
    store = Store(tmp_path / "host.db")
    svc = ScheduleService(store, llm)
    assert svc.view(gh(routes), "non_dev", TODAY)["plain_pending"] is True
    assert svc.view(gh(routes), "dev", TODAY)["plain_pending"] is False

    run(svc.fill_plain_titles("o/r", gh(routes).milestone_issues(1)))
    assert store.plain_title("o/r", 14, "쿠폰 total() 오류") == "쿠폰 금액 문제"
    assert store.plain_title("o/r", 17, "리뷰 반영") is None
    assert llm.metas == [{"task": "schedule_plain"}]
    assert "17" in llm.calls[0][0][-1]["content"]

    # 17은 아직 없으니 계속 기다린다. 17을 저장하면 끝난다
    assert svc.view(gh(routes), "non_dev", TODAY)["plain_pending"] is True
    store.save_plain_title("o/r", 17, "리뷰 반영", "검토 반영")
    view = svc.view(gh(routes), "non_dev", TODAY)
    assert view["plain_pending"] is False
    assert [i["title"] for i in view["milestones"][0]["items"]] == ["쿠폰 금액 문제", "검토 반영"]

    # 저장된 것만 남았으면 LLM을 부르지 않는다. 실패는 넘어간다
    run(svc.fill_plain_titles("o/r", issues))
    assert len(llm.calls) == 1
    broken = ScheduleService(store, FakeLLM([TurnEnd("모르겠어요")]))
    run(broken.fill_plain_titles("o/r", [_issue(18, "새 일")]))
    assert store.plain_title("o/r", 18, "새 일") is None


def _order_routes(count):
    issues = [_issue(n, f"할 일 {n}", body="본문") for n in range(1, count + 1)]
    return _routes([_milestone(1, "결제", "2026-11-10T07:00:00Z")], {1: issues})


def _suggest(tmp_path, answer, count=3, role="dev"):
    llm = FakeLLM([TurnEnd(answer)])
    svc = ScheduleService(Store(tmp_path / "host.db"), llm)
    return run(svc.suggest_order(gh(_order_routes(count)), 1, role)), llm


FAIL = {"ok": False, "message": "제안을 만들지 못했어요. 직접 순서를 정할 수 있어요."}


def test_순서_제안_검사(tmp_path):
    good = [{"number": 3, "reason": "마감이 급해요"}, {"number": 1, "reason": "먼저"}, {"number": 2, "reason": "뒤"}]
    result, llm = _suggest(tmp_path, "```json\n" + json.dumps(good, ensure_ascii=False) + "\n```")
    assert result == {"ok": True, "items": [{"number": 3, "title": "할 일 3", "reason": "마감이 급해요"},
                                            {"number": 1, "title": "할 일 1", "reason": "먼저"},
                                            {"number": 2, "title": "할 일 2", "reason": "뒤"}]}
    assert llm.metas == [{"task": "schedule_order"}]
    assert "11/10" in llm.calls[0][0][-1]["content"] or "2026-11-10" in llm.calls[0][0][-1]["content"]

    assert _suggest(tmp_path, json.dumps(good[:2]))[0] == FAIL                      # 번호 빠짐
    assert _suggest(tmp_path, json.dumps(good + [good[0]]))[0] == FAIL              # 중복
    assert _suggest(tmp_path, json.dumps(good[:2] + [{"number": 9, "reason": ""}]))[0] == FAIL   # 다른 번호
    assert _suggest(tmp_path, "순서는 3, 1, 2예요")[0] == FAIL                       # JSON 아님

    # 비개발자: 용어가 든 이유는 비운다
    jargon = [{"number": 1, "reason": "PR 먼저"}, {"number": 2, "reason": "쉬운 일"}, {"number": 3, "reason": "#1 다음"}]
    result, _ = _suggest(tmp_path, json.dumps(jargon, ensure_ascii=False), role="non_dev")
    assert [i["reason"] for i in result["items"]] == ["", "쉬운 일", ""]

    # 12개: 앞 10개만 보내고 나머지는 지금 순서대로 뒤에 붙인다
    ten = [{"number": n, "reason": "이유"} for n in range(10, 0, -1)]
    result, llm = _suggest(tmp_path, json.dumps(ten), count=12)
    sent = llm.calls[0][0][-1]["content"]
    assert "할 일 10" in sent and "할 일 11" not in sent and "할 일 12" not in sent
    assert [i["number"] for i in result["items"]] == list(range(10, 0, -1)) + [11, 12]
    assert [i["reason"] for i in result["items"]][-2:] == ["", ""]


def test_순서_정하기는_이_일정_이슈의_라벨만_바꾼다(tmp_path):
    issues = [_issue(14, "가", labels=["버그", "우선 3"]), _issue(15, "나"), _issue(13, "끝", "closed")]
    routes = _routes([_milestone(1, "결제", None)], {1: issues}, {("PUT", f"{GH}/issues/"): (200, [])})
    tracker = gh(routes)
    svc = service(tmp_path)
    with pytest.raises(ValueError):
        svc.apply_order(tracker, 1, [15, 14, 99])   # 다른 일정 이슈가 섞임
    with pytest.raises(ValueError):
        svc.apply_order(tracker, 1, [15])           # 빠짐
    with pytest.raises(ValueError):
        svc.apply_order(tracker, 1, [15, 14, 14])   # 중복
    assert not [c for c in tracker.http.calls if c[0] == "PUT"]

    svc.apply_order(tracker, 1, [15, 14])
    puts = [(c[1], c[3]) for c in tracker.http.calls if c[0] == "PUT"]
    assert puts == [(f"{GH}/issues/15/labels", {"labels": ["우선 1"]}),
                    (f"{GH}/issues/14/labels", {"labels": ["버그", "우선 2"]})]


def test_schedule_tracker는_GitHub_구성원_저장소_이름순_첫번째(tmp_path):
    store = Store(tmp_path / "host.db")
    store.ensure_demo()
    project = store.create_project("쇼핑앱", "", ["jisoo", "hyunwoo", "seoyeon"], "non_dev")
    ws = Workspace(store, env={"GITHUB_TOKEN": "t"})
    assert ws.schedule_tracker(store.get_project(project["id"])) is None
    store.set_connection(project["id"], "hyunwoo", "github", "o/zeta")
    store.set_connection(project["id"], "jisoo", "github", "o/alpha")
    store.set_connection(project["id"], "seoyeon", "slack", "C1")
    tracker = ws.schedule_tracker(store.get_project(project["id"]))
    assert isinstance(tracker, GitHubTracker) and tracker.target == "o/alpha"
    with pytest.raises(TrackerError, match="토큰"):
        Workspace(store, env={}).schedule_tracker(store.get_project(project["id"]))


def test_비개발자에게는_보여서는_안_되는_설명을_비우고_표시한다(tmp_path):
    routes = _routes(
        [_milestone(1, "v1.2 결제 개선", None, "#14 PR 머지 후 v1.2 배포"), _milestone(2, "배송", None, "배송 화면 다듬기")],
        {1: [], 2: []})
    svc = service(tmp_path)
    plain = {m["number"]: m for m in svc.view(gh(routes), "non_dev", TODAY)["milestones"]}
    assert (plain[1]["description"], plain[1]["description_hidden"]) == ("", True)
    assert (plain[2]["description"], plain[2]["description_hidden"]) == ("배송 화면 다듬기", False)
    dev = {m["number"]: m for m in svc.view(gh(routes), "dev", TODAY)["milestones"]}
    assert dev[1]["description"] == "#14 PR 머지 후 v1.2 배포" and "description_hidden" not in dev[1]


def test_빈_설명은_숨긴_것으로_보지_않는다(tmp_path):
    routes = _routes([_milestone(1, "결제", None, "")], {1: []})
    m = service(tmp_path).view(gh(routes), "non_dev", TODAY)["milestones"][0]
    assert (m["description"], m["description_hidden"]) == ("", False)


def test_대체_제목은_글_안의_버전_번호도_뺀다():
    assert _fallback_title("v1.2 배포 준비") == "배포 준비"
    assert _fallback_title("결제 v1.3 - 마무리") == "결제 마무리"


def test_비개발자_일정_이름도_번호_버전_용어를_뺀다():
    assert plain_milestone_name("v1.2 핫픽스 모음", "") == "모음"
    assert plain_milestone_name("결제 v1.3 #14 마무리", "") == "결제 마무리"
    assert plain_milestone_name("11월 출시", "") == "11월 출시"
    # 빼고 나니 남은 게 없으면 설명 첫 줄, 그것도 안 되면 정해 둔 문구
    assert plain_milestone_name("v1.2 핫픽스", "첫 공개 준비") == "첫 공개 준비"
    assert plain_milestone_name("v1.2 커밋 #3", "") == "이름이 아직 없는 일정"
    assert plain_milestone_name("v2.0", "") == "이름이 아직 없는 일정"


def test_비개발자_순서_이유에_보낸_할_일_번호가_있으면_비운다(tmp_path):
    answer = [{"number": 1, "reason": "2번 다음에 해요"}, {"number": 2, "reason": "먼저 해요"},
              {"number": 3, "reason": "3 은 마지막"}]
    result, llm = _suggest(tmp_path, json.dumps(answer, ensure_ascii=False), role="non_dev")
    assert [i["reason"] for i in result["items"]] == ["", "먼저 해요", ""]
    assert "번호를 쓰지 않는다" in llm.calls[0][0][0]["content"]
    # 개발자는 그대로
    result, _ = _suggest(tmp_path, json.dumps(answer, ensure_ascii=False))
    assert result["items"][0]["reason"] == "2번 다음에 해요"


def test_쉬운_제목에_보낸_할_일_번호가_있으면_저장하지_않는다(tmp_path):
    answer = json.dumps({"14": "14번 쿠폰 문제", "15": "배송비 계산", "16": "쿠폰 140개 정리"}, ensure_ascii=False)
    llm = FakeLLM([TurnEnd(answer)])
    store = Store(tmp_path / "host.db")
    svc = ScheduleService(store, llm)
    run(svc.fill_plain_titles("o/r", [_issue(14, "쿠폰 오류"), _issue(15, "배송비"), _issue(16, "쿠폰 정리")]))
    assert store.plain_title("o/r", 14, "쿠폰 오류") is None
    assert store.plain_title("o/r", 15, "배송비") == "배송비 계산"
    assert store.plain_title("o/r", 16, "쿠폰 정리") == "쿠폰 140개 정리"   # 140 은 14 가 아니다
    assert "번호를 쓰지 않는다" in llm.calls[0][0][0]["content"]


def test_쉬운_제목은_20개씩_나눠_보낸다(tmp_path):
    issues = [_issue(n, f"할 일 {n}") for n in range(1, 46)]
    answers = [TurnEnd(json.dumps({str(n): f"쉬운 일 {chr(0xAC00 + n)}" for n in range(a, b)}, ensure_ascii=False))
               for a, b in ((1, 21), (21, 41), (41, 46))]
    llm = FakeLLM(answers)
    store = Store(tmp_path / "host.db")
    run(ScheduleService(store, llm).fill_plain_titles("o/r", issues))
    assert len(llm.calls) == 3
    sent = [c[0][-1]["content"].count("\n") + 1 for c in llm.calls]
    assert sent == [20, 20, 5]
    assert all(store.plain_title("o/r", n, f"할 일 {n}") for n in range(1, 46))


class _BrokenLLM:
    """부를 때마다 실패하는 LLM. 몇 번 불렸는지 센다."""

    def __init__(self):
        self.calls = 0

    async def stream(self, messages, tools, meta=None):
        self.calls += 1
        raise RuntimeError("LLM 꺼짐")
        yield  # pragma: no cover


def test_실패한_묶음은_10분_동안_다시_보내지_않는다(tmp_path):
    now = [1000.0]
    llm = _BrokenLLM()
    svc = ScheduleService(Store(tmp_path / "host.db"), llm, clock=lambda: now[0])
    issues = [_issue(1, "가"), _issue(2, "나")]
    run(svc.fill_plain_titles("o/r", issues))
    assert llm.calls == 1
    now[0] += 599
    run(svc.fill_plain_titles("o/r", issues))
    assert llm.calls == 1          # 10분이 안 지났다
    run(svc.fill_plain_titles("other/repo", issues))
    assert llm.calls == 2          # 다른 저장소는 따로 센다
    now[0] += 2
    run(svc.fill_plain_titles("o/r", issues))
    assert llm.calls == 3          # 10분이 지나 다시 보낸다
    # 읽을 수 없는 답도 실패로 본다
    store = Store(tmp_path / "b.db")
    bad = FakeLLM([TurnEnd("모르겠어요")])
    svc = ScheduleService(store, bad, clock=lambda: now[0])
    run(svc.fill_plain_titles("o/r", issues))
    run(svc.fill_plain_titles("o/r", issues))
    assert len(bad.calls) == 1


def test_저장_오류는_채우기_안에서_기록만_한다(tmp_path, caplog):
    class BrokenStore(Store):
        def save_plain_title(self, *args):
            raise RuntimeError("디스크 가득")

    llm = FakeLLM([TurnEnd(json.dumps({"1": "쉬운 일"}, ensure_ascii=False))])
    svc = ScheduleService(BrokenStore(tmp_path / "host.db"), llm)
    run(svc.fill_plain_titles("o/r", [_issue(1, "가")]))   # 예외가 밖으로 나오지 않는다
    assert "디스크 가득" in caplog.text
