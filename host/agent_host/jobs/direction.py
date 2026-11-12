"""방향 기록. 사람이 맡긴 방향 하나가 끝날 때까지 남는 유일한 진실의 원천이다(11/08 설계 «방향과 덩어리»).

호스트는 이 기록을 만들고 실행기를 띄우기만 한다. 실행기는 기록을 읽어 다음 할 일을 한다.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import threading
import time
from datetime import datetime
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from agent_host.jobs.integration import RunLocked, hold_lock
from agent_host.jobs.records import REPLACE_WAITS, _now, _process_started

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
            if self.data.get("pid") != os.getpid():
                self.data["pid"] = os.getpid()
                self.data["pid_started"] = _process_started(os.getpid())
            self.save()

    def set_status(self, status: str, note: str = "") -> None:
        with self._lock:
            self.data["status"] = status
            if status != "running":     # 멈춤 · 한도 · 끝남이면 실행기의 지금 단계는 없다
                self.data["phase"] = None
            self.save()
        self.event(f"status_{status}", note=note)

    def set_phase(self, kind: str | None) -> None:
        """실행기의 지금 단계(planning · issues · checking · reporting). 이슈가 없는 단계도 «지금» 탭에 보이게 한다(11/09 실시험 3)."""
        with self._lock:
            self.data["phase"] = {"kind": kind, "at": _now()} if kind else None
            self.save()

    def notice(self, text: str) -> None:
        with self._lock:
            self.data["notices"].append({"at": _now(), "text": text})
            self.save()
        self.event("notice", note=text)

    def wait_for(self, kind: Literal["approval", "switch", "failed"], card: dict) -> None:
        with self._lock:
            self.data["wait"] = {"kind": kind, **card}
            self.data["status"] = "waiting"
            self.data["phase"] = None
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


# ---------- 이슈 만들기(11/08 설계 «총괄» 코드 검사 · «권한 경계») ----------

def body_hash(text: str) -> str:
    """GitHub 가 줄바꿈을 바꿔 돌려줘도 같은 본문으로 본다."""
    return hashlib.sha256((text or "").replace("\r\n", "\n").strip().encode("utf-8")).hexdigest()


def _footer(direction: Direction, row: dict) -> str:
    return (f"\n\n<!-- auto-direction id={direction.id} chunk={row['chunk']} key={row['key']}"
            f" retry_of={row.get('retry_of') or ''} -->")


def publish_chunk(gh, direction: Direction, chunk: int, me: str, review: Callable) -> list[dict]:
    """이 덩어리 이슈 중 아직 번호가 없는 것만 만든다. 하나 만들 때마다 기록해 끊겨도 같은 이슈를 두 번 만들지 않는다.
    review(draft, open_issues) 는 intake.review_draft 를 감싼 것이다. 중복 신호만 쓴다. 범위 · 정보 판단은 총괄 계획 검사가 이미 했다."""
    from agent_host.jobs.queue import DIRECTION     # queue 가 이 모듈을 import 한다
    repo = direction.data["slug"]
    open_issues = None
    for row in direction.issues_of(chunk):
        if row.get("number") or row.get("state") == "dropped":
            continue
        if open_issues is None:
            gh.ensure_labels(repo, [DIRECTION])     # 11/08 실제 시험: 처음 쓰는 저장소에 라벨이 없어 이슈 만들기가 실패했다
            open_issues = gh.open_issues(repo)
        verdict = review({"title": row["title"], "body": row["body"]}, open_issues)
        dup = getattr(verdict, "duplicate_of", None)
        if not verdict.passed and dup:
            if any(r.get("number") == dup for r in direction.data["issues"]):     # 이 방향이 이미 쓰는 이슈다. 같은 이슈를 두 작업이 함께 돌면 작업 폴더가 깨진다
                row["state"] = "dropped"
                direction.save()
                direction.notice(f"«{row['title']}» 는 이 방향의 #{dup} 과 겹쳐 뺐다")
                continue
            other = gh.issue(repo, dup)
            if other.get("author") == me:
                gh.set_labels(repo, dup, add=[DIRECTION])
                row.update(number=dup, body_hash=body_hash(other.get("body") or ""), state="ready", reused=True)
                direction.save()
                direction.event("issue_reused", note=f"#{dup} {row['title'][:80]}", chunk=chunk)
                continue
            row["state"] = "dropped"
            direction.save()
            direction.notice(f"«{row['title']}» 는 #{dup} 이 이미 다룬다. 다른 사람이 연 이슈라 가져다 쓰지 않았다")
            continue
        body = row["body"] + _footer(direction, row)
        number = gh.create_issue(repo, row["title"], body, [DIRECTION])
        row.update(number=number, body_hash=body_hash(body), state="ready")
        direction.save()
        direction.event("issue_created", note=f"#{number} {row['title'][:80]}", chunk=chunk)
    return [r for r in direction.issues_of(chunk) if r.get("number") and r.get("state") != "dropped"]


def retire(gh, direction: Direction, key: str, new_number: int) -> None:
    """다시 쓴 이슈의 원래 이슈를 닫는다."""
    row = next(i for i in direction.data["issues"] if i["key"] == key)
    repo = direction.data["slug"]
    gh.comment(repo, row["number"], f"#{new_number} 으로 다시 썼다")
    gh.close_issue(repo, row["number"])
    row["state"] = "retired"
    direction.save()
