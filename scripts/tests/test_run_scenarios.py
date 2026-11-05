"""scripts/run_scenarios.py 시험 — 채점 규칙은 모델 · 호스트 없이, 실행은 가짜 LLM 과 시험 DB 의 호스트로."""

import json
import sys

import pytest

import run_scenarios as rs

SC = {"id": "D-dev-report-01", "situation": "progress", "expect": {"intent": "report", "node": "report",
      "approval": True}, "must": ["쿠폰", "내일"], "forbid": [".js", "PR #"], "human_check": "말한 것만"}


def run(reply="쿠폰 버그 원인을 찾았고 내일 고칩니다", args=None, approval=True, intent="report", node="report",
        result="ok"):
    return {"reply": reply, "tool_args": args or [], "approval": approval,
            "trace": {"intent": intent, "node": node, "result": result, "ms": 1200, "llm_calls": 2}}


# ---------- 채점 ----------

def test_모두_맞으면_통과():
    s = rs.score(SC, run())
    assert s["passed"] is True and s["failures"] == []
    assert s["checks"] == {"intent": True, "node": True, "approval": True, "result": True, "must": True,
                           "forbid": True}


def test_경로가_다르면_어디가_틀렸는지():
    s = rs.score(SC, run(intent="chat", node="chat", approval=False))
    assert s["passed"] is False
    assert {"intent", "node", "approval"} <= {f.split(":")[0] for f in s["failures"]}


def test_기대_결과가_있으면_본다_되묻기_조용함():
    asked = {**SC, "expect": {"intent": "request", "node": "request", "approval": False, "result": "asked"}}
    assert rs.score(asked, run(intent="request", node="request", approval=False, result="asked"))["passed"]
    assert not rs.score(asked, run(intent="request", node="request", approval=False))["passed"]
    silent = {**SC, "expect": {"intent": None, "node": None, "approval": False, "result": "silent"}, "must": []}
    assert rs.score(silent, {"reply": "", "tool_args": [], "approval": False, "trace": {}})["passed"]
    assert not rs.score(silent, {"reply": "안녕하세요", "tool_args": [], "approval": False, "trace": {}})["passed"]


def test_금지_말은_답과_도구_인자_어디에_나와도_실패():
    s = rs.score(SC, run(args=[{"plain": "쿠폰 내일", "detail": "src/coupon.js 수정"}]))
    assert s["checks"]["forbid"] is False and any(".js" in f for f in s["failures"])


def test_반드시_들어갈_말이_없으면_실패():
    s = rs.score(SC, run(reply="고쳤습니다"))
    assert s["checks"]["must"] is False and any("내일" in f for f in s["failures"])


def test_요약은_노드별_통과율과_실패_목록():
    scores = [rs.score(SC, run()), rs.score({**SC, "id": "X"}, run(node="chat", intent="chat", approval=False))]
    summary = rs.summarize(scores)
    assert summary["total"] == 2 and summary["passed"] == 1
    assert summary["by_node"]["report"] == {"total": 2, "passed": 1}
    assert [f["id"] for f in summary["failed"]] == ["X"]


def test_결과_파일은_json과_사람이_읽는_md(tmp_path):
    scores = [rs.score(SC, run())]
    paths = rs.write_results(tmp_path, "fake", scores, meta={"model": "fake", "flow": "nodes"})
    data = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert data["summary"]["passed"] == 1 and data["meta"]["model"] == "fake"
    md = paths["md"].read_text(encoding="utf-8")
    assert "D-dev-report-01" in md and "통과" in md and "말한 것만" in md   # 사람이 볼 것도 함께


def test_결과를_대시보드에_올린다(tmp_path):
    """--upload: 터널로 연 대시보드(서버 127.0.0.1:8240)에 json 결과를 POST /api/runs 로 보낸다."""
    paths = rs.write_results(tmp_path, "fake", [rs.score(SC, run())], meta={"model": "fake", "flow": "nodes"})
    sent = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"file": "2026-10-26-1400-fake.json"}'

    def opener(req, timeout):
        sent.update(url=req.full_url, method=req.get_method(), type=req.get_header("Content-type"),
                    body=json.loads(req.data.decode("utf-8")), timeout=timeout)
        return Resp()

    assert rs.upload(paths["json"], "http://127.0.0.1:8240/", opener=opener) == "2026-10-26-1400-fake.json"
    assert sent["url"] == "http://127.0.0.1:8240/api/runs" and sent["method"] == "POST"
    assert sent["type"] == "application/json" and sent["body"]["meta"]["label"] == "fake"


