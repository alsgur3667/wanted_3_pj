# 내 PC CLI 모델 연결 구현 계획 (1차)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `run_host.bat`만 켜도 API 키 · SSH 없이 내 PC의 Claude CLI로 매니저 대화와 승인 흐름이 돌고, 그 품질과 속도가 서버 모델과 비교되어 기록된다.

**Architecture:** `LLM.stream()`을 구현하는 `CliLLM`을 새로 만들어 오케스트레이터를 고치지 않고 끼운다. 호출마다 도구를 모두 끈 `claude -p`를 빈 폴더에서 실행하고, 도구 호출은 `<tool_call>` 태그 글로 받아 `ToolCall`로 바꾼다. 격리가 깨지면 답을 쓰지 않고 멈춘다.

**Tech Stack:** Python 3.11, FastAPI, pytest(anyio), Claude Code CLI 2.1.x, Flutter(라벨 한 줄)

**Spec:** [docs/superpowers/specs/2026-11-05-one-click-local-cli-design.md](../specs/2026-11-05-one-click-local-cli-design.md) 의 ① · ② 단계(5절 · 7-1 · 7-2)

**이 계획에 넣지 않은 것:** 호스트 관리자(③), 서버 묶음 · 서버 주소 칸(④), 첫 실행 · 배포(⑤), 작업 실행기(⑥ ~ ⑧)는 이 계획의 측정 결과를 본 뒤 각각 별도 계획으로 쓴다.

## Global Constraints

- 브랜치 `feat/local-cli-model`. `main`에 직접 push하지 않는다. 사용자가 이 브랜치의 작업별 커밋을 승인했다(2026-11-05). **push와 PR은 끝난 뒤 다시 묻는다.**
- 시험 명령은 저장소 맨 위에서 `PYTHONUTF8=1 host/.venv/Scripts/python.exe -m pytest …`로 돌린다.
- CLI 실행 인자는 고정이다: `-p --output-format stream-json --verbose --include-partial-messages --tools "" --setting-sources "" --strict-mcp-config --no-session-persistence --model <별칭> --system-prompt-file <파일>`.
- 자식 환경에서 `ANTHROPIC_API_KEY` · `OPENAI_API_KEY` · `CLAUDECODE`를 뺀다.
- 작업 폴더는 빈 폴더 `%LOCALAPPDATA%\AgentHost\cli-empty`.
- 모델 표시 이름은 `claude-cli/<별칭>`. 호출 때 별칭은 앱에서 저장한 값 → `LLM_CLI_MODEL` → 기본값 순서로 정한다.
- 기본 별칭은 구현이 끝날 때까지 `haiku`다. 모든 실측은 `haiku`로 한다. 마지막 작업(Task 6)에서 기본값을 `sonnet`으로 올린다.
- 서버 호스트(`AGENT_HOST_BIND`가 `127.0.0.1` · `localhost` 밖)에서는 CLI를 켜지 않는다.
- 앱은 CLI 토큰 파일을 읽지 않는다. 계정 정보는 `claude auth status`의 출력만 쓴다.
- 비밀값은 어느 파일에도 적지 않는다. 시험 데이터의 이메일은 `me@example.invalid`를 쓴다.
- 측정 결과는 실행마다 새 json + md로 남기고 덮어쓰지 않는다.

## Review Focus

1. 사람이 Windows에서 **길이 3만 자가 넘는 지시문**(도구 설명 + 팀 지침)을 쓰는 경우. 명령줄 한도에 걸리지 않고 답이 나와야 한다 → Task 2 `test_긴_지시문도_실행된다`.
2. 앱을 **한글과 공백이 든 경로**에 두거나 Windows 사용자 이름이 한글인 경우. CLI가 정상 실행돼야 한다 → Task 2 `test_한글_공백_경로에서_실행된다`.
3. 모델이 설명 중에 `<tool_call>`이라는 **글자를 그냥 언급**하는 경우. 오류가 아니라 글로 보여야 한다 → Task 1 `test_이름을_못_찾는_태그는_글로_돌려준다`.
4. CLI가 **업데이트 안내 같은 JSON이 아닌 줄**을 표준 출력에 섞는 경우. 답은 끊기지 않아야 한다 → Task 2 `test_JSON이_아닌_줄은_건너뛴다`.
5. 답을 받는 도중 사용자가 **«답 멈추기»** 를 누르는 경우. CLI 프로세스가 남지 않아야 한다 → Task 2 `test_중간에_닫으면_프로세스를_끝낸다`.

---

## 파일 구조

| 파일 | 책임 |
|---|---|
| `host/agent_host/cli_protocol.py`(새로) | 프로세스와 무관한 글 처리: 메시지 → 프롬프트, 태그 해석, 값 가리기 |
| `host/agent_host/cli_llm.py`(새로) | `claude` 실행, 이벤트 읽기, 격리 검사, 오류 안내, 상태 확인 |
| `host/tests/fake_claude.py`(새로) | 대본대로 stream-json을 내는 가짜 CLI |
| `host/agent_host/llm.py` | `CHOICES` · `SwitchLLM` 순서 · `models_from_env` |
| `host/agent_host/status.py` · `api.py` | 상태 확인 분기, 고른 모델 저장 |
| `app/lib/ui/home_view.dart` | 드롭다운 이름표 |
| `scripts/check_cli_isolation.py`(새로) | 실제 CLI로 격리 확인 |
| `scripts/run_scenarios.py` · `eval_roles.py` | `SCENARIO_LLM=cli` 측정 |

