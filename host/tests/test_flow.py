"""핵심 흐름: 의도 분류 · 빠진 정보 판단 · 노드 정의. 가짜 LLM으로 서버 없이 돈다."""

from __future__ import annotations

import pytest

from agent_host.flow import (CLASSIFY_PROMPT, FIELDS, INTENTS, MISSING_PROMPT, NODES, QUESTIONS, Route, allowed,
                             already_asked, ask_missing, check_missing, classify, parse_missing, parse_route)
from agent_host.llm import FakeLLM, LLMError, TurnEnd

pytestmark = pytest.mark.anyio


# ---------- 의도 분류 ----------

def test_의도는_정확히_아홉_가지():
    """10/26 합침: 팀원 일곱 가지 + 회의 정리(meeting, PRD S2) · 범위 밖(out_of_scope)."""
    assert set(INTENTS) == {"request", "status", "change", "report", "files", "meeting", "out_of_scope", "chat",
                            "unclear"}


def test_기술_설명_요청은_통역으로_간다():
    assert "기술 설명" in INTENTS["change"]


def test_확신도가_낮으면_되묻는다():
    """U-1(10/26 시험): «이거 좀 봐 주세요»가 chat 으로 갔다. 모델이 자신 없다고 하면 unclear 로 되묻는다."""
    low = parse_route('{"intent": "chat", "confidence": 0.4, "reason": "애매"}')
    assert low.intent == "unclear" and "확신도" in low.reason
    assert parse_route('{"intent": "chat", "confidence": 0.9, "reason": "인사"}').intent == "chat"
    assert parse_route('{"intent": "chat", "confidence": "높음", "reason": "x"}').intent == "chat"  # 숫자가 아니면 보지 않는다
    assert "confidence" in CLASSIFY_PROMPT


def test_정상_JSON():
    assert parse_route('{"intent": "request", "reason": "금액 오류"}') == Route("request", "금액 오류")


def test_코드블록과_앞뒤_설명도_읽는다():
    assert parse_route('답:\n```json\n{"intent":"status","reason":"x"}\n```\n끝').intent == "status"


def test_형식_오류는_unclear():
    assert parse_route("모르겠어요").intent == "unclear"
    assert parse_route('{"intent": ').intent == "unclear"


def test_표에_없는_이름은_unclear():
    assert parse_route('{"intent":"bug","reason":"r"}').intent == "unclear"


async def test_분류는_도구_없이_한_번_부르고_말한_사람을_알려_준다():
    llm = FakeLLM([TurnEnd('{"intent":"change","reason":"결정 변경"}', [])])
    route = await classify(llm, "쿠폰 여러 장 같이 쓰게 해 주세요", "지수(비개발자 · 기획)")
    assert route == Route("change", "결정 변경")
    messages, tools = llm.calls[0]
    assert tools == []
    assert "change" in messages[0]["content"] and "request" in messages[0]["content"]
    assert "지수(비개발자 · 기획)" in messages[1]["content"] and "쿠폰 여러 장" in messages[1]["content"]


async def test_분류_중_모델_오류는_그대로_올린다():
    class Broken:
        async def stream(self, messages, tools, meta=None):
            raise LLMError("꺼짐", retryable=True)
            yield  # pragma: no cover

    with pytest.raises(LLMError):
        await classify(Broken(), "안녕", "지수")


# ---------- 빠진 정보 ----------

def test_빠진_정보는_다섯_칸():
    assert set(FIELDS) == set(QUESTIONS) == {"device", "steps", "expected", "screen", "when"}


def test_있는_칸만_빼고_빠진_칸():
    assert parse_missing('{"kind":"bug","present":["screen","expected"]}') == ("bug", ["device", "steps", "when"])


def test_기능_요청은_재현과_빈도를_묻지_않는다():
    """C5(10/26): 기능 · 디자인 요청에 기기까지 물어 «엑셀 내려받기»에도 휴대폰 · PC 를 물었다. 바라는 모습 · 화면만 묻는다."""
    assert parse_missing('{"kind":"feature","present":[]}') == ("feature", ["expected", "screen"])
    assert parse_missing('{"kind":"design","present":["screen"]}') == ("design", ["expected"])


