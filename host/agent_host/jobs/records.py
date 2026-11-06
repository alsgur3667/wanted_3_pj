"""자동화 작업 기록. 원인을 되짚고 성능을 비교하려고 남긴다.

기록은 작업을 방해하지 않는다. 쓰지 못하면 세어 두고 보고서에 밝힌다.
모든 기록은 파일에 쓰기 전에 가린다.
인수 시험이 든 호출의 기록은 작업이 끝나기 전까지 작업 기록 폴더 밖에 둔다. 작업 폴더가 그 안에 있어 작업자가 읽을 수 있기 때문이다.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from pathlib import Path

from agent_host.cli_protocol import MASKED, Scrubber
from agent_host.jobs.safety import SECRET_TEXT

TRANSCRIPT_LIMIT = 20_000_000
MIN_MASK_LENGTH = 3


class Masker:
    def __init__(self, values: Iterable[str | None]):
        self._scrub = Scrubber(values)

    def clean(self, text: str) -> str:
        return SECRET_TEXT.sub(MASKED, self._scrub.clean(text))


def default_masker(home: Path | None = None, env: Mapping[str, str] = os.environ, extra: Iterable[str | None] = ()) -> Masker:
    home = Path(home) if home is not None else Path.home()
    values = [str(home), home.as_posix(), env.get("USERNAME"), env.get("USER"), *extra]
    return Masker(v for v in values if v and len(v) >= MIN_MASK_LENGTH)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class JobRecords:
    """작업 하나의 기록. 비공개 기록은 publish_private 를 부를 때 작업 기록 폴더로 옮긴다."""

    def __init__(self, job_dir: Path, private_dir: Path, masker: Masker, transcript_limit: int = TRANSCRIPT_LIMIT):
        self.job_dir, self.private_dir = Path(job_dir), Path(private_dir)
        self.masker, self.transcript_limit = masker, transcript_limit
        self.failures = 0

    def _append(self, path: Path, text: str) -> bool:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(text)
            return True
        except OSError:
            self.failures += 1
            return False

    def _row(self, path: Path, row: dict) -> None:
        self._append(path, self.masker.clean(json.dumps(row, ensure_ascii=False)) + "\n")

    def add_problem(self, kind: str, step: str, attempt: int, summary: str, call: int | None = None, handled: str = "") -> None:
        self._row(self.job_dir / "problems.jsonl", {"at": _now(), "kind": kind, "step": step, "attempt": attempt, "summary": summary,
                                                    "call": call, "handled": handled})

    def tool(self, row: dict, private: bool = False) -> None:
        self._row((self.private_dir if private else self.job_dir) / "tools.jsonl", {"at": _now(), **row})

    def transcript_writer(self, call: int, private: bool = False) -> Callable[[str], None]:
        path = (self.private_dir if private else self.job_dir) / "transcript" / f"{call}.jsonl"
        written = {"size": 0, "cut": False}

        def write(line: str) -> None:
            if written["cut"]:
                return
            text = self.masker.clean(line)
            if written["size"] + len(text) > self.transcript_limit:
                written["cut"] = True
                self._append(path, '{"type":"잘림","note":"호출당 기록 상한을 넘어 뒤를 남기지 않았다"}\n')
                return
            written["size"] += len(text)
            self._append(path, text)
        return write

    def publish_private(self) -> None:
        """작업이 끝났을 때 부른다. 같은 파일이 있으면 뒤에 붙인다. 재시작으로 번호가 겹쳐도 덮어쓰지 않는다."""
        if not self.private_dir.exists():
            return
        try:
            for source in sorted(p for p in self.private_dir.rglob("*") if p.is_file()):
                self._append(self.job_dir / source.relative_to(self.private_dir), source.read_text(encoding="utf-8", errors="replace"))
            shutil.rmtree(self.private_dir, ignore_errors=True)
        except OSError:
            self.failures += 1