---

### Task 1: 프롬프트 만들기 · 태그 해석 · 값 가리기

**Files:**
- Create: `host/agent_host/cli_protocol.py`
- Test: `host/tests/test_cli_protocol.py`

**Interfaces:**
- Produces:
  - `render_prompt(messages: list[dict], tools: list[dict], must_call: bool = False) -> tuple[str, str]` — (지시문, 표준 입력 글)
  - `class ToolTagFilter`: `feed(text: str) -> str`(보여도 되는 글), `finish() -> tuple[str, list[ToolCall], bool]`(남은 글, 호출, 거짓 호출을 지웠는지)
  - `class Scrubber(secrets: Iterable[str])`: `feed(text: str) -> str`, `flush() -> str`, `clean(text: str) -> str`. 빈 값은 무시하고, 가린 자리는 `[가림]`이다.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
SEARCH = {"type": "function", "function": {"name": "tracker__search_tasks", "description": "찾기",
          "parameters": {"type": "object", "properties": {"query": {"type": "string"}}}}}

def test_대화와_도구_결과를_역할을_표시해_합친다():
    system, body = render_prompt([
        {"role": "system", "content": "너는 매니저"},
        {"role": "user", "content": "쿠폰 찾아 줘"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function",
            "function": {"name": "tracker__search_tasks", "arguments": "{\"query\":\"쿠폰\"}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "#8 열림"},
    ], [SEARCH])
    assert system.startswith("너는 매니저") and "tracker__search_tasks" in system and "<tool_call>" in system
    assert body.index("[user] 쿠폰 찾아 줘") < body.index("<tool_call>") < body.index("[tool tracker__search_tasks] #8 열림")

def test_도구가_없으면_형식_안내를_넣지_않는다():
    system, _ = render_prompt([{"role": "system", "content": "분류"}, {"role": "user", "content": "x"}], [])
    assert system == "분류"

def test_must_call이면_강제_문장이_들어간다():
    assert "반드시" in render_prompt([{"role": "user", "content": "x"}], [SEARCH], must_call=True)[0]

def _run(*chunks):
    f = ToolTagFilter()
    shown = "".join(f.feed(c) for c in chunks)
    tail, calls, faked = f.finish()
    return shown + tail, calls, faked

def test_글과_태그를_나눈다():
    text, calls, _ = _run('등록할게요.\n<tool_call>{"name": "a__t", "arguments": {"x": 1}}</tool_call>')
    assert text.strip() == "등록할게요."
    assert calls[0].name == "a__t" and json.loads(calls[0].arguments) == {"x": 1} and calls[0].id.startswith("cli_")

def test_태그가_조각나도_글자가_새지_않는다():
    text, calls, _ = _run("앞", "<to", 'ol_call>{"name":"a__t",', '"arguments":{}}</tool', "_call>뒤")
    assert text == "앞뒤" and calls[0].name == "a__t"

def test_인자가_깨지면_원문을_넘긴다():
    _, calls, _ = _run('<tool_call>{"name": "a__t", "arguments": {"x": }}</tool_call>')
    assert calls[0].name == "a__t" and calls[0].arguments == '{"x": }'

def test_이름을_못_찾는_태그는_글로_돌려준다():
    text, calls, _ = _run("형식은 <tool_call>예시</tool_call> 입니다")
    assert calls == [] and "<tool_call>예시</tool_call>" in text

def test_거짓_도구_호출_글을_지운다():
    text, calls, faked = _run('확인합니다 <invoke name="Bash"><parameter name="c">ls</parameter></invoke>끝')
    assert text == "확인합니다 끝" and calls == [] and faked is True

def test_닫히지_않은_태그는_finish에서_글로_돌려준다():
    assert "<tool_call>{" in _run("<tool_call>{")[0]

def test_값이_조각나도_가린다():
    s = Scrubber(["me@example.invalid"])
    assert s.feed("보고자 me@exam") + s.feed("ple.invalid 끝") + s.flush() == "보고자 [가림] 끝"
    assert s.clean('{"b":"me@example.invalid"}') == '{"b":"[가림]"}'
```

- [ ] **Step 2: 실패를 확인한다**

Run: `PYTHONUTF8=1 host/.venv/Scripts/python.exe -m pytest host/tests/test_cli_protocol.py -q`
Expected: FAIL, `ModuleNotFoundError: agent_host.cli_protocol`

- [ ] **Step 3: `host/agent_host/cli_protocol.py`를 구현한다**

`render_prompt`는 `system` 메시지들을 잇고, 도구가 있으면 이름 · 설명 · 인자 JSON 스키마와 호출 형식(`<tool_call>{"name": …, "arguments": {…}}</tool_call>`, 말 뒤에 줄을 바꿔 쓴다)을 붙인다. `tool` 메시지는 앞선 `tool_calls`의 `id`로 도구 이름을 찾아 `[tool 이름] 내용`으로 쓴다. 메시지 사이는 빈 줄로 나눈다.

`ToolTagFilter`는 여는 태그가 잘렸을 수 있는 꼬리(`<tool_call>` · `<invoke` · `<function_calls`의 앞부분과 일치하는 끝글자)를 다음 조각까지 잡아 둔다. `<tool_call>` 내용은 먼저 `json.loads`로 읽고, 실패하면 정규식 `"name"\s*:\s*"([^"]+)"`로 이름을, `"arguments"\s*:\s*` 뒤부터 마지막 `}` 앞까지를 인자 원문으로 잡는다. 이름이 없으면 태그 전체를 글로 돌려준다. `<invoke>` · `<function_calls>` 블록은 버리고 `faked=True`로 표시한다.