def test_형식이_깨지면_묻지_않고_진행한다():
    assert parse_missing("??") == ("bug", [])
    assert parse_missing('{"kind":"bug","present":"x"}') == ("bug", [])


async def test_빠진_정보_판단은_도구_없이_한_번():
    llm = FakeLLM([TurnEnd('{"kind":"bug","present":["screen"]}', [])])
    kind, missing = await check_missing(llm, "결제 페이지에서 쿠폰 쓰면 금액이 이상해요")
    assert kind == "bug" and missing == ["device", "steps", "when"]   # C5: 버그는 꼭 필요한 세 칸만
    assert llm.calls[0][1] == []


def test_되묻기_문장은_빠진_칸만_묻는다():
    s = ask_missing(["device", "when"])
    assert QUESTIONS["device"] in s and QUESTIONS["when"] in s and QUESTIONS["steps"] not in s


def test_이미_물었는지():
    assert already_asked([{"role": "user"}, {"role": "route", "intent": "request", "asked": ["device"]}])
    assert not already_asked([{"role": "route", "intent": "request", "asked": []}, {"role": "assistant"}])


# ---------- 노드 ----------

def test_의도마다_노드가_있다():
    assert set(NODES) == set(INTENTS)


def test_노드가_허용한_도구만():
    assert allowed(NODES["files"], "fileflow__index_files")
    assert allowed(NODES["request"], "tracker__create_task")
    assert not allowed(NODES["change"], "tracker__create_task")
    assert not allowed(NODES["status"], "tracker__send_progress_report")
    assert not allowed(NODES["chat"], "tracker__list_tasks")


def test_파일_노드는_카드_전용_도구를_뺀_파일_도구를_모두_허용한다():
    from agents.fileflow.agent import AGENT

    names = {f"fileflow__{spec.name}" for spec in AGENT.tool_specs()}
    assert "fileflow__answer_layout" in names
    assert not allowed(NODES["files"], "fileflow__answer_layout")
    assert {n for n in names if allowed(NODES["files"], n)} == names - {"fileflow__answer_layout"}


def test_모든_노드는_근거_없는_일정을_쓰지_않게_한다():
    assert all("조회되지 않은" in node.prompt for node in NODES.values())


def test_되묻기_노드는_원하는_일을_묻는다():
    assert "무엇" in NODES["unclear"].prompt


def test_회의_정리_노드는_결정_보류_할_일로_나누고_이슈는_승인으로():
    node = NODES["meeting"]
    assert all(w in node.prompt for w in ("결정", "보류", "할 일"))
    assert allowed(node, "tracker__create_task") and not allowed(node, "tracker__send_progress_report")


def test_범위_밖_노드는_도구_없이_할_수_있는_일을_알린다():
    assert NODES["out_of_scope"].tools == () and "할 수 있는 일" in NODES["out_of_scope"].prompt


def test_모든_노드에_사실_규칙과_결과_보고_규칙():
    """10/23 · 10/26 시험의 첫째 실패(근거 없는 담당 · 날짜 · 관계를 덧붙임, 하지 않은 일을 했다고 함)를 겨냥."""
    assert all("사실 규칙" in node.prompt and "결과 보고 규칙" in node.prompt for node in NODES.values())


def test_노드_지시문에는_판_번호가_있다():
    """고치기 전 · 뒤를 시나리오 결과로 비교하려면 어느 판으로 돌았는지 남아야 한다."""
    assert all(node.version >= 1 and node.label == f"{node.id}@{node.version}" for node in NODES.values())


@pytest.mark.parametrize("bad", ["NaN", "1.7", '"0.3"', "-0.2", "true"])
def test_확신도가_숫자_0에서_1이_아니면_보지_않는다(bad):
    """NaN 은 비교가 늘 거짓이라 검사를 빠져나가고, 경로 기록에 표준 JSON 이 아닌 NaN 을 남긴다(검토 10/26)."""
    r = parse_route('{"intent": "chat", "confidence": %s, "reason": "x"}' % bad)
    assert r.intent == "chat" and r.confidence is None



# ---------- C5 개선(10/26 기준선: luna 20/29 · 서버 15/29) ----------

