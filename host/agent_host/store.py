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
CREATE TABLE IF NOT EXISTS app_config (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(SCHEMA)
            # 채널 칸은 나중에 더했다. 예전 DB에도 붙인다(예전 대화는 채널이 아니다)
            columns = {r["name"] for r in db.execute("PRAGMA table_info(conversations)")}
            if "channel" not in columns:
                db.execute("ALTER TABLE conversations ADD COLUMN channel TEXT")
            if "builtin" not in columns:
                db.execute("ALTER TABLE conversations ADD COLUMN builtin INTEGER NOT NULL DEFAULT 0")

    def _connect(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        return _Tx(db)

    # --- 대화 ---

    def create_conversation(self, preset_id: str, channel: str | None = None, builtin: bool = False) -> dict:
        conv = {"id": uuid.uuid4().hex, "title": channel or "", "preset_id": preset_id, "created_at": _now(),
                "channel": channel, "builtin": int(builtin)}
        with self._connect() as db:
            db.execute(
                "INSERT INTO conversations (id, title, preset_id, created_at, channel, builtin)"
                " VALUES (:id, :title, :preset_id, :created_at, :channel, :builtin)", conv)
        return conv

    # --- 채널: 채널 하나가 대화 하나다 ---

    def list_channels(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM conversations WHERE channel IS NOT NULL ORDER BY rowid").fetchall()
        return [_channel(r) for r in rows]

    def ensure_channels(self, names: list[str], preset_id: str) -> list[dict]:
        existing = {c["name"] for c in self.list_channels()}
        for name in names:
            if name not in existing:
                self.create_conversation(preset_id, channel=name, builtin=True)
        return self.list_channels()

    def create_channel(self, name: str, preset_id: str) -> dict:
        if name in {c["name"] for c in self.list_channels()}:
            raise ValueError(f"이미 있는 채널이다: {name}")
        return _channel(self.create_conversation(preset_id, channel=name))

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

    # --- 앱 설정(팀 저장소 · 나) ---

    def get_config(self, key: str) -> str:
        with self._connect() as db:
            row = db.execute("SELECT value FROM app_config WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else ""

    def set_config(self, key: str, value: str) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO app_config VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value))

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
    return {"id": row["id"], "name": row["channel"], "preset_id": row["preset_id"], "builtin": bool(row["builtin"])}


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