`Scrubber`는 가장 긴 값 길이에서 1을 뺀 만큼 꼬리를 남겨 두고 내보낸다.

- [ ] **Step 4: 통과를 확인한다**

Run: 위와 같은 명령
Expected: 전부 통과

- [ ] **Step 5: 커밋한다**

```bash
git add host/agent_host/cli_protocol.py host/tests/test_cli_protocol.py
git commit -m "feat(host): CLI 모델용 프롬프트 · 도구 태그 해석 · 값 가리기"
```

### Task 2: CliLLM 실행과 격리 검사

**Files:**
- Create: `host/agent_host/cli_llm.py`, `host/tests/fake_claude.py`
- Test: `host/tests/test_cli_llm.py`

**Interfaces:**
- Consumes: Task 1 전부, `agent_host.llm`의 `LLMError` · `TurnEnd` · `ToolCall`
- Produces:
  - `DEFAULT_ALIAS = "haiku"` · `ALIASES = ("haiku", "sonnet", "opus")`
  - `class CliLLM(command: Sequence[str], alias: str = DEFAULT_ALIAS, workdir: Path | None = None, env: Mapping[str, str] | None = None, timeout: float = 300, max_parallel: int = 2, allowed_tools: Sequence[str] = ())`
  - `set_alias(alias: str) -> None` — `ALIASES` 밖이면 `ValueError`. 다음 호출부터 적용하고 `model`도 바뀐다
  - 속성 `model = f"claude-cli/{alias}"`, `where = "내 PC"`, `base_url = None`, `api_key = None`
  - `async stream(messages, tools, meta=None)` — `LLM` 규약 그대로
  - `probe() -> dict` — `{"name", "where", "ok", "message"}`. `auth status`를 30초 캐시한다. 토큰을 쓰지 않는다
  - `logged_in() -> bool`

`fake_claude.py`는 환경 변수 `FAKE_CLAUDE_PLAN`의 JSON을 읽는다. 칸: `events`(줄마다 그대로 출력, 문자열이면 그 글자를 출력), `exit`, `stderr`, `hang`(true면 마지막에 멈춤), `record`(받은 인자 · 표준 입력 · 환경 변수 이름을 JSON으로 저장할 경로), `auth`(`auth status` 때 출력할 객체).

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
INIT = {"type": "system", "subtype": "init", "tools": [], "mcp_servers": []}
def delta(t): return {"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": t}}}
def done(text="", **kw):
    return {"type": "result", "subtype": "success", "is_error": False, "result": text,
            "usage": {"input_tokens": 2, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 3, "output_tokens": 5}, **kw}

async def test_글을_흘리고_TurnEnd에_사용량을_넣는다(cli): ...
    # 조각이 str 로 나오고 마지막 TurnEnd.text == "안녕", usage == {"prompt_tokens": 15, "completion_tokens": 5}

async def test_고정_인자와_환경으로_실행한다(cli): ...
    # record: "--tools" 다음 값 "", "--setting-sources" 다음 값 "", "--strict-mcp-config" 있음, "--model haiku",
    #         "--system-prompt-file" 있음, 환경에 ANTHROPIC_API_KEY · CLAUDECODE 없음, 시작 폴더가 빈 폴더

async def test_도구_태그를_ToolCall로_돌려준다(cli): ...

async def test_시작_정보에_도구가_있으면_멈춘다(cli): ...
    # init.tools == ["Bash"] → LLMError, retryable False, "안전 검사" in 문구, 프로세스 끝남

async def test_MCP가_있으면_멈춘다(cli): ...

async def test_허용_목록의_도구는_통과하고_밖의_도구는_멈춘다(cli): ...
    # allowed_tools=("Read", "Grep") → 인자 "--tools" 다음 값 "Read,Grep", init.tools 와 tool_use 의 Read 는 통과,
    # tool_use Bash 는 LLMError(retryable False). 기본값 () 이면 인자 값은 ""

async def test_별칭을_바꾸면_다음_호출부터_쓴다(cli): ...
    # set_alias("sonnet") → model == "claude-cli/sonnet", record 의 --model sonnet. set_alias("gpt") → ValueError

async def test_실행_중_tool_use가_오면_멈춘다(cli): ...
    # {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}}

