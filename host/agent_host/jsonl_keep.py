"""호스트 기록 파일(jsonl) 보관 기간(#187) — 경로 기록 · 요청 기록 · 로컬 정리 요약이 끝없이 쌓이지 않게 한다.

켤 때 한 번, 그 뒤 every 줄을 쓸 때마다 keep_days 가 지난 줄을 지운다(게이트웨이 GATEWAY_KEEP_DAYS 기본값과 같은 30일).
시각을 읽지 못하는 줄은 지우지 않는다. 쓰기와 정리는 잠금 하나로 줄 세워, 정리하는 동안 붙은 줄을 잃지 않는다.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("agent_host.jsonl_keep")
KEEP_DAYS = 30
EVERY = 200
_LOCKS: dict[str, threading.Lock] = {}   # 같은 파일을 여러 곳에서 열어도 잠금은 하나(정리 중에 붙인 줄을 잃지 않게)
_LOCKS_GUARD = threading.Lock()


def _lock_for(path: Path) -> threading.Lock:
    key = os.path.normcase(os.path.abspath(path))
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.Lock())


class JsonlFile:
    def __init__(self, path: Path | str, keep_days: int = KEEP_DAYS, every: int = EVERY, time_key: str = "ts"):
        self.path, self.keep_days, self.every, self.time_key = Path(path), keep_days, every, time_key
        self._lock = _lock_for(self.path)
        self._writes = 0
        self.safe_prune()

    def append(self, record: dict) -> None:
        line = json.dumps(record, ensure_ascii=False) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line)
            self._writes += 1
            due = self._writes % self.every == 0
        if due:
            self.safe_prune()

    def safe_prune(self) -> None:
        try:
            self.prune()
        except OSError as e:   # 정리를 못 해도 기록은 그대로 쓴다
            log.warning("기록 파일 정리 실패(%s): %s", self.path, e)

    def prune(self) -> int:
        """keep_days 가 지난 줄을 지운다. 돌려주는 값: 지운 줄 수."""
        cut = datetime.now(timezone.utc) - timedelta(days=self.keep_days)
        with self._lock:
            if not self.path.exists():
                return 0
            lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
            keep = [x for x in lines if x.strip() and not self._older(x, cut)]
            removed = len([x for x in lines if x.strip()]) - len(keep)
            if removed:
                tmp = self.path.with_suffix(self.path.suffix + ".tmp")
                tmp.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
                os.replace(tmp, self.path)
            return removed

    def _older(self, line: str, cut: datetime) -> bool:
        try:
            ts = datetime.fromisoformat(json.loads(line)[self.time_key])
        except (ValueError, KeyError, TypeError):
            return False
        if ts.tzinfo is None:   # 시간대가 없으면 UTC 로 본다(호스트는 늘 UTC 로 적는다)
            ts = ts.replace(tzinfo=timezone.utc)
        return ts < cut
