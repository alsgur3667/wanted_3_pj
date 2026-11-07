"""방향 기록. 사람이 맡긴 방향 하나가 끝날 때까지 남는 유일한 진실의 원천이다(11/08 설계 «방향과 덩어리»).

호스트는 이 기록을 만들고 실행기를 띄우기만 한다. 실행기는 기록을 읽어 다음 할 일을 한다.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Literal

from agent_host.jobs.integration import RunLocked, hold_lock
from agent_host.jobs.records import REPLACE_WAITS, _now

FORMAT = 1
FOLDER = "directions"


class DirectionLocked(RunLocked):
    """같은 방향의 실행기가 이미 돈다."""


def direction_dir(home: Path, direction_id: str) -> Path:
    return Path(home) / FOLDER / direction_id


def new_direction_id() -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


class Direction:
    def __init__(self, home: Path, data: dict):
        self.home = Path(home)
        self.data = data
        self.id = data["id"]
        self.dir = direction_dir(self.home, self.id)
        self._lock = threading.RLock()     # 살아 있음 표시 스레드와 본 작업이 같은 파일을 쓴다

    # ---------- 만들기 · 읽기 ----------

    @staticmethod
    def create(home: Path, repo_path: Path, slug: str, text: str, settings: dict, refs: list[Path], me: str) -> Direction:
        did = new_direction_id()
        folder = direction_dir(home, did)
        folder.mkdir(parents=True, exist_ok=False)
        copied = []
        for ref in refs:
            ref = Path(ref)
            target = folder / "refs" / ref.name
            target.parent.mkdir(parents=True, exist_ok=True)
            if ref.is_dir():
                shutil.copytree(ref, target)
            else:
                shutil.copy2(ref, target)
            copied.append({"name": ref.name, "from": str(ref)})
        data = {"format": FORMAT, "id": did, "repo": str(Path(repo_path)), "slug": slug, "text": text, "added": [], "settings": dict(settings),
                "status": "planning", "wait": None, "chunks": [], "issues": [], "notices": [], "refs": copied, "pr_unit_now": None,
                "limit_reset_at": None, "pid": None, "beat_at": None, "runner_commit": None, "approved": [], "started_by": me,
                "created_at": _now(), "understood": "", "pr_reason": "", "plan_notes": "", "replan": None, "switch_count": 0, "report": None}
        d = Direction(home, data)
        d.save()
        d.event("direction_start", note=text[:200])
        return d

    @staticmethod
    def load(home: Path, direction_id: str) -> Direction:
        path = direction_dir(home, direction_id) / "direction.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format") != FORMAT:
            raise ValueError(f"기록 형식이 다르다({data.get('format')} ≠ {FORMAT}). 이 실행기로 이어 가지 않는다")
        return Direction(home, data)

    def reload(self) -> None:
        """API 가 바꾼 기록(승인 · 선택)을 실행기가 다시 읽는다."""
        fresh = Direction.load(self.home, self.id)
        with self._lock:
            self.data = fresh.data

    # ---------- 쓰기 ----------

    def save(self) -> None:
        with self._lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            temp = self.dir / f"direction.json.{secrets.token_hex(4)}.tmp"
            try:
                temp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
                for wait in REPLACE_WAITS:     # Windows 는 다른 프로그램이 읽는 동안 바꾸지 못한다
                    try:
                        os.replace(temp, self.dir / "direction.json")
                        return
                    except PermissionError:
                        time.sleep(wait)
                os.replace(temp, self.dir / "direction.json")
            finally:
                temp.unlink(missing_ok=True)

    def event(self, kind: str, note: str = "", chunk: int | None = None) -> None:
        line = json.dumps({"at": _now(), "kind": kind, "chunk": chunk, "note": note}, ensure_ascii=False) + "\n"
        with self._lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            with (self.dir / "events.jsonl").open("a", encoding="utf-8") as f:
                f.write(line)

    def beat(self) -> None:
        with self._lock:
            self.data["beat_at"] = time.time()
            self.data["pid"] = os.getpid()
            self.save()

    def set_status(self, status: str, note: str = "") -> None:
        with self._lock:
            self.data["status"] = status
            self.save()
        self.event(f"status_{status}", note=note)

    def notice(self, text: str) -> None:
        with self._lock:
            self.data["notices"].append({"at": _now(), "text": text})
            self.save()
        self.event("notice", note=text)

    def wait_for(self, kind: Literal["approval", "switch", "failed"], card: dict) -> None:
        with self._lock:
            self.data["wait"] = {"kind": kind, **card}
            self.data["status"] = "waiting"
            self.save()
        self.event(f"wait_{kind}", note=str(card.get("reason", ""))[:200], chunk=card.get("chunk"))

    def clear_wait(self) -> None:
        with self._lock:
            self.data["wait"] = None
            self.save()

    def lock(self):
        return hold_lock(self.dir / "runner.lock", "이 방향의 실행기가 이미 돌고 있다", DirectionLocked)

    # ---------- 읽기 도우미 ----------

    def chunk(self, n: int) -> dict:
        return next(c for c in self.data["chunks"] if c["n"] == n)

    def issues_of(self, n: int) -> list[dict]:
        return [i for i in self.data["issues"] if i["chunk"] == n]


def list_directions(home: Path) -> list[str]:
    folder = Path(home) / FOLDER
    if not folder.exists():
        return []
    return sorted((p.name for p in folder.iterdir() if (p / "direction.json").exists()), reverse=True)
