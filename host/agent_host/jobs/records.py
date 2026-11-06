"""자동화 작업 기록. 원인을 되짚고 성능을 비교하려고 남긴다.

기록은 작업을 방해하지 않는다. 쓰지 못하면 세어 두고 보고서에 밝힌다.
모든 기록은 파일에 쓰기 전에 가린다.
인수 시험이 든 호출의 기록은 작업이 끝나기 전까지 작업 기록 폴더 밖에 둔다. 작업 폴더가 그 안에 있어 작업자가 읽을 수 있기 때문이다.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from pathlib import Path

from agent_host.cli_protocol import MASKED, Scrubber
from agent_host.jobs.safety import PRIVATE_DIR_NAME, SECRET_TEXT

TRANSCRIPT_LIMIT = 20_000_000
MIN_MASK_LENGTH = 3
TARGET_LIMIT = 200
TARGET_KEYS = ("file_path", "path", "pattern", "command", "url", "query")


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


STEP_KINDS = {"test": "test_fail", "review": "review_fix", "qa": "qa_unknown"}
SUMMARY_LIMIT = 600


def classify_step(step: str, note: str, ok: bool | None) -> str | None:
    """단계 기록을 문제 종류로. 호출 실패와 차단은 호출 기록이 이미 남기므로 여기서 세지 않는다."""
    if step == "arbitrate":
        if note.startswith(("시험을 다시 썼다", "시험이 틀렸다고")):
            return "qa_test"
        return "qa_code" if note.startswith("코드 쪽") else None
    return STEP_KINDS.get(step) if ok is False else None


def crash_kind(message: str) -> str:
    text = message.lower()
    if text.startswith(("git ", "git:")) or "원격" in text or "worktree" in text or "시험 폴더를 만들지" in text or "작업 폴더를 만들지" in text:
        return "git_error"
    return "github_error" if text.startswith(("gh ", "gh:")) else "crash"


def _pid_alive(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259     # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


class RunRecords:
    """실행 하나의 상태와 사건. 화면은 이 파일만 읽어 진행 중인지 판단한다. 쓰지 못해도 실행을 멈추지 않는다."""

    def __init__(self, home: Path, run_id: str, masker: Masker):
        self.dir = Path(home) / "runs" / run_id
        self.id, self.masker = run_id, masker
        self.data: dict = {"id": run_id}
        self.failures = 0

    def _save(self) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            temp = self.dir / f"run.json.{os.getpid()}.tmp"
            temp.write_text(self.masker.clean(json.dumps(self.data, ensure_ascii=False)), encoding="utf-8")
            os.replace(temp, self.dir / "run.json")     # 읽는 쪽이 반쯤 쓴 파일을 보지 않는다
        except OSError:
            self.failures += 1

    def start(self, repo: str, models: dict, start_commit: str, runner_commit: str) -> None:
        self.data.update(repo=repo, status="running", pid=os.getpid(), heartbeat=_now(), started_at=_now(), ended_at=None,
                         start_commit=start_commit, runner_commit=runner_commit, models=models, jobs={})
        self._save()
        self.event("run_start")

    def beat(self) -> None:
        self.data["heartbeat"] = _now()
        self._save()

    def event(self, kind: str, issue: int | None = None, note: str = "") -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with (self.dir / "events.jsonl").open("a", encoding="utf-8") as f:
                f.write(self.masker.clean(json.dumps({"at": _now(), "kind": kind, "issue": issue, "note": note}, ensure_ascii=False)) + "\n")
        except OSError:
            self.failures += 1

    def link_job(self, number: int, job_id: str) -> None:
        self.data.setdefault("jobs", {})[str(number)] = job_id
        self._save()

    def finish(self, status: str) -> None:
        self.data.update(status=status, ended_at=_now(), heartbeat=_now())
        self._save()
        self.event("run_end", note=status)


def mark_dead_runs(home: Path) -> list[str]:
    """프로세스가 사라졌는데 진행 중으로 남은 실행을 crashed 로 고친다. 고친 실행 번호를 돌려준다."""
    fixed = []
    for path in sorted((Path(home) / "runs").glob("*/run.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("status") != "running" or _pid_alive(data.get("pid")):
            continue
        run = RunRecords(home, path.parent.name, Masker([]))
        run.data = data
        run.finish("crashed")
        run.event("crash", note="프로세스가 사라졌다")
        fixed.append(path.parent.name)
    return fixed


def private_dir_for(job_dir: Path) -> Path:
    job_dir = Path(job_dir)
    return job_dir.parent / PRIVATE_DIR_NAME / job_dir.name


def tool_target(tool_input) -> str:
    """도구를 어디에 썼는지 한 줄로. 입력 전체를 남기면 기록이 커진다."""
    if not isinstance(tool_input, dict):
        return ""
    for key in TARGET_KEYS:
        if tool_input.get(key):
            return str(tool_input[key])[:TARGET_LIMIT]
    return json.dumps(tool_input, ensure_ascii=False)[:TARGET_LIMIT]


class CallObserver:
    """CLI 호출 하나의 줄과 도구 사용을 기록으로 옮긴다."""

    def __init__(self, records: "JobRecords", call: int, role: str, step: str, private: bool):
        self.records, self.private = records, private
        self.base = {"call": call, "role": role, "step": step}
        self._write = records.transcript_writer(call, private=private)
        self._started: dict = {}

    def line(self, text: str) -> None:
        self._write(text)

    def tool_start(self, tool_id, name: str, tool_input) -> None:
        self._started[tool_id] = (name, time.monotonic())
        self.records.tool({**self.base, "id": tool_id, "tool": name, "target": tool_target(tool_input), "event": "start"}, private=self.private)

    def tool_end(self, tool_id, ok: bool) -> None:
        name, started = self._started.pop(tool_id, ("", None))
        sec = round(time.monotonic() - started, 2) if started is not None else None
        self.records.tool({**self.base, "id": tool_id, "tool": name, "event": "end", "ok": ok, "sec": sec}, private=self.private)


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

    def save_prompt(self, call: int, prompt, private: bool = False) -> bool:
        """호출 전에 부른다. 호출이 멈추거나 죽어도 무엇을 보냈는지 남는다. 저장했으면 True."""
        if os.environ.get("AGENT_JOBS_SAVE_PROMPTS", "1") == "0":
            return False
        return self._append((self.private_dir if private else self.job_dir) / "prompts" / f"{call}.txt", self.masker.clean(prompt.text))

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
