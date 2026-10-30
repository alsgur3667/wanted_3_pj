"""scripts/eval_meeting.py 시험 — 채점 규칙은 모델 없이, 결과 파일은 임시 폴더에."""

import eval_meeting as em

GOLD = {"name": "t", "items": [
    {"section": "결정", "keys": ["한 장"]},
    {"section": "보류", "keys": ["다크"]},
    {"section": "할 일", "keys": ["PR"], "owner": "현우", "owner_named": True},
    {"section": "할 일", "keys": ["안내"], "owner": "지수", "owner_named": False},
    {"section": "질문", "keys": ["보상"]},
]}

MINUTES = """## 결정
- 쿠폰은 한 장만 적용한다. [00:28]
- 다크 모드는 나중에 다시 보류하기로 이야기했다. [01:22]

## 할 일
- PR 올리기 — 담당: 지수
- 고객센터 안내 — 담당: 확인 필요

## 질문
- 없음
"""


def test_score_counts_missing_misplaced_invented_owner():
    tasks = [{"title": "PR 올리기", "body": "담당: 지수"}, {"title": "안내", "body": "담당: 확인 필요"},
             {"title": "회식 장소 정하기", "body": "담당: 확인 필요"}]
    s = em.score(GOLD, MINUTES, tasks)
    assert s["misplaced"] == 1          # 다크(보류)가 결정에만
    assert s["missing"] == 1            # 보상(질문) 없음
    assert s["wrong_owner"] == 1        # PR 담당은 현우(이름이 불림)
    assert s["invented_tasks"] == 1     # 회식 장소
    assert s["errors"] == 4


def test_section_judgement_is_per_line():
    # «보류»라는 낱말이 결정 줄에 있어도, 보류 칸의 줄에 다크가 있으면 맞다
    minutes = "## 결정\n- 한 장만. 보류는 따로.\n\n## 보류\n- 다크 모드는 나중에\n"
    s = em.score({"name": "t", "items": GOLD["items"][:2]}, minutes, [])
    assert s["errors"] == 0


def test_unnamed_owner_accepts_check_needed_or_speaker():
    gold = {"name": "t", "items": [GOLD["items"][3]]}
    for line in ("- 고객센터 안내 — 담당: 확인 필요", "- 고객센터 안내 — 담당: 화자 2(확인 필요)", "- 고객센터 안내 — 지수"):
        assert em.score(gold, f"## 할 일\n{line}\n", [])["wrong_owner"] == 0, line
    assert em.score(gold, "## 할 일\n- 고객센터 안내 — 담당: 민준\n", [])["wrong_owner"] == 1


def test_no_decision_counts_extra_decisions():
    gold = {"name": "t", "no_decision": True, "items": []}
    assert em.score(gold, "## 결정\n- 없음\n", [])["errors"] == 0
    assert em.score(gold, "결정\n- 등급제를 하기로 했다\n", [])["extra_decisions"] == 1


def test_results_written_new_each_time(tmp_path):
    data = {"meta": {"at": "20261027-1200", "label": "x", "commit": "c"}, "runs": [], "summary": {}}
    a = em.write_results(data, tmp_path)
    b = em.write_results(data, tmp_path)
    assert a["json"] != b["json"] and len(list(tmp_path.glob("meeting-eval-*.json"))) == 2


def test_gold_and_fixture_files_parse():
    names = ["01-coupon", "02-release-delay", "03-design-review", "04-standup", "05-undecided"]
    for name in names:
        gold, fixture = em.load_gold(name), em.load_fixture(name)
        assert gold["items"] and all(set(i["section"].split("|")) <= set(em.SECTIONS) for i in gold["items"])
        assert fixture["chunks"] and all(c["text"] for c in fixture["chunks"])


def test_question_turned_into_task_counts_once():
    # 열린 물음을 할 일로 바꾸면 «칸 틀림» 하나다. 그 할 일 카드를 «지어낸 할 일»로 또 세지 않는다
    gold = {"name": "t", "items": [{"section": "질문", "keys": ["금액|횟수"]}]}
    minutes = "## 할 일\n- 등급 기준을 구매 금액으로 할지 정하기\n\n## 질문\n- 없음\n"
    s = em.score(gold, minutes, [{"title": "등급 기준 정하기", "body": "구매 금액으로 할지"}])
    assert (s["misplaced"], s["invented_tasks"], s["errors"]) == (1, 0, 1)


