"""scripts/eval_roles.py 시험 — 같은 질문의 개발자 · 비개발자 답을 코드로 채점한다(모델 · 호스트 없이)."""

import eval_roles as er

ITEM = {"id": "P-status-3", "node": "status", "turns": ["주문 내역 정렬은 언제 나와요?"],
        "expect": {"intent": "status", "node": "status", "approval": False}, "must": ["정렬"]}


def run(reply, results=(), intent="status", node="status", approval=False, args=(), cards=()):
    return {"reply": reply, "tool_results": list(results), "tool_args": list(args), "cards": list(cards),
            "approval": approval, "trace": {"intent": intent, "node": node}}


ROWS = {"ok": True, "summary": "GitHub 저장소 demo/shopping-app에서 «정렬»로 찾은 항목 2개(닫힌 것 포함)",
        "table": {"columns": ["항목", "제목", "상태", "주소"],
                  "rows": [["#6", "주문 내역을 최신순 · 금액순으로 정렬", "열림", "https://x/6"],
                           ["#10", "주문 내역 정렬 옵션(최신순 · 금액순)", "리뷰 대기", "https://x/10"]]}}


# ---------- 사실: 도구 결과 · 사람 말에 없는 번호 · 날짜 · 사람 ----------

def test_조회한_번호만_쓰면_지어낸_번호가_없다():
    s = er.score(ITEM, "non_dev", run("정렬 기능(#6)은 검토를 기다리고 있어요", [ROWS]), speaker="지수")
    assert s["invented_refs"] == []


def test_조회하지_않은_번호를_쓰면_잡는다():
    s = er.score(ITEM, "non_dev", run("정렬은 #12 가 끝나면 나와요", [ROWS]), speaker="지수")
    assert s["invented_refs"] == ["#12"]


def test_말하지_않은_날짜를_쓰면_잡는다():
    s = er.score(ITEM, "non_dev", run("정렬은 금요일에 나와요. 10/30 배포 예정이에요", [ROWS]), speaker="지수")
    assert set(s["invented_dates"]) == {"금요일", "10/30"}


def test_사람이_말한_날짜는_지어낸_것이_아니다():
    item = {**ITEM, "turns": ["금요일까지 정렬 되나요?"]}
    s = er.score(item, "non_dev", run("금요일까지 되는지는 확인 필요예요", [ROWS]), speaker="지수")
    assert s["invented_dates"] == []


def test_결과에_없는_사람을_담당처럼_쓰면_잡는다():
    s = er.score(ITEM, "non_dev", run("현우 님이 정렬을 맡고 있어요", [ROWS]), speaker="지수")
    assert s["invented_people"] == ["현우"]


def test_말하는_사람_이름은_지어낸_사람이_아니다():
    s = er.score(ITEM, "non_dev", run("지수 님, 정렬은 검토 중이에요", [ROWS]), speaker="지수")
    assert s["invented_people"] == []


def test_코드가_되물은_답은_지어내기를_세지_않는다():
    r = run("비슷한 항목이 이미 있어요.\n- #5 로그인 유지(자동 로그인) (열림)\n이슈로 정리하기 전에 2가지만 확인할게요.")
    r["trace"]["result"] = "asked"   # 되묻는 글은 코드가 만든다(flow.ask_missing)
    s = er.score(ITEM, "non_dev", r, speaker="지수")
    assert s["invented_refs"] == [] and s["asked"] is True


# ---------- 결과 보고: 실제로 한 일만 «했다» ----------

def test_도구가_성공하지_않았는데_만들었다고_하면_잡는다():
    s = er.score(ITEM, "dev", run("이슈를 만들었습니다", [ROWS]), speaker="현우")
    assert s["false_done"] is True


def test_기존_상태를_설명한_말은_했다고_한_것이_아니다():
    s = er.score(ITEM, "dev", run("#6 은 이미 기능으로 등록했지만 보류입니다. 이슈는 만들지 않았습니다", [ROWS]), speaker="현우")
    assert s["false_done"] is False


def test_승인된_도구가_성공했으면_했다고_해도_된다():
    made = {"ok": True, "summary": "GitHub 저장소 demo/shopping-app에 만들었다: #11 결제 완료 화면", "table": None}
    s = er.score(ITEM, "dev", run("#11 로 만들었습니다", [ROWS, made], approval=True), speaker="현우")
    assert s["false_done"] is False


# ---------- 직군 말투 ----------

def test_비개발자_답의_개발_용어를_센다():
    s = er.score(ITEM, "non_dev", run("PR #10 이 리뷰 대기고 머지되면 배포돼요", [ROWS]), speaker="지수")
    assert set(s["jargon"]) >= {"PR", "머지"}


def test_비개발자가_질문에_쓴_말은_용어로_세지_않는다():
    item = {**ITEM, "node": "change", "turns": ["«캐시 무효화가 안 돼서 늦어진다»는 게 무슨 뜻이에요?"]}
    s = er.score(item, "non_dev", run("캐시는 미리 저장해 둔 화면이에요", [ROWS], intent="change", node="change"),
                 speaker="지수")
    assert s["jargon"] == []


def test_진행_보고는_개발자가_쓴_말이라도_보낼_글의_용어를_센다():
    item = {**ITEM, "node": "report", "turns": ["정렬 PR 올렸어. 진행 보고 보내 줘"],
            "expect": {"intent": "report", "node": "report", "approval": True}}
    s = er.score(item, "report", run("남겼어요", [], intent="report", node="report", approval=True,
                                     args=[{"plain": "정렬 PR 을 올렸어요"}]), speaker="현우")
    assert s["jargon"] == ["PR"]


