"""scripts/project_board.py 시험 — GitHub 를 부르지 않고 변환 · 복원 계획만 검사한다."""

import json

import pytest

import project_board as pb

# GraphQL 응답 모양을 줄인 예시(내보내기 대상 보드)
RAW_PROJECT = {
    "title": "AI CONNECT — 일정",
    "fields": {"nodes": [
        {"name": "Title", "dataType": "TITLE"},
        {"name": "Status", "dataType": "SINGLE_SELECT", "options": [{"name": "Todo"}, {"name": "In Progress"}, {"name": "Done"}]},
        {"name": "시작일", "dataType": "DATE"},
        {"name": "마감일", "dataType": "DATE"},
        {"name": "Assignees", "dataType": "ASSIGNEES"},
    ]},
    "items": {"nodes": [
        {"content": {"__typename": "Issue", "number": 4, "title": "[서버] 0단계 현황 확인", "state": "CLOSED",
                     "repository": {"nameWithOwner": "alsgur3667/wanted_3_pj"}, "milestone": {"title": "서버 인프라 1차"}},
         "fieldValues": {"nodes": [
             {"__typename": "ProjectV2ItemFieldSingleSelectValue", "name": "Done", "field": {"name": "Status"}},
             {"__typename": "ProjectV2ItemFieldDateValue", "date": "2026-10-19", "field": {"name": "시작일"}},
             {"__typename": "ProjectV2ItemFieldDateValue", "date": "2026-10-19", "field": {"name": "마감일"}},
             {"__typename": "ProjectV2ItemFieldTextValue", "text": "[서버] 0단계 현황 확인", "field": {"name": "Title"}},
         ]}},
        {"content": {"__typename": "DraftIssue", "title": "회의 준비"},
         "fieldValues": {"nodes": [
             {"__typename": "ProjectV2ItemFieldSingleSelectValue", "name": "Todo", "field": {"name": "Status"}},
         ]}},
    ]},
}


def test_normalize_keeps_user_fields_and_drops_builtins():
    data = pb.normalize_export(RAW_PROJECT, "alsgur3667", 3)
    names = [f["name"] for f in data["fields"]]
    assert names == ["Status", "시작일", "마감일"]            # Title · Assignees 같은 기본 필드는 옮기지 않는다
    assert data["fields"][0]["options"] == ["Todo", "In Progress", "Done"]
    assert data["source"] == {"owner": "alsgur3667", "number": 3, "title": "AI CONNECT — 일정"}


def test_normalize_items_carry_issue_identity_and_values():
    item = pb.normalize_export(RAW_PROJECT, "alsgur3667", 3)["items"][0]
    assert item == {
        "type": "Issue", "repo": "alsgur3667/wanted_3_pj", "number": 4, "title": "[서버] 0단계 현황 확인",
        "state": "CLOSED", "milestone": "서버 인프라 1차",
        "values": {"Status": "Done", "시작일": "2026-10-19", "마감일": "2026-10-19"},
    }


def test_normalize_keeps_draft_items():
    draft = pb.normalize_export(RAW_PROJECT, "alsgur3667", 3)["items"][1]
    assert draft["type"] == "DraftIssue" and draft["values"] == {"Status": "Todo"}


def test_export_is_stable_json():
    data = pb.normalize_export(RAW_PROJECT, "alsgur3667", 3)
    text = pb.dump(data)
    assert json.loads(text)["items"][0]["number"] == 4
    assert text.endswith("\n") and "\\u" not in text           # 한글이 그대로 읽히게 저장한다


# ---------- 복원 계획 ----------

EXPORT = pb.normalize_export(RAW_PROJECT, "alsgur3667", 3)
TARGET_FIELDS = {"Status": {"id": "F_status", "dataType": "SINGLE_SELECT",
                            "options": {"Todo": "O_todo", "In Progress": "O_prog", "Done": "O_done"}}}


def test_plan_creates_missing_date_fields_first():
    plan = pb.plan_restore(EXPORT, TARGET_FIELDS, {"[서버] 0단계 현황 확인": "I_4"}, set())
    creates = [s for s in plan if s["op"] == "create_field"]
    assert [c["name"] for c in creates] == ["시작일", "마감일"]
    assert plan.index(creates[-1]) < min(i for i, s in enumerate(plan) if s["op"] != "create_field")


def test_plan_matches_issue_by_title_adds_and_sets_values():
    plan = pb.plan_restore(EXPORT, TARGET_FIELDS, {"[서버] 0단계 현황 확인": "I_4"}, set())
    ops = [(s["op"], s.get("title"), s.get("field"), s.get("value")) for s in plan if s["op"] != "create_field"]
    assert ("add_item", "[서버] 0단계 현황 확인", None, None) in ops
    assert ("set_value", "[서버] 0단계 현황 확인", "Status", "Done") in ops
    assert ("set_value", "[서버] 0단계 현황 확인", "시작일", "2026-10-19") in ops


def test_plan_skips_add_when_item_already_on_board():
    plan = pb.plan_restore(EXPORT, TARGET_FIELDS, {"[서버] 0단계 현황 확인": "I_4"}, {"I_4"})
    assert not any(s["op"] == "add_item" and s["title"] == "[서버] 0단계 현황 확인" for s in plan)
    assert any(s["op"] == "set_value" and s["title"] == "[서버] 0단계 현황 확인" for s in plan)   # 값은 다시 맞춘다


def test_plan_reports_missing_issue_instead_of_creating_by_default():
    plan = pb.plan_restore(EXPORT, TARGET_FIELDS, {}, set())
    assert {"op": "missing_issue", "title": "[서버] 0단계 현황 확인", "source": "alsgur3667/wanted_3_pj#4"} in plan
    assert not any(s["op"] == "add_item" for s in plan if s.get("title") == "[서버] 0단계 현황 확인")


def test_plan_creates_issue_when_allowed():
    plan = pb.plan_restore(EXPORT, TARGET_FIELDS, {}, set(), create_missing=True)
    assert {"op": "create_issue", "title": "[서버] 0단계 현황 확인", "source": "alsgur3667/wanted_3_pj#4",
            "closed": True} in plan


def test_plan_adds_draft_items_as_drafts():
    plan = pb.plan_restore(EXPORT, TARGET_FIELDS, {}, set())
    assert {"op": "add_draft", "title": "회의 준비"} in plan


def test_plan_flags_unknown_select_option():
    fields = {"Status": {"id": "F", "dataType": "SINGLE_SELECT", "options": {"Todo": "O1"}}}
    plan = pb.plan_restore(EXPORT, fields, {"[서버] 0단계 현황 확인": "I_4"}, {"I_4"})
    assert {"op": "missing_option", "field": "Status", "value": "Done", "title": "[서버] 0단계 현황 확인"} in plan


# ---------- 값 변환 ----------

def test_value_payload_by_type():
    assert pb.value_payload({"dataType": "DATE"}, "2026-10-19") == {"date": "2026-10-19"}
    assert pb.value_payload({"dataType": "TEXT"}, "메모") == {"text": "메모"}
    assert pb.value_payload({"dataType": "NUMBER"}, 3) == {"number": 3.0}
    assert pb.value_payload({"dataType": "SINGLE_SELECT", "options": {"Done": "O9"}}, "Done") == {"singleSelectOptionId": "O9"}
    with pytest.raises(pb.BoardError):
        pb.value_payload({"dataType": "SINGLE_SELECT", "options": {}}, "Done")