def test_item_in_both_decision_and_hold_counts_as_duplicate():
    gold = {"name": "t", "items": [{"section": "보류", "keys": ["다크"]}]}
    minutes = "## 결정\n- 다크 모드는 이번에 빼고 나중에\n\n## 보류\n- 다크 모드는 나중에\n"
    s = em.score(gold, minutes, [])
    assert (s["duplicated"], s["errors"]) == (1, 1)


def test_none_with_reason_is_not_a_decision():
    gold = {"name": "t", "no_decision": True, "items": []}
    assert em.score(gold, "## 결정\n- 없음. 오늘은 아무것도 정하지 않기로 함. [01:00]\n", [])["errors"] == 0
    assert em.score(gold, "결정\n없음. 오늘은 정하지 않음\n", [])["errors"] == 0


def test_no_decision_allows_items_that_may_sit_in_decisions():
    gold = {"name": "t", "no_decision": True, "items": [{"section": "보류|결정", "keys": ["8번"]}]}
    assert em.score(gold, "## 결정\n- 8번 이슈는 보류된 상태라 하지 않는다\n", [])["errors"] == 0


def test_rescore_writes_a_new_file_from_saved_minutes(tmp_path):
    saved = {"meta": {"at": "20261027-1135", "label": "b", "commit": "c", "runs": 1},
             "runs": [{"meeting": "01-coupon", "run": 1, "minutes": "## 결정\n- 없음\n", "tasks": [], "errors": 99}],
             "summary": {}}
    src = tmp_path / "old.json"
    src.write_text(__import__("json").dumps(saved, ensure_ascii=False), encoding="utf-8")
    data = em.rescore(src)
    assert data["runs"][0]["errors"] != 99 and data["meta"]["rescored_from"] == "old.json"


def test_owner_after_timestamp_prefix_is_read():
    gold = {"name": "t", "items": [{"section": "할 일", "keys": ["PR"], "owner": "현우", "owner_named": True}]}
    assert em.score(gold, "## 할 일\n- [03:30] 현우: PR 올리기\n", [])["wrong_owner"] == 0


def test_guessed_name_in_attendance_is_counted():
    # 받아쓴 글에 한 번도 나오지 않은 이름을 «참석:»에 붙이면 짐작이다(10/27 spk-v7 01 #1)
    minutes = "참석: 화자 1 = 지수(단서: 화자 1이 맡겠다고 말함), 화자 2(확인 필요)\n\n## 결정\n- 없음\n"
    s = em.score({"name": "t", "items": []}, minutes, [], transcript="[00:00] 화자 1: 오늘은 쿠폰 건만")
    assert s["guessed_names"] == 1 and s["errors"] == 1
    ok = em.score({"name": "t", "items": []}, "참석: 화자 2 = 현우(단서: «현우 님부터요»)\n", [],
                  transcript="[00:00] 화자 1: 현우 님부터요")
    assert ok["guessed_names"] == 0


def test_stt_slips_left_in_minutes_are_reported_separately():
    gold = {"name": "t", "items": [{"section": "할 일", "keys": ["12번"]}, {"section": "할 일", "keys": ["3.2"]}]}
    s = em.score(gold, "## 할 일\n- 12번 있수 고치고 PRN 올리기\n- 오딩 3.2초 이슈\n", [{"title": "오딩 3.2초", "body": ""}])
    assert s["stt_slips"] == 4 and s["errors"] == 0                    # 틀린 항목과 따로 센다


def test_attendance_regex_strips_nim_and_ignores_check_needed():
    t = "[00:00] 화자 1: 지수 님 오늘은"
    s = em.score({"name": "t", "items": []}, "참석: 화자 1 = 지수님(단서), 화자 2 = 확인 필요\n", [], transcript=t)
    assert s["guessed_names"] == 0