# ---------- 가짜 GitHub ----------

API = "https://api.github.com/repos/demo/shopping-app/issues"


def test_가짜_GitHub은_깔아_둔_이슈를_보여_주고_새_이슈에_다음_번호를_준다():
    http = rs.fake_github([{"number": 3, "title": "로그인 버튼"}, {"number": 8, "title": "쿠폰 여러 장"}])
    status, data = http("GET", f"{API}?state=open&per_page=10", {}, None)
    assert status == 200 and [i["number"] for i in data] == [8, 3] and data[1]["html_url"].endswith("/issues/3")
    status, made = http("POST", API, {}, {"title": "쿠폰 금액", "body": "b"})
    assert status == 201 and made["number"] == 9 and made["title"] == "쿠폰 금액"
    status, data = http("GET", f"{API}?state=open&per_page=2", {}, None)
    assert [i["number"] for i in data] == [9, 8]                      # 새것부터, per_page 만큼
    status, c = http("POST", f"{API}/3/comments", {}, {"body": "x"})
    assert status == 201 and "/issues/3#" in c["html_url"]


def test_demo_는_시연_저장소와_같은_이슈_PR을_깐다():
    """docs/demo/README.md 의 저장소(scripts/seed_demo_repo.py DEMO)와 같은 번호 · 상태 · 본문."""
    http = rs.fake_github(*rs.demo_tracker())
    _, opened = http("GET", f"{API}?state=open&per_page=30", {}, None)
    assert [i["number"] for i in opened] == [8, 6, 5, 4, 3]           # 열린 이슈만(PR · 닫힌 것 빼고)
    _, everything = http("GET", f"{API}?state=all&per_page=100", {}, None)
    by = {i["number"]: i for i in everything}
    assert by[2]["state"] == "closed" and "배송비" in by[2]["title"] and "1장만" in by[8]["body"]
    assert "pull_request" in by[10] and by[10]["state"] == "open" and "pull_request" in by[9]
    _, made = http("POST", API, {}, {"title": "쿠폰 금액 오류", "body": "b"})
    assert made["number"] == 11


# ---------- 실행(가짜 LLM · 시험 DB 의 호스트) ----------

def host():
    pytest.importorskip("fastapi")   # 호스트 패키지가 없는 환경에서는 건너뛴다
    sys.path.insert(0, str(rs.HOST))
    from agent_host.llm import FakeLLM, LLMError, ToolCall, TurnEnd

    return FakeLLM, LLMError, ToolCall, TurnEnd


def route(intent, confidence=0.9):
    from agent_host.llm import TurnEnd

    return TurnEnd(json.dumps({"intent": intent, "confidence": confidence, "reason": "r"}), [])


ACC = {"id": "jisoo", "name": "지수", "role": "non_dev", "title": "기획"}


def test_시나리오_하나를_시험_DB의_호스트로_끝까지_돌린다():
    FakeLLM, _, ToolCall, TurnEnd = host()
    sc = {"id": "T", "account": ACC, "situation": "progress", "turns": ["진행 보고 보내 줘"]}
    llm = FakeLLM([route("report"), TurnEnd("", [ToolCall("c1", "tracker__send_progress_report",
                                                            '{"plain": "쿠폰 원인 찾음", "detail": "내일 수정"}')]),
                   TurnEnd("보냈어요", [])])
    out = rs.run_one(sc, llm, "nodes")
    assert out["trace"]["node"] == "report" and out["trace"]["account"] == "jisoo"
    from agent_host.flow import NODES
    assert out["trace"]["prompt_version"] == NODES["report"].label and "보냈어요" in out["reply"]


