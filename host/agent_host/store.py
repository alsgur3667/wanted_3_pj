"""대화와 설정을 로컬 SQLite에 둔다.

연결은 호출마다 열고 닫는다. FastAPI가 요청을 여러 스레드에서 처리하는데,
sqlite3 연결은 스레드끼리 나눠 쓸 수 없다. 프로토타입 규모에서는 이게 가장 단순하다.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from agent_host.presets import Preset
from agent_host.spec import Agent

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', preset_id TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL, body_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (agent_id TEXT PRIMARY KEY, values_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL, title TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, tracker TEXT NOT NULL DEFAULT 'none', target TEXT NOT NULL DEFAULT '',
    guide TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_members (
    project_id TEXT NOT NULL, account_id TEXT NOT NULL, PRIMARY KEY (project_id, account_id)
);
"""

DEFAULT_CHANNELS = ["요청", "회의", "개발", "진행"]
TEAM_CHAT = "팀 채팅"

# 시연용 계정. 비밀번호 없이 고르기만 한다(데모라고 밝힌다)
DEMO_ACCOUNTS = [
    ("jisoo", "지수", "non_dev", "기획"),
    ("hyunwoo", "현우", "dev", "개발"),
    ("seoyeon", "서연", "non_dev", "디자인"),
]
# 연결 대상(target)은 비워 두고 프로젝트 설정에서 채운다
DEMO_PROJECTS = [
    ("쇼핑앱", "github", ["jisoo", "hyunwoo", "seoyeon"]),
    ("사내 예약 시스템", "notion", ["hyunwoo", "seoyeon"]),
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(SCHEMA)
            # 채널 · 프로젝트 칸은 나중에 더했다. 예전 DB에도 붙인다(예전 대화는 채널이 아니다)
            columns = {r["name"] for r in db.execute("PRAGMA table_info(conversations)")}
            for name, kind in [("channel", "TEXT"), ("builtin", "INTEGER NOT NULL DEFAULT 0"),
                               ("project_id", "TEXT"), ("kind", "TEXT NOT NULL DEFAULT 'manager'")]:
                if name not in columns:
                    db.execute(f"ALTER TABLE conversations ADD COLUMN {name} {kind}")

    def _connect(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        return _Tx(db)

    # --- 대화 ---

    def create_conversation(self, preset_id: str, channel: str | None = None, builtin: bool = False,
                            project_id: str | None = None, kind: str = "manager") -> dict:
        conv = {"id": uuid.uuid4().hex, "title": channel or "", "preset_id": preset_id, "created_at": _now(),
                "channel": channel, "builtin": int(builtin), "project_id": project_id, "kind": kind}
        with self._connect() as db:
            db.execute(
                "INSERT INTO conversations (id, title, preset_id, created_at, channel, builtin, project_id, kind)"
                " VALUES (:id, :title, :preset_id, :created_at, :channel, :builtin, :project_id, :kind)", conv)
        return conv

    # --- 계정 ---

    def ensure_demo(self, preset_id: str = "non_dev") -> None:
        """계정이 하나도 없을 때만 데모 계정과 예시 프로젝트를 넣는다."""
        if self.list_accounts():
            return
        with self._connect() as db:
            db.executemany("INSERT INTO accounts VALUES (?, ?, ?, ?)", DEMO_ACCOUNTS)
        for name, tracker, members in DEMO_PROJECTS:
            self.create_project(name, tracker, "", "", members, preset_id)

    def list_accounts(self) -> list[dict]:
        with self._connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM accounts ORDER BY rowid")]

    def get_account(self, account_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        return dict(row) if row else None

    # --- 프로젝트: 연결(작업 보관소) 하나 + 구성원 + 채널들 + 팀 채팅 하나 ---

    def create_project(self, name: str, tracker: str, target: str, guide: str, members: list[str],
                       preset_id: str) -> dict:
        project_id = uuid.uuid4().hex
        with self._connect() as db:
            db.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?)",
                       (project_id, name, tracker, target, guide, _now()))
        self._set_members(project_id, members)
        for channel in DEFAULT_CHANNELS:
            self.create_conversation(preset_id, channel=channel, builtin=True, project_id=project_id)
        self.create_conversation(preset_id, channel=TEAM_CHAT, builtin=True, project_id=project_id, kind="team")
        return self.get_project(project_id)

    def update_project(self, project_id: str, *, name: str, tracker: str, target: str, guide: str,
                       members: list[str]) -> dict | None:
        with self._connect() as db:
            db.execute("UPDATE projects SET name = ?, tracker = ?, target = ?, guide = ? WHERE id = ?",
                       (name, tracker, target, guide, project_id))
        self._set_members(project_id, members)
        return self.get_project(project_id)

    def _set_members(self, project_id: str, members: list[str]) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM project_members WHERE project_id = ?", (project_id,))
            db.executemany("INSERT OR IGNORE INTO project_members VALUES (?, ?)", [(project_id, m) for m in members])

    def get_project(self, project_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if row is None:
                return None
            members = db.execute(
                "SELECT a.* FROM accounts a JOIN project_members m ON m.account_id = a.id"
                " WHERE m.project_id = ? ORDER BY a.rowid", (project_id,)).fetchall()
            convs = db.execute("SELECT * FROM conversations WHERE project_id = ? ORDER BY rowid",
                               (project_id,)).fetchall()
        project = dict(row)
        project["members"] = [dict(m) for m in members]
        project["channels"] = [_channel(c) for c in convs if c["kind"] == "manager"]
        project["team_chat_id"] = next((c["id"] for c in convs if c["kind"] == "team"), None)
        return project

    def list_projects(self, account_id: str) -> list[dict]:
        with self._connect() as db:
            ids = [r[0] for r in db.execute(
                "SELECT p.id FROM projects p JOIN project_members m ON m.project_id = p.id"
                " WHERE m.account_id = ? ORDER BY p.rowid", (account_id,))]
        return [self.get_project(i) for i in ids]

    def create_channel(self, project_id: str, name: str, preset_id: str) -> dict:
        if self.find_channel(project_id, name):
            raise ValueError(f"이미 있는 채널이다: {name}")
        return _channel(self.create_conversation(preset_id, channel=name, project_id=project_id))

    def find_channel(self, project_id: str, name: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM conversations WHERE project_id = ? AND kind = 'manager' AND channel = ?",
                             (project_id, name)).fetchone()
        return _channel(row) if row else None

    def list_conversations(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM conversations ORDER BY rowid DESC").fetchall()
        return [dict(r) for r in rows]

    def get_conversation(self, conversation_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        return dict(row) if row else None

    def set_preset(self, conversation_id: str, preset_id: str) -> None:
        with self._connect() as db:
            db.execute("UPDATE conversations SET preset_id = ? WHERE id = ?", (preset_id, conversation_id))

    def set_title_if_empty(self, conversation_id: str, title: str) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE conversations SET title = ? WHERE id = ? AND title = ''", (title, conversation_id)
            )

    def add_message(self, conversation_id: str, body: dict) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO messages (conversation_id, body_json, created_at) VALUES (?, ?, ?)",
                (conversation_id, json.dumps(body, ensure_ascii=False), _now()),
            )

    def messages(self, conversation_id: str) -> list[dict]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT body_json FROM messages WHERE conversation_id = ? ORDER BY id", (conversation_id,)
            ).fetchall()
        return [json.loads(r["body_json"]) for r in rows]

    # --- 설정 ---

    def saved_settings(self, agent_id: str) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT values_json FROM settings WHERE agent_id = ?", (agent_id,)).fetchone()
        return json.loads(row["values_json"]) if row else {}

    def save_settings(self, agent_id: str, values: dict) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO settings VALUES (?, ?) ON CONFLICT(agent_id) DO UPDATE SET values_json = excluded.values_json",
                (agent_id, json.dumps(values, ensure_ascii=False)),
            )