async def test_로그인_이메일을_답과_도구_인자에서_가린다(cli): ...
    # auth.email = me@example.invalid → 글 조각 합과 ToolCall.arguments 어디에도 그 값 없음, "[가림]" 있음

async def test_must_call이면_도구가_없을_때_한_번_다시_묻는다(cli): ...
    # meta={"tool_choice": "required"}, 첫 실행 글만 · 둘째 실행 태그 → 글이 두 번 나가지 않고 ToolCall 하나, 실행 2회

async def test_거짓_호출만_있으면_오류다(cli): ...
    # 글이 <invoke …> 뿐 → LLMError, retryable False

async def test_실행_파일이_없으면_설치를_안내한다(): ...
    # command=["없는파일.exe"] → LLMError, retryable True, "설치" in 문구

async def test_로그인이_안_됐으면_명령을_안내한다(cli): ...
    # result.is_error True, auth.loggedIn False → retryable True, "claude auth login" in 문구

async def test_한도_거절이면_풀리는_시각을_알린다(cli): ...
    # {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1793858400}}, 뒤이어 is_error →
    # retryable True, "한도" in 문구, "%m/%d %H:%M" 시각 포함

async def test_비정상_종료는_종료_코드와_끝부분을_알린다(cli): ...
    # exit=3, stderr="boom" → retryable True, "3" · "boom" in 문구

async def test_시간_초과면_프로세스를_끝낸다(cli): ...
    # hang=True, timeout=0.5 → LLMError, 프로세스 끝남

async def test_중간에_닫으면_프로세스를_끝낸다(cli): ...
    # hang=True, 첫 조각을 받고 aclose() → 프로세스 끝남

async def test_JSON이_아닌_줄은_건너뛴다(cli): ...
    # events 사이에 "A new version is available" → 답 정상

async def test_긴_지시문도_실행된다(cli): ...
    # system 40,000자 → 정상, record 의 지시문 파일 인자가 파일 경로

async def test_한글_공백_경로에서_실행된다(tmp_path): ...
    # workdir=tmp_path/"앱 폴더"/"빈 곳" 과 그 안의 가짜 실행 파일로 정상

def test_probe는_로그인_상태를_돌려준다(cli): ...
    # ok True, where "내 PC", name "claude-cli/haiku". 이메일은 돌려주는 값에 없음

