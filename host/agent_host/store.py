"""대화와 설정을 로컬 SQLite에 둔다.

연결은 호출마다 열고 닫는다. FastAPI가 요청을 여러 스레드에서 처리하는데,
sqlite3 연결은 스레드끼리 나눠 쓸 수 없다. 프로토타입 규모에서는 이게 가장 단순하다.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time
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
    id TEXT PRIMARY KEY, name TEXT NOT NULL, guide TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_members (
    project_id TEXT NOT NULL, account_id TEXT NOT NULL, PRIMARY KEY (project_id, account_id)
);
CREATE TABLE IF NOT EXISTS app_config (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS plain_titles (
    repo TEXT, number INTEGER, title TEXT, plain TEXT, PRIMARY KEY (repo, number)
);
"""

DEFAULT_CHANNELS = ["요청", "회의", "개발", "진행"]
TEAM_CHAT = "팀 채팅"

# 시연용 계정. 실제 서비스 계정이 아니라 발표에서 «데모 계정»이라고 밝힌다.
# 데모 비밀번호는 비밀이 아니다: 로그인 화면의 «○○로 보기» 버튼이 채워 넣는 공용 값이다(앱 login_page.dart와 같다)
DEMO_PASSWORD = "demo1234"
ACCOUNT_COLUMNS = "id, name, role, title"
DEMO_ACCOUNTS = [
    ("jisoo", "지수", "non_dev", "기획"),
    ("hyunwoo", "현우", "dev", "개발"),
    ("seoyeon", "서연", "non_dev", "디자인"),
]
# «로컬로 사용하기» 계정(11/09): 팀 서버 없이 이 PC 에서만 쓸 때. 데모 계정과 따로 둔다
LOCAL_ACCOUNT = ("local", "나", "dev", "로컬")
# 작업 도구는 사람마다 고른다(프로젝트 × 사람). 연결 대상(target)은 비워 두고 각자 채운다
DEMO_PROJECTS = [
    ("쇼핑앱", {"jisoo": "notion", "hyunwoo": "github", "seoyeon": "slack"}),
    ("사내 예약 시스템", {"hyunwoo": "github", "seoyeon": "jira"}),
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
                               ("project_id", "TEXT"), ("kind", "TEXT NOT NULL DEFAULT 'manager'"),
                               ("owner", "TEXT"), ("archived", "INTEGER NOT NULL DEFAULT 0")]:
                if name not in columns:
                    db.execute(f"ALTER TABLE conversations ADD COLUMN {name} {kind}")
            # 로그인(10/23). 예전 DB의 계정 표에도 비밀번호 칸을 붙인다
            if "password_hash" not in {r["name"] for r in db.execute("PRAGMA table_info(accounts)")}:
                db.execute("ALTER TABLE accounts ADD COLUMN password_hash TEXT NOT NULL DEFAULT ''")
            # 이슈 본문 형식(10/28). 팀이 앱에서 바꾼다. JSON {종류: 형식}
            if "issue_format" not in {r["name"] for r in db.execute("PRAGMA table_info(projects)")}:
                db.execute("ALTER TABLE projects ADD COLUMN issue_format TEXT NOT NULL DEFAULT ''")
            # 작업 도구는 사람마다 고른다(10/23). 예전 DB의 구성원 표에도 칸을 붙인다
            columns = {r["name"] for r in db.execute("PRAGMA table_info(project_members)")}
            for name in ("tracker", "target"):
                if name not in columns:
                    default = "'none'" if name == "tracker" else "''"
                    db.execute(f"ALTER TABLE project_members ADD COLUMN {name} TEXT NOT NULL DEFAULT {default}")

    def _connect(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        return _Tx(db)

    # --- 대화 ---

    def create_conversation(self, preset_id: str, channel: str | None = None, builtin: bool = False,
                            project_id: str | None = None, kind: str = "manager", owner: str | None = None) -> dict:
        conv = {"id": uuid.uuid4().hex, "title": channel or "", "preset_id": preset_id, "created_at": _now(),
                "channel": channel, "builtin": int(builtin), "project_id": project_id, "kind": kind, "owner": owner}
        with self._connect() as db:
            db.execute(
                "INSERT INTO conversations (id, title, preset_id, created_at, channel, builtin, project_id, kind, owner)"
                " VALUES (:id, :title, :preset_id, :created_at, :channel, :builtin, :project_id, :kind, :owner)", conv)
        return conv

    # --- 계정 ---

    def ensure_demo(self, preset_id: str = "non_dev") -> None:
        """계정이 하나도 없을 때만 데모 계정과 예시 프로젝트를 넣는다. 비밀번호가 없는 계정에는 데모 비밀번호를 준다."""
        if self.list_accounts():
            self._fill_passwords()
            return
        with self._connect() as db:
            db.executemany(f"INSERT INTO accounts ({ACCOUNT_COLUMNS}) VALUES (?, ?, ?, ?)", DEMO_ACCOUNTS)
        self._fill_passwords()
        for name, tools in DEMO_PROJECTS:
            project = self.create_project(name, "", list(tools), preset_id)
            for account_id, tracker in tools.items():
                self.set_connection(project["id"], account_id, tracker, "")

    def ensure_local_account(self) -> dict:
        """«로컬로 사용하기»(11/09) 계정. 팀 서버 없이 이 PC 호스트만 쓸 때 로그인 없이 이 계정으로 들어간다.
        없으면 만들고, 있으면 그대로 돌려준다."""
        if self.get_account(LOCAL_ACCOUNT[0]) is None:
            self.add_account(*LOCAL_ACCOUNT)
        return self.get_account(LOCAL_ACCOUNT[0])

    def add_account(self, account_id: str, name: str, role: str, title: str = "") -> None:
        with self._connect() as db:
            db.execute(f"INSERT OR IGNORE INTO accounts ({ACCOUNT_COLUMNS}, password_hash) VALUES (?, ?, ?, ?, ?)",
                       (account_id, name, role, title, _hash(account_id, DEMO_PASSWORD)))

    def _fill_passwords(self) -> None:
        with self._connect() as db:
            empty = [r[0] for r in db.execute("SELECT id FROM accounts WHERE password_hash = ''")]
            db.executemany("UPDATE accounts SET password_hash = ? WHERE id = ?",
                           [(_hash(i, DEMO_PASSWORD), i) for i in empty])

    def check_login(self, account_id: str, password: str) -> dict | None:
        """아이디 · 비밀번호가 맞으면 계정(비밀번호 칸은 빼고), 아니면 None."""
        with self._connect() as db:
            row = db.execute("SELECT password_hash FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if row is None or not row[0] or row[0] != _hash(account_id, password):
            return None
        return self.get_account(account_id)

    # --- 로그인 세션(서버 호스트가 요구한다) ---

    SESSION_SECONDS = 14 * 24 * 3600

    def new_session(self, account_id: str, now: float | None = None) -> str:
        """새 토큰을 만들어 돌려준다. DB 에는 해시만 남긴다."""
        token = secrets.token_urlsafe(32)
        with self._connect() as db:
            db.execute("INSERT INTO sessions (token_hash, account_id, created) VALUES (?, ?, ?)",
                       (_token_hash(token), account_id, time.time() if now is None else now))
        return token

    def session_account(self, token: str, now: float | None = None) -> str | None:
        """토큰이 가리키는 계정. 모르거나 기한(14일)이 지났으면 None."""
        with self._connect() as db:
            row = db.execute("SELECT account_id, created FROM sessions WHERE token_hash = ?",
                             (_token_hash(token),)).fetchone()
        if row is None or (time.time() if now is None else now) - row["created"] > self.SESSION_SECONDS:
            return None
        return row["account_id"]

    def list_accounts(self) -> list[dict]:
        with self._connect() as db:
            return [dict(r) for r in db.execute(f"SELECT {ACCOUNT_COLUMNS} FROM accounts ORDER BY rowid")]

    def get_account(self, account_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute(f"SELECT {ACCOUNT_COLUMNS} FROM accounts WHERE id = ?", (account_id,)).fetchone()
        return dict(row) if row else None

    # --- 프로젝트: 구성원(각자 고른 작업 도구) + 채널들 + 팀 채팅 하나 ---

    def create_project(self, name: str, guide: str, members: list[str], preset_id: str) -> dict:
        project_id = uuid.uuid4().hex
        with self._connect() as db:
            db.execute("INSERT INTO projects (id, name, guide, created_at) VALUES (?, ?, ?, ?)",
                       (project_id, name, guide, _now()))
        self._set_members(project_id, members)
        for channel in DEFAULT_CHANNELS:
            self.create_conversation(preset_id, channel=channel, builtin=True, project_id=project_id)
        self.create_conversation(preset_id, channel=TEAM_CHAT, builtin=True, project_id=project_id, kind="team")
        return self.get_project(project_id)

    def update_project(self, project_id: str, *, name: str, guide: str, members: list[str],
                       issue_format: dict | None = None) -> dict | None:
        """issue_format 을 주지 않으면(None) 저장한 형식을 그대로 둔다 — 앱이 이름 · 지침만 보내도 지워지지 않게."""
        with self._connect() as db:
            db.execute("UPDATE projects SET name = ?, guide = ? WHERE id = ?", (name, guide, project_id))
            if issue_format is not None:
                db.execute("UPDATE projects SET issue_format = ? WHERE id = ?",
                           (json.dumps(issue_format, ensure_ascii=False) if issue_format else "", project_id))
        self._set_members(project_id, members)
        return self.get_project(project_id)

    def _set_members(self, project_id: str, members: list[str]) -> None:
        """남는 구성원의 작업 도구는 그대로 두고, 빠진 사람만 지우고 새 사람만 넣는다."""
        with self._connect() as db:
            keep = f" AND account_id NOT IN ({','.join('?' * len(members))})" if members else ""
            db.execute(f"DELETE FROM project_members WHERE project_id = ?{keep}", (project_id, *members))
            db.executemany("INSERT OR IGNORE INTO project_members (project_id, account_id) VALUES (?, ?)",
                           [(project_id, m) for m in members])

    def set_connection(self, project_id: str, account_id: str, tracker: str, target: str) -> bool:
        """이 프로젝트에서 이 사람이 쓰는 작업 도구. 구성원이 아니면 False."""
        with self._connect() as db:
            done = db.execute("UPDATE project_members SET tracker = ?, target = ? WHERE project_id = ? AND account_id = ?",
                              (tracker, target, project_id, account_id)).rowcount
        return bool(done)

    def find_project(self, name: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT id FROM projects WHERE name = ?", (name,)).fetchone()
        return self.get_project(row[0]) if row else None

    def get_project(self, project_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if row is None:
                return None
            members = db.execute(
                "SELECT a.id, a.name, a.role, a.title, m.tracker, m.target FROM accounts a"
                " JOIN project_members m ON m.account_id = a.id"
                " WHERE m.project_id = ? ORDER BY a.rowid", (project_id,)).fetchall()
            convs = db.execute("SELECT * FROM conversations WHERE project_id = ? ORDER BY rowid",
                               (project_id,)).fetchall()
        project = {k: row[k] for k in ("id", "name", "guide", "created_at")}
        project["issue_format"] = json.loads(row["issue_format"]) if row["issue_format"] else {}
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

    # --- 앱 설정(10/22의 팀 저장소 설정 등) ---

    def get_config(self, key: str) -> str:
        with self._connect() as db:
            row = db.execute("SELECT value FROM app_config WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else ""

    def set_config(self, key: str, value: str) -> None:
        with self._connect() as db:
            db.execute("INSERT INTO app_config VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                       (key, value))

    def list_conversations(self, owner: str | None = None, archived: bool = False) -> list[dict]:
        """owner를 주면 그 사람의 «내 대화»(프로젝트 밖 대화)만, 최신순. archived 면 보관함의 대화만."""
        with self._connect() as db:
            if owner is None:
                rows = db.execute("SELECT * FROM conversations ORDER BY rowid DESC").fetchall()
            else:
                rows = db.execute("SELECT * FROM conversations WHERE project_id IS NULL AND owner = ? AND archived = ?"
                                  " ORDER BY rowid DESC", (owner, int(archived))).fetchall()
        return [dict(r) for r in rows]

    def set_archived(self, conversation_id: str, archived: bool) -> None:
        with self._connect() as db:
            db.execute("UPDATE conversations SET archived = ? WHERE id = ?", (int(archived), conversation_id))

    def delete_conversation(self, conversation_id: str) -> None:
        """대화와 그 메시지를 지운다(보관함의 «완전히 삭제»). 되돌릴 수 없다."""
        with self._connect() as db:
            db.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    def recent(self, account_id: str, limit: int = 8) -> list[dict]:
        """홈의 «최근 대화»: 내 대화와 내가 속한 프로젝트의 채널 · 팀 채팅 중 글이 있는 것, 마지막 글 순."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT c.id, c.title, c.channel, c.kind, c.project_id, p.name AS project, m.body_json, m.created_at"
                " FROM conversations c"
                " JOIN messages m ON m.id = (SELECT MAX(id) FROM messages WHERE conversation_id = c.id)"
                " LEFT JOIN projects p ON p.id = c.project_id"
                " WHERE (c.project_id IS NULL AND c.owner = ? AND c.archived = 0)"
                "    OR c.project_id IN (SELECT project_id FROM project_members WHERE account_id = ?)"
                " ORDER BY m.id DESC LIMIT ?", (account_id, account_id, limit)).fetchall()
        out = []
        for r in rows:
            body = json.loads(r["body_json"])
            text = body.get("content") if isinstance(body.get("content"), str) else ""
            if r["project_id"] is None:
                place = "내 대화"
            else:
                place = f"{r['project']} · " + ("팀 채팅" if r["kind"] == "team" else f"# {r['channel']}")
            out.append({"id": r["id"], "title": r["title"] or "새 대화", "place": place, "project_id": r["project_id"],
                        "last": (text or "(도구 실행)")[:80], "at": r["created_at"]})
        return out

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

    def clear_messages(self, conversation_id: str) -> int:
        """대화의 메시지를 모두 지운다(시연 · 연습 전에 깨끗한 화면). 지운 수를 돌려준다."""
        with self._connect() as db:
            return db.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,)).rowcount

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

    # --- 쉬운 제목(비개발자용 이슈 제목 요약) ---

    def plain_title(self, repo: str, number: int, title: str) -> str | None:
        """저장된 쉬운 제목을 돌려준다. 저장할 때의 원래 제목이 지금 제목과 다르면 None이다."""
        with self._connect() as db:
            row = db.execute("SELECT title, plain FROM plain_titles WHERE repo = ? AND number = ?",
                             (repo, number)).fetchone()
        return row["plain"] if row and row["title"] == title else None

    def save_plain_title(self, repo: str, number: int, title: str, plain: str) -> None:
        """쉬운 제목을 저장한다. 같은 이슈가 있으면 덮어쓴다."""
        with self._connect() as db:
            db.execute(
                "INSERT INTO plain_titles VALUES (?, ?, ?, ?) "
                "ON CONFLICT(repo, number) DO UPDATE SET title = excluded.title, plain = excluded.plain",
                (repo, number, title, plain),
            )


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _hash(account_id: str, password: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), f"agency:{account_id}".encode(), 50_000).hex()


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
