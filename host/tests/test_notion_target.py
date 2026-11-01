"""Notion 연결 대상 고르기 — 주소를 통째로 붙여 넣어도 되고, 토큰으로 볼 수 있는 데이터베이스 목록에서 고를 수도 있다."""

from __future__ import annotations

from agent_host.trackers import NotionTracker, notion_databases, notion_id
from test_api import as_
from test_api_credentials import _my_project, make
from test_credentials import FakeKeyring
from test_trackers import NOTION, FakeHttp

DB = "2f1c9a8b7e6d4c3ba1b2c3d4e5f6a7b8"
DASHED = "2f1c9a8b-7e6d-4c3b-a1b2-c3d4e5f6a7b8"
VIEW = "9a8b7c6d5e4f40a1b2c3d4e5f6a7b8c9"


def test_주소에서_데이터베이스_ID_를_뽑는다():
    assert notion_id(f"https://www.notion.so/myws/{DB}?v={VIEW}") == DB          # 보기(view) ID 는 버린다
    assert notion_id(f"https://www.notion.so/myws/cafe-{DB}?v={VIEW}&pvs=4") == DB  # 이름-ID 모양(이름이 16진 글자여도)
    assert notion_id(f"  {DASHED}  ") == DB
    assert notion_id(DB) == DB
    assert notion_id("db-1") == "db1"   # 32자리가 없으면 예전처럼 하이픈만 뗀다
    assert NotionTracker(f"https://www.notion.so/{DB}?v={VIEW}", "tok", FakeHttp({})).target == DB


SEARCH = (200, {"results": [
    {"object": "database", "id": DASHED, "url": "https://www.notion.so/" + DB,
     "title": [{"plain_text": "쇼핑앱 "}, {"plain_text": "기록"}]},
    {"object": "database", "id": "11111111-2222-3333-4444-555555555555", "url": "u2", "title": []},
]})


def test_토큰으로_볼_수_있는_데이터베이스_목록():
    http = FakeHttp({("POST", f"{NOTION}/search"): SEARCH})
    found = notion_databases("tok", http)
    assert found == [{"id": DB, "title": "쇼핑앱 기록", "url": "https://www.notion.so/" + DB},
                     {"id": "11111111222233334444555555555555", "title": "(제목 없음)", "url": "u2"}]
    method, _, headers, body = http.calls[-1]
    assert body["filter"] == {"property": "object", "value": "database"}
    assert headers["Authorization"] == "Bearer tok"


def test_목록_API_는_토큰이_있을_때만_찾는다(tmp_path):
    client = make(tmp_path, FakeKeyring(), env={"NOTION_TOKEN": "n"}, http=FakeHttp({("POST", f"{NOTION}/search"): SEARCH}))
    r = client.get("/trackers/notion/targets", headers=as_("jisoo"))
    assert r.status_code == 200 and [d["title"] for d in r.json()["items"]] == ["쇼핑앱 기록", "(제목 없음)"]
    assert "n" not in r.json().values()

    empty = make(tmp_path / "b", FakeKeyring())
    r = empty.get("/trackers/notion/targets", headers=as_("jisoo")).json()
    assert r["items"] == [] and "NOTION_TOKEN" in r["message"]
    assert empty.get("/trackers/jira/targets", headers=as_("jisoo")).status_code == 404


def test_목록_API_실패는_이유를_돌려준다(tmp_path):
    client = make(tmp_path, FakeKeyring(), env={"NOTION_TOKEN": "n"}, http=FakeHttp({("POST", f"{NOTION}/search"): (401, {})}))
    r = client.get("/trackers/notion/targets", headers=as_("jisoo")).json()
    assert r["items"] == [] and "토큰이 틀렸거나 만료됐다" in r["message"]


def test_주소를_붙여_넣어_저장하면_ID_만_남는다(tmp_path):
    client = make(tmp_path, FakeKeyring())
    project = _my_project(client)
    r = client.put(f"/projects/{project['id']}/connection", headers=as_("jisoo"),
                   json={"tracker": "notion", "target": f"https://www.notion.so/myws/{DB}?v={VIEW}"})
    me = next(m for m in r.json()["members"] if m["id"] == "jisoo")
    assert me["target"] == DB
