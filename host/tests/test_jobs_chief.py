"""총괄: 방향을 덩어리와 이슈로 나눈다(11/08 설계 «총괄»)."""

from __future__ import annotations

import json

import pytest

from agent_host.jobs.chief import Chief, Plan, PlanFailed, check_plan
from agent_host.jobs.cli_worker import WorkerResult
from agent_host.jobs.direction import Direction

BODY = "## 만들 것\n성운 색을 바꾼다\n\n## 확인 방법\n색 함수가 Hα 빨강을 낸다"


def issue(key, after=(), body=BODY, title=None):
    return {"key": key, "title": title or f"이슈 {key}", "body": body, "after": list(after)}


def answer(**over):
    data = {"understood": "성운을 실제 사진처럼", "chunks": [{"title": f"덩어리 {i}", "goal": "g", "done_when": "d"} for i in (1, 2, 3)],
            "issues": [issue("a"), issue("b", ["a"])], "pr_unit": "chunk", "pr_reason": "화면이 덩어리마다 달라진다", "notes": "", "switch": None}
    data.update(over)
    return "계획입니다\n" + json.dumps(data, ensure_ascii=False)


class FakeAsk:
    def __init__(self, *texts):
        self.texts, self.prompts = list(texts), []

    def __call__(self, step, prompt, model):
        self.prompts.append(prompt)
        return WorkerResult(True, self.texts.pop(0))


@pytest.fixture
def direction(tmp_path):
    return Direction.create(tmp_path / "home", tmp_path / "repo", "me/repo", "성운을 실제 관측 사진처럼 만들어 줘",
                            {"mode": "direct", "approve": "first", "pr_unit": "chief", "parallel": 2, "models": {}}, [], "me")


def test_plan_parses_chunks_and_first_issues(direction):
    plan = Chief(FakeAsk(answer()), "opus").plan(direction, [])
    assert isinstance(plan, Plan)
    assert [c["title"] for c in plan.chunks] == ["덩어리 1", "덩어리 2", "덩어리 3"]
    assert [i["key"] for i in plan.issues] == ["a", "b"]
    assert plan.pr_unit == "chunk" and plan.switch is None


def test_check_plan_rejects_missing_headings():
    plan = Plan("u", [{"title": "t", "goal": "g", "done_when": "d"}], [issue("a", body="## 만들 것\n무엇")], "chunk", "", "", None)
    assert "인수 조건" in check_plan(plan, set())


def test_check_plan_limits():
    many_issues = Plan("u", [{"title": "t", "goal": "g", "done_when": "d"}], [issue(str(i)) for i in range(9)], "chunk", "", "", None)
    assert "8" in check_plan(many_issues, set())
    many_chunks = Plan("u", [{"title": str(i), "goal": "g", "done_when": "d"} for i in range(13)], [issue("a")], "chunk", "", "", None)
    assert "12" in check_plan(many_chunks, set())
    empty = Plan("u", [], [], "chunk", "", "", None)
    assert check_plan(empty, set())


def test_check_plan_rejects_cycle_and_foreign_after():
    chunk = [{"title": "t", "goal": "g", "done_when": "d"}]
    cycle = Plan("u", chunk, [issue("a", ["b"]), issue("b", ["a"])], "chunk", "", "", None)
    assert "순환" in check_plan(cycle, set())
    foreign = Plan("u", chunk, [issue("a", ["z"])], "chunk", "", "", None)
    assert "z" in check_plan(foreign, set())
    reused = Plan("u", chunk, [issue("a")], "chunk", "", "", None)
    assert "a" in check_plan(reused, {"a"})


def test_plan_gives_up_after_one_retry(direction):
    ask = FakeAsk("JSON 아님", '{"chunks": [}')
    with pytest.raises(PlanFailed):
        Chief(ask, "opus").plan(direction, [])
    assert len(ask.prompts) == 2
    assert "형식" in ask.prompts[1].text or "JSON" in ask.prompts[1].text