def test_버그는_꼭_필요한_세_칸만_묻는다():
    """기대 결과 · 화면은 말에서 뻔하거나 캡처에 있는 일이 많아, 묻지 않고 초안에 «확인 필요»로 적는다."""
    assert parse_missing('{"kind":"bug","present":[]}') == ("bug", ["device", "steps", "when"])


def test_한_번에_두_가지까지만_묻는다():
    s = ask_missing(["device", "steps", "when"])
    assert QUESTIONS["device"] in s and QUESTIONS["when"] in s and QUESTIONS["steps"] not in s
    assert s.startswith("등록하기 전에 2가지만")


def test_되물을_때_비슷한_항목을_먼저_보인다():
    from agent_host.trackers import Item

    s = ask_missing(["expected"], similar=[Item("#3", "상품 상세 이미지를 눌러서 확대하고 싶음", "https://x/3", "열림")])
    assert s.index("#3") < s.index(QUESTIONS["expected"]) and "열림" in s
    # A 정책(10/29): 같은 일인지는 사람이 초안 카드에서 정한다. «새로 만들지 않겠다»고 미리 말하지 않는다
    assert "새로 만들지 않" not in s and "초안 카드" in s


def test_빠진_정보_판단은_말에서_뻔한_것을_있다고_본다():
    assert "뻔하" in MISSING_PROMPT and "버튼" in MISSING_PROMPT


def test_조언_방법_질문은_chat_으로_분류하라고_알려_준다():
    """C-pm-advice-01: «개발 쪽에 어떻게 전달하면 좋을까요?»가 request 로 가서 다섯 가지를 되물었다."""
    assert "어떻게" in CLASSIFY_PROMPT and "chat" in INTENTS and "조언" in INTENTS["chat"]


def test_요청_정리_판5는_묻지_않고_카드까지_간다():
    """A 정책(10/29): 비슷한 이슈가 있어도 «새로 만들까요?»라고 묻지 않고 초안 카드를 띄운다. 같은 일인지는 사람이 카드에서
    정한다(P-request-1 이 #4 를 보고 되물었다). 비슷한 이슈는 코드가 찾아 지시문에 넣으므로 검색 도구는 주지 않는다."""
    node = NODES["request"]
    assert node.label == "request@5" and node.tools == ("tracker__create_task",)
    assert "먼저 묻는다" not in node.prompt and "search_tasks" not in node.prompt and "비슷한 이슈(코드가 찾음)" in node.prompt


def test_비슷한_이슈_묶음():
    from agent_host.flow import similar_block
    from agent_host.trackers import Item

    assert similar_block([]) == "비슷한 이슈(코드가 찾음): 없음"
    lines = similar_block([Item("#2", "쿠폰을 쓰면 배송비까지 할인됨", "u2", "닫힘 · 버그")]).split(chr(10))
    assert lines == ["비슷한 이슈(코드가 찾음):", "- #2 쿠폰을 쓰면 배송비까지 할인됨 (닫힘 · 버그) u2"]


def test_빠진_정보_판단은_디자인과_기능_요청을_가린다():
    """S1-4 «글씨가 너무 작아서»를 bug 로 보고 재현 방법 · 빈도를 물었다. S1-biz «엑셀로 내려받는 기능»에 화면 · 바라는 모습을 또 물었다."""
    assert "글씨" in MISSING_PROMPT and "design" in MISSING_PROMPT
    assert "하고 싶은 일" in MISSING_PROMPT


def test_진행_보고_노드는_글로_확인받지_않고_바로_승인_카드를_띄운다():
    """S3P-dev-progress-01(C5 10/26): 도구 대신 «전송할지 확인해 주세요»라고 글로 물었다. 승인 카드는 도구가 띄운다."""
    assert "바로" in NODES["report"].prompt and NODES["report"].label == "report@4"


def test_진행_보고_노드는_보낼_글의_바꿔_쓰기를_미리_알려_준다():
    """10/27 지시문 녹화: 첫 글에 «PR»이 6번 모두 들어가 코드가 돌려보낸 뒤에야 고쳤다(보고마다 LLM 한 번 더)."""
    from agent_host.plainwords import EXAMPLES
    assert EXAMPLES in NODES["report"].prompt and "detail" in NODES["report"].prompt