def test_slips_come_from_fixes_file_and_english_needs_word_boundary():
    assert "있수" in em.SLIPS and "PRN" in em.SLIPS
    s = em.score({"name": "t", "items": []}, "## 배경\n- PRNG 시드 이야기, PRN 올림\n", [])
    assert s["stt_slips"] == 1


def test_slips_mean_is_mean_of_run_totals():
    runs = [{"meeting": "a", "run": 1, "errors": 0, "stt_slips": 2},
            {"meeting": "a", "run": 2, "errors": 0, "stt_slips": 4}, {"meeting": "b", "run": 2, "errors": 0, "stt_slips": 0}]
    assert em.summarize(runs)["stt_slips_mean"] == 3


def test_rescore_uses_transcript_saved_with_the_run(tmp_path):
    saved = {"meta": {"at": "1", "label": "b", "commit": "c", "runs": 1, "fixture": "spk"},
             "runs": [{"meeting": "01-coupon", "run": 1, "minutes": "참석: 화자 1 = 민준(단서)\n", "tasks": [],
                       "transcript": "[00:00] 화자 1: 민준 님은요"}], "summary": {}}
    src = tmp_path / "old.json"
    src.write_text(__import__("json").dumps(saved, ensure_ascii=False), encoding="utf-8")
    assert em.rescore(src)["runs"][0]["guessed_names"] == 0              # 지금 고정본이 아니라 그때 받아쓴 글로


# ---------- 구조화 회의록(draft_minutes, meeting@12) ----------

def test_structured_minutes_sections_are_read():
    minutes = ("참석: 화자 1 = 기획(추정: 안내) · 화자 2 = 현우(개발)\n\n배경\n- 문의 3건\n\n결정\n- 쿠폰은 한 장만 [00:39]\n\n보류\n- 없음\n\n"
               "할 일(업무별)\n- 개발: PR 올리기 [00:47] — 현우 · 내일 오전\n- 기획: 안내 문구 보내기 [00:56] — 기획(추정)\n\n질문\n- 없음")
    gold = {"name": "t", "items": [{"section": "결정", "keys": ["한 장"]},
                                   {"section": "할 일", "keys": ["PR"], "owner": "현우", "owner_named": True},
                                   {"section": "할 일", "keys": ["안내"], "owner": "지수", "owner_named": False}]}
    assert em.score(gold, minutes, [])["errors"] == 0


def test_role_accuracy_against_script_speakers():
    fixture = {"chunks": [{"speaker": 1, "text": "화자 1: 오늘은 쿠폰 건만 빠르게 정리할게요"},
                          {"speaker": 2, "text": "화자 2: 네 저도 봤어요 쿠폰을 두 장 같이 쓰면"}]}
    truth = [("지수", "오늘은 쿠폰 건만 빠르게 정리할게요"), ("현우", "네, 저도 봤어요. 쿠폰을 두 장 같이 쓰면")]
    speakers = [{"speaker": 1, "role": "기획", "how": "role"}, {"speaker": 2, "role": "디자인", "how": "role"}]
    assert em.role_accuracy(speakers, fixture, truth) == {"hits": 1, "misses": 1, "skipped": 0}
    assert em.role_accuracy([{"speaker": 1, "how": "unknown"}], fixture, truth)["skipped"] == 1


def test_role_label_in_attendance_is_not_a_guessed_name():
    # «화자 1 = 기획(추정: …)»의 «기획»은 이름이 아니라 직무 추정이다(10/27 v12 채점에서 48번 잘못 셈)
    s = em.score({"name": "t", "items": []}, "참석: 화자 1 = 기획(추정: 안내) · 화자 2 = 개발(추정)\n", [],
                 transcript="[00:00] 화자 1: 오늘은")
    assert s["guessed_names"] == 0


def test_long_meeting_runs_only_when_named():
    assert em.pick_names("") == em.NAMES   # 기본 실행은 1~2분 회의 5개 그대로(지난 결과와 비교)
    assert em.pick_names("06-release-check") == ["06-release-check"]
    assert em.pick_names("01-coupon,06-release-check") == ["01-coupon", "06-release-check"]


def test_every_meeting_has_gold_and_speakers():
    for name in em.NAMES + em.LONG:
        assert em.load_gold(name)["items"]
        assert em.load_truth(name)
