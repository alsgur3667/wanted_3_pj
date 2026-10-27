"""채팅 첨부 이미지: 복사 · OCR · LLM에 넘기는 글자 · 미리보기 · 고르기 창 · 화면용 도구."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent_host.api import create_app
from agent_host.attachments import AttachmentError, Attachments, content_for_llm
from agent_host.llm import FakeLLM, TurnEnd
from fileflow.ocr import OCRUnavailable
from tests.test_api import HOST, FakeTeamSource, H, as_, sse_events

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


class FakeOCR:
    def __init__(self, text="로그인 버튼\n오류 코드 500", fail=False):
        self.text, self.fail, self.calls = text, fail, 0

    def read(self, image: bytes) -> str:
        self.calls += 1
        if self.fail:
            raise OCRUnavailable("OCR 모델을 불러오지 못했다")
        return self.text


@pytest.fixture
def shot(tmp_path):
    path = tmp_path / "오류 화면.png"
    path.write_bytes(PNG)
    return path


def test_첨부는_복사하고_글자를_읽는다(tmp_path, shot):
    ocr = FakeOCR()
    att = Attachments(tmp_path / "uploads", ocr=lambda: ocr)
    out = att.add(str(shot))
    assert out["name"] == "오류 화면.png" and out["text"] == "로그인 버튼\n오류 코드 500" and out["error"] is None
    assert att.path(out["id"]).read_bytes() == PNG
    assert att.path("../host.db") is None and att.path("0" * 32 + ".exe") is None


def test_이미지가_아니거나_없으면_거부(tmp_path):
    att = Attachments(tmp_path / "uploads", ocr=lambda: FakeOCR())
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    with pytest.raises(AttachmentError, match="이미지나 녹음만"):
        att.add(str(tmp_path / "a.txt"))
    with pytest.raises(AttachmentError, match="파일이 없다"):
        att.add(str(tmp_path / "없음.png"))


def test_OCR을_못_쓰면_이유를_남기고_첨부는_된다(tmp_path, shot):
    assert Attachments(tmp_path / "u1", ocr=lambda: None).add(str(shot))["error"] == "OCR(PaddleOCR)이 설치되지 않았다"
    out = Attachments(tmp_path / "u2", ocr=lambda: FakeOCR(fail=True)).add(str(shot))
    assert out["text"] == "" and "불러오지 못했다" in out["error"]


def test_LLM에는_말_뒤에_이미지_속_글자를_붙인다():
    message = {"role": "user", "content": "이거 안 돼요",
               "images": [{"name": "a.png", "text": "결제 실패"}, {"name": "b.png", "text": "", "error": "글자가 없다"}]}
    text = content_for_llm(message)
    assert text.startswith("이거 안 돼요\n\n[첨부 이미지 1: a.png — 이미지 속 글자(OCR)]\n결제 실패")
    assert "[첨부 이미지 2: b.png — 글자를 읽지 못했다: 글자가 없다]" in text
    assert content_for_llm({"role": "user", "content": "그냥"}) == "그냥"


def client_with(tmp_path, script=(), ocr=None, picker=None):
    llm = FakeLLM(list(script))
    kwargs = {"picker": picker} if picker else {}
    app = create_app(HOST, llm, tmp_path / "host.db", team_source=FakeTeamSource(), tracker_env={},
                     ocr=lambda: ocr or FakeOCR(), **kwargs)
    return TestClient(app, base_url="http://127.0.0.1:8765"), llm


def test_채널에_캡처를_올리면_매니저가_이미지_속_글자를_받는다(tmp_path, shot):
    client, llm = client_with(tmp_path, [TurnEnd("이슈 초안을 만들게요", [])])
    channel = next(p for p in client.get("/projects", headers=as_("jisoo")).json() if p["name"] == "쇼핑앱")["channels"][0]
    with client.stream("POST", f"/conversations/{channel['id']}/messages", headers=as_("jisoo"),
                       json={"text": "로그인이 안 돼요", "preset_id": "non_dev", "images": [str(shot)]}) as r:
        sse_events(r)
    sent = llm.calls[0][0][1]["content"]
    assert sent.startswith("[지수] 로그인이 안 돼요") and "오류 코드 500" in sent
    saved = client.get(f"/conversations/{channel['id']}", headers=H).json()["messages"][0]
    image = saved["images"][0]
    assert image["name"] == "오류 화면.png" and "로그인 버튼" in image["text"]
    preview = client.get(f"/uploads/{image['id']}")  # 헤더 없이 연다(이미지 태그)
    assert preview.status_code == 200 and preview.content == PNG
    assert client.get("/uploads/없음.png").status_code == 404


def test_첨부_검사(tmp_path, shot):
    client, _ = client_with(tmp_path)
    conv = client.post("/conversations", headers=as_("jisoo"), json={"preset_id": "non_dev"}).json()
    url = f"/conversations/{conv['id']}/messages"
    assert client.post(url, headers=H, json={"text": "a", "images": [str(shot)] * 5}).status_code == 422
    assert client.post(url, headers=H, json={"text": "a", "images": [str(tmp_path / "x.exe")]}).status_code == 422


def test_팀_채팅에_올린_이미지도_글자와_함께_남는다(tmp_path, shot):
    client, llm = client_with(tmp_path)
    team = next(p for p in client.get("/projects", headers=as_("hyunwoo")).json() if p["name"] == "쇼핑앱")["team_chat_id"]
    with client.stream("POST", f"/conversations/{team}/messages", headers=as_("hyunwoo"),
                       json={"text": "이 화면 봐 주세요", "images": [str(shot)]}) as r:
        sse_events(r)
    assert llm.calls == []
    assert client.get(f"/conversations/{team}", headers=H).json()["messages"][0]["images"][0]["text"]


def test_고르기_창(tmp_path):
    asked = []
    client, _ = client_with(tmp_path, picker=lambda kind: asked.append(kind) or ["C:\\a.png"])
    assert client.post("/pick", headers=H, json={"kind": "images"}).json() == {"paths": ["C:\\a.png"]}
    assert client.post("/pick", headers=H, json={"kind": "exe"}).status_code == 422
    assert asked == ["images"]


def test_화면용_도구는_허용한_것만_설정이_있어야(tmp_path, monkeypatch):
    monkeypatch.setenv("FILEFLOW_CONTENT_DB", str(tmp_path / "content.db"))
    client, _ = client_with(tmp_path)
    assert client.post("/tools/fileflow/apply_plan", headers=H, json={}).status_code == 404
    no_roots = client.post("/tools/fileflow/index_status", headers=H, json={})
    assert no_roots.status_code == 422 and "설정 필요" in no_roots.json()["detail"]

    docs = tmp_path / "data"
    docs.mkdir()
    (docs / "계약.txt").write_text("계약 기간은 1년", encoding="utf-8")
    client.put("/agents/fileflow/settings", headers=H, json={"values": {"roots": [str(docs)]}})
    look = client.post("/tools/fileflow/index_files", headers=H, json={"args": {"folder": str(docs)}, "preview": True}).json()
    assert "새 파일 1" in look["summary"]
    assert client.post("/tools/fileflow/search_content", headers=H, json={"args": {"query": "계약 기간"}}).json()["table"] is None
    done = client.post("/tools/fileflow/index_files", headers=H, json={"args": {"folder": str(docs)}}).json()
    assert "색인 1개" in done["summary"]
    found = client.post("/tools/fileflow/search_content", headers=H, json={"args": {"query": "계약 기간"}}).json()
    assert found["table"]["rows"][0][0] == "계약.txt"
    outside = client.post("/tools/fileflow/index_files", headers=H, json={"args": {"folder": str(tmp_path)}, "preview": True})
    assert outside.status_code == 422 and "설정한 폴더 밖" in outside.json()["detail"]


# ---------- 녹음 첨부(회의 서기) ----------

def test_add_audio_skips_ocr(tmp_path):
    def no_ocr():
        raise AssertionError("녹음에는 OCR 을 하지 않는다")

    rec = tmp_path / "회의.m4a"
    rec.write_bytes(b"\x00" * 100)
    out = Attachments(tmp_path / "uploads", ocr=no_ocr).add(str(rec))
    assert out["kind"] == "audio" and out["text"] == "" and out["error"] is None
    assert out["id"].endswith(".m4a")


def test_add_bytes_audio_limit(tmp_path):
    att = Attachments(tmp_path / "uploads", ocr=lambda: FakeOCR())
    assert att.add_bytes("회의.m4a", b"\x00" * (20 * 1024 * 1024))["kind"] == "audio"   # 이미지 상한(15MB)보다 커도 된다
    with pytest.raises(AttachmentError, match="100MB 넘는 녹음은 나눠서 올려 주세요"):
        att.add_bytes("긴 회의.mp3", b"\x00" * (100 * 1024 * 1024 + 1))
    assert att.add_bytes("a.png", PNG)["kind"] == "image"


def test_remove_deletes_file_and_meta(tmp_path):
    att = Attachments(tmp_path / "uploads", ocr=lambda: FakeOCR())
    rec = att.add_bytes("회의.wav", b"\x00" * 10)
    att.remove(rec["id"])
    assert att.get(rec["id"]) is None and list((tmp_path / "uploads").iterdir()) == []
    att.remove(rec["id"])   # 없어도 조용히


def test_pick_audio_kind_allowed(tmp_path):
    asked = []
    client, _ = client_with(tmp_path, picker=lambda kind: asked.append(kind) or ["C:\회의.m4a"])
    assert client.post("/pick", headers=H, json={"kind": "audio"}).json() == {"paths": ["C:\회의.m4a"]}
    assert asked == ["audio"]


def test_sweep_removes_old_audio_only(tmp_path):
    import os
    import time

    att = Attachments(tmp_path / "uploads", ocr=lambda: FakeOCR())
    rec = att.add_bytes("회의.m4a", b"\x00" * 10)
    img = att.add_bytes("a.png", PNG)
    old = time.time() - 7200
    for f in (tmp_path / "uploads").iterdir():
        os.utime(f, (old, old))
    assert att.sweep_audio(max_age=3600) == 1
    assert att.get(rec["id"]) is None and att.get(img["id"]) is not None