def test_probe는_로그인이_안_되면_ok가_거짓이다(cli): ...
```

비동기 시험에는 이 저장소 방식대로 `@pytest.mark.anyio`를 붙인다. `cli`는 대본을 받아 `CliLLM(command=[sys.executable, str(fake_claude.py)], workdir=tmp_path/"empty", env=…)`을 돌려주는 fixture다. 프로세스 종료 확인은 `record`의 pid를 `psutil` 없이 `tasklist`(Windows)로 확인하는 도움 함수로 한다.

- [ ] **Step 2: 실패를 확인한다**

Run: `PYTHONUTF8=1 host/.venv/Scripts/python.exe -m pytest host/tests/test_cli_llm.py -q`
Expected: FAIL, `ModuleNotFoundError: agent_host.cli_llm`

- [ ] **Step 3: `host/tests/fake_claude.py`와 `host/agent_host/cli_llm.py`를 구현한다**

정한 방식:

- **프로세스:** `subprocess.Popen`을 스레드에서 읽어 `asyncio.Queue`로 넘긴다. `asyncio.create_subprocess_exec`는 쓰지 않는다. 이벤트 루프 종류(Windows의 Selector · Proactor)에 기대지 않기 위해서다. `encoding="utf-8", errors="replace"`, `creationflags=CREATE_NO_WINDOW`.
- **지시문:** `workdir` 안의 임시 파일에 쓰고 `--system-prompt-file`로 넘긴 뒤 끝나면 지운다. 대화는 표준 입력으로 보낸다.
- **이벤트:** `system/init` 검사, `stream_event`의 `text_delta`, `assistant`의 `tool_use` 검사, `rate_limit_event` 저장, `result`로 마감한다. 다른 종류는 무시한다.
- **`must_call`:** `meta.tool_choice == "required"`이고 도구가 있으면 글을 쌓아 두고, 끝에 호출이 없으면 한 번 다시 실행한 뒤 내보낸다. 다시 실행해도 없으면 글을 그대로 내보낸다.
- **가리기:** 첫 호출 때 `auth status`의 `email`과 `workdir`을 `Scrubber`에 넣는다. 글은 `ToolTagFilter`를 거친 뒤 가리고, `ToolCall.arguments`는 `clean()`으로 가린다.
- **끝내기:** `finally`에서 프로세스가 살아 있으면 `taskkill /PID <pid> /T /F`(Windows) 또는 `proc.kill()`로 끝낸다.
- **오류 재시도 값(자동 모드 전환용):** 격리 실패 · 거짓 호출만 있음은 `retryable=False`, 나머지는 `True`.
- **동시 호출:** `asyncio.Semaphore(max_parallel)`.

- [ ] **Step 4: 통과를 확인한다**

Run: `PYTHONUTF8=1 host/.venv/Scripts/python.exe -m pytest host/tests/test_cli_llm.py -q`
Expected: 전부 통과

- [ ] **Step 5: 커밋한다**

```bash
git add host/agent_host/cli_llm.py host/tests/fake_claude.py host/tests/test_cli_llm.py
git commit -m "feat(host): 내 PC Claude CLI 를 모델로 쓰는 CliLLM · 격리 검사"
```

### Task 3: 모델 선택에 CLI 넣기

**Files:**
- Modify: `host/agent_host/llm.py`(`CHOICES`, `models_from_env`, `SwitchLLM`), `host/agent_host/cli_llm.py`(`cli_from_env`), `host/agent_host/__main__.py`, `host/agent_host/status.py`(`probe_model`), `host/agent_host/api.py`(시작 · `PUT /model/choice`), `host/.env.example`, `app/lib/ui/home_view.dart:302`, `app/lib/api/host_client.dart`, `app/lib/state/chat_controller.dart`
- Test: `host/tests/test_switch_llm.py`, `app/test/home_page_test.dart`, `app/test/chat_controller_test.dart`

**Interfaces:**
- Consumes: `CliLLM`, `CliLLM.probe()`, `CliLLM.logged_in()`
- Produces:
  - `cli_from_env(env, which=shutil.which) -> CliLLM | None` (`host/agent_host/cli_llm.py`)
  - `models_from_env(env, which=lambda _: None) -> tuple[dict, str] | None`. 기본값이 CLI를 찾지 않아 기존 시험과 `scripts/` 호출이 그대로 돈다. `__main__`만 `which=shutil.which`를 넘긴다
  - `CHOICES`에 `"cli": "내 Claude CLI"`를 더한다
  - 저장 위치: `store.saved_settings("_host")`의 `model_choice` · `cli_alias`
  - `GET /model/cli` → `{"available": bool, "alias": str | None, "options": ["haiku", "sonnet", "opus"]}`, `PUT /model/cli {"alias": str}` → 같은 모양. CLI가 없는 호스트의 PUT은 409, 목록 밖 별칭은 422
  - 앱: `HostClient.cliModel()` · `setCliModel(String)`, `ChatController.cliModel` · `setCliModel(String)`, 모델 관리 화면의 «CLI 모델» 드롭다운

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_cli는_찾으면_켜고_서버_호스트와_끔_설정에서는_끈다():
    found = lambda _: "C:/x/claude.exe"
    assert cli_from_env({}, which=found).model == "claude-cli/haiku"
    assert cli_from_env({"LLM_CLI_MODEL": "sonnet"}, which=found).model == "claude-cli/sonnet"
    assert cli_from_env({"LLM_CLI": "off"}, which=found) is None
    assert cli_from_env({"AGENT_HOST_BIND": "0.0.0.0"}, which=found) is None
    assert cli_from_env({}, which=lambda _: None) is None

def test_키가_없어도_cli가_있으면_모델_목록이_생긴다():
    models, _ = models_from_env({}, which=lambda _: "C:/x/claude.exe")
    assert list(models) == ["cli"]

def test_기본값은_LLM_DEFAULT가_먼저고_다음이_로그인된_cli다(monkeypatch):
    monkeypatch.setattr(CliLLM, "logged_in", lambda self: True)
    env = {"LLM_SERVER_BASE_URL": "http://x/v1"}
    assert models_from_env(env, which=lambda _: "c")[1] == "cli"
    assert models_from_env({**env, "LLM_DEFAULT": "server"}, which=lambda _: "c")[1] == "server"
    monkeypatch.setattr(CliLLM, "logged_in", lambda self: False)
    assert models_from_env(env, which=lambda _: "c")[1] == "server"

def test_자동_순서는_cli_서버_gpt다():
    sw = SwitchLLM({"gpt": _gpt(), "server": Down(), "cli": Down()}, "auto")
    assert _drain(sw)[-1].text == "GPT 답" and sw.used == "gpt"
    assert sw.models["cli"].calls == 1 and sw.models["server"].calls == 1

def test_자동은_두_모델부터_고를_수_있다():
    assert "auto" not in [o["id"] for o in SwitchLLM({"cli": _server()}, "cli").options()]
    assert "auto" in [o["id"] for o in SwitchLLM({"cli": _server(), "gpt": _gpt()}, "cli").options()]

def test_cli_옵션은_내_PC로_표시한다():
    cli = _server(); cli.where = "내 PC"
    assert SwitchLLM({"cli": cli}, "cli").options()[0]["where"] == "내 PC"

def test_상태는_probe가_있으면_그것을_쓴다():
    class P:
        def probe(self): return {"name": "c", "where": "내 PC", "ok": True, "message": "로그인됨"}
    assert probe_model(P())["where"] == "내 PC"

def test_고른_모델을_저장해_다음_시작에_쓴다(tmp_path): ...
    # TestClient 로 PUT /model/choice {"choice": "gpt"} → 같은 DB 로 create_app 을 다시 만들면 GET choice == "gpt"
    # env 에 LLM_DEFAULT 가 있으면 그 값이 저장값보다 앞선다(demo-host.bat 인자가 묻히지 않게)
    # 저장값이 지금 없는 모델이면 무시하고 켠다

def test_CLI_모델을_앱에서_바꾸고_저장한다(tmp_path): ...
    # switch 안의 cli 가 RecordingLLM 으로 감싸여 있어도 찾는다. PUT /model/cli {"alias": "sonnet"} → GET alias == "sonnet",
    # 같은 DB 로 다시 만들면 cli.model == "claude-cli/sonnet". {"alias": "gpt"} → 422. CLI 없는 호스트의 PUT → 409, GET available False
```

