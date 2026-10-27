"""회의록 확인 · 만들기(정해진 칸 → 코드 규칙 → 글 · 할 일). 설계: docs/superpowers/specs/2026-10-27-meeting-structured-design.md"""

import pytest

from agent_host.minutes import MinutesError, build

TRANSCRIPT = """[00:00] 화자 1: 오늘은 쿠폰 건만 빠르게 정리할게요. 고객센터 문의가 3건 들어왔어요.
[00:09] 화자 2: 쿠폰을 두 장 같이 쓰면 금액이 마이너스까지 내려가요.
[00:39] 화자 1: 좋아요. 그럼 쿠폰은 한 장만 쓰는 걸로 정할게요. 여러 장 쓰는 건 다음 달에 다시 이야기해요.
[00:47] 화자 2: 고치는 건 제가 오늘 할게요. 내일 오전까지 PR 올리겠습니다.
[00:56] 화자 1: 저는 고객센터에 안내 문구를 보낼게요.
[01:09] 화자 1: 보상까지 할지는 고객센터 팀장님께 물어보고 알려드릴게요."""
ROLES = ["기획", "개발", "디자인"]
NAMES = ["지수", "현우", "민준"]


def raw(**over):
    base = {
        "title": "쿠폰 회의",
        "background": ["고객센터 문의 3건 [00:00]"],
        "speakers": [{"speaker": 1, "name": None, "role": "기획", "how": "role", "evidence": "고객센터 안내"},
                     {"speaker": 2, "name": None, "role": "개발", "how": "role", "evidence": "PR 을 올린다"}],
        "items": [
            {"kind": "결정", "text": "쿠폰은 한 장만", "speaker": 1, "quote": "쿠폰은 한 장만 쓰는 걸로 정할게요", "time": "00:39"},
            {"kind": "보류", "text": "여러 장은 다음 달", "speaker": 1, "quote": "여러 장 쓰는 건 다음 달에", "time": "00:39"},
            {"kind": "할 일", "text": "쿠폰 한 장만 적용되게 고치고 PR", "speaker": 2, "due": "내일 오전",
             "quote": "내일 오전까지 PR 올리겠습니다", "time": "00:47"},
            {"kind": "할 일", "text": "고객센터 안내 문구 보내기", "speaker": 1, "quote": "고객센터에 안내 문구를 보낼게요",
             "time": "00:56"},
            {"kind": "질문", "text": "보상할지 팀장 답 대기", "speaker": 1, "quote": "팀장님께 물어보고", "time": "01:09"},
        ],
    }
    base.update(over)
    return base


def make(r=None, transcript=TRANSCRIPT, duration=82.0):
    return build(r or raw(), transcript, ROLES, NAMES, duration)


def test_rejects_bad_shape():
    with pytest.raises(MinutesError, match="items"):
        make(raw(items=None))
    with pytest.raises(MinutesError, match="kind"):
        make(raw(items=[{"kind": "결론", "text": "x", "quote": "쿠폰", "time": "00:00"}]))


def test_quote_not_in_transcript_marks_check():
    r = raw()
    r["items"][0]["quote"] = "쿠폰 세 장까지 허용"
    m = make(r)
    line = next(l for l in m.text.splitlines() if "쿠폰은 한 장만" in l)
    assert "확인 필요" in line


def test_time_out_of_range_dropped():
    r = raw()
    r["items"][0]["time"] = "09:59"
    line = next(l for l in make(r).text.splitlines() if "쿠폰은 한 장만" in l)
    assert "09:59" not in line


def test_name_not_in_transcript_downgraded():
    r = raw()
    r["speakers"][0].update(name="지수", how="name")
    m = make(r)
    assert "지수" not in m.text and "기획(추정" in m.text


def test_role_not_in_member_titles_dropped():
    r = raw()
    r["speakers"][0].update(role="PM")
    m = make(r)
    assert "PM" not in m.text and "화자 1(확인 필요)" in m.text


