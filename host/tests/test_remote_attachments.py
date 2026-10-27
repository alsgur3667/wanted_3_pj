"""서버 호스트 첨부(계획 13b) — 서버는 내 PC 파일을 열 수 없다. 로컬 호스트가 복사 · OCR 하고, 앱이 내용을 서버에 올린다."""

from __future__ import annotations

import base64

from fastapi.testclient import TestClient

from agent_host.api import create_app
from agent_host.llm import FakeLLM, TurnEnd
from agent_host.store import DEMO_PASSWORD
from tests.test_api import HOST, FakeTeamSource, H, sse_events
from tests.test_attachments import PNG, FakeOCR, shot  # noqa: F401  (shot 은 픽스처)


def make(tmp_path, monkeypatch, require_token, script=()):
    monkeypatch.delenv("AGENT_HOST_BIND", raising=False)
    llm = FakeLLM(list(script))
    app = create_app(HOST, llm, tmp_path / "host.db", team_source=FakeTeamSource(), tracker_env={},
                     ocr=lambda: FakeOCR(), require_token=require_token)
    return TestClient(app, base_url="http://127.0.0.1:8765"), llm


def test_로컬_호스트는_경로를_받아_복사하고_글자를_읽어_준다(tmp_path, monkeypatch, shot):
    c, _ = make(tmp_path, monkeypatch, require_token=False)
    got = c.post("/attachments/prepare", headers={**H, "X-Agency-Account": "jisoo"}, json={"path": str(shot)}).json()
    assert got["name"] == "오류 화면.png" and "로그인 버튼" in got["text"]
    assert c.get(f"/uploads/{got['id']}").content == PNG


def test_서버_호스트는_경로_첨부를_받지_않는다(tmp_path, monkeypatch, shot):
    c, _ = make(tmp_path, monkeypatch, require_token=True)
    auth = {**H, "Authorization": "Bearer " + c.post("/login", headers=H, json={"id": "jisoo", "password": DEMO_PASSWORD}).json()["token"]}
    assert c.post("/attachments/prepare", headers=auth, json={"path": str(shot)}).status_code == 403
    team = c.get("/projects", headers=auth).json()[0]["team_chat_id"]
    r = c.post(f"/conversations/{team}/messages", headers=auth, json={"text": "봐 주세요", "images": [str(shot)]})
    assert r.status_code == 403


def test_서버_호스트에_내용을_올리고_id_로_보낸다(tmp_path, monkeypatch):
    c, llm = make(tmp_path, monkeypatch, require_token=True, script=[TurnEnd("확인했어요", [])])
    auth = {**H, "Authorization": "Bearer " + c.post("/login", headers=H, json={"id": "jisoo", "password": DEMO_PASSWORD}).json()["token"]}
    up = c.post("/uploads", headers=auth, json={"name": "오류 화면.png", "data": base64.b64encode(PNG).decode(),
                                                 "text": "로그인 버튼\n오류 코드 500", "error": None})
    assert up.status_code == 201
    image = up.json()
    assert image["name"] == "오류 화면.png" and c.get(f"/uploads/{image['id']}").content == PNG
    shop = next(p for p in c.get("/projects", headers=auth).json() if p["name"] == "쇼핑앱")
    with c.stream("POST", f"/conversations/{shop['channels'][0]['id']}/messages", headers=auth,
                  json={"text": "로그인이 안 돼요", "preset_id": "non_dev", "image_ids": [image["id"]]}) as r:
        sse_events(r)
    assert "오류 코드 500" in llm.calls[0][0][1]["content"]          # 로컬에서 읽은 글자가 매니저에게 간다
    saved = c.get(f"/conversations/{shop['channels'][0]['id']}", headers=auth).json()["messages"][0]["images"][0]
    assert saved["id"] == image["id"] and saved["text"].startswith("로그인 버튼")


def test_올리기는_이미지만_크기와_이름을_확인한다(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, require_token=False)
    head = {**H, "X-Agency-Account": "jisoo"}
    data = base64.b64encode(PNG).decode()
    assert c.post("/uploads", headers=head, json={"name": "a.exe", "data": data}).status_code == 422
    assert c.post("/uploads", headers=head, json={"name": "a.png", "data": "!!!"}).status_code == 422
    assert c.post("/uploads", headers=head, json={"name": "../a.png", "data": data}).json()["name"] == "a.png"
    assert c.post("/uploads", headers=head, json={"name": r"C:\Users\jisoo\b.png", "data": data}).json()["name"] == "b.png"
    team = c.get("/projects", headers=head).json()[0]["team_chat_id"]
    r = c.post(f"/conversations/{team}/messages", headers=head, json={"text": "x", "image_ids": ["0" * 32 + ".png"]})
    assert r.status_code == 422                                            # 올리지 않은 id


# ---------- 녹음 첨부(회의 서기) ----------