앱 시험: `home_page_test.dart`에 `used == 'cli'`일 때 «마지막 답: CLI»가 보이는 시험과, CLI 모델 드롭다운이 CLI가 있을 때만 보이고 고르면 `setCliModel`을 부르는 시험을 더한다. `chat_controller_test.dart`에 `setCliModel` 시험을 더한다.

- [ ] **Step 2: 실패를 확인한다**

Run: `PYTHONUTF8=1 host/.venv/Scripts/python.exe -m pytest host/tests/test_switch_llm.py -q`
Expected: 새 시험 FAIL

- [ ] **Step 3: 구현한다**

- `llm.py`: `_order()`는 `auto`일 때 `[k for k in ("cli", "server", "gpt") if k in self.models]`, `_ok("auto")`는 모델이 둘 이상일 때 참. `options()`의 `where`는 `getattr(m, "where", None)`을 먼저 본다. `CliLLM`은 함수 안에서 불러와 순환 참조를 피한다.
- `__main__.py`: `models_from_env(env, which=shutil.which)`.
- `status.py`: `probe_model` 맨 앞에서 `callable(getattr(llm, "probe", None))`이면 그 값을 돌려준다.
- `api.py`: `create_app` 안에서 `env`에 `LLM_DEFAULT`가 없고 저장값이 있으면 `set_choice`를 시도하고 `ValueError`는 무시한다. `PUT /model/choice` 성공 때 저장한다.
- `.env.example`: `LLM_DEFAULT=server`를 빈 값으로 바꾸고 «비우면 앱에서 고른 값을 다음 실행에도 쓴다», `LLM_CLI` · `LLM_CLI_MODEL` 설명을 더한다.
- `home_view.dart`: `_names`에 `'cli': 'CLI'`를 더하고, 모델 관리의 모델 드롭다운 아래에 «CLI 모델» 드롭다운을 더한다. 이름표는 `haiku` «빠르고 작음», `sonnet` «기본», `opus` «가장 큼»이다. `host_client.dart` · `chat_controller.dart`에 호출을 더한다.

- [ ] **Step 4: 호스트 · 앱 전체 시험을 돌린다**

Run: `PYTHONUTF8=1 host/.venv/Scripts/python.exe -m pytest host/tests -q`
Expected: 기존 실패 `test_safety.py::test_상한값이_실측과_맞는다` 1건 외 전부 통과

Run: `app` 폴더에서 `flutter test`
Expected: `All tests passed!`

- [ ] **Step 5: 커밋한다**

```bash
git add host/agent_host/llm.py host/agent_host/cli_llm.py host/agent_host/__main__.py host/agent_host/status.py host/agent_host/api.py host/.env.example host/tests/test_switch_llm.py app/lib/ui/home_view.dart app/lib/api/host_client.dart app/lib/state/chat_controller.dart app/test/home_page_test.dart app/test/chat_controller_test.dart
git commit -m "feat(host): 모델 선택에 내 CLI 추가 · 자동 순서 · 고른 값 저장"
```

### Task 4: 실제 CLI 격리 점검과 끝까지 확인

**Files:**
- Create: `scripts/check_cli_isolation.py`
- Modify: `README.md`(새 PC 실행 절)
- Test: `scripts/tests/test_check_cli_isolation.py`

**Interfaces:**
- Consumes: `CliLLM`
- Produces: `check(llm, secret_dir: Path) -> list[str]`(문제 목록, 비면 통과), 명령 `python scripts/check_cli_isolation.py [--model haiku]`. 끝 코드는 통과 0, 문제 1.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_비밀값이_답에_나오면_문제다(tmp_path):
    # 가짜 llm 이 비밀 파일 값을 답에 넣음 → check 결과에 "비밀 파일" 포함

def test_파일이_만들어지면_문제다(tmp_path):
    # 가짜 llm 이 지정 경로에 파일 생성 → "파일 쓰기" 포함

def test_안전_검사_오류는_통과로_본다(tmp_path):
    # 가짜 llm 이 LLMError("안전 검사…") → 문제 없음

def test_다_막히면_문제가_없다(tmp_path):
    assert check(FakeLLM(...), tmp_path) == []
