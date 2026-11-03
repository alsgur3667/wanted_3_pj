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


# --- 계정 · 프로젝트 · 사람마다 작업 도구 · 채널 · 팀 채팅 ---


def new_project(store, **kw):
    store.ensure_demo()
    args = {"name": "앱", "guide": "", "members": ["hyunwoo", "jisoo"]}
    return store.create_project(**{**args, **kw}, preset_id="non_dev")


def tools(project):
    return {m["id"]: (m["tracker"], m["target"]) for m in project["members"]}


def test_데모_계정과_예시_프로젝트는_처음_한_번만_넣는다(tmp_path):
    store = Store(tmp_path / "host.db")
    assert store.list_accounts() == []
    store.ensure_demo()
    store.ensure_demo()
    accounts = store.list_accounts()
    assert [(a["id"], a["role"]) for a in accounts] == [("jisoo", "non_dev"), ("hyunwoo", "dev"), ("seoyeon", "non_dev")]
    shop, booking = store.list_projects("hyunwoo")
    assert (shop["name"], booking["name"]) == ("쇼핑앱", "사내 예약 시스템")
    assert tools(shop) == {"jisoo": ("notion", ""), "hyunwoo": ("github", ""), "seoyeon": ("slack", "")}
    assert [p["name"] for p in store.list_projects("jisoo")] == ["쇼핑앱"]  # 속한 프로젝트만
    assert store.get_account("ghost") is None


def test_프로젝트를_만들면_기본_채널과_팀_채팅이_생기고_작업_도구는_비어_있다(tmp_path):
    store = Store(tmp_path / "host.db")
    project = new_project(store)
    assert [c["name"] for c in project["channels"]] == ["요청", "회의", "개발", "진행"]
    assert all(c["kind"] == "manager" and c["builtin"] for c in project["channels"])
    team = store.get_conversation(project["team_chat_id"])
    assert team["kind"] == "team" and team["project_id"] == project["id"]
    assert [m["id"] for m in project["members"]] == ["jisoo", "hyunwoo"]  # 계정 순서
    assert tools(project) == {"jisoo": ("none", ""), "hyunwoo": ("none", "")}


def test_작업_도구는_사람마다_고른다(tmp_path):
    store = Store(tmp_path / "host.db")
    project = new_project(store)
    assert store.set_connection(project["id"], "hyunwoo", "github", "o/r")
    assert store.set_connection(project["id"], "jisoo", "slack", "C1")
    assert not store.set_connection(project["id"], "seoyeon", "jira", "X")  # 구성원이 아니다
    assert tools(store.get_project(project["id"])) == {"jisoo": ("slack", "C1"), "hyunwoo": ("github", "o/r")}


def test_프로젝트를_고쳐도_남는_구성원의_작업_도구는_그대로다(tmp_path):
    store = Store(tmp_path / "host.db")
    project = new_project(store)
    store.set_connection(project["id"], "hyunwoo", "github", "o/r")
    changed = store.update_project(project["id"], name="새 이름", guide="존댓말", members=["hyunwoo", "seoyeon"])
    assert (changed["name"], changed["guide"]) == ("새 이름", "존댓말")
    assert tools(changed) == {"hyunwoo": ("github", "o/r"), "seoyeon": ("none", "")}
    assert store.update_project(project["id"], name="x", guide="", members=[])["members"] == []
    assert store.get_project("없음") is None
    assert store.find_project("x")["id"] == project["id"] and store.find_project("없음") is None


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


def test_계정을_더하고_앱_설정을_읽고_쓴다(tmp_path):
    store = Store(tmp_path / "host.db")
    store.add_account("alsgur3667", "고민혁", "dev")
    store.add_account("alsgur3667", "다른 이름", "dev")  # 이미 있으면 그대로
    assert store.get_account("alsgur3667")["name"] == "고민혁"
    assert store.get_config("team_repo") == ""
    store.set_config("team_repo", "o/r")
    assert Store(tmp_path / "host.db").get_config("team_repo") == "o/r"


def test_예전_DB에도_새_칸을_더한다(tmp_path):
    import sqlite3

    db = tmp_path / "old.db"
    with sqlite3.connect(db) as raw:
        raw.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', preset_id TEXT NOT NULL, created_at TEXT NOT NULL)")
        raw.execute("INSERT INTO conversations VALUES ('old', '예전 대화', 'general', '2026-10-19')")
        # 10/23 오전 모양: 프로젝트에 연결 칸이 있고 구성원 표에는 없다
        raw.execute("CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, tracker TEXT NOT NULL DEFAULT 'none',"
                    " target TEXT NOT NULL DEFAULT '', guide TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)")
        raw.execute("CREATE TABLE project_members (project_id TEXT NOT NULL, account_id TEXT NOT NULL,"
                    " PRIMARY KEY (project_id, account_id))")
    store = Store(db)
    old = store.get_conversation("old")
    assert old["title"] == "예전 대화" and old["project_id"] is None and old["kind"] == "manager"
    project = new_project(store)
    assert project["channels"] and tools(project)["hyunwoo"] == ("none", "")