def test_진행_답변_노드는_PR_목록도_본다():
    """S3-2(C5 10/26): 리뷰 대기 PR 을 볼 도구가 없었다."""
    assert allowed(NODES["status"], "tracker__list_pulls") and NODES["status"].label == "status@4"
    assert "list_pulls" in NODES["status"].prompt


async def test_분류에_관련_항목을_함께_준다():
    """S4-1: 분류는 이미 정한 결정(#8 보류)을 몰라 «쿠폰 여러 장»을 일반 요청으로 봤다(C5 10/26)."""
    from agent_host.trackers import Item

    llm = FakeLLM([TurnEnd('{"intent":"change","confidence":0.9,"reason":"보류된 결정"}', [])])
    related = [Item("#8", "쿠폰 여러 장 같이 쓰기", "u8", "열림 · 기능, 보류")]
    route = await classify(llm, "쿠폰 여러 장 같이 쓰게 해 주세요", "지수(비개발자)", related=related)
    assert route.intent == "change"
    said = llm.calls[0][0][1]["content"]
    assert "#8 쿠폰 여러 장 같이 쓰기 (열림 · 기능, 보류)" in said
    assert "보류" in CLASSIFY_PROMPT and "change" in CLASSIFY_PROMPT


async def test_분류에_관련_항목_본문_앞부분도_준다():
    """P-change-2(10/27): #5 본문의 «이번 배포 범위는 아니다»를 몰라 6번 모두 새 요청으로 분류했다."""
    from agent_host.trackers import Item

    llm = FakeLLM([TurnEnd('{"intent":"change","confidence":0.9,"reason":"범위 밖으로 정함"}', [])])
    related = [Item("#5", "로그인 유지(자동 로그인)", "u5", "열림 · 기능", note="이번 배포 범위는 아니다.")]
    await classify(llm, "자동 로그인 이번 배포에 꼭 넣어 주세요", "지수(비개발자)", related=related)
    assert "#5 로그인 유지(자동 로그인) (열림 · 기능) — 이번 배포 범위는 아니다." in llm.calls[0][0][1]["content"]


def test_관련_항목은_참고일_뿐_조언_신고를_change로_바꾸지_않는다():
    """C-pm-advice-01(C5 10/26 4차): 관련 쿠폰 항목을 함께 주자 조언 질문이 change 로 갔다."""
    assert "참고" in CLASSIFY_PROMPT and "조언 질문은 관련 항목이 있어도 change 가 아니다" in CLASSIFY_PROMPT


def test_설명해_달라는_부탁은_change로_고르라고_알려_준다():
    """S4-biz-schedule-02(C5 3회 0/3): «왜 일정이 늘어나는지 설명해 달라»가 «결정을 바꿀 때만 change» 규칙 뒤 chat 으로 갔다."""
    assert "왜 일정이 늘어나는지" in CLASSIFY_PROMPT and "설명해 달라" in CLASSIFY_PROMPT


def test_meeting_node_has_save_minutes():
    from agent_host.flow import NODES, allowed

    node = NODES["meeting"]
    assert allowed(node, "tracker__save_minutes") and allowed(node, "tracker__create_task")
    for words in ("녹음 시각", "확인 필요", "save_minutes"):
        assert words in node.prompt
    assert node.version >= 2


def test_meeting_node_v3_rules():
    from agent_host.flow import NODES

    node = NODES["meeting"]
    assert node.version >= 3
    for words in ("배경", "다음에 다시", "보류"):   # «질문이 없으면 없음»은 12판부터 minutes.py 가 지킨다(test_minutes)
        assert words in node.prompt


def test_meeting_node_v4_waiting_answer_goes_to_question():
    from agent_host.flow import NODES

    node = NODES["meeting"]
    assert node.version >= 4
    assert "물어보고 알려 주겠다" in node.prompt and "보류에 넣지 않는다" in node.prompt


def test_meeting_node_v5_one_item_one_place():
    from agent_host.flow import NODES

    node = NODES["meeting"]
    assert node.version >= 5 and "한 항목은 한 칸에만" in node.prompt


