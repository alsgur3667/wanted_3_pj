"""작업 진행 기록: 단계마다 한 줄씩 `progress.jsonl` 에 남긴다. 세션이 끝나도 남아 나중에 다시 본다."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from agent_host.jobs.records import SUMMARY_LIMIT, classify_step


class ProgressLog:
    def __init__(self, job_dir: Path, records=None):
        self.path = Path(job_dir) / "progress.jsonl"
        self.records = records

    def add(self, step: str, attempt: int, note: str = "", turns: int | None = None, sec: float | None = None,
            ok: bool | None = None) -> None:
        row = {"at": datetime.now().isoformat(timespec="seconds"), "step": step, "attempt": attempt, "ok": ok,
               "turns": turns, "sec": sec, "note": note}
        if self.records:
            self.records.progress(row)
        else:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8", errors="backslashreplace") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            except OSError:
                pass     # 진행 기록을 못 써도 작업은 계속한다
        kind = classify_step(step, note, ok) if self.records else None
        if kind:
            self.records.add_problem(kind, step, attempt, note[:SUMMARY_LIMIT])
