"""앱 설정의 토큰 입력 · 연결 확인 API. 비밀값은 응답에 나오지 않는다."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent_host.api import create_app
from agent_host.llm import FakeLLM
from test_api import HOST, FakeTeamSource, as_
from test_credentials import FakeKeyring
from test_trackers import FakeHttp


def make(tmp_path, ring=None, env=None, http=None, require_token=False):
    app = create_app(HOST, FakeLLM([]), tmp_path / "host.db", team_source=FakeTeamSource(), tracker_env=env or {},
                     tracker_http=http or FakeHttp({}), credential_ring=ring, require_token=require_token)
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_토큰을_저장하면_저장됨만_보이고_값은_나오지_않는다(tmp_path):
    ring = FakeKeyring()
    client = make(tmp_path, ring)
    r = client.put("/credentials/github", headers=as_("jisoo"), json={"values": {"GITHUB_TOKEN": "ghp_secret"}})
    assert r.status_code == 200, r.text
    assert "ghp_secret" not in r.text
    field = r.json()["kinds"]["github"][0]
    assert field == {"key": "GITHUB_TOKEN", "label": field["label"], "secret": True, "saved": True, "source": "app"}
    assert r.json()["writable"] is True
    assert next(t for t in client.get("/trackers", headers=as_("jisoo")).json() if t["id"] == "github")["ready"] is True


def test_비밀이_아닌_값은_보여_주고_빈_값은_지운다(tmp_path):
    ring = FakeKeyring()
    client = make(tmp_path, ring)
    body = {"values": {"JIRA_BASE_URL": "https://team.atlassian.net", "JIRA_EMAIL": "me@x.com", "JIRA_API_TOKEN": "t"}}
    fields = {f["key"]: f for f in client.put("/credentials/jira", headers=as_("jisoo"), json=body).json()["kinds"]["jira"]}
    assert fields["JIRA_EMAIL"]["value"] == "me@x.com" and "value" not in fields["JIRA_API_TOKEN"]
    confluence = {f["key"]: f for f in client.get("/credentials", headers=as_("jisoo")).json()["kinds"]["confluence"]}
    assert confluence["JIRA_API_TOKEN"]["saved"] is True    # 같은 아틀라시안 계정
    client.put("/credentials/jira", headers=as_("jisoo"), json={"values": {"JIRA_API_TOKEN": ""}})
    assert client.get("/credentials", headers=as_("jisoo")).json()["kinds"]["jira"][2]["saved"] is False


def test_모르는_키와_모르는_도구는_거절(tmp_path):
    client = make(tmp_path, FakeKeyring())
    assert client.put("/credentials/github", headers=as_("jisoo"), json={"values": {"OPENAI_API_KEY": "x"}}).status_code == 422
    assert client.put("/credentials/trello", headers=as_("jisoo"), json={"values": {}}).status_code == 404


def test_저장소가_없거나_서버_호스트면_저장하지_않는다(tmp_path):
    client = make(tmp_path, None)
    assert client.get("/credentials", headers=as_("jisoo")).json()["writable"] is False
    assert client.put("/credentials/github", headers=as_("jisoo"), json={"values": {"GITHUB_TOKEN": "x"}}).status_code == 403
    server = make(tmp_path / "s", FakeKeyring(), require_token=True)
    token = server.post("/login", headers=as_("jisoo"), json={"id": "jisoo", "password": "demo1234"}).json().get("token")
    headers = {**as_("jisoo"), **({"Authorization": f"Bearer {token}"} if token else {})}
    assert server.put("/credentials/github", headers=headers, json={"values": {"GITHUB_TOKEN": "x"}}).status_code == 403


def _my_project(client) -> dict:
    return client.get("/projects", headers=as_("jisoo")).json()[0]


def test_연결_확인은_실제로_한_번_읽어_본다(tmp_path):
    http = FakeHttp({("GET", "https://api.github.com/repos/o/r/issues"): (200, [])})
    client = make(tmp_path, FakeKeyring(), env={"GITHUB_TOKEN": "g"}, http=http)
    project = _my_project(client)
    client.put(f"/projects/{project['id']}/connection", headers=as_("jisoo"), json={"tracker": "github", "target": "o/r"})
    r = client.post(f"/projects/{project['id']}/connection/check", headers=as_("jisoo"))
    assert r.json() == {"ok": True, "message": "연결됨 · GitHub 저장소 o/r"}


def test_연결_확인_실패는_이유를_돌려준다(tmp_path):
    http = FakeHttp({("GET", "https://api.github.com/repos/o/r/issues"): (401, {})})
    client = make(tmp_path, FakeKeyring(), env={"GITHUB_TOKEN": "g"}, http=http)
    project = _my_project(client)
    client.put(f"/projects/{project['id']}/connection", headers=as_("jisoo"), json={"tracker": "github", "target": "o/r"})
    r = client.post(f"/projects/{project['id']}/connection/check", headers=as_("jisoo")).json()
    assert r["ok"] is False and "토큰이 틀렸거나 만료됐다" in r["message"]
    client.put(f"/projects/{project['id']}/connection", headers=as_("jisoo"), json={"tracker": "notion", "target": "db"})
    r = client.post(f"/projects/{project['id']}/connection/check", headers=as_("jisoo")).json()
    assert r["ok"] is False and "NOTION_TOKEN" in r["message"]


def test_컨플루언스도_고를_수_있다(tmp_path):
    client = make(tmp_path, FakeKeyring())
    project = _my_project(client)
    r = client.put(f"/projects/{project['id']}/connection", headers=as_("jisoo"), json={"tracker": "confluence", "target": "shop"})
    assert r.status_code == 200
    me = next(m for m in r.json()["members"] if m["id"] == "jisoo")
    assert me["tracker"] == "confluence"