def test_meeting_node_v6_owner_only_when_named():
    from agent_host.flow import NODES

    node = NODES["meeting"]
    assert node.version >= 6
    assert "이름이 불린 사람만 담당" in node.prompt and "올린 사람" in node.prompt


def test_meeting_node_v7_speaker_names_and_open_questions():
    from agent_host.flow import NODES

    p = NODES["meeting"].prompt
    assert NODES["meeting"].version >= 7
    for words in ("단서", "짐작하지 않는다",    # 화자 → 이름 잇기(«참석:» · «화자 N(확인 필요)» 모양은 12판부터 minutes.py)
                  "할 일이 아니라 질문", "빠짐없이"):   # 열린 물음 · 결정 빠짐(기준선 10/27)
        assert words in p, words


def test_meeting_node_v8_names_only_from_transcript_and_fixes_slips():
    from agent_host.flow import NODES

    p = NODES["meeting"].prompt
    assert NODES["meeting"].version >= 8
    assert "받아쓴 글에 그 이름이 실제로 나온" in p                    # 구성원 목록에만 있는 이름을 붙이지 않는다
    for fix in ("있수 → 이슈", "PRN → PR", "운영 제재 → 운영체제", "안내문고 → 안내 문구"):
        assert fix in p, fix


def test_meeting_node_v9_decides_one_section_in_order():
    from agent_host.flow import NODES

    p = NODES["meeting"].prompt
    assert NODES["meeting"].version >= 9
    assert p.index("① ") < p.index("② ") < p.index("③ ") < p.index("④ ")


def test_meeting_node_v11_limits_fixes_and_names():
    # 10/27 검토: 받아쓰기 바로잡기가 글 메모에도 걸림 · 목록에만 있는 이름. 10판의 «미루는 말이 있으면 ③»은
    # 05 를 모두 보류로 보내(8.33) 11판에서 뺐다 — 다시 넣지 않게 함께 본다
    from agent_host.flow import NODES

    p = NODES["meeting"].prompt
    assert NODES["meeting"].version >= 11
    for words in ("의견 · 답을 달라는 말은 ④", "받아쓴 글에 그 이름이 실제로 나온",   # 목록에만 있는 이름 · 참석 위치는 12판부터 minutes.py
                  "받아쓴 녹음일 때, 문맥상 말이 안 될 때만 바로잡는다"):
        assert words in p, words
    assert "미루는 말(③의 신호)" not in p


def test_stt_fixes_missing_file_does_not_break_import(tmp_path, monkeypatch):
    from agent_host import flow, prompts

    monkeypatch.setattr(prompts, "ROOT", tmp_path)
    assert flow._stt_fixes() == ""


def test_meeting_node_v12_uses_draft_minutes():
    from agent_host.flow import NODES, allowed

    node = NODES["meeting"]
    p = node.prompt
    assert node.version >= 12 and allowed(node, "tracker__draft_minutes")
    for words in ("tracker__draft_minutes", "quote", "role", "구성원 직함", "how"):
        assert words in p, words
    assert p.index("tracker__draft_minutes") < p.index("tracker__save_minutes")   # 글 회의록은 실패했을 때만


def test_meeting_node_v13_owner_missing_is_still_task():
    from agent_host.flow import NODES

    p = NODES["meeting"].prompt
    assert NODES["meeting"].version >= 13
    assert "담당자 정해지면" in p and "누가 할지는 다음 회의에서" in p and "일 자체를 미룬 것만" in p


def test_진행_답변은_개발자에게도_제목을_준다():
    """10/28 직군별 측정: status@3 «개발자에게는 번호 · 상태 · 링크»에서 개발자 답 12번 중 11번이 일 이름 없이 «#10 · 리뷰 대기»만 줬다."""
    assert "번호 · 제목 · 상태 · 링크" in NODES["status"].prompt and NODES["status"].label == "status@4"


