"""호스트 API: FastAPI TestClient + 가짜 LLM."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_host.api import create_app
from agent_host.llm import FakeLLM, ToolCall, TurnEnd

HOST = Path(__file__).resolve().parent.parent
H = {"X-Agent-Host": "1"}


class FakeTeamSource:
    def __init__(self, text=None):
        self.text = text or TEAM_YAML

    def fetch(self, repo, path):
        assert path == ".agency/team.yaml"
        return self.text


TEAM_YAML = """team: 쇼핑앱팀
members:
  - id: jisoo
    name: 지수
    role: non_dev
  - id: hyunwoo
    name: 현우
    role: dev
"""


def make_client(tmp_path, script=(), team_source=None, env=None, http=None):
    llm = FakeLLM(list(script))
    kwargs = {"tracker_http": http} if http else {}
    app = create_app(HOST, llm, tmp_path / "host.db", team_source=team_source or FakeTeamSource(),
                     tracker_env=env or {}, **kwargs)
    return TestClient(app, base_url="http://127.0.0.1:8765"), llm


def as_(account: str) -> dict:
    return {**H, "X-Agency-Account": account}


def sse_events(response) -> list[tuple[str, dict]]:
    events, kind = [], None
    for line in response.iter_lines():
        if line.startswith("event: "):
            kind = line[len("event: "):]
        elif line.startswith("data: "):
            events.append((kind, json.loads(line[len("data: "):])))
    return events


def test_헤더_없는_요청은_403(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.get("/agents").status_code == 403
    assert client.post("/approvals/x", json={"approve": True}).status_code == 403


def test_다른_사이트_Origin은_CORS_허용_안됨(tmp_path):
    client, _ = make_client(tmp_path)
    preflight = {"Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "X-Agent-Host"}
    evil = client.options("/agents", headers={"Origin": "https://evil.example", **preflight})
    assert "access-control-allow-origin" not in evil.headers
    local = client.options("/agents", headers={"Origin": "http://localhost:5173", **preflight})
    assert local.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_다른_Host_헤더는_거부한다_DNS_리바인딩(tmp_path):
    """evil.example이 127.0.0.1을 가리키게 바뀌면 그 페이지는 같은 출처라 헤더를 붙일 수 있다."""
    client, _ = make_client(tmp_path)
    r = client.get("/agents", headers={**H, "Host": "evil.example:8765"})
    assert r.status_code == 400
    assert client.get("/agents", headers={**H, "Host": "localhost:8765"}).status_code == 200


def test_health는_헤더_없이_된다(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.get("/health").json() == {"ok": True, "service": "agent-host"}


def test_agents는_fileflow와_필수_설정_누락을_보여준다(tmp_path):
    client, _ = make_client(tmp_path)
    body = client.get("/agents", headers=H).json()
    agent = next(a for a in body["agents"] if a["id"] == "fileflow")
    assert agent["name"] == "파일 정리기"
    assert agent["settings"][0]["key"] == "roots" and agent["settings"][0]["type"] == "folders"
    assert agent["missing"] == ["roots"]
    assert body["failures"] == {}


def test_설정_저장과_검증(tmp_path):
    client, _ = make_client(tmp_path)
    bad = client.put("/agents/fileflow/settings", headers=H, json={"values": {"roots": [str(tmp_path / "없음")]}})
    assert bad.status_code == 422 and "폴더가 없다" in bad.json()["detail"]
    ok = client.put("/agents/fileflow/settings", headers=H, json={"values": {"roots": [str(tmp_path)]}})
    assert ok.status_code == 200 and ok.json()["missing"] == []
    assert client.put("/agents/ghost/settings", headers=H, json={"values": {}}).status_code == 404


def test_프리셋_목록(tmp_path):
    client, _ = make_client(tmp_path)
    ids = [p["id"] for p in client.get("/presets", headers=H).json()]
    assert set(ids) == {"dev", "non_dev"}


def test_메시지_SSE_이벤트_순서(tmp_path):
    client, _ = make_client(tmp_path, [TurnEnd("안녕하세요", [])])
    conv = client.post("/conversations", headers=H, json={"preset_id": "non_dev"}).json()
    with client.stream("POST", f"/conversations/{conv['id']}/messages", headers=H,
                       json={"text": "안녕", "preset_id": "non_dev"}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        events = sse_events(r)
    assert [k for k, _ in events] == ["text_delta"] * 3 + ["done"]
    assert "".join(d["text"] for k, d in events if k == "text_delta") == "안녕하세요"


def test_승인_흐름_SSE(tmp_path):
    root = tmp_path / "data"
    (root / "dl").mkdir(parents=True)
    (root / "dl" / "a.pdf").write_text("x", encoding="utf-8")
    script = [TurnEnd("", [ToolCall("c1", "fileflow__plan_organize", json.dumps({"folder": str(root / "dl")}))]), TurnEnd("계획을 만들었어요", [])]
    client, llm = make_client(tmp_path, script)
    client.put("/agents/fileflow/settings", headers=H, json={"values": {"roots": [str(root)]}})
    conv = client.post("/conversations", headers=H, json={"preset_id": "non_dev"}).json()

    with client.stream("POST", f"/conversations/{conv['id']}/messages", headers=H,
                       json={"text": "계획", "preset_id": "non_dev"}) as r:
        first = sse_events(r)
    plan_id = first[1][1]["summary"].split()[1].rstrip(":")
    llm.script += [
        TurnEnd("", [ToolCall("c2", "fileflow__apply_plan", json.dumps({"plan_id": plan_id}))]),
        TurnEnd("정리했어요", []),
    ]

    seen = []
    with client.stream("POST", f"/conversations/{conv['id']}/messages", headers=H,
                       json={"text": "실행", "preset_id": "non_dev"}) as r:
        kind = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                kind = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                seen.append(kind)
                if kind == "approval_request":
                    assert not (root / "dl" / "Documents").exists()
                    ok = client.post(f"/approvals/{data['approval_id']}", headers=H, json={"approve": True})
                    assert ok.status_code == 200
    assert seen == ["tool_call", "approval_request", "tool_result", "text_delta", "text_delta", "text_delta", "done"]
    assert (root / "dl" / "Documents" / "a.pdf").exists()


def test_모르는_승인_id는_404(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.post("/approvals/없음", headers=H, json={"approve": True}).status_code == 404


@pytest.mark.parametrize("note, want", [("  사진은 두고 ", "사진은 두고"), ("   ", None), (None, None),
                                        ("가" * 2100, "가" * 2000)],
                         ids=["strip", "blank", "missing", "cap"])
def test_승인_결정의_고칠_말을_다듬어_넘긴다(tmp_path, monkeypatch, note, want):
    from agent_host.approvals import ApprovalBroker
    seen = []
    monkeypatch.setattr(ApprovalBroker, "resolve",
                        lambda self, approval_id, approve, note=None: seen.append((approval_id, approve, note)) or True)
    client, _ = make_client(tmp_path)
    body = {"approve": False} if note is None else {"approve": False, "note": note}
    assert client.post("/approvals/a1", headers=H, json=body).status_code == 200
    assert seen == [("a1", False, want)]


def test_대화_목록과_메시지_조회(tmp_path):
    client, _ = make_client(tmp_path, [TurnEnd("답", [])])
    conv = client.post("/conversations", headers=H, json={"preset_id": "non_dev"}).json()
    with client.stream("POST", f"/conversations/{conv['id']}/messages", headers=H,
                       json={"text": "질문", "preset_id": "non_dev"}) as r:
        sse_events(r)
    listed = client.get("/conversations", headers=H).json()
    assert listed[0]["id"] == conv["id"] and listed[0]["title"] == "질문"
    detail = client.get(f"/conversations/{conv['id']}", headers=H).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert client.get("/conversations/없음", headers=H).status_code == 404


def test_없는_대화와_프리셋은_거부(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.post("/conversations/없음/messages", headers=H, json={"text": "a", "preset_id": "non_dev"}).status_code == 404
    assert client.post("/conversations", headers=H, json={"preset_id": "ghost"}).status_code == 422


# --- 계정 · 프로젝트 · 채널 · 팀 채팅 ---


def shop(client, account="hyunwoo") -> dict:
    return next(p for p in client.get("/projects", headers=as_(account)).json() if p["name"] == "쇼핑앱")


def say(client, conv_id, text, account, preset="non_dev"):
    with client.stream("POST", f"/conversations/{conv_id}/messages", headers=as_(account),
                       json={"text": text, "preset_id": preset}) as r:
        return sse_events(r)


def test_데모_계정_세_명이_있다(tmp_path):
    client, _ = make_client(tmp_path)
    accounts = client.get("/accounts", headers=H).json()
    assert [(a["name"], a["role"]) for a in accounts] == [("지수", "non_dev"), ("현우", "dev"), ("서연", "non_dev")]


def test_프로젝트는_계정을_골라야_보이고_내가_속한_것만_보인다(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.get("/projects", headers=H).status_code == 401
    assert client.get("/projects", headers=as_("ghost")).status_code == 401
    assert [p["name"] for p in client.get("/projects", headers=as_("hyunwoo")).json()] == ["쇼핑앱", "사내 예약 시스템"]
    assert [p["name"] for p in client.get("/projects", headers=as_("jisoo")).json()] == ["쇼핑앱"]
    project = shop(client)
    assert [c["name"] for c in project["channels"]] == ["요청", "회의", "개발", "진행"]
    assert project["team_chat_id"]


def test_프로젝트를_만들면_만든_사람도_구성원이다(tmp_path):
    client, _ = make_client(tmp_path)
    made = client.post("/projects", headers=as_("seoyeon"), json={"name": "디자인 시스템", "members": ["jisoo"]})
    assert made.status_code == 201
    body = made.json()
    assert [m["id"] for m in body["members"]] == ["jisoo", "seoyeon"]
    assert "디자인 시스템" in [p["name"] for p in client.get("/projects", headers=as_("jisoo")).json()]


def test_프로젝트_검사(tmp_path):
    client, _ = make_client(tmp_path)
    bad = [{"name": " "}, {"name": "가" * 31}, {"name": "a", "members": ["ghost"]}]
    for body in bad:
        assert client.post("/projects", headers=as_("jisoo"), json=body).status_code == 422, body
    assert client.post("/projects", headers=H, json={"name": "a"}).status_code == 401


def test_프로젝트를_고친다(tmp_path):
    client, _ = make_client(tmp_path)
    project = shop(client)
    changed = client.put(f"/projects/{project['id']}", headers=as_("hyunwoo"),
                         json={"name": "쇼핑앱", "guide": "짧게", "members": ["jisoo"]}).json()
    assert changed["guide"] == "짧게" and [m["id"] for m in changed["members"]] == ["jisoo", "hyunwoo"]
    assert client.put("/projects/없음", headers=as_("hyunwoo"), json={"name": "a"}).status_code == 404


def test_프로젝트에_채널을_추가하고_중복은_거부한다(tmp_path):
    client, _ = make_client(tmp_path)
    project = shop(client)
    made = client.post(f"/projects/{project['id']}/channels", headers=H, json={"name": "#디자인"})
    assert made.status_code == 201 and made.json()["name"] == "디자인"
    assert client.post(f"/projects/{project['id']}/channels", headers=H, json={"name": "디자인"}).status_code == 409
    assert client.post(f"/projects/{project['id']}/channels", headers=H, json={"name": " "}).status_code == 422
    assert client.post("/projects/없음/channels", headers=H, json={"name": "a"}).status_code == 404


def test_보관소_종류와_토큰_준비_여부(tmp_path):
    client, _ = make_client(tmp_path, env={"NOTION_TOKEN": "n"})
    kinds = {k["id"]: k["ready"] for k in client.get("/trackers", headers=H).json()}
    assert kinds == {"none": True, "github": False, "jira": False, "notion": True, "confluence": False, "slack": False}


def test_채널에_말하면_작성자가_남고_매니저가_답한다(tmp_path):
    client, llm = make_client(tmp_path, [TurnEnd("접수했어요", [])])
    channel = shop(client)["channels"][0]
    say(client, channel["id"], "버튼이 안 눌려요", "jisoo")
    messages = client.get(f"/conversations/{channel['id']}", headers=H).json()["messages"]
    assert messages[0] == {"role": "user", "content": "버튼이 안 눌려요", "author": "jisoo"}
    assert messages[1]["role"] == "assistant"
    system, user = llm.calls[0][0][0]["content"], llm.calls[0][0][1]
    assert "«쇼핑앱» 프로젝트" in system and "지금 말하는 사람: 지수(비개발자 · 기획)" in system
    assert user == {"role": "user", "content": "[지수] 버튼이 안 눌려요"}


def test_팀_채팅은_저장만_하고_매니저는_불렀을_때만_답한다(tmp_path):
    client, llm = make_client(tmp_path, [TurnEnd("정리했어요", [])])
    team = shop(client)["team_chat_id"]
    assert say(client, team, "로그인 고쳤어요", "hyunwoo") == [("done", {"type": "done"})]
    assert llm.calls == []
    say(client, team, "@매니저 지수 님께 쉽게 정리해 줘", "jisoo")
    assert len(llm.calls) == 1
    assert llm.calls[0][0][1] == {"role": "user", "content": "[현우] 로그인 고쳤어요"}
    messages = client.get(f"/conversations/{team}", headers=H).json()["messages"]
    assert [(m["role"], m.get("author")) for m in messages] == [("user", "hyunwoo"), ("user", "jisoo"), ("assistant", None)]


def test_내_작업_도구를_고른다(tmp_path):
    client, _ = make_client(tmp_path)
    project = shop(client)
    url = f"/projects/{project['id']}/connection"
    done = client.put(url, headers=as_("jisoo"), json={"tracker": "slack", "target": " C123 "})
    assert done.status_code == 200
    mine = next(m for m in done.json()["members"] if m["id"] == "jisoo")
    assert (mine["tracker"], mine["target"]) == ("slack", "C123")
    assert client.put(url, headers=as_("jisoo"), json={"tracker": "trello"}).status_code == 422
    assert client.put(url, headers=as_("jisoo"), json={"tracker": "github", "target": "그냥이름"}).status_code == 422
    booking = next(p for p in client.get("/projects", headers=as_("hyunwoo")).json() if p["name"] == "사내 예약 시스템")
    assert client.put(f"/projects/{booking['id']}/connection", headers=as_("jisoo"),
                      json={"tracker": "jira", "target": "X"}).status_code == 403  # 구성원이 아니다
    assert client.put(url, headers=H, json={"tracker": "none"}).status_code == 401
    off = client.put(url, headers=as_("jisoo"), json={"tracker": "none", "target": "남는 값"}).json()
    assert next(m for m in off["members"] if m["id"] == "jisoo")["target"] == ""


def test_예전에_연결한_팀_저장소는_켤_때_프로젝트로_살아난다(tmp_path):
    from agent_host.store import Store

    Store(tmp_path / "host.db").set_config("team_repo", "o/r")
    client, _ = make_client(tmp_path)
    names = [p["name"] for p in client.get("/projects", headers=as_("hyunwoo")).json()]
    assert "쇼핑앱팀" in names  # FakeTeamSource의 팀 이름


def test_로그인은_아이디_비밀번호가_맞아야_한다(tmp_path):
    from agent_host.store import DEMO_PASSWORD

    client, _ = make_client(tmp_path)
    ok = client.post("/login", headers=H, json={"id": " jisoo ", "password": DEMO_PASSWORD})
    body = ok.json()
    assert ok.status_code == 200 and len(body.pop("token")) >= 32      # 세션 토큰(작업 10). 비밀번호 칸은 없다
    assert body == {"id": "jisoo", "name": "지수", "role": "non_dev", "title": "기획"}
    assert client.post("/login", headers=H, json={"id": "jisoo", "password": "x"}).status_code == 401
    assert client.post("/login", headers=H, json={"id": "ghost", "password": DEMO_PASSWORD}).status_code == 401


def test_내_대화는_만든_사람에게만_보인다(tmp_path):
    client, _ = make_client(tmp_path)
    made = client.post("/conversations", headers=as_("hyunwoo"), json={"preset_id": "dev"}).json()
    assert made["owner"] == "hyunwoo" and made["project_id"] is None
    assert [c["id"] for c in client.get("/conversations", headers=as_("hyunwoo")).json()] == [made["id"]]
    assert client.get("/conversations", headers=as_("jisoo")).json() == []


def test_최근_대화는_계정이_필요하다(tmp_path):
    client, _ = make_client(tmp_path, [TurnEnd("네", [])])
    assert client.get("/recent", headers=H).status_code == 401
    say(client, shop(client)["channels"][0]["id"], "안녕", "jisoo")
    assert [r["place"] for r in client.get("/recent", headers=as_("hyunwoo")).json()] == ["쇼핑앱 · # 요청"]


def test_상태는_모델과_GPU를_준다(tmp_path):
    llm = FakeLLM([])
    app = create_app(HOST, llm, tmp_path / "host.db", team_source=FakeTeamSource(), tracker_env={},
                     model_probe=lambda: {"name": "qwen", "ok": True}, gpu_probe=lambda: {"available": False})
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    assert client.get("/status", headers=H).json() == {"model": {"name": "qwen", "ok": True}, "gpu": {"available": False}}


def test_흐름을_켜면_프로젝트_채널_글에_경로_이벤트와_기록이_남는다(tmp_path):
    script = [TurnEnd('{"intent":"status","reason":"진행 질문"}', []), TurnEnd("진행 중이에요", [])]
    llm = FakeLLM(script)
    app = create_app(HOST, llm, tmp_path / "host.db", team_source=FakeTeamSource(), tracker_env={}, flow=True)
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    channel = next(c for c in shop(client, "jisoo")["channels"] if c["name"] == "요청")
    events = say(client, channel["id"], "쿠폰 버그 언제 고쳐져요?", "jisoo")
    assert ("route", {"type": "route", "intent": "status", "node": "status", "reason": "진행 질문"}) in events
    detail = client.get(f"/conversations/{channel['id']}", headers=as_("jisoo")).json()
    assert [m["role"] for m in detail["messages"]][:2] == ["user", "route"]
    assert "지수" in llm.calls[0][0][1]["content"]  # 분류에 말한 사람을 알려 준다


def test_프로젝트_이슈_형식을_고친다(tmp_path):
    client, _ = make_client(tmp_path)
    project = shop(client)
    url = f"/projects/{project['id']}"
    changed = client.put(url, headers=as_("hyunwoo"), json={"name": "쇼핑앱", "issue_format": {"bug": "문제: {현상}"}}).json()
    assert changed["issue_format"] == {"bug": "문제: {현상}"}
    for bad in [{"question": "{x}"}, {"bug": "가" * 4001}]:
        assert client.put(url, headers=as_("hyunwoo"), json={"name": "쇼핑앱", "issue_format": bad}).status_code == 422, bad
    assert client.put(url, headers=as_("hyunwoo"), json={"name": "쇼핑앱"}).json()["issue_format"] == {"bug": "문제: {현상}"}


def test_tools_endpoint_returns_view(tmp_path, monkeypatch):
    from agent_host import api
    from agent_host.registry import Registry
    from agent_host.spec import tool

    @tool
    def answer_like(ctx) -> dict:
        """view를 돌려주는 가짜 도구."""
        return {"summary": "답함", "table": None, "view": {"open": 0}}

    original = Registry.find_tool

    def fake_find(self, full_name):
        found = original(self, "fileflow__answer_layout")
        return (found[0], answer_like.__tool_spec__) if full_name == "fileflow__answer_layout" and found else found

    monkeypatch.setattr(Registry, "find_tool", fake_find)
    client, _ = make_client(tmp_path)
    assert ("fileflow", "answer_layout") in api.UI_TOOLS and ("fileflow", "apply_layout") not in api.UI_TOOLS
    client.put("/agents/fileflow/settings", headers=H, json={"values": {"roots": [str(tmp_path)]}})
    r = client.post("/tools/fileflow/answer_layout", json={"args": {}}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json() == {"summary": "답함", "table": None, "view": {"open": 0}}


def test_answer_layout은_허용_목록을_통과하고_apply_layout은_막힌다(tmp_path):
    client, _ = make_client(tmp_path)
    client.put("/agents/fileflow/settings", headers=H, json={"values": {"roots": [str(tmp_path)]}})
    body = {"args": {"plan_id": "nope", "question": 1, "option": 0}}
    r = client.post("/tools/fileflow/answer_layout", json=body, headers=H)
    assert r.status_code == 422   # 허용됨(404가 아님). 없는 계획이라 도구가 거절한다
    r = client.post("/tools/fileflow/apply_layout", json={"args": {"plan_id": "x"}}, headers=H)
    assert r.status_code == 404