def test_owner_filled_name_then_role_then_speaker():
    t = TRANSCRIPT.replace("[00:47] 화자 2:", "[00:45] 화자 1: 현우 님 부탁해요.\n[00:47] 화자 2:")
    r = raw()
    r["speakers"][1].update(name="현우", how="name")
    m = make(r, transcript=t)
    owners = {x["title"]: x["owner"] for x in m.tasks}
    assert owners["쿠폰 한 장만 적용되게 고치고 PR"] == "현우"
    assert owners["고객센터 안내 문구 보내기"] == "기획(추정)"
    r2 = raw()
    r2["speakers"][0].update(role=None, how="unknown")
    assert {x["title"]: x["owner"] for x in make(r2).tasks}["고객센터 안내 문구 보내기"] == "화자 1(확인 필요)"


def test_tasks_grouped_by_work_and_cards_match_section():
    m = make()
    section = m.text.split("할 일(업무별)", 1)[1].split("\n질문", 1)[0]
    lines = [l for l in section.splitlines() if l.startswith("- ")]
    assert len(lines) == len(m.tasks) == 2
    assert any(l.startswith("- 개발:") for l in lines) and any(l.startswith("- 기획:") for l in lines)
    assert m.text.index("참석:") < m.text.index("배경") < m.text.index("결정") < m.text.index("보류") \
        < m.text.index("할 일(업무별)") < m.text.index("질문")


def test_no_tasks_section_says_none():
    r = raw()
    r["items"] = [i for i in r["items"] if i["kind"] != "할 일"]
    m = make(r)
    assert m.tasks == [] and "할 일(업무별)\n- 없음" in m.text


def test_decision_also_in_hold_removed():
    r = raw()
    r["items"].append({"kind": "결정", "text": "여러 장은 다음 달", "speaker": 1, "quote": "여러 장 쓰는 건 다음 달에",
                       "time": "00:39"})
    m = make(r)
    assert m.text.count("여러 장은 다음 달") == 1


# ---------- 검토 반영(10/27) ----------

def test_group_follows_owner_not_speaker():
    r = raw()
    r["items"][3].update(owner="현우")                       # 기획(화자 1)이 말했지만 현우(개발)의 일
    t = TRANSCRIPT + "\n[01:15] 화자 1: 현우 님 부탁해요."
    m = build(r, t, ROLES, NAMES, 90.0, {"현우": "개발", "지수": "기획"})
    assert next(x for x in m.tasks if x["title"] == "고객센터 안내 문구 보내기")["group"] == "개발"
    r2 = raw()
    r2["items"][3].update(owner="디자인")
    assert next(x for x in make(r2).tasks if x["title"] == "고객센터 안내 문구 보내기")["group"] == "디자인"


def test_request_to_someone_else_is_not_owned_by_speaker():
    r = raw()
    r["items"][3].update(quote="안내 문구 좀 보내 주세요")
    t = TRANSCRIPT + "\n[01:15] 화자 1: 안내 문구 좀 보내 주세요."
    owner = next(x for x in build(r, t, ROLES, NAMES, 90.0).tasks if x["title"] == "고객센터 안내 문구 보내기")["owner"]
    assert owner == "담당 확인 필요"


def test_owner_not_spoken_is_dropped_even_if_not_member():
    r = raw()
    r["items"][2].update(owner="김철수")
    assert next(x for x in make(r).tasks if "PR" in x["title"])["owner"] != "김철수"


def test_dedupe_does_not_remove_decision_for_short_hold():
    r = raw()
    r["items"].append({"kind": "보류", "text": "쿠폰", "speaker": 1, "quote": "쿠폰", "time": "00:00"})
    assert "쿠폰은 한 장만" in make(r).text


def test_too_short_quote_is_not_grounded():
    r = raw()
    r["items"][0]["quote"] = "네"
    line = next(l for l in make(r).text.splitlines() if "쿠폰은 한 장만" in l)
    assert "확인 필요" in line


