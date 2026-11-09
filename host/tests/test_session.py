"""로그인 세션 토큰(계획 2026-10-23 작업 10) — 서버 호스트는 토큰으로 사람을 정하고, 로컬 호스트는 지금처럼."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent_host.api import create_app
from agent_host.llm import FakeLLM
from agent_host.store import DEMO_PASSWORD, Store
from tests.test_api import H, HOST, FakeTeamSource

DEMO = {"id": "jisoo", "password": DEMO_PASSWORD}   # 공용 데모 값(비밀 아님, store.py 참고)


def client(tmp_path, monkeypatch, require_token=None, bind=None):
    monkeypatch.delenv("AGENT_HOST_BIND", raising=False)
    if bind:
        monkeypatch.setenv("AGENT_HOST_BIND", bind)
    app = create_app(HOST, FakeLLM([]), tmp_path / "host.db", team_source=FakeTeamSource(), tracker_env={},
                     require_token=require_token)
    return TestClient(app, base_url="http://127.0.0.1:8766")


def login(c) -> str:
    r = c.post("/login", headers=H, json=DEMO)
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_로컬_호스트는_지금처럼_계정_헤더만으로_된다(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    assert c.get("/conversations", headers={**H, "X-Agency-Account": "hyunwoo"}).status_code == 200
    assert login(c)                                     # 토큰은 주지만 요구하지 않는다


def test_서버_호스트는_토큰_없으면_401(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch, require_token=True)
    assert c.get("/health").status_code == 200
    assert c.get("/conversations", headers={**H, "X-Agency-Account": "jisoo"}).status_code == 401
    assert c.get("/conversations", headers={**H, "Authorization": "Bearer nope"}).status_code == 401


def test_서버_호스트는_토큰의_계정으로_움직인다(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch, require_token=True)
    token = login(c)
    auth = {**H, "Authorization": f"Bearer {token}"}
    conv = c.post("/conversations", headers=auth, json={"preset_id": "non_dev"})
    assert conv.status_code == 200
    mine = c.get("/conversations", headers={**auth, "X-Agency-Account": "jisoo"})
    assert mine.status_code == 200 and conv.json()["id"] in [x["id"] for x in mine.json()]


def test_서버_호스트에서_남의_계정_헤더를_보내면_401(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch, require_token=True)
    token = login(c)
    r = c.get("/conversations", headers={**H, "Authorization": f"Bearer {token}", "X-Agency-Account": "hyunwoo"})
    assert r.status_code == 401


def test_바인딩이_로컬이_아니면_토큰을_요구한다(tmp_path, monkeypatch):
    assert client(tmp_path / "a", monkeypatch, bind="0.0.0.0").get("/conversations", headers={**H, "X-Agency-Account": "jisoo"}).status_code == 401
    assert client(tmp_path / "b", monkeypatch, bind="127.0.0.1").get("/conversations", headers={**H, "X-Agency-Account": "jisoo"}).status_code == 200


def test_토큰은_해시로만_남고_기한이_지나면_무효(tmp_path):
    store = Store(tmp_path / "host.db")
    store.ensure_demo("non_dev")
    token = store.new_session("jisoo", now=1000.0)
    assert store.session_account(token, now=1000.0 + 60) == "jisoo"
    assert store.session_account(token, now=1000.0 + Store.SESSION_SECONDS + 1) is None
    assert store.session_account("nope", now=1000.0) is None
    assert token.encode() not in (tmp_path / "host.db").read_bytes()


def test_서버_호스트도_로그인_화면이_부르는_목록은_토큰_없이_연다(tmp_path, monkeypatch):
    """앱은 로그인 전에 프리셋 · 직원 · 작업 도구 종류 · 계정 목록을 부른다. 막으면 «호스트에 연결되지 않았어요»로 보인다(10/26 실제 확인)."""
    c = client(tmp_path, monkeypatch, require_token=True)
    for path in ("/presets", "/agents", "/trackers", "/accounts"):
        assert c.get(path, headers=H).status_code == 200, path
    assert c.put("/agents/tracker/settings", headers=H, json={"values": {}}).status_code == 401   # 쓰기는 여전히 토큰


# --- 로컬로 사용하기(11/09): 팀 서버 없이 이 PC 호스트만으로 로그인 없이 들어간다 ---

def test_로컬_호스트는_로컬_계정을_만들어_돌려준다(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    first = c.post("/accounts/local", headers=H)
    assert first.status_code == 200, first.text
    assert first.json() == {"id": "local", "name": "나", "role": "dev", "title": "로컬"}
    again = c.post("/accounts/local", headers=H)
    assert again.json()["id"] == "local"
    ids = [a["id"] for a in c.get("/accounts", headers=H).json()]
    assert ids.count("local") == 1                       # 두 번 불러도 하나만 있다
    assert {"jisoo", "hyunwoo", "seoyeon"} <= set(ids)   # 데모 계정은 그대로 남는다


def test_서버_호스트는_로컬_계정을_만들지_않는다(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch, require_token=True)
    assert c.post("/accounts/local", headers=H).status_code in (401, 403)
    token = login(c)
    r = c.post("/accounts/local", headers={**H, "Authorization": f"Bearer {token}"})
    assert r.status_code == 403
    assert "local" not in [a["id"] for a in c.get("/accounts", headers=H).json()]