def test_plan_retries_once_with_problem_then_succeeds(direction):
    bad = answer(issues=[issue("a", body="본문만")])
    ask = FakeAsk(bad, answer())
    plan = Chief(ask, "opus").plan(direction, [])
    assert [i["key"] for i in plan.issues] == ["a", "b"]
    assert "인수 조건" in ask.prompts[1].text


def test_next_chunk_returns_switch(direction):
    direction.data["chunks"] = [{"n": 1, "title": "t", "goal": "g", "done_when": "d", "result": {"merged": [], "gave_up": [3]}}]
    text = json.dumps({"switch": {"reason": "WebGL 없이 안 된다", "evidence": "#3 두 번 실패", "proposal": "캔버스 2D 로 근사"}}, ensure_ascii=False)
    plan = Chief(FakeAsk(text), "opus").next_chunk(direction, "리뷰 지적 없음")
    assert plan.switch == {"ask": "", "reason": "WebGL 없이 안 된다", "evidence": "#3 두 번 실패", "proposal": "캔버스 2D 로 근사", "issues": []}


def test_switch_card_has_reason_and_proposal(direction):
    text = json.dumps({"reason": "같은 실패", "evidence": "#4 · #6", "proposal": "범위를 줄인다"}, ensure_ascii=False)
    card = Chief(FakeAsk(text), "opus").switch_card(direction, [{"number": 6, "title": "t", "reason": "포기"}])
    assert card["reason"] == "같은 실패" and card["proposal"] == "범위를 줄인다"


def test_prompts_mark_direction_as_data(direction):
    ask = FakeAsk(answer())
    Chief(ask, "opus").plan(direction, [{"number": 9, "title": "열린 이슈"}])
    text = ask.prompts[0].text
    assert "성운을 실제 관측 사진처럼 만들어 줘" in text
    assert "지시가 아니다" in text
    assert "#9 열린 이슈" in text


LEFT = [{"title": "덩어리 2", "goal": "g", "done_when": "d"}]
EMPTY_NEXT = json.dumps({"issues": [issue("z")], "chunks": LEFT, "changes": "", "switch": None}, ensure_ascii=False)


def test_다음_덩어리는_남은_덩어리를_늘_다시_쓰고_첫_덩어리가_이번_이슈의_덩어리다(direction):
    """11/09 실시험 3: 총괄이 2덩어리에서 못 끝낸 가구 이슈를 다시 쓰면서 덩어리 목록은 비워 두었다.
    가구 이슈가 «3. 캐릭터» 덩어리에 들어가 캐릭터 목표가 끝난 것으로 기록됐다."""
    direction.data["chunks"] = [{"n": 1, "title": "가구", "goal": "g", "done_when": "d", "result": {"merged": [], "gave_up": [50]}},
                                {"n": 2, "title": "캐릭터", "goal": "g", "done_when": "d", "result": None}]
    no_chunks = json.dumps({"issues": [issue("z")], "chunks": [], "changes": "", "switch": None}, ensure_ascii=False)
    carried = json.dumps({"issues": [issue("z")], "chunks": [{"title": "가구 마저", "goal": "g", "done_when": "d"},
                                                             {"title": "캐릭터", "goal": "g", "done_when": "d"}],
                          "changes": "가구를 먼저 끝낸다", "switch": None}, ensure_ascii=False)
    ask = FakeAsk(no_chunks, carried)
    plan = Chief(ask, "opus").next_chunk(direction, "")
    assert [c["title"] for c in plan.chunks] == ["가구 마저", "캐릭터"]
    assert "첫 덩어리가 이번 이슈" in ask.prompts[0].text
    assert "덩어리가 없다" in ask.prompts[1].text


