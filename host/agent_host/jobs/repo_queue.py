"""저장소별 작업 묶음 대기열(11/11 설계 2-4).

항목은 «작업 묶음» 하나다. 맡긴 묶음(앱의 «이슈 맡기기» 한 번)과 방향 둘이 있다.
상태는 waiting(차례 기다림) → running(도는 중) → 끝나면 지움. 방향만 decision(사람 결정 대기)이 더 있다.
호스트(API)와 대기열 실행기가 같은 파일을 고치므로 늘 파일 잠금을 쥐고 고친다.
"""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from agent_host.jobs.integration import RunLocked, hold_lock
from agent_host.jobs.records import replace_file

QUEUE_FOLDER = "queue"
EDIT_RETRY_SEC = 0.1
EDIT_WAIT_SEC = 10
MAX_FAILURES = 3     # 같은 항목이 이만큼 터지거나 멈추면 «failed» 로 두고 더 꺼내지 않는다(11/11 최종 검토 2)


def _name(slug: str) -> str:
    return slug.replace("/", "--")


def queue_path(home: Path, slug: str) -> Path:
    return Path(home) / QUEUE_FOLDER / f"{_name(slug)}.json"


def runner_path(home: Path, slug: str) -> Path:
    """실행기가 쓰는 살아 있음 기록(pid · beat_at · waiting_for)."""
    return Path(home) / QUEUE_FOLDER / f"{_name(slug)}.runner.json"


def runner_launch_path(home: Path, slug: str) -> Path:
    """호스트가 띄울 때 쓰는 기록(pid · launched_at). 실행기 기록과 파일을 나눠 서로 덮어쓰지 않는다."""
    return Path(home) / QUEUE_FOLDER / f"{_name(slug)}.runner-launch.json"


def runner_lock_path(home: Path, slug: str) -> Path:
    return Path(home) / QUEUE_FOLDER / f"{_name(slug)}.runner.lock"


def runner_log_path(home: Path, slug: str) -> Path:
    return Path(home) / QUEUE_FOLDER / f"{_name(slug)}.log"


def hold_path(home: Path, slug: str) -> Path:
    """앱을 완전히 종료하며 멈춘 대기열의 표시(automation_hold). 있으면 실행기를 다시 띄우지 않는다."""
    return Path(home) / QUEUE_FOLDER / f"{_name(slug)}.hold.json"