def test_tracker_가_있으면_말한_사람을_가짜_GitHub에_연결해_돈다():
    FakeLLM, _, ToolCall, TurnEnd = host()
    seen = []

    class Spy(FakeLLM):
        async def stream(self, messages, tools, meta=None):
            seen.append([m.get("content") for m in messages if m.get("role") == "tool"])
            async for part in super().stream(messages, tools, meta):
                yield part

    sc = {"id": "T", "account": {**ACC, "id": "hyunwoo", "role": "dev"}, "situation": "status",
          "turns": ["오늘 새로 올라온 이슈 보여줘"], "tracker": "demo"}
    out = rs.run_one(sc, Spy([route("status"), TurnEnd("", [ToolCall("c1", "tracker__list_tasks", "{}")]),
                              TurnEnd("#3 · #4 가 열려 있어요", [])]), "nodes")
    assert out["trace"]["node"] == "status"
    assert any("상품 상세 이미지" in str(c) and "#8" in str(c) for c in seen[-1])


def test_캡처를_붙이면_이미지_속_글자가_모델에_간다():
    FakeLLM, _, _, TurnEnd = host()
    sc = {"id": "T", "account": ACC, "situation": "bug", "turns": ["쿠폰 쓰면 금액이 이상해요"],
          "images": [{"file": "docs/demo/captures/01-checkout-coupon.png", "text": "쿠폰 할인 (5,000원 쿠폰) -10,000원"}]}
    llm = FakeLLM([route("request"), TurnEnd('{"kind": "bug", "present": []}', [])])
    out = rs.run_one(sc, llm, "nodes")
    assert "-10,000원" in llm.calls[0][0][1]["content"] and out["trace"]["result"] == "asked"


def test_모델이_꺼져_있으면_error로_끝난다():
    _, LLMError, _, _ = host()

    class Off:
        async def stream(self, messages, tools, meta=None):
            raise LLMError("모델 서버(127.0.0.1:8210)에 연결할 수 없다", retryable=True)
            yield  # pragma: no cover

    sc = {"id": "T", "account": ACC, "situation": "error", "turns": ["쿠폰 버그 있어요"], "model": "off"}
    out = rs.run_one(sc, Off(), "nodes")
    assert out["trace"]["result"] == "error" and "8210" in out["reply"]


def test_팀_채팅에서_매니저를_부르지_않으면_조용하다():
    FakeLLM, _, _, _ = host()
    sc = {"id": "T", "account": ACC, "situation": "team_chat", "channel": "팀 채팅", "turns": ["오늘 점심 뭐 먹어요?"]}
    llm = FakeLLM([])
    out = rs.run_one(sc, llm, "nodes")
    assert out["reply"] == "" and out["trace"] == {} and llm.calls == []


def test_여러_턴은_한_대화에서_차례로_말한다():
    FakeLLM, _, ToolCall, TurnEnd = host()
    sc = {"id": "T", "account": ACC, "situation": "bug", "tracker": "demo",
          "turns": ["결제 페이지에서 쿠폰 쓰면 금액이 이상해요", "아이폰이고 매번 그래요"]}
    llm = FakeLLM([route("request"), TurnEnd('{"kind": "bug", "present": []}', []),
                   route("request"), TurnEnd("", [ToolCall("c1", "tracker__create_task", '{"title": "쿠폰 금액", "body": "b"}')]),
                   TurnEnd("초안을 만들었어요", [])])
    out = rs.run_one(sc, llm, "nodes")
    assert out["approval"] is True and out["trace"]["result"] == "ok" and "#11" in json.dumps(out["tool_results"], ensure_ascii=False)


def test_파일_정리_승인은_자동으로_하지_않고_기록도_시험_폴더에만():
    """F-1 같은 시나리오가 실제 PC 파일을 옮기지 않게: 작업 도구(tracker) 카드만 자동 승인, 그 밖은 거절."""
    import os

    FakeLLM, _, ToolCall, TurnEnd = host()
    before = os.environ.get("FILEFLOW_JOURNAL")
    seen = {}

    class Spy(FakeLLM):
        async def stream(self, messages, tools, meta=None):
            seen.setdefault("journal", os.environ.get("FILEFLOW_JOURNAL"))
            async for part in super().stream(messages, tools, meta):
                yield part

    sc = {"id": "T", "account": ACC, "situation": "files", "turns": ["다운로드 폴더 정리해 줘"]}
    llm = Spy([route("files"), TurnEnd("", [ToolCall("c1", "fileflow__apply_plan", '{"plan_id": "p1"}')]),
               TurnEnd("정리 계획을 보여 드렸어요", [])])
    out = rs.run_one(sc, llm, "nodes")
    assert not any(name.startswith("fileflow.") for name in out["approved"])
    assert seen["journal"] and "FileFlow" not in seen["journal"]
    assert os.environ.get("FILEFLOW_JOURNAL") == before