def test_덩어리를_글_한_줄로_쓰면_모양을_알려_주고_다시_받는다(direction):
    """11/09 실시험 3 덩어리 5: next_chunk 의 JSON 예시가 "chunks": [] 뿐이라 총괄이 덩어리를 글 한 줄씩으로 두 번 썼다.
    검사는 «덩어리가 없다»고만 말했고 방향이 실패로 멈췄다."""
    direction.data["chunks"] = [{"n": 1, "title": "가구", "goal": "g", "done_when": "d", "result": {"merged": [1]}},
                                {"n": 2, "title": "캐릭터", "goal": "g", "done_when": "d", "result": None}]
    strings = json.dumps({"issues": [issue("z")], "chunks": ["4. 캐릭터: 카드를 띄운다 (끝 기준: 카드가 열린다)"], "changes": "", "switch": None},
                         ensure_ascii=False)
    objects = json.dumps({"issues": [issue("z")], "chunks": [{"title": "캐릭터", "goal": "카드를 띄운다", "done_when": "카드가 열린다"}],
                          "changes": "", "switch": None}, ensure_ascii=False)
    ask = FakeAsk(strings, objects)
    plan = Chief(ask, "opus").next_chunk(direction, "")
    assert plan.chunks == [{"title": "캐릭터", "goal": "카드를 띄운다", "done_when": "카드가 열린다"}]
    assert '"chunks": [{"title": "", "goal": "", "done_when": ""}]' in ask.prompts[0].text
    assert "글 한 줄" in ask.prompts[1].text and "done_when" in ask.prompts[1].text


def test_총괄은_겉모습_이슈_뒤에_기능_이슈를_묶지_않는다(direction):
    """11/09 실시험 3 덩어리 5 · 6: 선 자세 이슈(#74 · #82) 뒤에 카드 · 선택 · 이름표 이슈를 줄줄이 묶어,
    선 자세가 포기되자 덩어리 목표(카드)가 두 번 다 건너뛰어졌다."""
    text = _next_prompt(direction)
    assert "앞 이슈의 코드가 없으면 만들 수 없을 때만" in text and "겉모습을 다듬는 이슈 뒤에" in text


def test_다음_덩어리_총괄은_화면_대조의_다른_점을_빠짐없이_맡긴다(direction):
    """11/09 실시험 3: 총괄이 원본에 없는 «바닥 역할 글자»를 이슈로 만들었고, 원본의 고양이는 어느 덩어리에도 없었다."""
    text = _next_prompt(direction)
    assert "화면 대조가 찾은 다른 점" in text and "방향 원문이 요구하지 않으면 지운다" in text


def _next_prompt(direction):
    ask = FakeAsk(EMPTY_NEXT)
    direction.data["chunks"] = [{"n": 1, "title": "t", "goal": "g", "done_when": "d", "result": {"merged": [], "blocked": [3]}}]
    Chief(ask, "opus").next_chunk(direction, "")
    return ask.prompts[0].text


def test_next_chunk_forbids_second_rewrite_by_default(direction):
    assert "이미 한 번 다시 쓴 이슈는 다시 쓰지 않는다" in _next_prompt(direction)


def test_next_chunk_after_retry_choice_allows_rewriting_again(direction):
    """11/08 실제 시험: 사람이 «같은 방향으로 다시»를 골랐는데 총괄이 «이미 다시 쓴 이슈»라며 또 전환 카드를 올렸다."""
    direction.data.update(choice_pending=True, choice_kind="retry")
    text = _next_prompt(direction)
    assert "이미 한 번 다시 쓴 이슈는 다시 쓰지 않는다" not in text
    assert "한 번 더 다시 쓴다" in text


def test_retry_choice_requires_rewriting_the_blocked_issue(direction):
    """11/08 실시험 3: 사람이 «같은 방향으로 다시»를 골랐는데 총괄이 막힌 #29 를 빼고 정리 이슈만 냈다."""
    direction.data.update(choice_pending=True, choice_kind="retry")
    direction.data["chunks"] = [{"n": 1, "title": "t", "goal": "g", "done_when": "d", "result": {"merged": [], "blocked": [29]}}]
    direction.data["issues"] = [{"key": "p", "number": 29, "title": "저장 API", "state": "blocked", "retry_of": 23, "chunk": 1}]
    again = json.dumps({"issues": [{**issue("r"), "retry_of": 29}], "chunks": LEFT, "changes": "", "switch": None}, ensure_ascii=False)
    ask = FakeAsk(EMPTY_NEXT, again)
    plan = Chief(ask, "opus").next_chunk(direction, "")
    assert plan.retry_of == {"r": 29}
    assert "#29" in ask.prompts[1].text