def test_통역은_조회_결과에_없는_담당을_쓰지_않고_개발자에게_번호를_준다():
    """10/28 서버 모델: 통역 실패 11 / 18 중 7건이 비개발자 답에 «현우(개발자)가 작업해야»처럼 담당을 지어냄,
    3건이 개발자 답에 이슈 번호 없음, 2건이 비개발자 답에 «PR»."""
    prompt = NODES["change"].prompt
    assert "담당 · 일정은 조회 결과에 있을 때만" in prompt and "번호" in prompt and "PR → 코드 변경" in prompt
    assert NODES["change"].label == "change@3"


def test_통역은_핵심_낱말_하나로_먼저_찾는다():
    """규칙 ⑤ 뒤 서버 시나리오 S4-1 이 3번 중 2번 실패: «쿠폰 함께 사용»처럼 여러 낱말로 찾아 0건(낱말이 모두 든 항목만 찾는다),
    또는 찾지 않고 지어냄. 통과한 판은 모두 «쿠폰» 한 낱말로 찾았다(10/28)."""
    prompt = NODES["change"].prompt
    assert "핵심 낱말 하나" in prompt and "한 번 더" in prompt


def test_요청_정리는_칸으로_이슈를_만든다():
    """10/28 A: 본문 모양은 코드가 정한다. 모델은 kind 와 fields 만 넣는다."""
    prompt = NODES["request"].prompt
    assert "kind" in prompt and "fields" in prompt and NODES["request"].label == "request@5"


def test_빠진_정보_확인은_한_동작이나_말한_순서를_재현_방법으로_본다():
    """10/28 측정: S1-qa-bug-02 «로그인 버튼을 눌러도 반응이 없습니다 · 매번»에 8번 중 7번 «어떤 순서로 하면 다시 생기나요?»를 물었다.
    P-request-1 «결제하고 완료 화면으로 넘어가면 바로 그래요»에도 steps 가 없다고 했다."""
    assert "로그인 버튼을 눌러도" in MISSING_PROMPT and "넘어가면" in MISSING_PROMPT and "steps" in MISSING_PROMPT


# ---------- 코드 규칙 ①: 글에 기기 · 빈도 낱말이 있으면 묻지 않는다(10/28 서버 모델) ----------

async def test_기기_빈도_낱말이_있으면_모델이_없다고_해도_묻지_않는다():
    """서버 모델(Qwen3-VL-8B AWQ)이 «아이폰 15 사파리 · 매번»을 말한 P-request-1 에 3번 모두 «기기 없음»으로 답했다."""
    llm = FakeLLM([TurnEnd('{"kind":"bug","present":[]}', [])])
    _, missing = await check_missing(llm, "결제 완료 화면에서 주문 번호가 안 보여요. 아이폰 15 사파리에서 매번 그래요.")
    assert missing == ["steps"]


@pytest.mark.parametrize("text, found", [
    ("갤럭시 S23 에서 로그인이 안 돼요", {"device"}),
    ("PC 크롬에서 버튼이 안 눌려요", {"device"}),
    ("Android 14 에서만 그래요", {"device"}),
    ("어제부터 가끔 그래요", {"when"}),
    ("배포 후부터 계속 그래요", {"when"}),
    ("쿠폰 쓰면 금액이 이상해요", set()),
    ("PRice 표시가 이상해요", set()),
    ("윈도우 11 에서 결제가 안 돼요", {"device"}),
    ("윈도우에서만 그래요", {"device"}),
    ("엣지 브라우저에서 안 열려요", {"device"}),
    ("MS Edge 로 열면 깨져요", {"device"}),
    ("edge에서 안 열려요", {"device"}),
    # #129 리뷰(민혁): 기기가 아닌 뜻으로 쓰인 «윈도우 · edge»는 세지 않는다
    ("팝업 윈도우가 안 닫혀요", set()),
    ("edge case에서 결제가 실패해요", set()),
    ("엣지 케이스에서 금액이 틀려요", set()),
])
def test_코드가_찾는_기기_빈도_낱말(text, found):
    from agent_host.flow import seen_in_text
    assert seen_in_text(text) == found


# ---------- 진행 답변 규칙(10/28 서버 모델: «지금 열려 있는 일 전부 알려 줘»를 진행 보고로 6번 모두) ----------