def _load(path: Path) -> list[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("entries") or []
    except (OSError, ValueError):
        return []


def read_queue(home: Path, slug: str) -> list[dict]:
    return _load(queue_path(home, slug))


def all_queues(home: Path) -> dict[str, list[dict]]:
    """파일 이름이 아니라 항목에 남긴 slug 로 저장소를 정한다. 빈 대기열은 slug 를 파일에 따로 둔다."""
    folder = Path(home) / QUEUE_FOLDER
    found: dict[str, list[dict]] = {}
    if not folder.is_dir():
        return found
    for path in sorted(folder.glob("*.json")):
        if path.name.endswith(".hold.json"):     # 멈춤 표시(automation_hold)는 대기열이 아니다(11/13 최종 검토 1)
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("slug") and "entries" in data:     # 실행기 기록(*.runner.json)은 대기열이 아니다
            found[data["slug"]] = [r for r in data["entries"] or [] if isinstance(r, dict)]
    return found


@contextmanager
def edit_queue(home: Path, slug: str) -> Iterator[list[dict]]:
    """잠금을 쥐고 목록을 내준다. 나갈 때 저장한다. 다른 쪽이 쥐고 있으면 잠깐씩 다시 시도한다."""
    path = queue_path(home, slug)
    lock = path.with_name(f"{path.name}.lock")
    deadline = time.monotonic() + EDIT_WAIT_SEC
    while True:
        try:
            held = hold_lock(lock, "대기열을 고치는 중이다")
            held.__enter__()
            break
        except RunLocked:
            if time.monotonic() > deadline:
                raise
            time.sleep(EDIT_RETRY_SEC)
    try:
        rows = _load(path)
        yield rows
        temp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
        temp.write_text(json.dumps({"slug": slug, "entries": rows}, ensure_ascii=False), encoding="utf-8")
        replace_file(temp, path)
    finally:
        held.__exit__(None, None, None)


def _entry(kind: str, repo: str, **rest) -> dict:
    return {"id": secrets.token_hex(4), "kind": kind, "state": "waiting", "repo": str(repo), "added_at": time.time(),
            "issues": [], "models": {}, "parallel": 1, "direction": None, **rest}


def add_bundle(home: Path, slug: str, repo: str, issues: list[dict], models: dict, parallel: int) -> dict:
    row = _entry("bundle", repo, issues=list(issues), models=dict(models), parallel=parallel)
    with edit_queue(home, slug) as rows:
        rows.append(row)
    return row


def add_direction(home: Path, slug: str, repo: str, direction_id: str, front: bool = False) -> dict:
    """이미 있으면 차례 기다림으로 바꾸고, front 면 맨 앞으로 옮긴다(결정을 마친 방향, 11/11 사용자 결정)."""
    with edit_queue(home, slug) as rows:
        row = next((r for r in rows if r["kind"] == "direction" and r["direction"] == direction_id), None)
        if row is None:
            row = _entry("direction", repo, direction=direction_id)
        else:
            rows.remove(row)
            if row["state"] != "running":
                row["state"] = "waiting"
        if front:
            at = next((i for i, r in enumerate(rows) if r["state"] != "running"), len(rows))     # 도는 항목 앞에는 서지 않는다
            rows.insert(at, row)
        else:
            rows.append(row)
    return row


def take_next(home: Path, slug: str) -> dict | None:
    with edit_queue(home, slug) as rows:
        row = next((r for r in rows if r["state"] == "waiting"), None)
        if row is not None:
            row["state"] = "running"
            row["started_at"] = time.time()
        return dict(row) if row else None


def pause_direction(home: Path, slug: str, direction_id: str) -> None:
    with edit_queue(home, slug) as rows:
        for r in rows:
            if r["kind"] == "direction" and r["direction"] == direction_id:
                r["state"] = "decision"


def finish(home: Path, slug: str, entry_id: str) -> None:
    with edit_queue(home, slug) as rows:
        rows[:] = [r for r in rows if r["id"] != entry_id]


def put_back(home: Path, slug: str, entry_id: str, issues: list[dict] | None = None, failed: str | None = None) -> None:
    """끝내지 못한 항목을 맨 앞 «waiting» 으로 되돌린다(한도 · 실행기 죽음). issues 를 주면 남은 이슈로 바꾼다.
    failed 에 이유를 주면 실패로 센다. MAX_FAILURES 번이면 «failed» 로 두어, 같은 항목이 실행기를 끝없이 다시 띄우며
    뒤 항목을 막지 않게 한다. 한도로 되돌린 것은 세지 않는다."""
    with edit_queue(home, slug) as rows:
        row = next((r for r in rows if r["id"] == entry_id), None)
        if row is None:
            return
        rows.remove(row)
        row["state"] = "waiting"
        if issues is not None:
            row["issues"] = list(issues)
        if failed is not None:
            row["failures"] = int(row.get("failures") or 0) + 1
            row["error"] = failed[:300]
            if row["failures"] >= MAX_FAILURES:
                row["state"] = "failed"
        rows.insert(0, row)


def remove_waiting_bundle(home: Path, slug: str, entry_id: str) -> dict | None:
    with edit_queue(home, slug) as rows:
        row = next((r for r in rows if r["id"] == entry_id), None)
        if row is None or row["kind"] != "bundle" or row["state"] not in ("waiting", "failed"):
            return None
        rows.remove(row)
        return row


def queued_numbers(home: Path, slug: str) -> dict[int, str]:
    """맡긴 묶음의 이슈 번호 → waiting · running."""
    return {i["number"]: r["state"] for r in read_queue(home, slug) if r["kind"] == "bundle" for i in r["issues"]}