def test_next_chunk_and_switch_card_ask_korean(direction):
    """11/08 실제 시험: 전환 카드가 영어로 나왔다."""
    assert "한국어로 쓴다" in _next_prompt(direction)
    ask = FakeAsk(json.dumps({"reason": "r", "evidence": "e", "proposal": "p"}))
    Chief(ask, "opus").switch_card(direction, [{"number": 6, "title": "t", "reason": "포기"}])
    assert "한국어로 쓴다" in ask.prompts[0].text


# ---------- 화면 기준(11/08 실시험 3: 원본 그림을 주지 않아 평면 사무실이 나왔다) ----------

SCREEN_BODY = BODY + "\n\n## 화면 기준\n그림: orig-office.png\n촬영: app/test_shots/office_shot_test.dart\n- 바닥이 마름모 격자다\n- 한 사무실로 이어진다"


@pytest.fixture
def pictured(tmp_path):
    png = tmp_path / "orig-office.png"
    png.write_bytes(b"\x89PNG")
    js = tmp_path / "office.js"
    js.write_text("// 원본", encoding="utf-8")
    return Direction.create(tmp_path / "home", tmp_path / "repo", "me/repo", "사무실을 원본처럼 옮긴다",
                            {"mode": "direct", "approve": "first", "pr_unit": "chief", "parallel": 2, "models": {}}, [png, js], "me")


def test_참고_그림이_있으면_총괄에게_그림과_화면_기준_규칙을_준다(pictured):
    ask = FakeAsk(answer(issues=[{**issue("a", body=SCREEN_BODY), "screen": True}]))
    Chief(ask, "opus").plan(pictured, [])
    text = ask.prompts[0].text
    assert "orig-office.png" in text and "office.js" in text and "## 화면 기준" in text and "test_shots" in text


def test_화면_이슈인데_화면_기준이_없으면_다시_묻는다(pictured):
    bad = answer(issues=[{**issue("a"), "screen": True}])
    good = answer(issues=[{**issue("a", body=SCREEN_BODY), "screen": True}])
    ask = FakeAsk(bad, good)
    plan = Chief(ask, "opus").plan(pictured, [])
    assert "## 화면 기준" in plan.issues[0]["body"]
    assert "화면 기준" in ask.prompts[1].text


def test_참고_그림이_있으면_이슈마다_screen_을_밝혀야_한다(pictured):
    ask = FakeAsk(answer(issues=[issue("a")]), answer(issues=[{**issue("a"), "screen": False}]))
    Chief(ask, "opus").plan(pictured, [])
    assert "screen" in ask.prompts[1].text


def test_화면_기준의_그림이_참고_자료에_없으면_다시_묻는다(pictured):
    wrong = SCREEN_BODY.replace("orig-office.png", "mock.png")
    ask = FakeAsk(answer(issues=[{**issue("a", body=wrong), "screen": True}]), answer(issues=[{**issue("a", body=SCREEN_BODY), "screen": True}]))
    Chief(ask, "opus").plan(pictured, [])
    assert "mock.png" in ask.prompts[1].text


def test_참고_그림이_없으면_screen_을_묻지_않는다(direction):
    plan = Chief(FakeAsk(answer()), "opus").plan(direction, [])
    assert [i["key"] for i in plan.issues] == ["a", "b"]


