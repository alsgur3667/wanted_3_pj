"""docs/flow/prompts/build/build_prompt_viewer.py 시험 — 녹화(LLM 이 받은 것 · 돌려준 것)를 단계 카드로 바꾸는 규칙. 모델 · 호스트 없이."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "docs" / "flow" / "prompts" / "build"))
import build_prompt_viewer as pv  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "host"))
from agent_host.flow import CLASSIFY_PROMPT, MISSING_PROMPT, NODES  # noqa: E402

SPEAKER = {"id": "jisoo", "name": "지수", "role": "non_dev", "title": "기획"}


def node_system(node="status"):
    preset = pv.presets()["non_dev"].system_prompt
    return f"{preset}\n\n당신은 «쇼핑앱» 프로젝트에 붙은 전담 매니저다.\n\n{NODES[node].prompt}"


def call(task, messages, out_text="", out_calls=(), tools=()):
    return {"task": task, "messages": messages, "tools": [{"name": t, "description": "", "parameters": {}} for t in tools],
            "out_text": out_text, "out_calls": list(out_calls)}


def classify(text, related="- #10 주문 내역 정렬 (리뷰 대기)"):
    user = f"말한 사람: 지수(비개발자)\n{text}" + (f"\n\n관련 항목(작업 도구에서 찾음):\n{related}" if related else "")
    return call("flow/classify", [{"role": "system", "content": CLASSIFY_PROMPT}, {"role": "user", "content": user}],
                '{"intent":"status","confidence":0.9,"reason":"진행 질문"}')


def tool_msg(ok=True, summary="열린 PR 1개"):
    return {"role": "tool", "content": json.dumps({"ok": ok, "summary": summary, "table": None}, ensure_ascii=False)}


def status_entry():
    sys_ = node_system()
    user = {"role": "user", "content": "[지수] 검토 기다리는 거 있어요?"}
    ask = {"role": "assistant", "content": None, "tool_calls": [{"function": {"name": "tracker__list_pulls"}}]}
    return {"id": "P-status-2", "role": "non_dev", "speaker": SPEAKER, "turns": ["검토 기다리는 거 있어요?"], "cards": [],
            "trace": {"intent": "status", "node": "status", "result": "ok"}, "reply": "검토 기다리는 코드 변경이 1건 있어요.",
            "calls": [classify("검토 기다리는 거 있어요?"),
                      call("node/status", [{"role": "system", "content": sys_}, user],
                           out_calls=[{"name": "tracker__list_pulls", "arguments": "{}"}], tools=["tracker__list_pulls"]),
                      call("after/tracker.list_pulls", [{"role": "system", "content": sys_}, user, ask, tool_msg()],
                           "검토 기다리는 코드 변경이 1건 있어요.", tools=["tracker__list_pulls"])]}


def kinds(entry):
    return [s["kind"] for s in pv.steps_of(entry)]


def test_진행_답변은_사람_조회_분류_노드_도구_노드_끝():
    assert kinds(status_entry()) == ["사람", "코드 · 조회", "AI · LLM — 의도 분류", "AI · LLM — 진행 답변 노드",
                                     "코드 · 조회", "AI · LLM — 진행 답변 노드", "코드 · 끝"]


def test_LLM_카드에는_지시문_네_겹과_받은_것_돌려준_것이_있다():
    node = [s for s in pv.steps_of(status_entry()) if s["kind"] == "AI · LLM — 진행 답변 노드"][1]
    assert node["layers"] == ["직군 말투(비개발자)", "팀 맥락", f"노드 지시문({NODES['status'].label})", "공통 규칙"]
    assert node["got"][0][1].startswith("성공 — 열린 PR 1개")
    assert node["out"] == [["LLM 이 쓴 글", "검토 기다리는 코드 변경이 1건 있어요."]]


def test_캡처를_붙이면_OCR_카드가_조회_앞에():
    e = {**status_entry(), "images": ["쿠폰 할인 -10,000원"]}
    assert kinds(e)[:3] == ["사람", "AI · OCR", "코드 · 조회"]


def test_녹음을_붙이면_STT_카드가_있고_분류가_없다():
    e = status_entry()
    e = {**e, "audio": ["첫 구간", "둘째 구간"], "calls": e["calls"][1:]}
    ks = kinds(e)
    assert ks[1] == "AI · STT (+ 화자 구분)" and "AI · LLM — 의도 분류" not in ks
    stt = pv.steps_of(e)[1]
    assert stt["blocks"][0][1] == "[00:00] 첫 구간\n[00:30] 둘째 구간"


def test_기록_도구가_성공하면_사이에_승인_카드():
    e = status_entry()
    e["cards"] = ["이슈를 만든다"]
    e["calls"][1]["out_calls"] = [{"name": "tracker__create_task", "arguments": "{}"}]
    assert kinds(e)[3:6] == ["AI · LLM — 진행 답변 노드", "사람 · 승인", "코드 · 기록"]


def test_돌려보낸_도구는_코드_검사_카드():
    e = status_entry()
    e["calls"][2]["messages"][-1] = tool_msg(False, "보낼 글(plain)에 개발 용어 «PR»가 있다")
    assert "코드 · 검사" in kinds(e)


def test_되물은_턴은_되묻는_질문으로_끝난다():
    e = status_entry()
    missing = call("flow/missing", [{"role": "system", "content": MISSING_PROMPT}, {"role": "user", "content": "쿠폰 이상해요"}],
                   '{"kind":"bug","present":[]}')
    e = {**e, "calls": [e["calls"][0], missing], "trace": {"intent": "request", "node": "request", "result": "asked"}}
    assert kinds(e)[-2:] == ["AI · LLM — 빠진 정보 확인", "코드 · 끝"]
    assert pv.steps_of(e)[-1]["title"] == "되묻는 질문을 보낸다"


def test_녹화_정보에는_키를_남기지_않는다(monkeypatch):
    monkeypatch.setenv("SCENARIO_API_KEY", "sk-secret-123")
    meta = pv.recording_meta("try", "gpt-x", None, "none")
    assert "sk-secret" not in json.dumps(meta) and meta["model"] == "gpt-x" and meta["label"] == "try"


def test_페이지에_데이터와_팀이_고치는_설정이_들어간다(tmp_path):
    (tmp_path / "models.yaml").write_text("- role: LLM — 의도 분류\n  when: 늘\n  io: 말 → JSON\n  where: 팀 서버\n  ours: 우리 LLM\n  spare: GPT\n",
                                          encoding="utf-8")
    (tmp_path / "notes.yaml").write_text("findings: []\nnexts: []\n", encoding="utf-8")
    out = tmp_path / "page.html"
    pv.build_page({"meta": {"label": "t", "at": "2026-10-27-1800"}, "entries": [status_entry()]}, out, tmp_path)
    page = out.read_text(encoding="utf-8")
    assert page.startswith("<!doctype html>") and "활용하는 모델" in page
    blob = page.split('<script id="data" type="application/json">')[1].split("</script>")[0]
    data = json.loads(blob.replace("<\\/", "</"))
    assert data["models"][0]["ours"] == "우리 LLM" and data["questions"][0]["count"] == "LLM 3번"


def test_가장_최근_녹화를_고른다(tmp_path):
    for name in ("2026-10-27-1800-a.json", "2026-10-28-0900-b.json", "2026-10-27-2300-c.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    assert pv.latest_recording(tmp_path).name == "2026-10-28-0900-b.json"


def test_질문마다_서비스_전체_흐름의_같은_상황으로_가는_주소가_있다(tmp_path):
    """두 페이지를 잇는다(10/28): 지시문 페이지 질문 → service-explained 페이지 «#flow/상황/직군»."""
    (tmp_path / "models.yaml").write_text("[]\n", encoding="utf-8")
    (tmp_path / "notes.yaml").write_text("findings: []\nnexts: []\n", encoding="utf-8")
    other = {**status_entry(), "id": "P-없는-질문"}
    data = pv.page_data({"meta": {"label": "t", "at": "2026-10-27-1800"}, "entries": [status_entry(), other]}, tmp_path)
    assert data["questions"][0]["flow"] == "status-pr/non_dev" and data["questions"][1]["flow"] == ""