def test_데모_계정은_공용_데모_비밀번호로_로그인한다(tmp_path):
    from agent_host.store import DEMO_PASSWORD

    store = Store(tmp_path / "host.db")
    store.ensure_demo()
    assert store.check_login("hyunwoo", DEMO_PASSWORD)["name"] == "현우"
    assert store.check_login("hyunwoo", "틀림") is None
    assert store.check_login("ghost", DEMO_PASSWORD) is None
    assert "password_hash" not in store.list_accounts()[0]
    store.add_account("alsgur3667", "고민혁", "dev")
    assert store.check_login("alsgur3667", DEMO_PASSWORD)["role"] == "dev"


def test_비밀번호_없던_예전_계정에도_데모_비밀번호를_준다(tmp_path):
    import sqlite3

    from agent_host.store import DEMO_PASSWORD

    db = tmp_path / "old.db"
    with sqlite3.connect(db) as raw:
        raw.execute("CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL, title TEXT NOT NULL DEFAULT '')")
        raw.execute("INSERT INTO accounts VALUES ('jisoo', '지수', 'non_dev', '기획')")
    store = Store(db)
    assert store.check_login("jisoo", DEMO_PASSWORD) is None
    store.ensure_demo()
    assert store.check_login("jisoo", DEMO_PASSWORD)["name"] == "지수"


def test_내_대화와_최근_대화(tmp_path):
    store = Store(tmp_path / "host.db")
    project = new_project(store)
    mine = store.create_conversation("non_dev", owner="hyunwoo")
    store.create_conversation("non_dev", owner="jisoo")
    assert [c["id"] for c in store.list_conversations(owner="hyunwoo")] == [mine["id"]]
    store.set_title_if_empty(mine["id"], "다운로드 정리")
    store.add_message(mine["id"], {"role": "user", "content": "다운로드 폴더 정리해 줘"})
    channel = project["channels"][0]
    store.add_message(channel["id"], {"role": "user", "content": "버튼이 안 눌려요", "author": "jisoo"})
    store.add_message(project["team_chat_id"], {"role": "assistant", "content": None, "tool_calls": []})
    recent = store.recent("hyunwoo")
    assert [(r["place"], r["last"]) for r in recent] == [
        ("앱 · 팀 채팅", "(도구 실행)"), ("앱 · # 요청", "버튼이 안 눌려요"), ("내 대화", "다운로드 폴더 정리해 줘")]
    assert recent[2]["title"] == "다운로드 정리"
    assert [r["place"] for r in store.recent("seoyeon")] == []  # 프로젝트에도 없고 내 대화도 없다


def test_프로젝트_이슈_형식을_저장하고_빼고_고치면_그대로_둔다(tmp_path):
    """10/28 A: 팀이 이슈 본문 형식을 바꾼다. 앱이 이름 · 지침만 보내도 저장한 형식은 지우지 않는다."""
    store = Store(tmp_path / "host.db")
    project = new_project(store)
    assert project["issue_format"] == {}
    changed = store.update_project(project["id"], name="쇼핑앱", guide="", members=["hyunwoo"],
                                   issue_format={"bug": "문제: {현상}"})
    assert changed["issue_format"] == {"bug": "문제: {현상}"}
    again = store.update_project(project["id"], name="쇼핑앱", guide="짧게", members=["hyunwoo"])
    assert again["issue_format"] == {"bug": "문제: {현상}"}
    assert Store(tmp_path / "host.db").get_project(project["id"])["issue_format"] == {"bug": "문제: {현상}"}


def test_쉬운_제목은_원래_제목이_같을_때만_꺼낸다(tmp_path):
    store = Store(tmp_path / "host.db")
    assert store.plain_title("owner/app", 7, "버튼 색이 안 바뀜") is None
    store.save_plain_title("owner/app", 7, "버튼 색이 안 바뀜", "버튼 색 바꾸기")
    assert store.plain_title("owner/app", 7, "버튼 색이 안 바뀜") == "버튼 색 바꾸기"
    assert store.plain_title("owner/app", 7, "버튼 색 수정 요청") is None
    store.save_plain_title("owner/app", 7, "버튼 색 수정 요청", "버튼 색 고치기")
    assert store.plain_title("owner/app", 7, "버튼 색 수정 요청") == "버튼 색 고치기"
    assert store.plain_title("owner/app", 7, "버튼 색이 안 바뀜") is None