def _channel(row) -> dict:
    row = dict(row)
    return {"id": row["id"], "name": row["channel"], "preset_id": row["preset_id"], "builtin": bool(row["builtin"]),
            "kind": row["kind"]}


class _Tx:
    """`with`가 끝나면 커밋하고 연결을 닫는다 (sqlite3의 with는 닫지 않는다)."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def __enter__(self) -> sqlite3.Connection:
        return self.db

    def __exit__(self, exc_type, *_):
        with closing(self.db):
            if exc_type is None:
                self.db.commit()


def effective_settings(agent: Agent, preset: Preset, saved: dict) -> dict:
    values = {s.key: s.default for s in agent.settings}
    values.update(preset.settings.get(agent.id) or {})
    values.update(saved)
    return values


def missing_required(agent: Agent, values: dict) -> list[str]:
    return [s.key for s in agent.settings if s.required and values.get(s.key) in (None, "", [])]


def validate_settings(agent: Agent, values: dict) -> dict:
    known = {s.key: s for s in agent.settings}
    for key, value in values.items():
        setting = known.get(key)
        if setting is None:
            raise ValueError(f"모르는 설정: {key}")
        if value is None:
            continue
        if setting.type == "text" and not isinstance(value, str):
            raise ValueError(f"{setting.label}: 글자여야 한다")
        if setting.type == "bool" and not isinstance(value, bool):
            raise ValueError(f"{setting.label}: 참/거짓이어야 한다")
        if setting.type == "choice" and value not in setting.choices:
            raise ValueError(f"{setting.label}: 선택지에 없는 값이다 ({value})")
        if setting.type == "folders":
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ValueError(f"{setting.label}: 폴더 목록이어야 한다")
            for folder in value:
                if not Path(folder).is_dir():
                    raise ValueError(f"{setting.label}: 폴더가 없다 ({folder})")
    return values