@pytest.mark.parametrize("text, listing", [
    ("지금 열려 있는 일 전부 알려 줘", True),
    ("오늘 새로 올라온 이슈 보여줘", True),
    ("지금 검토 기다리는 거 있어요?", True),
    ("남은 작업 뭐 있어?", True),
    ("열린 이슈 목록 보여 줘", True),
    ("정렬 PR 올렸어. 진행 보고 보내 줘", False),
    ("남은 일 팀에 진행 보고로 남겨 줘", False),
    ("열린 이슈 중에 로그인 버그 이슈로 만들어 줘", False),
    ("쿠폰 쓰면 금액이 이상해요", False),
])
def test_목록을_묻는_말(text, listing):
    from agent_host.flow import asks_list
    assert asks_list(text) is listing


@pytest.mark.parametrize("question, reply, add", [
    ("주문 내역 정렬은 언제 나와요?", "#6 주문 내역 정렬 — 열림", True),
    ("정렬 며칠에 끝나요?", "아직 끝나지 않았어요", True),
    ("정렬은 언제 나와요?", "일정은 확인 필요합니다", False),
    ("정렬은 언제 나와요?", "일정이 아직 정해지지 않았어요", False),
    ("정렬은 언제 나와요?", "10/30 배포 예정이에요", False),
    ("정렬은 언제 나와요?", "11월 2일까지 해요", False),
    ("쿠폰 일은 어디까지 됐어요?", "#8 보류", False),
    ("정렬은 언제 나와요?", "일정은 아직 확인이 필요해요", False),
    # 서버 모델(10/28 재측정): 일정이 아닌 «확인이 필요»를 보고 붙이지 않았다
    ("정렬은 언제 나와요?", "#6 아직 끝나지 않음. 추가로 확인이 필요한 사항이 없습니다.", True),
])
def test_일정을_물었는데_답에_날짜도_확인_필요도_없으면_한_줄_붙인다(question, reply, add):
    """서버 모델이 «언제 나와요?»에 «#6 … — 열림» 한 줄로 끝냈다(P-status-3 개발자 3번 모두). 날짜는 조회 결과에 없다."""
    from agent_host.flow import needs_date_note
    assert needs_date_note(question, reply) is add


# ---------- 코드 규칙 ④: 가리키는 말과 부탁만 있는 짧은 말은 되묻기(10/28 서버 모델) ----------

@pytest.mark.parametrize("text, vague", [
    ("이거 좀 봐 주세요", True),
    ("@매니저 이거 좀 봐 줘", True),
    ("저거 확인해 주실래요?", True),
    ("이것 좀 봐주세요!", True),
    ("이거 좀 봐 주세요. 결제 버튼이 안 눌려요", False),
    ("쿠폰 이거 좀 봐 주세요", False),
    ("이거 언제 돼요?", False),
    ("회의 정리해 줘", False),
])
def test_가리키는_말과_부탁만_있으면_되묻기(text, vague):
    """서버 모델이 «이거 좀 봐 주세요»를 개발자는 요청, 비개발자는 일반 대화로 분류했다(P-unclear-1 · U-1, 3번 모두)."""
    from agent_host.flow import only_pointing
    assert only_pointing(text) is vague


def test_구성원_줄만_뺀다():
    from agent_host.project import without_members
    text = "전담 매니저다.\n구성원: 지수(기획), 현우(개발)\n지금 말하는 사람: 지수(기획).\n작업 도구(사람마다): 지수 Notion, 현우 GitHub o/r\n팀 지침:\n- 쿠폰은 1장"
    assert without_members(text) == "전담 매니저다.\n지금 말하는 사람: 지수(기획).\n팀 지침:\n- 쿠폰은 1장"


def test_되묻는_말에는_이슈라는_말이_없다():
    """빠진 정보 질문은 비개발자에게 가는 고정 문장이다(10/29: 이슈 대신 등록한 문제)."""
    from agent_host.flow import ask_missing
    from agent_host.trackers import Item

    s = ask_missing(["device", "when"], similar=[Item("#2", "쿠폰 금액 오류", "https://x/2", "닫힘")])
    assert "이슈" not in s and "등록하기 전에 2가지만 확인할게요." in s
