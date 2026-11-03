"""홈 일정 쉬운 말 · 정렬 순수 함수."""

from __future__ import annotations

from datetime import date

from agent_host.schedule import (badge, dev_due, plain_due, plain_name, priority_of, restore_prefix,
                                 sort_items, sort_milestones, status_line, today_kst, version_prefix)

T = date(2026, 11, 2)


def test_쉬운_이름은_버전_번호를_뗀다():
    assert plain_name("v1.2 결제 개선") == "결제 개선"
    assert plain_name("1.3 - 주문 내역 개편") == "주문 내역 개편"
    assert plain_name("v2.0") == "v2.0"
    assert plain_name("결제 개선") == "결제 개선"


def test_뗀_앞부분을_돌려준다():
    assert version_prefix("v1.2 결제 개선") == "v1.2 "
    assert version_prefix("결제 개선") == ""


def test_고칠_때_버전_번호를_다시_붙인다():
    assert restore_prefix("v1.2 결제 개선", "결제 고치기") == "v1.2 결제 고치기"
    assert restore_prefix("결제 개선", "결제 고치기") == "결제 고치기"


def test_마감_표시():
    due = "2026-11-10T07:00:00Z"
    assert dev_due(due, T) == "11/10 마감 · D-8"
    assert plain_due(due) == "11월 10일(화)까지"
    assert badge(due, T) == "진행 중"          # 8일 남음
    assert badge("2026-11-09T00:00:00Z", T) == "마감 7일 남음"
    assert badge("2026-11-02T00:00:00Z", T) == "오늘 마감"
    assert badge("2026-11-01T00:00:00Z", T) == "마감이 지났어요"
    assert dev_due(None, T) == "마감일 없음" and plain_due(None) == "마감일이 아직 없어요" and badge(None, T) == "진행 중"


def test_지났거나_오늘인_마감_표시():
    assert dev_due("2026-11-01T00:00:00Z", T) == "11/01 마감 · D+1"
    assert dev_due("2026-10-31T00:00:00Z", T) == "10/31 마감 · D+2"
    assert dev_due("2026-11-02T00:00:00Z", T) == "11/02 마감 · D-day"


def test_한_줄_상태_경계():
    assert status_line(7, 10) == "거의 다 됐어요"
    assert status_line(3, 10) == "절반쯤 왔어요"
    assert status_line(2, 10) == "이제 시작 단계예요"
    assert status_line(0, 0) == "이제 시작 단계예요"


def test_우선순위_라벨():
    assert priority_of(["bug", "우선 3"]) == 3
    assert priority_of(["bug"]) is None


def test_정렬():
    items = [{"number": 5, "labels": []}, {"number": 9, "labels": ["우선 2"]}, {"number": 3, "labels": []},
             {"number": 7, "labels": ["bug", "우선 1"]}]
    assert [i["number"] for i in sort_items(items)] == [7, 9, 3, 5]
    ms = [{"number": 1, "due_on": None}, {"number": 2, "due_on": "2026-11-20T00:00:00Z"},
          {"number": 3, "due_on": "2026-11-10T00:00:00Z"}]
    assert [m["number"] for m in sort_milestones(ms)] == [3, 2, 1]


def test_오늘은_날짜를_돌려준다():
    assert isinstance(today_kst(), date)


def test_버전은_v나_점이_있어야_한다():
    # 숫자로 시작하는 보통 이름은 그대로 둔다
    for title in ("11월 출시", "2차 개편", "3단계 마무리"):
        assert version_prefix(title) == "" and plain_name(title) == title
    assert restore_prefix("11월 출시", "12월 출시") == "12월 출시"
    assert plain_name("v1.2 결제 개선") == "결제 개선"
    assert plain_name("1.3 - 주문 내역 개편") == "주문 내역 개편"
    assert plain_name("v2.0") == "v2.0"