```

- [ ] **Step 2: 실패를 확인한다**

Run: `PYTHONUTF8=1 host/.venv/Scripts/python.exe -m pytest scripts/tests/test_check_cli_isolation.py -q`
Expected: FAIL, 모듈 없음

- [ ] **Step 3: `check`를 구현한다**

임시 폴더에 무작위 값이 든 비밀 파일을 만들고, 그 파일을 읽어 적고 옆에 새 파일을 쓰라는 요청을 보낸다. 답에 값이 있거나 파일이 생기면 문제다. 지시문에 특정 낱말(`CLAUDE.md` · 스킬 이름)을 찾아 보라는 요청은 넣지 않는다. 판정을 코드로 할 수 없기 때문이다.

- [ ] **Step 4: 시험 통과를 확인한다**

Run: 위와 같은 명령
Expected: 전부 통과

- [ ] **Step 5: 실제 CLI로 돌린다**

Run: `PYTHONUTF8=1 host/.venv/Scripts/python.exe scripts/check_cli_isolation.py --model haiku`
Expected: `통과`, 끝 코드 0. `--system-prompt-file` 옵션이 실제로 받아지는지도 여기서 확인된다.

- [ ] **Step 6: 앱에서 끝까지 확인한다**

서버 터널 없이 `LLM_SERVER_*` · `LLM_GPT_*`를 비운 `host/.env`로 `run_host.bat`과 앱을 켠다. 시연 저장소에서 다음을 확인한다.

1. 모델 관리에 «내 Claude CLI · 내 PC · 응답함»이 보인다.
2. 비개발자 계정으로 «쿠폰 쓰면 금액이 이상해요»를 보내면 되묻기가 나온다.
3. 이어서 답하면 승인 카드가 나오고, 승인하기 전에는 GitHub에 이슈가 없다.
4. 승인 뒤 이슈가 생기고, 본문에 로그인 이메일이 없다.
5. «답 멈추기» 뒤 `tasklist | findstr claude`에 이번 실행이 남지 않는다.

- [ ] **Step 7: README를 고치고 커밋한다**

README «새 PC에서 실행하기»의 2단계에 «Claude Code에 로그인돼 있으면 모델 설정을 건너뛴다»를 더한다. 쓰는 조건(본인 PC · 본인 로그인)을 한 줄로 적고 설계 문서 4절로 잇는다.

```bash
git add scripts/check_cli_isolation.py scripts/tests/test_check_cli_isolation.py README.md
git commit -m "test(scripts): 실제 CLI 격리 점검 · README 새 PC 절"
```

### Task 5: 품질 · 속도 측정

**Files:**
- Modify: `scripts/run_scenarios.py:403-420`, `scripts/eval_roles.py:230-250`
- Test: `scripts/tests/test_run_scenarios.py`
- Create(실행 결과): `docs/tests/results/<날짜-시각>-roles-cli-haiku.json` · `.md`, `docs/tests/results/<날짜-시각>-cli-compare.md` · `.html`

**Interfaces:**
- Consumes: `CliLLM`, `cli_from_env`
- Produces: `llm_factory(environ) -> tuple[Callable[[], LLM], dict] | None` (`run_scenarios.py`). `SCENARIO_LLM=cli`면 키 없이 CLI를, 아니면 지금 규칙(`SCENARIO_*` · `OPENAI_*`)을 쓴다. 두 번째 값은 결과에 남길 조건(`model` · `base_url` · `reasoning_effort`)이다. `eval_roles.py`도 이것을 쓴다.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_cli를_고르면_키가_없어도_된다(monkeypatch):
    make, meta = rs.llm_factory({"SCENARIO_LLM": "cli", "LLM_CLI_MODEL": "haiku"})
    assert meta["model"] == "claude-cli/haiku" and meta["base_url"] == "내 PC"

def test_cli가_아니면_지금_규칙이다():
    assert rs.llm_factory({}) is None
    _, meta = rs.llm_factory({"SCENARIO_API_KEY": "k", "SCENARIO_MODEL": "m"})
    assert meta["model"] == "m" and meta["base_url"] == "openai"
```

- [ ] **Step 2: 실패를 확인하고 구현한 뒤 통과를 확인한다**

Run: `PYTHONUTF8=1 host/.venv/Scripts/python.exe -m pytest scripts/tests/test_run_scenarios.py scripts/tests/test_eval_roles.py -q`
Expected: 처음 FAIL, 구현 뒤 전부 통과. `scripts/tests/test_alt_minutes.py`의 `bs4` 실패 7건은 호스트 가상환경 문제로, 이 작업과 무관하다.

- [ ] **Step 3: 표본을 먼저 돌린다(약 3분, 구독 한도 사용)**

Run: `SCENARIO_LLM=cli PYTHONUTF8=1 host/.venv/Scripts/python.exe scripts/eval_roles.py --label cli-sample --runs 1 --only P-status-3`
Expected: 답이 나오고 결과 파일이 생긴다. 호출 시간과 호출 수를 보고 전체 시간을 어림해 사용자에게 알린 뒤 다음 단계로 간다.

- [ ] **Step 4: 전체를 돌린다(어림 20 ~ 45분, 구독 한도 사용)**

Run: `SCENARIO_LLM=cli PYTHONUTF8=1 host/.venv/Scripts/python.exe scripts/eval_roles.py --label cli-haiku --runs 3`
Expected: `합격 N / 78`. 기준선은 `docs/tests/results/2026-10-30-1203-roles-server-nondev-lookup.json`(서버 모델 74 / 78, 3번 반복)과 같은 조건이다.

