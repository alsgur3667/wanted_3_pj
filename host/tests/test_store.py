"""SQLite 저장소와 설정 병합·검증."""

from __future__ import annotations

import pytest

from agent_host.presets import Preset
from agent_host.spec import Agent, Setting
from agent_host.store import Store, effective_settings, missing_required, validate_settings

AGENT = Agent(
    id="fileflow",
    name="파일 정리기",
    description="",
    settings=[
        Setting("roots", "다룰 폴더", type="folders", required=True),
        Setting("mode", "모드", type="choice", choices=("빠름", "꼼꼼"), default="빠름"),
        Setting("note", "메모", type="text"),
        Setting("dry", "연습", type="bool", default=False),
    ],
)


def preset_with(values: dict) -> Preset:
    return Preset(id="p", name="P", system_prompt="", agents=["fileflow"], settings={"fileflow": values})


def test_대화와_메시지를_저장하고_다시_읽는다(tmp_path):
    db = tmp_path / "host.db"
    conv = Store(db).create_conversation("general")
    Store(db).add_message(conv["id"], {"role": "user", "content": "안녕"})
    again = Store(db)
    assert again.get_conversation(conv["id"])["preset_id"] == "general"
    assert again.messages(conv["id"]) == [{"role": "user", "content": "안녕"}]


def test_대화_목록은_최신순(tmp_path):
    store = Store(tmp_path / "host.db")
    first = store.create_conversation("general")
    second = store.create_conversation("general")
    assert [c["id"] for c in store.list_conversations()] == [second["id"], first["id"]]


def test_제목은_비어_있을_때만_정한다(tmp_path):
    store = Store(tmp_path / "host.db")
    conv = store.create_conversation("general")
    store.set_title_if_empty(conv["id"], "첫 질문")
    store.set_title_if_empty(conv["id"], "두 번째")
    assert store.get_conversation(conv["id"])["title"] == "첫 질문"


def test_프리셋을_바꾼다(tmp_path):
    store = Store(tmp_path / "host.db")
    conv = store.create_conversation("general")
    store.set_preset(conv["id"], "developer")
    assert store.get_conversation(conv["id"])["preset_id"] == "developer"


def test_설정을_저장하고_읽는다(tmp_path):
    store = Store(tmp_path / "host.db")
    assert store.saved_settings("fileflow") == {}
    store.save_settings("fileflow", {"roots": ["C:/a"]})
    assert Store(tmp_path / "host.db").saved_settings("fileflow") == {"roots": ["C:/a"]}


def test_설정_우선순위는_기본값_프리셋_저장값_순():
    assert effective_settings(AGENT, preset_with({"roots": ["P"]}), {"roots": ["S"]})["roots"] == ["S"]
    assert effective_settings(AGENT, preset_with({"roots": ["P"]}), {})["roots"] == ["P"]
    assert effective_settings(AGENT, preset_with({}), {})["mode"] == "빠름"


def test_빈_필수값을_찾는다():
    assert missing_required(AGENT, {"roots": []}) == ["roots"]
    assert missing_required(AGENT, {"roots": None}) == ["roots"]
    assert missing_required(AGENT, {"roots": ["C:/a"]}) == []


def test_모르는_키와_없는_폴더는_거부(tmp_path):
    with pytest.raises(ValueError, match="모르는 설정"):
        validate_settings(AGENT, {"nope": 1})
    with pytest.raises(ValueError, match="폴더가 없다"):
        validate_settings(AGENT, {"roots": [str(tmp_path / "없음")]})
    assert validate_settings(AGENT, {"roots": [str(tmp_path)]}) == {"roots": [str(tmp_path)]}


def test_타입이_틀린_값은_거부():
    with pytest.raises(ValueError, match="선택지"):
        validate_settings(AGENT, {"mode": "아무거나"})
    with pytest.raises(ValueError):
        validate_settings(AGENT, {"dry": "yes"})
    with pytest.raises(ValueError):
        validate_settings(AGENT, {"note": 3})
    with pytest.raises(ValueError):
        validate_settings(AGENT, {"roots": "C:/a"})
