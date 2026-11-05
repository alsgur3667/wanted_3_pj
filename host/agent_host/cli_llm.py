"""내 PC 에 로그인된 Claude CLI 를 모델로 쓴다(API 키 · 서버 없음).

오케스트레이터가 아는 `LLM.stream()` 을 그대로 구현한다. 호출마다 도구를 끈 `claude -p` 를 빈 폴더에서 실행하고,
도구 호출은 글(`<tool_call>`)로 받아 호스트가 실행한다. 그래서 승인 카드 · 노드별 도구 제한이 그대로 유지된다.
CLI 가 허용 목록 밖 도구를 쓰려 하면 답을 쓰지 않고 멈춘다(닫힘 실패). CLI 판이 바뀌어 옵션 동작이 달라져도 잡기 위해서다.

쓰는 조건: 본인 PC · 본인 로그인. 공식 CLI 를 부르기만 하고 토큰 파일은 읽지 않는다.
설계: docs/superpowers/specs/2026-11-05-one-click-local-cli-design.md 4절 · 7-1
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Mapping, Sequence
from contextlib import aclosing
from pathlib import Path

from agent_host.cli_protocol import Scrubber, ToolTagFilter, new_nonce, render_prompt
from agent_host.llm import LLMError, ToolCall, TurnEnd

ALIASES = ("haiku", "sonnet", "opus")
DEFAULT_ALIAS = "sonnet"   # 앱 «모델 관리»에서 바꾼다. 측정은 docs/tests/results/2026-11-05-cli-compare.md
READ_TOOLS = ("Read", "Grep", "Glob")   # 매니저 대화에 켤 수 있는 도구. 쓰기 · 명령 실행은 넣지 않는다(외부 쓰기는 승인 카드로)
# 11/05 표본: 켜면 모델이 호스트 도구까지 CLI 도구 호출로 부르려 해 격리 검사에 걸린다(0 / 2). 그 처리 전에는 끈 채 둔다
CHILD_ENV_DROP = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CLAUDECODE")   # 키가 있으면 구독 대신 키로 과금된다
AUTH_CACHE_SECONDS = 30
INSTALL = "Claude Code를 찾지 못했어요. 설치해 주세요"
LOGIN = "Claude Code에 로그인되어 있지 않아요. 터미널에서 claude auth login 을 실행해 주세요"
NO_ACCOUNT = "Claude 계정 정보를 읽지 못해 답을 멈췄어요. 터미널에서 claude auth status 를 확인해 주세요"
TOOL_BLOCKS = ("tool_use", "server_tool_use")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _default_workdir(env: Mapping[str, str]) -> Path:
    return Path(env.get("LOCALAPPDATA") or os.path.expanduser("~")) / "AgentHost" / "cli-empty"


def _kill_tree(proc: subprocess.Popen) -> None:
    """자식까지 끝낸다. 파이썬 가상환경 실행 파일처럼 프로세스가 둘로 뜨는 경우에도 남지 않게 한다."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=_NO_WINDOW)
    else:
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def cli_from_env(env: Mapping[str, str], which=shutil.which) -> "CliLLM | None":
    """이 PC 에서 쓸 CLI 모델. 끔 설정(LLM_CLI=off) · 서버 호스트 · 실행 파일 없음이면 None.
    서버 호스트에서 켜지 않는다: 한 사람의 로그인으로 팀 요청을 처리하게 되기 때문이다(설계 4절)."""
    if (env.get("LLM_CLI") or "").strip().lower() in ("off", "0", "false"):
        return None
    if (env.get("AGENT_HOST_BIND") or "127.0.0.1") not in ("127.0.0.1", "localhost"):
        return None
    path = which("claude")
    if not path:
        return None
    alias = (env.get("LLM_CLI_MODEL") or DEFAULT_ALIAS).strip()
    if alias not in ALIASES:
        raise ValueError(f"LLM_CLI_MODEL 은 {', '.join(ALIASES)} 중 하나여야 한다: {alias}")
    tools = tuple(t.strip() for t in (env.get("LLM_CLI_TOOLS") or "").split(",") if t.strip())
    if extra := [t for t in tools if t not in READ_TOOLS]:
        raise ValueError(f"LLM_CLI_TOOLS 에는 {', '.join(READ_TOOLS)} 만 넣을 수 있다: {', '.join(extra)}")
    return CliLLM([path], alias=alias, env=env, allowed_tools=tools)


