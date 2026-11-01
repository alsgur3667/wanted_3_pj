"""대화 비우기(시연 · 연습 전에 깨끗한 화면) — 내 PC 호스트에서만, 그 대화만."""

from __future__ import annotations

from agent_host.store import Store
from tests.test_api import H
from tests.test_session import client, login

A = {**H, "X-Agency-Account": "hyunwoo"}


def channels(c, headers=A) -> dict[str, str]:
    shop = next(p for p in c.get("/projects", headers=headers).json() if p["name"] == "쇼핑앱")
    return {ch["name"]: ch["id"] for ch in shop["channels"]} | {"팀 채팅": shop["team_chat_id"]}


def test_비우면_그_대화의_메시지만_지운다(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    ids = channels(c)
    store = Store(tmp_path / "host.db")
    for text in ("하나", "둘"):
        store.add_message(ids["요청"], {"role": "user", "content": text, "author": "jisoo"})
    store.add_message(ids["개발"], {"role": "user", "content": "남는다", "author": "hyunwoo"})

    r = c.delete(f"/conversations/{ids['요청']}/messages", headers=A)

    assert r.status_code == 200 and r.json() == {"removed": 2}
    assert c.get(f"/conversations/{ids['요청']}", headers=A).json()["messages"] == []
    assert [m["content"] for m in c.get(f"/conversations/{ids['개발']}", headers=A).json()["messages"]] == ["남는다"]


def test_없는_대화는_404(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    assert c.delete("/conversations/없는대화/messages", headers=A).status_code == 404


def test_서버_호스트는_비우기를_거절한다(tmp_path, monkeypatch):
    """여러 PC 가 같은 팀 채팅을 본다. 한 사람이 모두의 대화를 지우지 못하게."""
    c = client(tmp_path, monkeypatch, require_token=True)
    auth = {**H, "Authorization": f"Bearer {login(c)}"}
    team_chat = channels(c, auth)["팀 채팅"]
    Store(tmp_path / "host.db").add_message(team_chat, {"role": "user", "content": "모두의 글", "author": "jisoo"})
    assert c.delete(f"/conversations/{team_chat}/messages", headers=auth).status_code == 403
    assert len(c.get(f"/conversations/{team_chat}", headers=auth).json()["messages"]) == 1