def _team_and_audio(c, head):
    up = c.post("/uploads", headers=head, json={"name": "회의.m4a", "data": base64.b64encode(b"\x00" * 64).decode()})
    assert up.status_code == 201
    return c.get("/projects", headers=head).json()[0]["team_chat_id"], up.json()["id"]


def test_message_with_audio_without_manager_rejected(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, require_token=False)
    head = {**H, "X-Agency-Account": "jisoo"}
    team, audio = _team_and_audio(c, head)
    r = c.post(f"/conversations/{team}/messages", headers=head, json={"text": "회의 녹음이에요", "audio_ids": [audio]})
    assert r.status_code == 422 and "녹음은 @매니저 와 함께 보낸다" in r.json()["detail"]
    assert c.get(f"/uploads/{audio}").status_code == 404            # 서버에 남기지 않는다


def test_message_rejects_two_audios(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, require_token=False)
    head = {**H, "X-Agency-Account": "jisoo"}
    team, a = _team_and_audio(c, head)
    _, b = _team_and_audio(c, head)
    r = c.post(f"/conversations/{team}/messages", headers=head, json={"text": "@매니저 회의 정리", "audio_ids": [a, b]})
    assert r.status_code == 422


def test_message_rejects_image_id_in_audio_ids(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, require_token=False)
    head = {**H, "X-Agency-Account": "jisoo"}
    team = c.get("/projects", headers=head).json()[0]["team_chat_id"]
    image = c.post("/uploads", headers=head, json={"name": "a.png", "data": base64.b64encode(PNG).decode()}).json()["id"]
    r = c.post(f"/conversations/{team}/messages", headers=head, json={"text": "@매니저 정리", "audio_ids": [image]})
    assert r.status_code == 422 and "녹음이 아니다" in r.json()["detail"]


def test_audio_with_manager_reaches_meeting_turn(tmp_path, monkeypatch):
    monkeypatch.delenv("STT_BASE_URL", raising=False)
    c, llm = make(tmp_path, monkeypatch, require_token=False)
    head = {**H, "X-Agency-Account": "jisoo"}
    team, audio = _team_and_audio(c, head)
    with c.stream("POST", f"/conversations/{team}/messages", headers=head,
                  json={"text": "@매니저 회의 정리해 줘", "audio_ids": [audio]}) as r:
        events = [data for _, data in sse_events(r)]
    assert any(e.get("type") == "route" and e.get("intent") == "meeting" for e in events)
    assert any(e.get("type") == "error" and "받아쓰기 서버가 꺼져 있어요" in e.get("message", "") for e in events)
    assert c.get(f"/uploads/{audio}").status_code == 404 and llm.calls == []


def _audio_files(tmp_path):
    return [f for f in (tmp_path / "uploads").iterdir() if f.suffix in (".m4a", ".wav")]


def test_uploads_get_hides_audio_and_delete_removes(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, require_token=False)
    head = {**H, "X-Agency-Account": "jisoo"}
    _, audio = _team_and_audio(c, head)
    assert c.get(f"/uploads/{audio}").status_code == 404            # 녹음은 헤더 없이 열리지 않는다
    assert c.get(f"/uploads/{audio}", headers=head).status_code == 200   # 앱(헤더 있음)은 팀 서버에 올리려고 읽는다
    assert c.delete(f"/uploads/{audio}", headers=head).status_code == 204
    assert _audio_files(tmp_path) == []


def test_rejected_message_removes_its_audio(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, require_token=False)
    head = {**H, "X-Agency-Account": "jisoo"}
    team, a = _team_and_audio(c, head)
    _, b = _team_and_audio(c, head)
    r = c.post(f"/conversations/{team}/messages", headers=head, json={"text": "@매니저 정리", "audio_ids": [a, b]})
    assert r.status_code == 422 and _audio_files(tmp_path) == []


def test_image_ids_reject_audio_id(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, require_token=False)
    head = {**H, "X-Agency-Account": "jisoo"}
    team, audio = _team_and_audio(c, head)
    r = c.post(f"/conversations/{team}/messages", headers=head, json={"text": "@매니저 봐 줘", "image_ids": [audio]})
    assert r.status_code == 422 and "이미지가 아니다" in r.json()["detail"]
    assert _audio_files(tmp_path) == []


def test_too_big_upload_rejected_before_decode(tmp_path, monkeypatch):
    from agent_host import attachments as att_mod

    monkeypatch.setattr(att_mod, "AUDIO_MAX_BYTES", 100)
    c, _ = make(tmp_path, monkeypatch, require_token=False)
    head = {**H, "X-Agency-Account": "jisoo"}
    r = c.post("/uploads", headers=head, json={"name": "회의.m4a", "data": base64.b64encode(b"\x00" * 1000).decode()})
    assert r.status_code == 413 and "100MB" in r.json()["detail"]