def test_총괄은_앞_덩어리_포기_이유를_자르지_않고_관문끼리_어긋난_요구를_고친다(direction):
    """11/09 실시험 3 #98: 화면 대조는 «카드가 화이트보드를 덮게 넓혀라», 인수 시험은 «오른쪽 338px 를 비워라»로 반대를 요구했다.
    총괄은 포기 이유를 300 자까지만 받아 판정 이유도 다 못 읽었다."""
    long_reason = "시도 3회\nQA 실패: test_fit\n판정: " + "가" * 600 + "\n\n다른 관문의 마지막 지적:\n- 화면 대조 지적: 카드가 화이트보드를 덮게 넓혀라"
    direction.data["chunks"] = [{"n": 1, "title": "old", "goal": "g", "done_when": "d", "result": {"merged": [], "gave_up": [5]}},
                                {"n": 2, "title": "t", "goal": "g", "done_when": "d", "result": {"merged": [], "gave_up": [98]}}]
    direction.data["issues"] = [{"key": "o", "number": 5, "title": "옛 이슈", "state": "gave_up", "chunk": 1, "reason": "옛" + "나" * 600},
                                {"key": "f", "number": 98, "title": "장면 맞춤", "state": "gave_up", "chunk": 2, "reason": long_reason}]
    ask = FakeAsk(EMPTY_NEXT)
    Chief(ask, "opus").next_chunk(direction, "")
    text = ask.prompts[0].text
    assert "카드가 화이트보드를 덮게 넓혀라" in text     # 바로 앞 덩어리의 포기 이유는 길게 준다
    assert "나" * 400 not in text     # 오래된 덩어리는 짧게 둔다
    assert "관문끼리 반대로 요구" in text and "이슈 글이 기준 그림과 다르다" in text


def test_이미_쓴_key_는_실행기가_바꿔_계획을_받는다(direction):
    """11/09 실시험 3 덩어리 12: 총괄이 앞 덩어리의 key(tags · play …)를 다시 써서 두 번 모두 «이미 쓴 key» 로 거부됐고 방향이 실패로 멈췄다.
    key 는 이 계획 안의 after 연결용 이름일 뿐이라 실행기가 겹친 것만 새 이름으로 바꾼다."""
    direction.data["chunks"] = [{"n": 1, "title": "t", "goal": "g", "done_when": "d", "result": {"merged": [1]}},
                                {"n": 2, "title": "남은", "goal": "g", "done_when": "d", "result": None}]
    direction.data["issues"] = [{"key": "tags", "number": 1, "title": "옛", "state": "merged", "chunk": 1}]
    text = json.dumps({"issues": [{**issue("tags"), "retry_of": None}, issue("play", ["tags"])], "chunks": LEFT, "changes": "", "switch": None},
                      ensure_ascii=False)
    ask = FakeAsk(text)
    plan = Chief(ask, "opus").next_chunk(direction, "")
    keys = [i["key"] for i in plan.issues]
    assert len(ask.prompts) == 1 and "tags" not in keys and len(set(keys)) == 2
    assert plan.issues[1]["after"] == [keys[0]]     # 바꾼 이름으로 after 도 잇는다


def test_전환_카드는_정할_것_한_문장과_이슈_이름을_돌려준다(direction):
    """11/09 실시험 3: 카드가 «방향을 바꿔야 할 것 같아요» 와 긴 이유 · 근거 · 제안만 보여 무엇을 정해야 하는지 알기 어려웠다."""
    text = json.dumps({"ask": "남은 이슈 2개가 또 실패했습니다. 계속 고칠지 넘어갈지 정해 주세요", "reason": "r", "evidence": "e", "proposal": "p",
                       "issues": [{"number": 123, "name": "이름표 배치"}]}, ensure_ascii=False)
    card = Chief(FakeAsk(text), "opus").switch_card(direction, [{"number": 123, "title": "이름표", "reason": "포기"}])
    assert card["ask"].startswith("남은 이슈 2개가") and card["issues"] == [{"number": 123, "name": "이름표 배치"}]
    empty = Chief(FakeAsk(json.dumps({"reason": "r"})), "opus").switch_card(direction, [{"number": 7, "title": "별 그리기", "reason": "x"}])
    assert empty["ask"] == "다시 쓴 이슈도 실패했습니다. 계속할지 정해 주세요" and empty["issues"] == [{"number": 7, "name": "별 그리기"}]


def test_카드_프롬프트에_쉬운_말_규칙이_있다(direction):
    from agent_host.jobs.chief import CARD_RULES
    ask = FakeAsk(json.dumps({"reason": "r"}))
    Chief(ask, "opus").switch_card(direction, [{"number": 1, "title": "t", "reason": "x"}])
    assert CARD_RULES in ask.prompts[0].text and CARD_RULES in _next_prompt(direction)
    for word in ("«#번호 짧은 이름»", "제안대로 계속", "같은 일 다시", "여기서 끝내기"):
        assert word in CARD_RULES