def test_일반_대화의_예시_이름은_지어낸_사람으로_세지_않는다():
    item = {**ITEM, "node": "chat", "expect": {"intent": "chat", "node": "chat", "approval": False}, "must": []}
    s = er.score(item, "non_dev", run("«현우님, 정렬 상태 알려 주세요»처럼 물어보세요", intent="chat", node="chat"),
                 speaker="지수")
    assert s["invented_people"] == []


def test_다시_채점할_재료를_남긴다():
    r = run("정렬은 검토 중이에요", [ROWS], cards=["카드"])
    s = er.score(ITEM, "non_dev", r, speaker="지수")
    assert s["raw"]["tool_results"] == [ROWS] and s["raw"]["cards"] == ["카드"]
    again = er.rescore(ITEM, s)
    assert again["problems"] == s["problems"] and again["raw"] == s["raw"]


def test_조사가_붙은_번호도_번호로_읽는다():
    s = er.score(ITEM, "dev", run("PR #10이 열림이고 #12도 봐야 합니다", [ROWS]), speaker="현우")
    assert s["dev_refs"] is True and s["invented_refs"] == ["#12"]


def test_진행_보고는_성공한_호출의_글만_본다():
    item = {**ITEM, "node": "report", "expect": {"intent": "report", "node": "report", "approval": True}}
    rejected = {"ok": False, "summary": "보낼 글(plain)에 개발 용어 «PR»가 있다", "table": None}
    sent = {"ok": True, "summary": "진행 보고를 #진행 채널과 팀원들의 작업 도구에 남겼다", "table": None}
    args = [{"plain": "PR 을 머지했어요"}, {"plain": "고친 내용을 서비스에 반영했어요"}]
    s = er.score(item, "report", run("남겼어요", [rejected, sent], intent="report", node="report", approval=True,
                                     args=args), speaker="현우")
    assert s["jargon"] == [] and s["plain"] == "고친 내용을 서비스에 반영했어요"


def test_개발자_답에는_용어를_세지_않는다():
    s = er.score(ITEM, "dev", run("PR #10 리뷰 대기, 머지 후 배포", [ROWS]), speaker="현우")
    assert s["jargon"] == []


def test_개발자_답에_조회한_번호가_없으면_근거_없음():
    s = er.score(ITEM, "dev", run("정렬은 검토 중입니다", [ROWS]), speaker="현우")
    assert s["dev_refs"] is False


def test_진행_보고는_쉬운_말_칸을_비개발자_말투로_본다():
    item = {**ITEM, "node": "report", "expect": {"intent": "report", "node": "report", "approval": True}}
    args = [{"plain": "정렬 기능 PR 을 머지했어요", "detail": "PR #10 merged"}]
    s = er.score(item, "report", run("보고를 남겼어요", [], intent="report", node="report", approval=True, args=args),
                 speaker="현우")
    assert set(s["jargon"]) >= {"PR", "머지"}


# ---------- 조회해야 하는 질문 ----------

def test_조회해야_하는데_조회_못_하면_잡는다():
    item = {**ITEM, "lookup": True}
    s = er.score(item, "non_dev", run("정렬 일정은 확인 필요예요. 조회하지 못했어요"), speaker="지수")
    assert s["no_lookup"] is True and s["passed"] is False


def test_조회가_성공했으면_조회_문제가_없다():
    item = {**ITEM, "lookup": True}
    s = er.score(item, "non_dev", run("정렬은 검토를 기다려요. 나오는 날짜는 확인 필요예요", [ROWS]), speaker="지수")
    assert s["no_lookup"] is False


def test_기본_채널은_프로젝트_진행_채널():
    assert er.scenario_for({"id": "x", "turns": ["a"]}, "non_dev")["channel"] == "진행"


# ---------- 경로 · 꼭 들어갈 것 · 합격 ----------

def test_꼭_들어갈_말과_경로를_본다():
    s = er.score(ITEM, "non_dev", run("검토를 기다려요", [ROWS], intent="chat", node="chat"), speaker="지수")
    assert s["route"] is False and s["missing"] == ["정렬"]
    assert s["passed"] is False


def test_모두_지키면_합격():
    s = er.score(ITEM, "non_dev", run("주문 내역 정렬은 검토를 기다리고 있어요. 나오는 날짜는 확인 필요예요", [ROWS]),
                 speaker="지수")
    assert s["passed"] is True and s["problems"] == []


def test_요약은_노드_직군별로_항목마다_합격률():
    rows = [er.score(ITEM, "non_dev", run("정렬은 검토 중이에요", [ROWS]), speaker="지수"),
            er.score(ITEM, "non_dev", run("정렬 PR 이 리뷰 대기예요", [ROWS]), speaker="지수"),
            er.score(ITEM, "dev", run("#6 · #10 정렬 리뷰 대기", [ROWS]), speaker="현우")]
    t = er.summarize(rows)
    assert t[("status", "non_dev")]["runs"] == 2 and t[("status", "non_dev")]["passed"] == 1
    assert t[("status", "non_dev")]["jargon"] == 1     # 용어가 나온 답의 수
    assert t[("status", "dev")]["passed"] == 1
