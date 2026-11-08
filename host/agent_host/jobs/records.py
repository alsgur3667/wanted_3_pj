"""자동화 작업 기록. 원인을 되짚고 성능을 비교하려고 남긴다.

기록은 작업을 방해하지 않는다. 쓰지 못하면 세어 두고 보고서에 밝힌다.
모든 기록은 파일에 쓰기 전에 가린다.
인수 시험이 든 호출의 기록은 작업이 끝나기 전까지 작업 기록 폴더 밖에 둔다. 작업 폴더가 그 안에 있어 작업자가 읽을 수 있기 때문이다.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import threading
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


# 키는 머리줄만 가리면 본문이 남는다. 끝줄이 없어도(잘린 출력) 그 뒤를 지운다
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.DOTALL)
TOKEN_SHAPES = re.compile(r"\bgh[opsu]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}|\bBearer\s+[A-Za-z0-9._~+/=-]{16,}|\bhf_[A-Za-z0-9]{20,}|"
                          r"\bAIza[A-Za-z0-9_-]{20,}|\bsk-[A-Za-z0-9_-]{20,}|\bxox[abprs]-[A-Za-z0-9-]{10,}|\bAKIA[0-9A-Z]{16}|"
                          # 메일: JSON 이스케이프(\n 등)의 글자를 삼키지 않는다. 삼키면 기록 줄이 JSON 으로 안 읽힌다(11/08 #29)
                          r"(?:(?<!\\)\b|(?<=\\[nrtbf]))[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]*[A-Za-z]{2,}\b")


def path_spellings(path) -> list[str]:
    """한 경로의 여러 표기: 역슬래시 · 슬래시 · 깃 배시(/c/...) · JSON 으로 겹친 역슬래시."""
    text = str(path)
    forward = text.replace("\\", "/")
    back = forward.replace("/", "\\")
    spellings = [forward, back, back.replace("\\", "\\\\"), back.replace("\\", "\\\\\\\\")]
    if len(forward) > 1 and forward[1] == ":":
        spellings.append(f"/{forward[0].lower()}{forward[2:]}")
    return spellings


class Masker:
    def __init__(self, values: Iterable[str | None], path_names: Iterable[str] = ()):
        self._scrub = Scrubber(values)
        names = [re.escape(n) for n in path_names if n]
        # 사용자 이름은 경로 안에서만 가린다. USERNAME 이 user 면 "type":"user" 까지 가려진다(11/06)
        self._names = re.compile(r"((?:[\\/]+)Users(?:[\\/]+))(?:" + "|".join(names) + r")(?=[\\/\"'\s]|$)", re.IGNORECASE) if names else None

    def clean(self, text: str) -> str:
        text = self._scrub.clean(text)
        if self._names:
            text = self._names.sub(lambda m: m.group(1) + MASKED, text)
        text = PRIVATE_KEY.sub(MASKED, text)
        text = TOKEN_SHAPES.sub(MASKED, text)
        return SECRET_TEXT.sub(MASKED, text)


def default_masker(home: Path | None = None, env: Mapping[str, str] = os.environ, extra: Iterable = ()) -> Masker:
    home = Path(home) if home is not None else Path.home()
    values = [*path_spellings(home)]
    for item in extra:
        values += path_spellings(item) if item else []
    names = {env.get("USERNAME"), env.get("USER"), home.name}
    return Masker((v for v in values if v and len(v) >= MIN_MASK_LENGTH), path_names=[n for n in names if n and len(n) >= MIN_MASK_LENGTH])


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


def _process_started(pid) -> int | None:
    """프로세스가 태어난 시각. 번호는 재사용되므로 이 값까지 맞아야 같은 프로세스다. Windows 밖에서는 None."""
    if os.name != "nt" or not isinstance(pid, int) or pid <= 0:
        return None
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    times = [wintypes.FILETIME() for _ in range(4)]
    ok = kernel.GetProcessTimes(handle, *[ctypes.byref(t) for t in times])
    kernel.CloseHandle(handle)
    return (times[0].dwHighDateTime << 32) + times[0].dwLowDateTime if ok else None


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


REPLACE_WAITS = (0.05, 0.1, 0.2, 0.5, 1)


def replace_file(temp: Path, target: Path) -> None:
    """임시 파일로 바꿔 쓴다. Windows 는 다른 프로그램(읽는 쪽 · 백신 검사)이 잡은 동안 바꾸지 못하므로 잠깐씩 다시 한다.
    11/09: queue 의 running-*.json 바꿔치기가 PermissionError 로 밤샘 실행을 터뜨렸다(시험 중 한 번)."""
    for wait in REPLACE_WAITS:
        try:
            os.replace(temp, target)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(temp, target)


def jobs_home(env: Mapping[str, str] = os.environ) -> Path:
    return Path(env.get("AGENT_JOBS_DIR") or Path(env.get("LOCALAPPDATA") or Path.home()) / "AgentHost" / "jobs")


class RunRecords:
    """실행 하나의 상태와 사건. 화면은 이 파일만 읽어 진행 중인지 판단한다. 쓰지 못해도 실행을 멈추지 않는다."""

    def __init__(self, home: Path, run_id: str, masker: Masker):
        self.dir = Path(home) / "runs" / run_id
        self.id, self.masker = run_id, masker
        self.data: dict = {"id": run_id}
        self.failures = 0
        self._lock = threading.RLock()     # 신호 스레드와 본 작업이 같은 파일을 쓴다
        self._ended = False

    def _save(self) -> None:
        temp = self.dir / f"run.json.{secrets.token_hex(4)}.tmp"
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            temp.write_text(self.masker.clean(json.dumps(self.data, ensure_ascii=False)), encoding="utf-8", errors="backslashreplace")
            for wait in REPLACE_WAITS:     # Windows 는 다른 프로그램이 읽는 동안 바꾸지 못한다
                try:
                    os.replace(temp, self.dir / "run.json")     # 읽는 쪽이 반쯤 쓴 파일을 보지 않는다
                    return
                except PermissionError:
                    time.sleep(wait)
            os.replace(temp, self.dir / "run.json")
        except (OSError, ValueError):
            self.failures += 1
            temp.unlink(missing_ok=True)

    def start(self, repo: str, models: dict, start_commit: str, runner_commit: str) -> None:
        with self._lock:
            self.data.update(repo=repo, status="running", pid=os.getpid(), pid_started=_process_started(os.getpid()), heartbeat=_now(), started_at=_now(), ended_at=None,
                             start_commit=start_commit, runner_commit=runner_commit, models=models, jobs={})
            self._save()
        self.event("run_start")

    def beat(self) -> None:
        with self._lock:
            if self._ended:
                return
            self.data["heartbeat"] = _now()
            self._save()

    def event(self, kind: str, issue: int | None = None, note: str = "") -> None:
        try:
            line = self.masker.clean(json.dumps({"at": _now(), "kind": kind, "issue": issue, "note": note}, ensure_ascii=False)) + "\n"
            with self._lock:     # 잠금 없이 덧붙이면 동시에 쓴 줄이 오류 없이 사라진다(11/07 측정: 1,200줄 중 4줄)
                self.dir.mkdir(parents=True, exist_ok=True)
                with (self.dir / "events.jsonl").open("a", encoding="utf-8", errors="backslashreplace") as f:
                    f.write(line)
        except (OSError, ValueError):
            self.count_failure()

    def count_failure(self) -> None:
        with self._lock:
            self.failures += 1

    def link_job(self, number: int, job_id: str, title: str = "") -> None:
        with self._lock:
            self.data.setdefault("jobs", {})[str(number)] = job_id
            self.data.setdefault("titles", {})[str(number)] = title
            self._save()

    def set_plan(self, rows: list[dict]) -> None:
        """맡은 이슈와 앞 이슈. 화면이 시작 전 이슈를 그릴 때 읽는다."""
        with self._lock:
            self.data["plan"] = rows
            self._save()

    def set_integration(self, **fields) -> None:
        with self._lock:
            self.data.setdefault("integration", {}).update(fields)
            self._save()

    def finish(self, status: str, at: str | None = None) -> None:
        """at: 죽은 실행을 뒤늦게 고칠 때의 끝 시각(마지막 신호). 지금 시각을 쓰면 실행 시간이 부풀어 오른다."""
        with self._lock:
            self._ended = True
            at = at or _now()
            self.data.update(status=status, ended_at=at, heartbeat=at, failures=self.failures + (self.data.get("failures") or 0))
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
        if data.get("status") != "running":
            continue
        saved = data.get("pid_started")
        if _pid_alive(data.get("pid")) and (saved is None or _process_started(data.get("pid")) == saved):
            continue
        run = RunRecords(home, path.parent.name, Masker([]))
        run.data = data
        run.finish("crashed", at=data.get("heartbeat"))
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


def _result_chars(block: dict) -> int:
    content = block.get("content")
    return len(content) if isinstance(content, str) else len(json.dumps(content, ensure_ascii=False))


class CallObserver:
    """CLI 호출 하나의 줄 · 사건 · 도구 사용을 기록으로 옮긴다. 인수 시험이 드러나는 호출의 세부는 비공개로 쓴다."""

    def __init__(self, records: "JobRecords", call: int, role: str, step: str, private: bool):
        self.records, self.private = records, private
        self.base = {"call": call, "role": role, "step": step}
        self.span = f"call-{call}"
        self._write = records.transcript_writer(call, private=private)
        self._started: dict = {}
        self._lines = 0
        self._chats = 0
        self._parent = None
        self._sizes: dict = {}
        self.summary: dict = {}

    def line(self, text: str) -> None:
        self._lines += 1
        self._write(text)

    def event(self, event: dict) -> None:
        kind = event.get("type")
        if event.get("session_id"):
            self.summary["gen_ai.conversation.id"] = event["session_id"]
        if kind == "assistant":
            self._parent = event.get("parent_tool_use_id")
            message = event.get("message") or {}
            self.summary.setdefault("request_id", event.get("request_id"))
            if message.get("model"):
                self.summary["gen_ai.response.model"] = message["model"]
            usage = message.get("usage") or {}
            if usage:
                self._chats += 1
                self.records.span({"span_id": f"{self.span}-m{self._chats}", "parent_span_id": self.span, "kind": "chat", "name": "chat", "event": "end", "step": self.base["step"],
                                   "gen_ai.operation.name": "chat", "gen_ai.response.model": message.get("model"), "message_id": message.get("id"),
                                   "gen_ai.usage.input_tokens": usage.get("input_tokens", 0), "gen_ai.usage.output_tokens": usage.get("output_tokens", 0),
                                   "cache_read_tokens": usage.get("cache_read_input_tokens", 0), "cache_write_tokens": usage.get("cache_creation_input_tokens", 0)}, private=self.private)
        elif kind == "user":
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    self._sizes[block.get("tool_use_id")] = _result_chars(block)
        elif kind == "result":
            self.summary.update(cost_usd=event.get("total_cost_usd"), api_ms=event.get("duration_api_ms"))

    def tool_start(self, tool_id, name: str, tool_input) -> None:
        self._started[tool_id] = (name, time.monotonic())
        target = tool_target(tool_input)
        self.records.tool({**self.base, "id": tool_id, "tool": name, "target": target, "event": "start", "parent_tool_use_id": self._parent, "transcript_line": self._lines}, private=self.private)
        self.records.span({"span_id": f"{self.span}-t{tool_id}", "parent_span_id": self.span, "kind": "tool", "name": f"execute_tool {name}", "event": "start", "step": self.base["step"],
                           "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": name, "gen_ai.tool.call.id": tool_id, "target": target}, private=self.private)

    def tool_end(self, tool_id, ok: bool) -> None:
        name, started = self._started.pop(tool_id, ("", None))
        sec = round(time.monotonic() - started, 2) if started is not None else None
        size = self._sizes.pop(tool_id, None)
        self.records.tool({**self.base, "id": tool_id, "tool": name, "event": "end", "ok": ok, "sec": sec, "result_chars": size}, private=self.private)
        self.records.span({"span_id": f"{self.span}-t{tool_id}", "parent_span_id": self.span, "kind": "tool", "name": f"execute_tool {name}", "event": "end", "step": self.base["step"], "ok": ok, "sec": sec,
                           "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": name, "gen_ai.tool.call.id": tool_id, "result_chars": size}, private=self.private)


class JobRecords:
    """작업 하나의 기록. 비공개 기록은 publish_private 를 부를 때 작업 기록 폴더로 옮긴다."""

    def __init__(self, job_dir: Path, private_dir: Path, masker: Masker, transcript_limit: int = TRANSCRIPT_LIMIT,
                 run_id: str | None = None, on_failure: Callable[[], None] | None = None, sealer=None):
        self.job_dir, self.private_dir = Path(job_dir), Path(private_dir)
        self.masker, self.transcript_limit = masker, transcript_limit
        self.run_id, self.on_failure, self.sealer = run_id, on_failure, sealer
        self.failures = 0
        self.trace_id = self.job_dir.name
        self._opened: set[str] | None = None

    def _append(self, path: Path, text: str) -> bool:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if self.sealer and path.is_relative_to(self.private_dir):
                text = self.sealer.seal(text)
            # CLI 의 JSON 에서 짝 없는 글자가 올 수 있다. 기록 때문에 멈추지 않는다
            with path.open("a", encoding="utf-8", errors="backslashreplace") as f:
                f.write(text)
            return True
        except (OSError, ValueError):
            self.note_failure()
            return False

    def note_failure(self) -> None:
        self.failures += 1
        if self.on_failure:
            self.on_failure()

    def _folder(self, private: bool) -> Path:
        return self.private_dir if private else self.job_dir

    def call(self, row: dict) -> None:
        self._row(self.job_dir / "calls.jsonl", {**row, "run_id": self.run_id})

    def denied(self, item: str, private: bool = False) -> None:
        self._append(self._folder(private) / "denied.jsonl", self.masker.clean(item) + "\n")

    def progress(self, row: dict) -> None:
        self._row(self.job_dir / "progress.jsonl", {**row, "run_id": self.run_id})

    def write_text(self, name: str, text: str) -> None:
        """통째로 다시 쓰는 기록. 가려서 쓰고, 못 쓰면 센다."""
        try:
            self.job_dir.mkdir(parents=True, exist_ok=True)
            (self.job_dir / name).write_text(self.masker.clean(text), encoding="utf-8", errors="backslashreplace")
        except (OSError, ValueError):
            self.note_failure()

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

    def span(self, row: dict, private: bool = False) -> None:
        """나무 구조 한 줄. 칸 이름은 OpenTelemetry GenAI 규약을 따른다(개발 단계라 schema 를 적는다)."""
        self._row((self.private_dir if private else self.job_dir) / "spans.jsonl", {"at": _now(), "schema": 1, "trace_id": self.trace_id, **row})

    def open_once(self, span_id: str, parent: str | None, kind: str, name: str, **attrs) -> None:
        """재시작해도 같은 뿌리 · 단계 구간을 두 번 열지 않는다."""
        if self._opened is None:
            self._opened = set()
            try:
                for line in (self.job_dir / "spans.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict):
                        self._opened.add(row.get("span_id"))
            except OSError:
                pass
        if span_id not in self._opened:
            self._opened.add(span_id)
            self.span({"span_id": span_id, "parent_span_id": parent, "kind": kind, "name": name, "event": "start", **attrs})

    def handoff(self, source: str, target: str, reason: str, attempt: int, part: dict, call: int) -> None:
        """누가 누구에게 무엇을 넘겼나. 본문은 넣지 않고 해시와 크기만 둔다. 내용은 그 호출의 프롬프트에 있다."""
        self._row(self.job_dir / "handoffs.jsonl", {"at": _now(), "from": source, "to": target, "reason": reason, "artifact": part["part"], "attempt": attempt,
                                                    "chars": part["chars"], **({"sha256": part["sha256"]} if "sha256" in part else {}), "prompt_call": call})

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
            clean = True
            for source in sorted(p for p in self.private_dir.rglob("*") if p.is_file()):
                text = source.read_text(encoding="utf-8", errors="replace")
                if self.sealer:
                    try:
                        text = self.sealer.open_lines(text)
                    except ValueError:      # 열쇠가 다르면 지우지 않는다. 평문을 잃지 않게 남긴다
                        self.note_failure()
                        clean = False
                        continue
                # 파일마다 옮기는 즉시 지운다. 도중에 죽어 다시 불러도 겹치지 않고, 못 옮긴 것은 남는다
                if self._append(self.job_dir / source.relative_to(self.private_dir), text):
                    source.unlink()
                else:
                    clean = False
            if clean:
                shutil.rmtree(self.private_dir, ignore_errors=True)
        except OSError:
            self.note_failure()