def test_memo_time_not_in_text_dropped():
    memo = "쿠폰은 한 장만 쓰기로 했다. 현우가 PR 을 올린다."
    r = {"title": "메모", "items": [{"kind": "결정", "text": "쿠폰은 한 장만", "quote": "쿠폰은 한 장만 쓰기로", "time": "12:34"}]}
    assert "12:34" not in build(r, memo, ROLES, NAMES, None).text


def test_hold_that_only_lacks_an_owner_becomes_task():
    # 10/27 팀 기준(A): 사람만 안 정한 일은 보류가 아니라 할 일(담당 확인 필요)
    t = TRANSCRIPT + "\n[01:20] 화자 1: 마케팅 팀에 알려야 하는데 그건 담당자 정해지면 하는 걸로 남겨 두죠."
    r = raw()
    r["items"].append({"kind": "보류", "text": "마케팅 팀에 바뀐 날짜 알리기", "speaker": 1,
                       "quote": "담당자 정해지면 하는 걸로 남겨 두죠", "time": "01:20"})
    m = build(r, t, ROLES, NAMES, 90.0)
    task = next(x for x in m.tasks if "마케팅" in x["title"])
    assert task["owner"] == "담당 확인 필요" and "마케팅" not in m.text.split("보류", 1)[1].split("할 일(업무별)", 1)[0]


def test_task_whose_owner_is_left_for_later_is_not_owned_by_speaker():
    t = TRANSCRIPT + "\n[01:20] 화자 2: 마케팅 팀에 알리는 건 담당자 정해지면 하는 걸로 남겨 두죠."
    r = raw()
    r["items"].append({"kind": "할 일", "text": "마케팅 팀에 바뀐 날짜 알리기", "speaker": 2,
                       "quote": "담당자 정해지면 하는 걸로", "time": "01:20"})
    task = next(x for x in build(r, t, ROLES, NAMES, 90.0).tasks if "마케팅" in x["title"])
    assert task["owner"] == "담당 확인 필요"


def test_hold_with_self_commitment_also_makes_task():
    # 02: «쿠폰 표시는 제가 기획 쪽에서 확인해 볼게요. 오늘은 정하지 말고 보류해요» → 보류 + 할 일(10/27, 13판에서 10번 중 9번 놓침)
    t = TRANSCRIPT + "\n[01:30] 화자 1: 쿠폰 표시는 제가 기획 쪽에서 한 번 확인해 볼게요. 오늘은 정하지 말고 보류해요."
    r = raw()
    r["items"].append({"kind": "보류", "text": "쿠폰 표시를 이번에 뺄지", "speaker": 1,
                       "quote": "오늘은 정하지 말고 보류해요", "time": "01:30"})
    m = build(r, t, ROLES, NAMES, 100.0)
    hold = m.text.split("\n보류", 1)[1].split("할 일(업무별)", 1)[0]
    task = next(x for x in m.tasks if "쿠폰 표시" in x["title"])
    assert "쿠폰 표시" in hold and task["owner"] == "기획(추정)" and task["group"] == "기획"


def test_hold_with_commitment_not_duplicated_when_task_exists():
    t = TRANSCRIPT + "\n[01:30] 화자 1: 쿠폰 표시는 제가 확인해 볼게요. 오늘은 보류해요."
    r = raw()
    r["items"] += [{"kind": "보류", "text": "쿠폰 표시를 이번에 뺄지", "speaker": 1, "quote": "오늘은 보류해요", "time": "01:30"},
                   {"kind": "할 일", "text": "쿠폰 표시를 이번에 뺄지 확인", "speaker": 1, "quote": "쿠폰 표시는 제가 확인해 볼게요",
                    "time": "01:30"}]
    assert sum("쿠폰 표시" in x["title"] for x in build(r, t, ROLES, NAMES, 100.0).tasks) == 1