def test_병합된_PR은_병합으로_보인다():
    """trackers._github_state 는 merged_at 으로 «PR 병합»을 가린다. 없으면 #9 가 «PR 닫힘»으로 보였다(검토 10/26)."""
    host()
    from agent_host.trackers import _github_state

    http = rs.fake_github(*rs.demo_tracker())
    _, everything = http("GET", f"{API}?state=all&per_page=100", {}, None)
    by = {i["number"]: i for i in everything}
    assert _github_state(by[9]) != _github_state(by[10]) and "병합" in _github_state(by[9])


def test_호스트가_오류로_답하면_조용함으로_채점하지_않고_멈춘다(monkeypatch):
    """요청이 401 · 422 로 끝나면 답 · 경로 기록이 비어 E-2(silent)가 통과로 나왔다(검토 10/26)."""
    FakeLLM, _, _, _ = host()
    monkeypatch.setenv("AGENT_HOST_BIND", "0.0.0.0")      # 서버 PC 셸에 남은 값이어도 시험 호스트는 토큰을 요구하지 않는다
    sc = {"id": "T", "account": ACC, "situation": "team_chat", "channel": "팀 채팅", "turns": ["점심 뭐 먹어요?"]}
    assert rs.run_one(sc, FakeLLM([]), "nodes")["trace"] == {}
    bad = {**sc, "account": {**ACC, "role": "boss"}}
    with pytest.raises(RuntimeError, match="422"):
        rs.run_one(bad, FakeLLM([]), "nodes")


def test_노드가_없는_시나리오도_결과_파일을_쓴다(tmp_path):
    """E-1 · E-2 는 기대 노드가 null 이다. 노드별 표를 정렬하다 None 과 글자를 비교해 결과를 잃었다(10/26 실제 실행)."""
    silent = {**SC, "id": "E-2", "expect": {"intent": None, "node": None, "approval": False, "result": "silent"},
              "must": []}
    scores = [rs.score(SC, run()), rs.score(silent, {"reply": "", "tool_args": [], "approval": False, "trace": {}})]
    paths = rs.write_results(tmp_path, "x", scores, meta={"model": "m", "flow": "nodes"})
    md = paths["md"].read_text(encoding="utf-8")
    assert "| (흐름 없음) | 1 / 1 |" in md and "| report | 1 / 1 |" in md



def test_승인_카드_내용도_들어갈_말로_본다():
    """S1-2: 비슷한 #2 는 승인 카드에 붙는데(트래커 미리보기), 채점이 답 · 도구 인자만 봐서 실패로 셌다(C5 10/26)."""
    sc = {**SC, "must": ["#2"], "forbid": []}
    out = run(reply="초안을 만들었어요")
    assert not rs.score(sc, out)["passed"]
    assert rs.score(sc, {**out, "cards": ["할 일을 만든다 — 비슷한 항목 #2 쿠폰을 쓰면 배송비까지 할인됨(닫힘)"]})["passed"]


def test_들어갈_말과_금지_말은_세로줄로_여러_표기를_받는다():
    """S1-qa-bug-02: «Android 14»로 옮긴 것을 «안드로이드» 없음으로 셌다."""
    sc = {**SC, "must": ["안드로이드|Android", "내일"], "forbid": ["PR #|풀 리퀘스트"]}
    assert rs.score(sc, run(reply="Android 14 로그인 버그, 내일 고침"))["passed"]
    assert not rs.score(sc, run(reply="Android 내일 풀 리퀘스트 올림"))["passed"]


def test_가짜_GitHub은_열린_PR_목록에_답한다():
    http = rs.fake_github(*rs.demo_tracker())
    status, pulls = http("GET", "https://api.github.com/repos/demo/shopping-app/pulls?state=open&per_page=10", {}, None)
    assert status == 200 and [p["number"] for p in pulls] == [10] and pulls[0]["draft"] is False


def test_가짜_GitHub은_라벨도_돌려준다():
    http = rs.fake_github(*rs.demo_tracker())
    _, everything = http("GET", "https://api.github.com/repos/demo/shopping-app/issues?state=all&per_page=100", {}, None)
    by = {i["number"]: i for i in everything}
    assert {"name": "보류"} in by[8]["labels"]