class CliLLM:
    where = "내 PC"
    base_url = None
    api_key = None

    def __init__(self, command: Sequence[str], alias: str = DEFAULT_ALIAS, workdir: Path | None = None,
                 env: Mapping[str, str] | None = None, timeout: float = 240, max_parallel: int = 2,
                 allowed_tools: Sequence[str] = (), total_timeout: float = 1200):
        self.command = list(command)
        self.env = dict(os.environ if env is None else env)
        self.workdir = Path(workdir) if workdir else _default_workdir(self.env)
        self.timeout = timeout              # 출력이 이만큼(초) 끊기면 멈춘 것으로 본다(11/05 측정: 멈춘 호출이 300초를 기다렸다)
        self.total_timeout = total_timeout  # 한 호출의 전체 상한
        self.allowed_tools = tuple(allowed_tools)
        self._alias = alias
        self._semaphore = asyncio.Semaphore(max_parallel)
        self._auth_cache: tuple[float, dict | None] | None = None
        self._email: str | None = None      # 마지막으로 읽은 로그인 이메일. 상태를 못 읽게 돼도 계속 가린다
        self._account_read = False
        self._missing = False               # 실행 파일이 없다
        self.last_limit: dict | None = None

    @property
    def alias(self) -> str:
        return self._alias

    @property
    def model(self) -> str:
        return f"claude-cli/{self._alias}"

    def set_alias(self, alias: str) -> None:
        if alias not in ALIASES:
            raise ValueError(f"고를 수 없는 CLI 모델: {alias}")
        self._alias = alias

    # ---------- 상태 ----------

    def _child_env(self) -> dict[str, str]:
        return {k: v for k, v in self.env.items() if k not in CHILD_ENV_DROP}

    def _auth(self, fresh: bool = False) -> dict | None:
        """`claude auth status` 의 출력. 실행 파일이 없거나 읽지 못하면 None. 토큰을 쓰지 않는다."""
        now = time.monotonic()
        if not fresh and self._auth_cache and now - self._auth_cache[0] < AUTH_CACHE_SECONDS:
            return self._auth_cache[1]
        self.workdir.mkdir(parents=True, exist_ok=True)
        try:
            done = subprocess.run([*self.command, "auth", "status"], capture_output=True, encoding="utf-8", errors="replace",
                                  timeout=15, cwd=self.workdir, env=self._child_env(), creationflags=_NO_WINDOW)
            data = json.loads(done.stdout)
        except OSError:
            self._missing = True
            return None
        except (subprocess.TimeoutExpired, ValueError):
            return None
        self._missing = False
        if not isinstance(data, dict):
            return None
        self._account_read = True
        self._email = data.get("email") or self._email
        self._auth_cache = (now, data)   # 읽은 것만 캐시한다. 못 읽었으면 다음에 다시 묻는다
        return data

    def logged_in(self) -> bool:
        return bool((self._auth() or {}).get("loggedIn"))

    def probe(self) -> dict:
        """홈 · 모델 관리 화면의 상태. 이메일은 돌려주지 않는다."""
        auth = self._auth()
        base = {"name": self.model, "where": self.where}
        if auth is None:
            return {**base, "ok": False, "message": INSTALL if self._missing else NO_ACCOUNT}
        if not auth.get("loggedIn"):
            return {**base, "ok": False, "message": LOGIN}
        return {**base, "ok": True, "message": "로그인됨"}

    # ---------- 호출 ----------

    def _args(self, system_file: str) -> list[str]:
        return [*self.command, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
                "--tools", ",".join(self.allowed_tools), "--setting-sources", "", "--strict-mcp-config",
                "--no-session-persistence", "--model", self._alias, "--system-prompt-file", system_file]

    def _check_init(self, event: dict) -> None:
        """시작 정보가 도구 목록을 말하지 않으면 격리를 확인할 수 없다. CLI 판이 바뀌어 칸 이름이 달라져도 닫힌 쪽으로 실패한다."""
        tools = event.get("tools")
        if not isinstance(tools, list):
            raise LLMError("안전 검사에 걸려 답을 멈췄어요(시작 정보에 도구 목록이 없음)", retryable=False)
        self._guard(tools)
        if event.get("mcp_servers"):
            raise LLMError("안전 검사에 걸려 답을 멈췄어요(MCP 서버가 연결됨)", retryable=False)

    @staticmethod
    def _require_init(seen: bool) -> None:
        if not seen:
            raise LLMError("안전 검사에 걸려 답을 멈췄어요(시작 정보를 받기 전에 답이 옴)", retryable=False)

    def _guard(self, tools) -> None:
        extra = [str(t) for t in tools or [] if t not in self.allowed_tools]
        if extra:
            raise LLMError(f"안전 검사에 걸려 답을 멈췄어요(허용되지 않은 도구: {', '.join(extra)})", retryable=False)

    def _failure(self, result: dict) -> LLMError:
        info = self.last_limit or {}
        if info.get("status") == "rejected":
            when = time.strftime("%m/%d %H:%M", time.localtime(info["resetsAt"])) if info.get("resetsAt") else "알 수 없음"
            return LLMError(f"Claude 사용 한도에 닿았어요. {when} 뒤에 다시 쓸 수 있어요", retryable=True)
        auth = self._auth(fresh=True)
        if auth is None:
            return LLMError(INSTALL if self._missing else NO_ACCOUNT, retryable=True)
        if not auth.get("loggedIn"):
            return LLMError(LOGIN, retryable=True)
        return LLMError(f"Claude CLI 오류: {str(result.get('result') or '')[:300]}", retryable=True)

    async def _attempt(self, system: str, body: str, nonce: str, tool_names: Sequence[str]):
        """한 번 실행. 글 조각을 흘리고 마지막에 TurnEnd 하나."""
        self.workdir.mkdir(parents=True, exist_ok=True)
        auth = await asyncio.to_thread(self._auth)
        if auth is None and not self._account_read:
            # 이메일을 모르면 가릴 수 없다. 이슈 본문에 들어가지 않게 실행하지 않는다
            raise LLMError(INSTALL if self._missing else NO_ACCOUNT, retryable=True)
        scrub = Scrubber([self._email, str(self.workdir), self.workdir.as_posix()])
        tags = ToolTagFilter(nonce, tool_names)
        self.last_limit = None
        # 지시문은 파일로 넘긴다. 명령줄로 넘기면 Windows 길이 제한(약 3만 2천 자)에 걸린다
        handle, system_file = tempfile.mkstemp(prefix="system-", suffix=".txt", dir=self.workdir)
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            f.write(system)
        proc = None
        try:
            try:
                proc = subprocess.Popen(self._args(system_file), cwd=self.workdir, env=self._child_env(),
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
            except OSError as e:
                raise LLMError(INSTALL, retryable=True) from e
            lines, stderr_tail = self._pump(proc, body)
            text: list[str] = []
            usage, result, deltas, seen_init = None, None, 0, False
            deadline = time.monotonic() + self.total_timeout
            while True:
                try:
                    wait = min(self.timeout, deadline - time.monotonic())
                    line = await asyncio.wait_for(lines.get(), max(wait, 0.01))
                except asyncio.TimeoutError as e:
                    raise LLMError(f"Claude CLI가 {wait:.0f}초 동안 답하지 않아 멈췄어요", retryable=True) from e
                if line is None:
                    break
                try:
                    event = json.loads(line)
                except ValueError:
                    continue   # 업데이트 안내 같은 줄
                kind = event.get("type")
                if kind == "system" and event.get("subtype") == "init":
                    self._check_init(event)
                    seen_init = True
                elif kind == "assistant":
                    self._require_init(seen_init)
                    self._guard(b.get("name") for b in (event.get("message") or {}).get("content", [])
                                if isinstance(b, dict) and b.get("type") in TOOL_BLOCKS)
                elif kind == "rate_limit_event":
                    self.last_limit = event.get("rate_limit_info") or {}
                elif kind == "stream_event":
                    inner = event.get("event") or {}
                    block = inner.get("content_block") or {}
                    if block.get("type") in TOOL_BLOCKS:   # 도구가 끝나기 전, 시작 조각에서 멈춘다
                        self._guard([block.get("name")])
                    delta = inner.get("delta") or {}
                    if delta.get("type") == "text_delta":
                        self._require_init(seen_init)
                        deltas += 1
                        if out := scrub.feed(tags.feed(delta.get("text") or "")):
                            text.append(out)
                            yield out
                elif kind == "result":
                    result = event
                    break
            if result is None:
                await asyncio.to_thread(proc.wait)
                raise LLMError(f"Claude CLI가 멈췄어요(종료 코드 {proc.returncode}): {''.join(stderr_tail)[-300:]}", retryable=True)
            if result.get("is_error"):   # 로그인 실패는 시작 정보 없이 올 수 있다. 내보낸 글이 없으므로 안전하다
                raise await asyncio.to_thread(self._failure, result)
            self._require_init(seen_init)
            if not deltas and result.get("result"):
                if out := scrub.feed(tags.feed(result["result"])):
                    text.append(out)
                    yield out
            tail, calls, faked = tags.finish()
            if out := scrub.feed(tail) + scrub.flush():
                text.append(out)
                yield out
            if faked and not calls and not "".join(text).strip():
                raise LLMError("모델이 쓸 수 없는 도구를 부르려 해서 답을 멈췄어요", retryable=False)
            u = result.get("usage") or {}
            usage = {"prompt_tokens": sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                                                  "cache_read_input_tokens")),
                     "completion_tokens": u.get("output_tokens") or 0} if u else None
            cleaned = [ToolCall(c.id, c.name, scrub.clean(c.arguments)) for c in calls]
            yield TurnEnd("".join(text), cleaned, usage)
        finally:
            if proc is not None:
                await asyncio.to_thread(_kill_tree, proc)
            Path(system_file).unlink(missing_ok=True)

    @staticmethod
    def _pump(proc: subprocess.Popen, body: str) -> tuple[asyncio.Queue, list[str]]:
        """표준 입력 쓰기 · 출력 읽기를 스레드로 돌린다. 이벤트 루프 종류(Windows Selector · Proactor)에 기대지 않으려는 것이다."""
        loop = asyncio.get_running_loop()
        lines: asyncio.Queue = asyncio.Queue()
        stderr_tail: list[str] = []

        def put(item) -> None:
            try:
                loop.call_soon_threadsafe(lines.put_nowait, item)
            except RuntimeError:
                pass   # 받는 쪽이 이미 끝났다

        def write() -> None:
            try:
                proc.stdin.write(body)
                proc.stdin.close()
            except (OSError, ValueError):
                pass

        def read() -> None:
            for line in proc.stdout:
                put(line)
            put(None)

        def read_err() -> None:
            for line in proc.stderr:
                stderr_tail.append(line)
                del stderr_tail[:-20]

        for target in (write, read, read_err):
            threading.Thread(target=target, daemon=True).start()
        return lines, stderr_tail

    async def stream(self, messages, tools, meta=None):
        must = bool(tools) and bool(meta and meta.get("tool_choice") == "required")
        nonce = new_nonce()
        names = [(t.get("function") or {}).get("name") for t in tools or []]
        system, body = render_prompt(messages, tools, must_call=must, nonce=nonce)
        async with self._semaphore:
            if not must:
                # 호출한 쪽이 닫으면(답 멈추기) 안쪽 실행도 바로 닫아 프로세스를 끝낸다
                async with aclosing(self._attempt(system, body, nonce, names)) as parts:
                    async for part in parts:
                        yield part
                return
            # 도구를 꼭 불러야 하는 호출: 다시 물을 수 있어 글을 쌓아 둔다(글이 두 번 나가지 않게)
            parts = [p async for p in self._attempt(system, body, nonce, names)]
            if not parts[-1].tool_calls:
                again = f'{body}\n\n<msg-{nonce} role="user">\n도구를 아직 부르지 않았다. 지금 도구를 불러라.\n</msg-{nonce}>'
                parts = [p async for p in self._attempt(system, again, nonce, names)]
            for part in parts:
                yield part
