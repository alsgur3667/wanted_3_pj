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


# --- 계정 · 프로젝트 · 채널 · 팀 채팅 ---


def new_project(store, **kw):
    store.ensure_demo()
    args = {"name": "앱", "tracker": "github", "target": "o/r", "guide": "", "members": ["hyunwoo", "jisoo"]}
    return store.create_project(**{**args, **kw}, preset_id="non_dev")


def test_데모_계정과_예시_프로젝트는_처음_한_번만_넣는다(tmp_path):
    store = Store(tmp_path / "host.db")
    assert store.list_accounts() == []
    store.ensure_demo()
    store.ensure_demo()
    accounts = store.list_accounts()
    assert [(a["id"], a["role"]) for a in accounts] == [("jisoo", "non_dev"), ("hyunwoo", "dev"), ("seoyeon", "non_dev")]
    assert [p["name"] for p in store.list_projects("hyunwoo")] == ["쇼핑앱", "사내 예약 시스템"]
    assert [p["name"] for p in store.list_projects("jisoo")] == ["쇼핑앱"]  # 속한 프로젝트만
    assert store.get_account("ghost") is None


def test_프로젝트를_만들면_기본_채널과_팀_채팅이_생긴다(tmp_path):
    store = Store(tmp_path / "host.db")
    project = new_project(store)
    assert [c["name"] for c in project["channels"]] == ["요청", "회의", "개발", "진행"]
    assert all(c["kind"] == "manager" and c["builtin"] for c in project["channels"])
    team = store.get_conversation(project["team_chat_id"])
    assert team["kind"] == "team" and team["project_id"] == project["id"]
    assert [m["id"] for m in project["members"]] == ["jisoo", "hyunwoo"]  # 계정 순서
    assert project["tracker"] == "github" and project["target"] == "o/r"


def test_프로젝트를_고친다(tmp_path):
    store = Store(tmp_path / "host.db")
    project = new_project(store)
    changed = store.update_project(project["id"], name="새 이름", tracker="notion", target="db1", guide="존댓말",
                                   members=["seoyeon"])
    assert (changed["name"], changed["tracker"], changed["target"], changed["guide"]) == ("새 이름", "notion", "db1", "존댓말")
    assert [m["id"] for m in changed["members"]] == ["seoyeon"]
    assert store.get_project("없음") is None


def test_채널은_프로젝트_안에서만_이름이_겹치면_안_된다(tmp_path):
    store = Store(tmp_path / "host.db")
    a, b = new_project(store, name="A"), new_project(store, name="B")
    made = store.create_channel(a["id"], "디자인", "dev")
    assert made["name"] == "디자인" and made["builtin"] is False
    with pytest.raises(ValueError):
        store.create_channel(a["id"], "디자인", "dev")
    store.create_channel(b["id"], "디자인", "dev")  # 다른 프로젝트는 괜찮다
    assert [c["name"] for c in store.get_project(a["id"])["channels"]][-1] == "디자인"
    assert store.find_channel(a["id"], "진행")["name"] == "진행"
    assert store.find_channel(a["id"], "없음") is None


def test_메시지에_작성자가_남는다(tmp_path):
    store = Store(tmp_path / "host.db")
    project = new_project(store)
    store.add_message(project["team_chat_id"], {"role": "user", "content": "점심 뭐 먹지", "author": "jisoo"})
    assert store.messages(project["team_chat_id"])[0]["author"] == "jisoo"


def test_예전_DB에도_새_칸을_더한다(tmp_path):
    import sqlite3

    db = tmp_path / "old.db"
    with sqlite3.connect(db) as raw:
        raw.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', preset_id TEXT NOT NULL, created_at TEXT NOT NULL)")
        raw.execute("INSERT INTO conversations VALUES ('old', '예전 대화', 'general', '2026-10-19')")
    store = Store(db)
    old = store.get_conversation("old")
    assert old["title"] == "예전 대화" and old["project_id"] is None and old["kind"] == "manager"
    assert new_project(store)["channels"]
