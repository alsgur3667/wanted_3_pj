"""내 대화 보관 · 보관함에서 완전히 지우기. 프로젝트 채널 · 팀 채팅은 보관하거나 지우지 않는다."""

from __future__ import annotations

from agent_host.store import Store
from tests.test_api import H
from tests.test_session import client

A = {**H, "X-Agency-Account": "hyunwoo"}
B = {**H, "X-Agency-Account": "jisoo"}


def made(c, headers=A) -> str:
    return c.post("/conversations", headers=headers, json={"preset_id": "dev"}).json()["id"]


def ids(c, archived=False, headers=A) -> list[str]:
    url = "/conversations?archived=true" if archived else "/conversations"
    return [conv["id"] for conv in c.get(url, headers=headers).json()]


def test_보관하면_내_대화에서_빠지고_보관함에_들어간다(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    keep, gone = made(c), made(c)
    r = c.put(f"/conversations/{gone}/archive", headers=A, json={"archived": True})
    assert r.status_code == 200 and r.json()["archived"] == 1
    assert ids(c) == [keep] and ids(c, archived=True) == [gone]
    c.put(f"/conversations/{gone}/archive", headers=A, json={"archived": False})   # 되돌리기
    assert set(ids(c)) == {keep, gone} and ids(c, archived=True) == []


def test_보관한_대화는_홈_최근_대화에도_안_보인다(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    conv = made(c)
    Store(tmp_path / "host.db").add_message(conv, {"role": "user", "content": "안녕", "author": "hyunwoo"})
    assert conv in [r["id"] for r in c.get("/recent", headers=A).json()]
    c.put(f"/conversations/{conv}/archive", headers=A, json={"archived": True})
    assert conv not in [r["id"] for r in c.get("/recent", headers=A).json()]


def test_보관함에_있는_대화만_완전히_지운다(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    conv = made(c)
    Store(tmp_path / "host.db").add_message(conv, {"role": "user", "content": "지울 글", "author": "hyunwoo"})
    assert c.delete(f"/conversations/{conv}", headers=A).status_code == 409   # 보관하지 않은 대화
    c.put(f"/conversations/{conv}/archive", headers=A, json={"archived": True})
    assert c.delete(f"/conversations/{conv}", headers=A).status_code == 204
    assert ids(c, archived=True) == [] and c.get(f"/conversations/{conv}", headers=A).status_code == 404
    assert Store(tmp_path / "host.db").messages(conv) == []


def test_남의_대화와_프로젝트_채널은_보관하거나_지우지_않는다(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    mine = made(c)
    assert c.put(f"/conversations/{mine}/archive", headers=B, json={"archived": True}).status_code == 403
    shop = next(p for p in c.get("/projects", headers=A).json() if p["name"] == "쇼핑앱")
    channel = shop["channels"][0]["id"]
    assert c.put(f"/conversations/{channel}/archive", headers=A, json={"archived": True}).status_code == 422
    assert c.delete(f"/conversations/{channel}", headers=A).status_code == 422
    assert c.delete("/conversations/없음", headers=A).status_code == 404
