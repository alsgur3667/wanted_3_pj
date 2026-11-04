"""홈 일정 패널의 순수 함수: 쉬운 말 변환 · 마감 계산 · 정렬. 네트워크나 저장소를 건드리지 않는다."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

# 버전은 앞에 v가 있거나 점이 있어야 한다("11월 출시" · "2차 개편"은 버전이 아니다)
_VERSION = re.compile(r"^(?:v\d+(?:\.\d+)*|\d+(?:\.\d+)+)(?=[\s\-:·]|$)\s*[-:·]?\s*")
_PRIORITY = re.compile(r"^우선 (\d+)$")
_WEEKDAYS = "월화수목금토일"


def version_prefix(title: str) -> str:
    """이름 앞의 버전 번호 부분(`"v1.2 "`). 없거나 이름이 전부 버전이면 빈 문자열."""
    m = _VERSION.match(title)
    if not m or not title[m.end():]:
        return ""
    return m.group(0)


def plain_name(title: str) -> str:
    """버전 번호를 뗀 이름. 전부 버전 번호면 원래 이름을 그대로 돌려준다."""
    prefix = version_prefix(title)
    return title[len(prefix):] if prefix else title


def restore_prefix(old_title: str, new_plain: str) -> str:
    """고친 쉬운 이름에 원래 버전 번호를 다시 붙인다."""
    return version_prefix(old_title) + new_plain


def _due_date(due_on: str | None) -> date | None:
    # GitHub due_on은 앞 10자(YYYY-MM-DD)만 날짜로 쓴다.
    if not due_on:
        return None
    return date.fromisoformat(due_on[:10])


def days_left(due_on: str | None, today: date) -> int | None:
    """오늘부터 마감일까지 남은 날수(지났으면 음수). 마감일이 없으면 None."""
    d = _due_date(due_on)
    return None if d is None else (d - today).days


def dev_due(due_on: str | None, today: date) -> str:
    """개발자용 마감 표시: `11/10 마감 · D-8`, 지나면 `D+2`, 오늘이면 `D-day`."""
    d = _due_date(due_on)
    if d is None:
        return "마감일 없음"
    left = (d - today).days
    tag = "D-day" if left == 0 else f"D-{left}" if left > 0 else f"D+{-left}"
    return f"{d:%m/%d} 마감 · {tag}"


def plain_due(due_on: str | None) -> str:
    """비개발자용 마감 표시: `11월 10일(화)까지`."""
    d = _due_date(due_on)
    if d is None:
        return "마감일이 아직 없어요"
    return f"{d.month}월 {d.day}일({_WEEKDAYS[d.weekday()]})까지"


def badge(due_on: str | None, today: date) -> str:
    """마감 배지: 지남 · 오늘 · 7일 이내 · 그 밖에는 진행 중."""
    left = days_left(due_on, today)
    if left is None:
        return "진행 중"
    if left < 0:
        return "마감이 지났어요"
    if left == 0:
        return "오늘 마감"
    if left <= 7:
        return f"마감 {left}일 남음"
    return "진행 중"


def status_line(closed: int, total: int) -> str:
    """진행률에 따른 한 줄 상태. 할 일이 없으면 시작 단계."""
    ratio = closed / total if total else 0
    if ratio >= 0.7:
        return "거의 다 됐어요"
    if ratio >= 0.3:
        return "절반쯤 왔어요"
    return "이제 시작 단계예요"


def priority_of(labels: list[str]) -> int | None:
    """`우선 N` 라벨의 N. 없으면 None."""
    for label in labels:
        m = _PRIORITY.match(label)
        if m:
            return int(m.group(1))
    return None


def sort_items(items: list[dict]) -> list[dict]:
    """우선순위 오름차순, 우선순위가 없는 것은 뒤에 번호순."""
    def key(item: dict) -> tuple:
        p = priority_of(item.get("labels", []))
        return (p is None, p or 0, item["number"])
    return sorted(items, key=key)


def sort_milestones(ms: list[dict]) -> list[dict]:
    """마감일 오름차순, 마감일이 없는 것은 뒤."""
    return sorted(ms, key=lambda m: (not m.get("due_on"), (m.get("due_on") or "")[:10]))


def today_kst() -> date:
    """한국 시간 기준 오늘. 한국은 서머타임이 없어 고정 +9시간을 쓴다(Windows에 tzdata가 없어도 동작)."""
    return datetime.now(timezone(timedelta(hours=9))).date()