def test_여러_번_돌린_결과를_시나리오별_통과_횟수와_평균으로_묶는다(tmp_path):
    """같은 판도 실행마다 ±2 흔들린다(C5 10/26). 개선인지 흔들림인지 보려면 여러 번 돌려 묶는다."""
    a = {**SC, "id": "A"}
    b = {**SC, "id": "B"}
    runs = []
    for passed_b in (True, False, True):
        scores = [rs.score(a, run()), rs.score(b, run() if passed_b else run(reply="없음"))]
        runs.append(json.loads(rs.write_results(tmp_path, f"r{len(runs)}", scores, {"model": "m", "flow": "nodes"})["json"]
                               .read_text(encoding="utf-8")))
    agg = rs.aggregate(runs)
    assert agg["runs"] == 3 and agg["mean"] == 5 / 3 and (agg["min"], agg["max"]) == (1, 2)
    assert agg["by_id"]["A"] == 3 and agg["by_id"]["B"] == 2
    md = rs.aggregate_md({"m": agg}, ["A", "B"])
    assert "| A | 3/3 |" in md and "| B | 2/3 |" in md and "1.67" in md


def test_녹음을_붙이면_받아쓴_글이_회의_정리로_간다():
    import shutil

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg 가 없다")
    FakeLLM, _, _, TurnEnd = host()
    sc = {"id": "T", "account": ACC, "situation": "meeting", "channel": "팀 채팅", "turns": ["@매니저 회의 정리해 줘"],
          "audio": {"name": "회의.m4a", "transcript": ["쿠폰은 한 장만 쓰기로 해요", "(확인 필요)"]}}
    llm = FakeLLM([TurnEnd("회의록을 정리했어요", [])])
    out = rs.run_one(sc, llm, "nodes")
    assert out["trace"]["intent"] == "meeting" and out["trace"]["node"] == "meeting"
    sent = llm.calls[0][0][-1]["content"]
    assert "[00:00] 쿠폰은 한 장만 쓰기로 해요" in sent and "[00:30 ~ " in sent and "확인 필요: 받아쓰지 못함" in sent


# ---------- 모델 고르기(SCENARIO_LLM=cli, 11/05) ----------

def test_cli를_고르면_키가_없어도_된다():
    make, meta = rs.llm_factory({"SCENARIO_LLM": "cli", "LLM_CLI_MODEL": "haiku"}, which=lambda _: "C:/x/claude.exe")
    assert meta["model"] == "claude-cli/haiku" and meta["base_url"] == "내 PC" and make().model == "claude-cli/haiku"


def test_cli를_못_찾으면_None이다():
    assert rs.llm_factory({"SCENARIO_LLM": "cli"}, which=lambda _: None) is None


def test_cli가_아니면_지금_규칙이다():
    assert rs.llm_factory({}) is None
    make, meta = rs.llm_factory({"SCENARIO_API_KEY": "k", "SCENARIO_MODEL": "m"})
    assert meta == {"model": "m", "base_url": "openai", "reasoning_effort": None} and make().model == "m"


# ---------- 진행 로그(11/05): 파일만 봐도 진행률 · 남은 시간을 안다 ----------

def test_진행_로그는_항목마다_한_줄을_남기고_남은_시간을_어림한다(tmp_path):
    now = [100.0]
    log = rs.ProgressLog(tmp_path, "roles-x", total=4, at="2026-11-05-1200", clock=lambda: now[0])
    now[0] = 110.0
    log.add("P-a dev", True)
    now[0] = 120.0
    log.add("P-b dev", False, "빠짐: 말")
    rows = [json.loads(line) for line in log.path.read_text(encoding="utf-8").splitlines()]
    assert log.path.name == "2026-11-05-1200-roles-x.progress.jsonl"
    assert rows[0]["done"] == 1 and rows[0]["total"] == 4 and rows[0]["item"] == "P-a dev" and rows[0]["passed"] is True
    assert rows[1]["done"] == 2 and rows[1]["passed_so_far"] == 1 and rows[1]["elapsed_sec"] == 20.0
    assert rows[1]["eta_sec"] == 20.0 and rows[1]["note"] == "빠짐: 말" and "at" in rows[1]
