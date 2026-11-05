"""밤샘 작업에서 공식 `claude -p` 를 역할별로 부른다.

역할: designer(읽기 · 찾기만) · worker(작업 폴더에서 수정 · 시험) · judge(도구 없음).
매니저 대화의 CliLLM 과 달리 도구를 켠다. 그래서 금지 규칙(settings)과 권한 분류기(auto)로 막고,
호스트의 비밀값이 자식으로 넘어가지 않게 환경을 허용 목록으로 넘긴다. bypassPermissions 는 쓰지 않는다.
쓰는 조건: 본인이 맡긴 작업 · 본인 PC · 본인 로그인(설계 4절).
"""

from __future__ import annotations

import json
import queue
import shutil
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from agent_host.cli_llm import _kill_tree

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
READ_TOOLS = ("Read", "Grep", "Glob")
ROLES = ("designer", "worker", "judge")
ENV_KEEP = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "USERPROFILE", "USERNAME",
            "HOMEDRIVE", "HOMEPATH", "HOME", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
            "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS", "LANG", "PYTHONUTF8")


class LimitReached(Exception):
    """구독 한도에 닿았다. 실패가 아니라 대기다. reset_at 은 다시 쓸 수 있는 시각(유닉스 초)."""

    def __init__(self, reset_at: int | None):
        super().__init__(f"사용 한도: {reset_at}")
        self.reset_at = reset_at


@dataclass
class WorkerResult:
    ok: bool
    text: str = ""
    error: str = ""
    tools: list[str] = field(default_factory=list)
    denied: list[str] = field(default_factory=list)
    turns: int | None = None
    sec: float = 0.0


class CliWorker:
    def __init__(self, command: Sequence[str] | None = None, env: Mapping[str, str] | None = None, settings: dict | None = None,
                 extra_env: Sequence[str] = ()):
        self.command = list(command) if command else [shutil.which("claude") or "claude"]
        import os

        source = dict(os.environ if env is None else env)
        upper = {k.upper(): k for k in source}
        keep = [*ENV_KEEP, *(k.upper() for k in extra_env)]
        self.env = {upper[k]: source[upper[k]] for k in keep if k in upper}
        self.settings = settings or {}

    def _args(self, model: str, role: str, max_turns: int) -> list[str]:
        args = [*self.command, "-p", "--output-format", "stream-json", "--verbose", "--setting-sources", "", "--strict-mcp-config",
                "--no-session-persistence", "--model", model, "--max-turns", str(max_turns), "--settings", json.dumps(self.settings)]
        if role == "worker":
            return [*args, "--permission-mode", "auto", "--permission-prompts", "none"]
        return [*args, "--tools", ",".join(READ_TOOLS) if role == "designer" else ""]

    def run(self, prompt: str, cwd: Path, model: str, role: str, max_turns: int, timeout: float = 1800) -> WorkerResult:
        if role not in ROLES:
            raise ValueError(f"모르는 역할: {role}")
        allowed = None if role == "worker" else (READ_TOOLS if role == "designer" else ())
        started = time.monotonic()
        result = WorkerResult(ok=False)
        try:
            proc = subprocess.Popen(self._args(model, role, max_turns), cwd=cwd, env=self.env, stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                                    creationflags=_NO_WINDOW)
        except OSError:
            result.error = "Claude Code를 찾지 못했어요. 설치해 주세요"
            return result
        lines: queue.Queue = queue.Queue()
        stderr_tail: list[str] = []

        def write() -> None:
            try:
                proc.stdin.write(prompt)
                proc.stdin.close()
            except (OSError, ValueError):
                pass

        def read() -> None:
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)

        def read_err() -> None:
            for line in proc.stderr:
                stderr_tail.append(line)
                del stderr_tail[:-20]

        for target in (write, read, read_err):
            threading.Thread(target=target, daemon=True).start()

        final, limit = None, None
        try:
            while True:
                left = started + timeout - time.monotonic()
                try:
                    line = lines.get(timeout=max(left, 0.01))
                except queue.Empty:
                    result.error = f"{timeout:g}초 안에 끝나지 않았어요"
                    return result
                if line is None:
                    break
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                kind = event.get("type")
                if kind == "assistant":
                    for block in (event.get("message") or {}).get("content") or []:
                        if not isinstance(block, dict) or block.get("type") not in ("tool_use", "server_tool_use"):
                            continue
                        name = str(block.get("name"))
                        result.tools.append((name + " " + json.dumps(block.get("input") or {}, ensure_ascii=False))[:200])
                        if allowed is not None and name not in allowed:
                            result.error = f"{role} 역할이 허용되지 않은 도구를 썼어요: {name}"
                            return result
                elif kind == "rate_limit_event":
                    limit = event.get("rate_limit_info") or {}
                elif kind == "result":
                    final = event
                    break
            if final is None:
                proc.wait(timeout=10)
                result.error = f"Claude CLI가 멈췄어요(종료 코드 {proc.returncode}): {''.join(stderr_tail)[-300:]}"
                return result
            result.turns = final.get("num_turns")
            result.text = final.get("result") or ""
            result.denied = [json.dumps(d, ensure_ascii=False)[:200] for d in final.get("permission_denials") or []]
            if final.get("is_error"):
                if (limit or {}).get("status") == "rejected":
                    raise LimitReached(limit.get("resetsAt"))
                result.error = ("턴 상한에 닿았어요" if final.get("subtype") == "error_max_turns"
                                else f"Claude CLI 오류: {result.text[:300]}")
                return result
            result.ok = True
            return result
        finally:
            _kill_tree(proc)
            result.sec = round(time.monotonic() - started, 1)