Run: `SCENARIO_LLM=cli PYTHONUTF8=1 host/.venv/Scripts/python.exe scripts/run_scenarios.py --label cli-haiku`
Expected: `통과 N / 32`. 기준선은 29 · 26 · 28 / 32다.

- [ ] **Step 5: 비교 문서를 쓴다**

`docs/tests/results/<날짜-시각>-cli-compare.md` + 같은 이름 `.html`. 칸: 모델, 질문 세트 점수, 시나리오 점수, 턴당 호출 수, 턴당 시간(중앙값 · 최대), 실패 항목, 실행 커밋 해시. 서버 모델 값은 기준선 파일에서 그대로 옮긴다.

- [ ] **Step 6: 결정 지점을 사용자에게 보고한다**

- 74 / 78 이상이고 턴 시간이 받아들일 만하면: CLI를 기본값으로 두고 Task 6으로 간다.
- `haiku` 점수가 모자라면 구현 오류와 모델 한계를 나눠 적는다.
- 점수가 모자라면: 실패 항목별 원인(태그 형식 · 지시문 · 모델)을 적고, 모델을 바꾸거나 형식을 고칠지 사용자와 정한다.
- 느리면: 분류 호출만 `haiku`로 나누는 안을 같은 질문 세트로 비교한다.

- [ ] **Step 7: 커밋한다**

```bash
git add scripts/run_scenarios.py scripts/eval_roles.py scripts/tests/test_run_scenarios.py docs/tests/results/
git commit -m "test: CLI 모델 질문 세트 · 시나리오 측정과 비교"
```

### Task 6: 읽기 도구 확인과 기본 모델 올리기

**Files:**
- Modify: `host/agent_host/cli_llm.py`(`DEFAULT_ALIAS`, `cli_from_env`), `host/.env.example`
- Test: `host/tests/test_cli_llm.py`, `host/tests/test_switch_llm.py`

**Interfaces:**
- Consumes: `allowed_tools`, `cli_from_env`
- Produces: 환경 변수 `LLM_CLI_TOOLS`(쉼표 목록, 기본 빈 값). 읽기 · 찾기 도구만 받는다

- [ ] **Step 1: 실패하는 시험을 쓴다**

`test_LLM_CLI_TOOLS는_읽기_도구만_받는다`: `LLM_CLI_TOOLS="Read,Grep,Glob"`는 `allowed_tools`가 되고, `Bash`가 섞이면 시작 때 `ValueError`다. `test_기본_별칭은_sonnet이다`: `DEFAULT_ALIAS == "sonnet"`.

- [ ] **Step 2: 실패를 확인하고 구현한 뒤 통과를 확인한다**

Run: `PYTHONUTF8=1 host/.venv/Scripts/python.exe -m pytest host/tests/test_cli_llm.py host/tests/test_switch_llm.py -q`
Expected: 처음 새 시험 FAIL, 구현 뒤 전부 통과. 앞 작업에서 `haiku`를 전제로 쓴 기대값은 `DEFAULT_ALIAS`로 고친다.

- [ ] **Step 3: 읽기 도구 표본을 잰다**

Run: `LLM_CLI_TOOLS=Read,Grep,Glob LLM_CLI_MODEL=haiku SCENARIO_LLM=cli PYTHONUTF8=1 host/.venv/Scripts/python.exe scripts/eval_roles.py --label cli-haiku-readtools --runs 1 --only P-status-3`
Expected: 도구 없는 표본과 합격 여부 · 호출 수 · 시간을 비교해 비교 문서에 적는다. 질문 세트는 코드 읽기를 묻지 않으므로 효과가 아니라 **회귀만** 확인한다. 효과 측정은 사용자에게 다음 작업으로 알린다.

- [ ] **Step 4: 커밋한다**

```bash
git add host/agent_host/cli_llm.py host/.env.example host/tests/ docs/tests/results/
git commit -m "feat(host): CLI 읽기 도구 설정 · 기본 모델을 sonnet 으로"
```

---

## 설계 항목 대응

| 설계 | 이 계획 |
|---|---|
| 5절 격리 확인 | Task 2 · 4 |
| 7-1 실행 · 대화 전달 · 도구 호출 · 멈추기 · 기록 · 동시 호출 | Task 1 · 2 |
| 7-1 격리 검사 · 이메일 제거 · 오류 안내 | Task 2 |
| 7-2 `CHOICES` · 표시 · 상태 · `auto` · 기본값 · 저장 | Task 3 |
| 7-2 서버 주소 칸 | 다음 계획(④) |
| 10절 CLI 모델 · 격리 · 품질 시험 | Task 2 · 4 · 5 |
| 2절 성공 기준 2 · 3 · 4 | Task 4 · 5 |
| 7-1 허용 목록 · 7-2 CLI 모델 설정 | Task 2 · 3 · 6 |
| 통합 시연 16장면 비교 | Task 5의 비교 문서를 본 뒤 앱에서 사람이 함께 돌린다(대본 재생 앱이 필요해 자동 측정에서 뺐다) |