def test_페이지는_공통_토큰을_쓰고_탭은_그대로_디자인은_드롭다운으로_고른다(tmp_path):
    """docs/flow/DESIGN.md(10/28): 세 페이지가 shared/tokens.css 의 글꼴 · 색을 쓴다. 위쪽 탭은 정보 화면 메뉴라 탭으로 둔다
    (오른쪽 위 드롭다운은 portfolio 의 «같은 내용을 다른 디자인으로 보기» 전용)."""
    out = tmp_path / "p.html"
    pv.build_page({"meta": {"label": "t", "at": "2026-10-27-1800"}, "entries": [status_entry()]}, out, tmp_path)
    html = out.read_text(encoding="utf-8")
    assert "/*TOKENS*/" not in html and "Pretendard Variable" in html
    assert 'role="tablist"' in html and '<select id="view"' not in html
    # 오른쪽 위 «디자인»: 같은 단계를 카드 · 표 · 펼치기 · 번호 목록으로(탭과 별개)
    for d in ("flow", "matrix", "docs", "editorial"):
        assert f'<option value="{d}">' in html
    assert "prefers-color-scheme:dark" not in html


def test_올려둔_지시문_페이지는_지금_코드로_다시_만든_것과_같다(tmp_path):
    """지시문 원문 탭은 녹화가 아니라 지금 코드(flow.py · presets)에서 읽는다. 지시문을 고치고 페이지를 다시 만들지 않으면
    올려둔 페이지가 옛 지시문을 보인다(10/28 #143 뒤 통역 3판이 빠짐). 지시문을 고쳤으면 --build-only 로 다시 만든다."""
    rec = pv.latest_recording(pv.OUT_DIR / "recordings")
    built = pv.build_page(json.loads(rec.read_text(encoding="utf-8")), tmp_path / "p.html").read_text(encoding="utf-8")
    committed = (pv.OUT_DIR / "manager-prompts.html").read_text(encoding="utf-8")
    assert built.replace("\r\n", "\n") == committed.replace("\r\n", "\n"), \
        "python docs/flow/prompts/build/build_prompt_viewer.py --build-only 로 다시 만들어 주세요"
