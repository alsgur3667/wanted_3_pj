# 에이전트 데스크톱 앱 프로토타입 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Claude 같은 Flutter 데스크톱 채팅 앱에서, localhost Python 호스트에 꽂힌 에이전트(첫 번째: 파일 정리기)를 LLM이 골라 호출하고 위험한 도구는 승인 후에만 실행한다.

**Architecture:** `host/`는 FastAPI 에이전트 호스트다. `agents/<id>/agent.py`를 자동 등록하고, 오케스트레이터가 OpenAI 스트리밍 ↔ 도구 실행 ↔ 승인 대기를 돌리며 SSE로 이벤트를 흘린다. `app/`은 Flutter 데스크톱 앱으로 SSE를 화면 상태로 바꿔 메시지·도구 카드·승인 카드를 그린다. FileFlow 코어는 `host/fileflow/`에 수정 없이 들어간다.

**Tech Stack:** Python 3.11, FastAPI 0.146.0, uvicorn 0.54.0, openai 3.35.1, pyyaml 6.0.3, python-dotenv 1.2.4, pytest 9.1.1, httpx 0.28.1 · Flutter 3.47.7 (Dart 3.13.5), http 1.6.0, flutter_markdown_plus 1.0.12, file_selector 1.1.0

**Spec:** [`docs/superpowers/specs/2026-10-19-agent-desktop-prototype-design.md`](../specs/2026-10-19-agent-desktop-prototype-design.md)

## Global Constraints

- 호스트는 `127.0.0.1:8765`에만 바인드한다
- LLM에 보내는 도구 이름은 `<agent_id>__<tool>` (예: `fileflow__find_files`)
- 한 턴의 도구 호출은 최대 **8번**. 넘으면 멈추고 `error` 이벤트
- `requires_approval` 도구는 승인 전에 **절대 실행하지 않는다**. 연결이 끊기면 대기 중 승인은 자동 거절
- SSE 이벤트 타입은 정확히: `text_delta`, `tool_call`, `approval_request`, `settings_required`, `tool_result`, `error`, `done`
- FileFlow 코어(`host/fileflow/`)는 수정하지 않는다. 파일을 옮기는 코드는 `fileflow/mover.py`뿐
- 1차 프리셋: `general`(기본), `developer`, `office`
- 설정 타입: `text` · `folders` · `choice` · `bool`
- 상태 관리는 Flutter 기본 `ChangeNotifier`만. 상태 관리 라이브러리 금지
- 디자인: 크림색 배경, 포인트 색은 네이비 `#14233A` · 하늘색 `#5B8FD6`, 라이트·다크
- 테스트 이름은 기존 FileFlow처럼 한국어 문장 (`test_승인_전에는_실행하지_않는다`)
- 모든 커밋 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`

## Review Focus

1. **LLM이 잘못된 인자나 없는 도구 이름을 보낸다** → 호스트는 죽지 않고 `tool_result(ok=false)`로 LLM에 알려 턴을 이어간다 (Task 6)
2. **사용자 브라우저의 다른 웹페이지가 `localhost:8765`를 호출한다** → `X-Agent-Host` 헤더가 없거나 localhost 밖 Origin이면 거부. 승인 엔드포인트도 마찬가지 (Task 8)
3. **같은 승인을 두 번 보내거나, 같은 `plan_id`를 두 번 실행한다** → 두 번째는 무시/만료. 파일이 두 번 옮겨지지 않는다 (Task 6, Task 7)
4. **설정 폴더와 이름이 비슷한 형제 폴더** (`C:\data` 설정, `C:\data2` 요청), 대소문자만 다른 경로 → 형제는 거부, 대소문자 차이는 허용 (Task 7)
5. **SSE 이벤트 하나가 네트워크 조각 두 개로 나뉘어 도착한다** (한글 UTF-8 바이트 중간에서 잘림 포함) → Flutter 파서가 온전한 이벤트 하나로 복원 (Task 9)

---

## 파일 구조

```
host/
  requirements.txt  .env.example  conftest.py(→ tests/conftest.py)
  fileflow/                 [Task 1] 기존 코어 복사 (수정 금지)
  agent_host/
    __init__.py
    __main__.py             [Task 8] uvicorn 실행
    spec.py                 [Task 2] Agent·Setting·tool·ToolContext·ToolError·ToolSpec
    registry.py             [Task 3] 에이전트 폴더 로드
    presets.py              [Task 3] 프리셋 yaml 로드
    store.py                [Task 4] SQLite + 설정 병합/검증
    llm.py                  [Task 5] LLM 프로토콜, FakeLLM, OpenAILLM
    approvals.py            [Task 6] 승인 대기
    orchestrator.py         [Task 6] 대화 한 턴
    api.py                  [Task 8] FastAPI, SSE
  agents/fileflow/agent.py  [Task 7]
  presets/{general,developer,office}.yaml  [Task 3]
  tests/
app/                        [Task 9~11] Flutter
  lib/api/{sse.dart,host_client.dart,events.dart}
  lib/state/{timeline.dart,chat_controller.dart}
  lib/ui/{theme.dart,home_page.dart,chat_view.dart,composer.dart,settings_page.dart}
  lib/ui/cards/{tool_card.dart,approval_card.dart,settings_required_card.dart}
  test/{sse_test.dart,timeline_test.dart}
run_host.bat  run_app.bat   [Task 8, Task 10]
```

---

### Task 1: FileFlow 코어와 테스트 임포트

**Files:**
- Create: `host/fileflow/*.py` (원본 `C:\Users\user\Desktop\AI-Engineering-Lab\projects\2026-10-14-fileflow\fileflow\` 8개 파일 그대로)
- Create: `host/tests/test_{categories,finder,mover,planner,safety,scanner,undo}.py` (원본 그대로)
- Create: `host/tests/conftest.py`, `host/requirements.txt`, `host/.gitignore`

**Interfaces:**
- Produces: `fileflow.finder.scan_tree(root, on_progress=None, should_stop=None) -> (tuple[FoundFile], ScanStats)`, `fileflow.finder.search(files, query="", categories=(), modified_after=None, min_size_bytes=None)`, `fileflow.scanner.scan(root) -> ScanResult`, `fileflow.planner.build_plan(scan_result) -> MovePlan`, `fileflow.mover.apply_plan(plan, excluded=()) -> MoveReport`, `fileflow.mover.undo_batch(batch) -> UndoReport`, `fileflow.journal.record(root, moved) -> Batch | None`, `fileflow.journal.last_batch()`, `fileflow.journal.JOURNAL_ENV`, `fileflow.safety.validate_root(path)`, `fileflow.safety.is_inside(root, candidate)`, `fileflow.safety.taken_key(path)`

- [ ] **Step 1: 파일 복사.** 원본의 `fileflow/`와 위 7개 테스트 파일만 복사한다. `test_cli.py`, UI 테스트, `ui/`, `main.py`, `gui.py`, `vendor/`는 가져오지 않는다.
- [ ] **Step 2: `host/tests/conftest.py`** — 원본 conftest에서 Qt 부분(`QT_QPA_PLATFORM`, `창을_정리한다`)을 빼고 `기록_파일을_격리한다` 픽스처만 남긴다. 이후 모든 테스트가 진짜 `%LOCALAPPDATA%` 기록 파일을 건드리지 않게 하는 장치다.
- [ ] **Step 3: `host/requirements.txt`** — Tech Stack의 Python 패키지를 `==`로 고정. `host/.gitignore`: `.venv/`, `.env`, `__pycache__/`, `*.db`.
- [ ] **Step 4: venv 만들고 설치**

Run: `cd host && python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt`

- [ ] **Step 5: 테스트 실행**

Run: `cd host && .venv/Scripts/python -m pytest -q`
Expected: `156 passed` (categories 13, finder 26, mover 22, planner 21, safety 32, scanner 21, undo 21)

- [ ] **Step 6: Commit** — 메시지 `chore: FileFlow 코어와 테스트 임포트 (2026-10-14 작업, 수정 없음)`. 프로젝트 기간 전 작업임을 메시지로 구분한다.

---

### Task 2: 에이전트 규격 (`spec.py`)

**Files:**
- Create: `host/agent_host/__init__.py`, `host/agent_host/spec.py`
- Test: `host/tests/test_spec.py`

**Interfaces:**
- Produces:
  - `Setting(key: str, label: str, type: Literal["text","folders","choice","bool"], required: bool = False, default: Any = None, choices: tuple[str, ...] = ())` — frozen dataclass
  - `ToolContext(settings: dict, state: dict)` — dataclass. `state`는 에이전트별로 호스트가 살아 있는 동안 유지
  - `class ToolError(Exception)` — 도구가 사용자에게 보여줄 실패를 알릴 때
  - `ToolSpec(name: str, description: str, parameters: dict, func: Callable, requires_approval: bool, preview: Callable | None, args_model: type[BaseModel])`
  - `tool(func=None, *, requires_approval=False, preview=None)` — 데코레이터. `func.__tool_spec__ = ToolSpec(...)` 붙이고 함수 그대로 반환
  - `Agent(id: str, name: str, description: str, settings: list[Setting], tools: list[Callable])`, `Agent.tool_specs() -> list[ToolSpec]`
  - 도구 결과 형식(모든 도구 공통): `{"summary": str, "table": {"columns": [str], "rows": [[str]]} | None}`

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_타입_힌트와_docstring으로_스키마를_만든다():
    @tool
    def find(ctx: ToolContext, query: str, limit: int = 20) -> dict:
        """파일을 찾는다."""
    s = find.__tool_spec__
    assert s.name == "find" and s.description == "파일을 찾는다."
    assert s.parameters["type"] == "object"
    assert set(s.parameters["properties"]) == {"query", "limit"}   # ctx 제외
    assert s.parameters["required"] == ["query"]
    assert s.requires_approval is False

def test_Literal은_enum이_된다():
    @tool
    def f(ctx: ToolContext, kind: Literal["Images", "Audio"]) -> dict:
        """."""
    assert f.__tool_spec__.parameters["properties"]["kind"]["enum"] == ["Images", "Audio"]

def test_승인_필요_도구는_표시가_붙는다():
    def pv(ctx, plan_id): return {"summary": "x", "table": None}
    @tool(requires_approval=True, preview=pv)
    def apply(ctx: ToolContext, plan_id: str) -> dict:
        """."""
    assert apply.__tool_spec__.requires_approval and apply.__tool_spec__.preview is pv

def test_args_model이_잘못된_인자를_거부한다():
    @tool
    def f(ctx: ToolContext, limit: int) -> dict:
        """."""
    with pytest.raises(ValidationError):
        f.__tool_spec__.args_model(limit="많이")

def test_데코레이터_없는_함수는_Agent_tool_specs에서_오류():
    def bare(ctx): ...
    with pytest.raises(TypeError):
        Agent(id="a", name="A", description="", settings=[], tools=[bare]).tool_specs()
```

- [ ] **Step 2: 실패 확인** — Run: `cd host && .venv/Scripts/python -m pytest tests/test_spec.py -q` → Expected: ImportError

- [ ] **Step 3: 구현** — `inspect.signature`로 첫 파라미터(`ctx`)를 빼고 `pydantic.create_model`로 `args_model`을 만든 뒤 `model_json_schema()`에서 최상위 `title`과 각 속성의 `title`을 지운다. 기본값 `[]`는 `Field(default_factory=list)`로 바꾼다.

- [ ] **Step 4: 통과 확인** — 같은 명령 → `5 passed`
- [ ] **Step 5: Commit** — `feat(host): 에이전트 규격 — 함수에서 도구 스키마 생성`

---

### Task 3: 에이전트 등록과 프리셋

**Files:**
- Create: `host/agent_host/registry.py`, `host/agent_host/presets.py`, `host/presets/general.yaml`, `host/presets/developer.yaml`, `host/presets/office.yaml`
- Test: `host/tests/test_registry.py`, `host/tests/test_presets.py`

**Interfaces:**
- Consumes: Task 2 `Agent`, `ToolSpec`
- Produces:
  - `Registry(agents: dict[str, Agent], failures: dict[str, str])`, `Registry.find_tool(full_name: str) -> tuple[Agent, ToolSpec] | None` (`"fileflow__find_files"` 형식 해석)
  - `load_agents(agents_dir: Path) -> Registry`
  - `Preset(id: str, name: str, system_prompt: str, agents: list[str], settings: dict[str, dict])`
  - `load_presets(presets_dir: Path, known_agents: Collection[str]) -> dict[str, Preset]` — 모르는 에이전트 id는 목록에서 뺀다
  - `DEFAULT_PRESET = "general"`

- [ ] **Step 1: 실패하는 테스트 작성** (`tmp_path`에 가짜 에이전트 폴더를 써서)

```python
def test_폴더의_agent_py를_등록한다(tmp_path):   # agents/echo/agent.py 에 AGENT 정의
    reg = load_agents(tmp_path)
    assert list(reg.agents) == ["echo"] and reg.failures == {}

def test_import_오류인_에이전트만_빠진다(tmp_path):   # good/ 정상, broken/ 은 raise RuntimeError("boom")
    reg = load_agents(tmp_path)
    assert list(reg.agents) == ["good"]
    assert "boom" in reg.failures["broken"]

def test_AGENT_없음과_id_불일치는_실패로_기록(tmp_path):   # noagent/, wrongid/(id="other")
    reg = load_agents(tmp_path)
    assert set(reg.failures) == {"noagent", "wrongid"}

def test_전체_도구_이름을_해석한다(tmp_path):
    reg = load_agents(tmp_path)
    agent, spec = reg.find_tool("echo__say")
    assert agent.id == "echo" and spec.name == "say"
    assert reg.find_tool("echo__nope") is None and reg.find_tool("garbage") is None

def test_프리셋을_읽고_모르는_에이전트는_뺀다(tmp_path):   # agents: [fileflow, ghost]
    presets = load_presets(tmp_path, known_agents={"fileflow"})
    assert presets["developer"].agents == ["fileflow"]

def test_실제_프리셋_3개가_있다():
    presets = load_presets(HOST / "presets", known_agents={"fileflow"})
    assert set(presets) == {"general", "developer", "office"}
    assert all(p.agents == ["fileflow"] for p in presets.values())
```

- [ ] **Step 2: 실패 확인** — `pytest tests/test_registry.py tests/test_presets.py -q` → ImportError
- [ ] **Step 3: 구현** — `importlib.util.spec_from_file_location(f"agents_{folder}", path)`로 import한다. import부터 검증까지 전부 `try`로 감싸 `failures[folder] = f"{type(e).__name__}: {e}"`로 남긴다. 검증: `AGENT`가 `Agent`인지, `id == 폴더 이름`인지, `tool_specs()`가 성공하는지. `__`로 시작하는 폴더는 건너뛴다. 프리셋 3개의 `system_prompt`는 각 직군 말투로 2~3줄 작성(공통: "불필요한 수식어를 쓰지 않는다. 파일을 바꾸는 작업은 반드시 도구로 계획을 먼저 보여준다.").
- [ ] **Step 4: 통과 확인** — 같은 명령 → `6 passed`
- [ ] **Step 5: Commit** — `feat(host): 에이전트 폴더 자동 등록과 직군 프리셋`

---

### Task 4: 저장소와 설정 (`store.py`)

**Files:**
- Create: `host/agent_host/store.py`
- Test: `host/tests/test_store.py`

**Interfaces:**
- Consumes: Task 2 `Setting`, Task 3 `Preset`
- Produces:
  - `Store(db_path: Path)` — 생성 시 테이블 만들기. `conversations(id TEXT PK, title, preset_id, created_at)`, `messages(id INTEGER PK, conversation_id, body_json, created_at)`, `settings(agent_id TEXT PK, values_json)`
  - `Store.create_conversation(preset_id: str) -> dict` (`{"id","title","preset_id","created_at"}`, id는 uuid4 hex)
  - `Store.list_conversations() -> list[dict]` (최신순) · `Store.get_conversation(id) -> dict | None`
  - `Store.set_preset(conversation_id, preset_id)` · `Store.set_title_if_empty(conversation_id, title)`
  - `Store.add_message(conversation_id, body: dict)` — body는 OpenAI chat 메시지 형식 그대로 · `Store.messages(conversation_id) -> list[dict]`
  - `Store.saved_settings(agent_id) -> dict` · `Store.save_settings(agent_id, values: dict)`
  - `effective_settings(agent: Agent, preset: Preset, saved: dict) -> dict` — 우선순위 `Setting.default` < `preset.settings[agent.id]` < `saved`
  - `missing_required(agent: Agent, values: dict) -> list[str]` — required인데 `None`·`""`·`[]`인 key
  - `validate_settings(agent: Agent, values: dict) -> dict` — 실패 시 `ValueError(사람이 읽을 메시지)`

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_대화와_메시지를_저장하고_다시_읽는다(tmp_path): ...  # 새 Store 인스턴스로 다시 열어도 남아 있음
def test_대화_목록은_최신순(tmp_path): ...
def test_설정_우선순위는_기본값_프리셋_저장값_순(): 
    assert effective_settings(agent, preset_with({"roots": ["P"]}), {"roots": ["S"]})["roots"] == ["S"]
    assert effective_settings(agent, preset_with({"roots": ["P"]}), {})["roots"] == ["P"]
def test_빈_필수값을_찾는다():
    assert missing_required(agent_roots_required, {"roots": []}) == ["roots"]
def test_모르는_키와_없는_폴더는_거부(tmp_path):
    with pytest.raises(ValueError, match="모르는 설정"): validate_settings(agent, {"nope": 1})
    with pytest.raises(ValueError, match="폴더가 없다"): validate_settings(agent, {"roots": [str(tmp_path / "없음")]})
def test_choice는_선택지_밖_값을_거부(): ...
```

- [ ] **Step 2: 실패 확인** — `pytest tests/test_store.py -q` → ImportError
- [ ] **Step 3: 구현** — 표준 `sqlite3`, 연결은 호출마다 열고 닫는다(스레드 안전, 프로토타입 규모). `folders`는 `list[str]`이면서 각 경로가 `Path.is_dir()`이어야 한다.
- [ ] **Step 4: 통과 확인** → `6 passed`
- [ ] **Step 5: Commit** — `feat(host): SQLite 대화 저장과 에이전트 설정 병합·검증`

---

### Task 5: LLM 어댑터 (`llm.py`)

**Files:**
- Create: `host/agent_host/llm.py`, `host/.env.example`
- Test: `host/tests/test_llm.py`

**Interfaces:**
- Produces:
  - `ToolCall(id: str, name: str, arguments: str)` — `arguments`는 LLM이 준 **원문 JSON 문자열** (파싱은 오케스트레이터가 하고, 깨진 JSON도 거기서 처리)
  - `TurnEnd(text: str, tool_calls: list[ToolCall])`
  - `class LLM(Protocol): def stream(self, messages: list[dict], tools: list[dict]) -> AsyncIterator[str | TurnEnd]` — 글자 조각(`str`)들을 내고 마지막에 `TurnEnd` 하나
  - `class LLMError(Exception)` — `retryable: bool` 속성
  - `FakeLLM(script: list[TurnEnd])` — 호출될 때마다 다음 `TurnEnd`를 꺼내 `text`를 2글자씩 흘린 뒤 그 `TurnEnd`를 낸다. `FakeLLM.calls`에 받은 `(messages, tools)` 기록
  - `OpenAILLM(api_key: str | None, model: str | None)` — 키나 모델이 없으면 `stream`에서 `LLMError("host/.env에 OPENAI_API_KEY와 OPENAI_MODEL을 넣어 주세요", retryable=False)`

- [ ] **Step 1: 실패하는 테스트 작성**

```python
@pytest.mark.anyio
async def test_FakeLLM은_글자를_흘리고_TurnEnd로_끝난다():
    llm = FakeLLM([TurnEnd("안녕하세요", [])])
    out = [x async for x in llm.stream([], [])]
    assert "".join(o for o in out if isinstance(o, str)) == "안녕하세요"
    assert out[-1] == TurnEnd("안녕하세요", [])

@pytest.mark.anyio
async def test_키가_없으면_재시도_불가_오류():
    with pytest.raises(LLMError) as e:
        [x async for x in OpenAILLM(api_key=None, model="m").stream([], [])]
    assert e.value.retryable is False
```
`tests/conftest.py`에 `@pytest.fixture def anyio_backend(): return "asyncio"` 추가.

- [ ] **Step 2: 실패 확인** — `pytest tests/test_llm.py -q` → ImportError
- [ ] **Step 3: 구현** — 먼저 Context7로 **openai 3.35.1 Python SDK의 Chat Completions 스트리밍 + tool_calls 델타 누적 방식**을 확인한다(메이저 버전이 바뀌었으니 기억에 의존하지 않는다). `AsyncOpenAI`로 `stream=True` 호출. 도구 호출 델타는 `index`별로 `id`·`name`·`arguments` 문자열을 이어 붙인다. 인증 오류 → `retryable=False`, 레이트리밋·연결 오류 → `retryable=True`. `tools`가 빈 리스트면 `tools` 파라미터를 보내지 않는다. `.env.example`: `OPENAI_API_KEY=`, `OPENAI_MODEL=` (주석: "쓰는 키에서 사용 가능한 모델 이름. OpenAI 대시보드에서 확인").
- [ ] **Step 4: 통과 확인** → `2 passed`
- [ ] **Step 5: Commit** — `feat(host): LLM 어댑터 — OpenAI 스트리밍과 테스트용 가짜 LLM`

---

### Task 6: 승인과 오케스트레이터

**Files:**
- Create: `host/agent_host/approvals.py`, `host/agent_host/orchestrator.py`
- Test: `host/tests/test_orchestrator.py`, `host/tests/test_approvals.py`

**Interfaces:**
- Consumes: Task 2 `ToolContext`, `ToolError`, `ToolSpec` · Task 3 `Registry`, `Preset` · Task 4 `Store`, `effective_settings`, `missing_required` · Task 5 `LLM`, `TurnEnd`, `ToolCall`, `LLMError`
- Produces:
  - `ApprovalBroker()` · `.open(call_id: str) -> tuple[str, asyncio.Future[bool]]` · `.resolve(approval_id: str, approve: bool) -> bool` (모르는 id거나 이미 결정됐으면 `False`) · `.deny_all(approval_ids: Iterable[str])`
  - `Orchestrator(registry: Registry, presets: dict[str, Preset], store: Store, llm: LLM, approvals: ApprovalBroker, max_tool_calls: int = 8)`
  - `Orchestrator.run_turn(conversation_id: str, text: str, preset_id: str) -> AsyncIterator[dict]` — 이벤트 dict는 `{"type": <SSE 타입>, ...}`. 필드는 스펙 7절 표 그대로
  - `Orchestrator.state_for(agent_id) -> dict` — 에이전트별 `ToolContext.state` (호스트 수명 동안 유지)

**턴 알고리즘** (스펙 8절): 대화의 `preset_id`가 요청과 다르면 `store.set_preset` → 메시지 저장 → 시스템 프롬프트 + 기존 메시지 + 프리셋 에이전트 도구로 `llm.stream` → `str`은 `text_delta` → `TurnEnd`의 assistant 메시지(tool_calls 포함) 저장 → 각 `ToolCall`마다:
1. `tool_call` 이벤트
2. 이름 해석 실패 / 프리셋에 없는 에이전트 / JSON 파싱 실패 / `args_model` 검증 실패 → `tool_result(ok=false, error=...)`
3. `missing_required` 있으면 `settings_required` + 결과 `"설정 필요: ..."`
4. `requires_approval`: `preview`를 `asyncio.to_thread`로 실행(`ToolError`면 승인 없이 실패 결과) → `approval_request` → future 대기 → 거절이면 `"사용자가 거절함"`
5. 실행은 `asyncio.to_thread(spec.func, ctx, **args)`. `ToolError` → 그 메시지, 다른 예외 → `"도구 오류: {type}: {msg}"`
6. `tool_result` 이벤트(필드: `call_id`, `ok`, `summary`, `table`, `error`, `denied` — 거절이면 `denied=true`) + `{"role":"tool","tool_call_id":id,"content":json}` 저장

tool_calls가 없으면 `done`. 도구 호출 누적 8번 초과 시 `error("도구 호출이 너무 많아 멈췄다", retryable=False)` 후 `done`. `LLMError` → `error(str, retryable)` 후 `done`. 첫 사용자 메시지 앞 30자를 대화 제목으로. 제너레이터가 닫히면(`finally`) 이 턴에서 연 승인을 `deny_all`.

- [ ] **Step 1: 실패하는 테스트 작성** — 가짜 에이전트 `demo`(도구 `echo`, 승인 필요 `danger`, 예외 던지는 `boom`, required 설정 `key`)를 테스트 안에서 만들고 `FakeLLM`으로 시나리오를 짠다.

```python
async def test_도구를_부르고_결과를_LLM에_돌려준다():
    # script: [TurnEnd("", [ToolCall("c1","demo__echo",'{"x":"a"}')]), TurnEnd("끝", [])]
    types = [e["type"] for e in events]
    assert types == ["tool_call", "tool_result", "text_delta", "done"]
    assert llm.calls[1][0][-1]["role"] == "tool"

async def test_승인_전에는_실행하지_않는다():
    # danger 호출 → approval_request까지 받고 멈춘 상태에서 실행 카운터 확인
    assert ran == [] ; broker.resolve(approval_id, True) ; 이후 ran == ["danger"]

async def test_거절하면_실행하지_않고_거절을_알린다(): ...      # ran == [], tool_result.denied is True
async def test_스트림이_닫히면_대기_승인은_자동_거절(): ...     # aclose() 후 ran == [], broker.resolve(id, True) is False
async def test_같은_승인을_두_번_보내도_한_번만_실행(): ...     # 두 번째 resolve False, ran 길이 1   [Review Focus 3]
async def test_없는_도구와_깨진_JSON과_잘못된_인자는_실패_결과로(): ...  # "demo__nope", '{x', '{"x":5}' 각각 ok=false, done까지 도달   [Review Focus 1]
async def test_도구_예외는_턴을_죽이지_않는다(): ...           # boom → ok=false, error에 예외 메시지, 마지막 done
async def test_필수_설정이_없으면_settings_required(): ...    # 실행 안 됨, 이벤트에 agent="demo", missing=["key"]
async def test_프리셋에_없는_에이전트_도구는_거부(): ...
async def test_도구_호출_9번째에서_멈춘다(): ...                # error 이벤트 1개, 실행 8번
async def test_LLM_오류는_error_이벤트로(): ...                # retryable 그대로 전달
async def test_대화가_저장되어_다음_턴에_이어진다(): ...
async def test_다른_프리셋으로_보내면_대화_프리셋이_바뀐다(): ...  # 두 번째 턴 시스템 프롬프트가 새 프리셋 것
```

- [ ] **Step 2: 실패 확인** — `pytest tests/test_orchestrator.py tests/test_approvals.py -q` → ImportError
- [ ] **Step 3: 구현** — 위 알고리즘대로.
- [ ] **Step 4: 통과 확인** → 전부 PASS
- [ ] **Step 5: 버그 주입으로 테스트 검증** — `orchestrator.py`에서 승인 대기(4단계)를 임시로 지우고 테스트를 돌린다. Expected: `test_승인_전에는_실행하지_않는다`와 `test_거절하면…`이 FAIL. 확인 후 되돌리고 다시 전부 PASS. 결과를 커밋 메시지 본문에 한 줄로 남긴다.
- [ ] **Step 6: Commit** — `feat(host): 오케스트레이터 — 도구 호출, 승인 대기, 오류 격리`

---

### Task 7: 파일 정리기 에이전트

**Files:**
- Create: `host/agents/fileflow/agent.py`
- Test: `host/tests/test_fileflow_agent.py`

**Interfaces:**
- Consumes: Task 1 FileFlow 코어 · Task 2 `Agent`, `Setting`, `tool`, `ToolContext`, `ToolError`
- Produces: `AGENT` (id `fileflow`, name `파일 정리기`, 설정 `Setting("roots", "다룰 폴더", type="folders", required=True)`), 도구 4개:
  - `find_files(ctx, query: str, categories: list[Literal["Images","Documents","Videos","Audio","Archives","Others"]] = [], modified_after: date | None = None, min_size_mb: float | None = None, limit: int = 20)`
  - `plan_organize(ctx, folder: str)`
  - `apply_plan(ctx, plan_id: str, exclude: list[str] = [])` — `requires_approval=True`, `preview=preview_apply`
  - `undo_last(ctx)` — `requires_approval=True`, `preview=preview_undo`

**동작 결정:**
- `find_files`: 각 root를 처음 한 번 `scan_tree`해 `ctx.state["index"][root]`에 둔다. 표 열은 `이름`, `폴더`, `크기`, `수정일`, `경로`. 표와 요약은 `limit`개까지만(최대 100). 요약 예: `"'견적서' 3개 찾음"`. 결과가 많으면 `"1,203개 중 20개"`
- `plan_organize`: `folder`가 어느 root에도 `safety.is_inside`가 아니면 `ToolError("설정한 폴더 밖이다: …")`. `safety.validate_root`도 통과해야 한다. `scan` → `build_plan` → `ctx.state["plans"][plan_id] = plan` (plan_id는 uuid4 앞 8자). 요약: 카테고리별 이동 수, 이름 바뀜 수, 막힌 수. 표(최대 50행): `파일`, `이동 위치`, `상태`
- `preview_apply`: 계획이 없으면 `ToolError("계획이 만료됨, 다시 만들어 주세요")`. 있으면 `"{n}개 이동 · {r}개 이름 변경 · {e}개 제외"` + 표
- `apply_plan`: 계획을 `state`에서 **꺼내 지운 뒤** `mover.apply_plan(plan, excluded={taken_key(Path(p)) for p in exclude})` → `journal.record(report.root, report.moved)`. 요약: 옮김/건너뜀/실패 수, 표는 건너뜀·실패 이유
- `preview_undo` / `undo_last`: `journal.last_batch()`가 없으면 `ToolError("되돌릴 정리가 없다")`. 요약은 배치 시각과 파일 수

- [ ] **Step 1: 실패하는 테스트 작성** (`tmp_path`에 파일 몇 개를 만들고 `ToolContext(settings={"roots":[str(root)]}, state={})`)

```python
def test_이름_조각으로_찾는다(): ...            # "보고 2024" → 2024_분기보고서.pdf
def test_limit만큼만_돌려준다(): ...           # 파일 30개, limit=5 → rows 5, summary에 "30개 중 5개"
def test_계획_승인_실행_되돌리기_끝까지(): ...   # plan → preview → apply → 파일이 Documents/로 → undo → 원위치
def test_같은_계획은_두_번_실행되지_않는다(): ... # 두 번째 apply_plan → ToolError "만료"   [Review Focus 3]
def test_설정_폴더_밖은_거부한다(): ...          # roots=[C:\...\data], folder=...\data2 → ToolError   [Review Focus 4]
def test_대소문자만_다른_경로는_허용한다(): ...   # folder를 upper()로 → 계획 생성 성공   [Review Focus 4]
def test_제외한_파일은_옮기지_않는다(): ...
def test_되돌릴_게_없으면_ToolError(): ...
def test_에이전트_코드에_삭제와_덮어쓰기_API가_없다(): ...  # test_mover.py의 금지 목록을 agents/fileflow/에도 적용
def test_레지스트리가_실제_fileflow_에이전트를_등록한다():
    reg = load_agents(HOST / "agents")
    assert "fileflow" in reg.agents and reg.failures == {}
```

- [ ] **Step 2: 실패 확인** — `pytest tests/test_fileflow_agent.py -q` → ImportError
- [ ] **Step 3: 구현** — 위 결정대로. 코어 함수만 부르고 파일 시스템을 직접 바꾸지 않는다.
- [ ] **Step 4: 통과 확인** → 전부 PASS, 그리고 `pytest -q` 전체 PASS (코어 156개 포함)
- [ ] **Step 5: Commit** — `feat(agents): 파일 정리기 — 찾기, 정리 계획, 승인 후 실행, 되돌리기`

---

### Task 8: 호스트 API와 실행 스크립트

**Files:**
- Create: `host/agent_host/api.py`, `host/agent_host/__main__.py`, `run_host.bat`
- Test: `host/tests/test_api.py`

**Interfaces:**
- Consumes: Task 3~7 전부
- Produces:
  - `create_app(host_dir: Path, llm: LLM, db_path: Path) -> FastAPI` — 엔드포인트는 스펙 7절 표 그대로
  - SSE 프레임: `event: <type>\ndata: <json, ensure_ascii=False>\n\n`, `media_type="text/event-stream"`
  - `GET /agents?preset_id=` (생략 시 `general`) 응답 항목: `{"id","name","description","settings":[{key,label,type,required,default,choices}],"values":{...},"missing":[...]}` + 최상위 `"failures": {id: reason}`
  - `python -m agent_host` → `.env` 로드(python-dotenv) → `OpenAILLM(os.getenv("OPENAI_API_KEY"), os.getenv("OPENAI_MODEL"))`, DB는 `%LOCALAPPDATA%\AgentHost\host.db` → uvicorn `127.0.0.1:8765`

**보안 결정** (Review Focus 2): `/health` 외 모든 요청은 헤더 `X-Agent-Host: 1`이 있어야 한다(없으면 403). CORS는 `allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"`, `allow_headers=["X-Agent-Host", "Content-Type"]`. 다른 사이트의 페이지는 이 헤더를 붙인 요청을 보낼 수 없다(사전 요청에서 막힘).

- [ ] **Step 1: 실패하는 테스트 작성** (FastAPI `TestClient`, `FakeLLM`, `tmp_path` DB)

```python
def test_헤더_없는_요청은_403(): assert client.get("/agents").status_code == 403   # [Review Focus 2]
def test_다른_사이트_Origin은_CORS_허용_안됨():
    r = client.options("/agents", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "X-Agent-Host"})
    assert "access-control-allow-origin" not in r.headers
def test_health는_헤더_없이_된다(): ...
def test_agents는_fileflow와_필수_설정_누락을_보여준다(): ...   # missing == ["roots"]
def test_설정_저장과_검증(): ...                                # 없는 폴더 → 422, 정상 → 200 후 missing == []
def test_메시지_SSE_이벤트_순서(): ...                          # FakeLLM 글자만 → text_delta…, done
def test_승인_흐름_SSE(): ...      # 스트림을 스레드에서 읽다 approval_request를 받으면 POST /approvals/{id}, 이어서 tool_result·done
def test_모르는_승인_id는_404(): ...
def test_대화_목록과_메시지_조회(): ...
```

- [ ] **Step 2: 실패 확인** — `pytest tests/test_api.py -q` → ImportError
- [ ] **Step 3: 구현** — `StreamingResponse(async_gen)`. `run_turn` 이벤트를 프레임으로 바꾸기만 한다. `run_host.bat`: `cd /d %~dp0host && .venv\Scripts\python -m agent_host`.
- [ ] **Step 4: 통과 확인** → 전부 PASS, 전체 `pytest -q` PASS
- [ ] **Step 5: 실제 실행 확인** — `run_host.bat` 실행 후 `curl -s http://127.0.0.1:8765/health` → `{"ok":true}`, `curl -s -H "X-Agent-Host: 1" http://127.0.0.1:8765/agents`에 `fileflow`
- [ ] **Step 6: Commit** — `feat(host): FastAPI SSE API, localhost 보호 헤더, 실행 스크립트`

---

### Task 9: Flutter 프로젝트, 호스트 클라이언트, SSE → 화면 상태

**Files:**
- Create: `app/` (`flutter create --platforms=windows,web --org com.aiconnect app`), `app/lib/api/events.dart`, `app/lib/api/sse.dart`, `app/lib/api/host_client.dart`, `app/lib/state/timeline.dart`
- Test: `app/test/sse_test.dart`, `app/test/timeline_test.dart`

**Interfaces:**
- Consumes: Task 8 API와 SSE 이벤트
- Produces:
  - `sealed class HostEvent` — `TextDelta(text)`, `ToolCallEvent(callId, agent, tool, args)`, `ApprovalRequest(approvalId, callId, summary, table)`, `SettingsRequired(agent, missing)`, `ToolResultEvent(callId, ok, summary, table?, error?, denied)`, `ErrorEvent(message, retryable)`, `Done()`. `HostEvent.fromSse(String type, Map json)`
  - `TableData(columns: List<String>, rows: List<List<String>>)`
  - `Stream<(String type, String data)> parseSse(Stream<List<int>> bytes)` — UTF-8 디코딩은 **스트림 변환기**로(바이트 경계에서 한글이 깨지지 않게), 빈 줄에서 이벤트 확정
  - `HostClient(baseUrl = "http://127.0.0.1:8765")` — `health()`, `agents()`, `saveSettings(id, values)`, `presets()`, `conversations()`, `conversation(id)`, `createConversation(presetId)`, `send(conversationId, text, presetId) -> Stream<HostEvent>`, `approve(approvalId, bool)`. 모든 요청에 `X-Agent-Host: 1`
  - `Timeline` (순수 Dart, Flutter 의존 없음) — `List<TimelineItem> items`, `void apply(HostEvent e)`, `bool get waitingApproval`. `TimelineItem`: `UserMessage(text)`, `AssistantMessage(text)`(델타 누적), `ToolCard(callId, agent, tool, args, status: running|ok|failed|denied, summary, table)`, `ApprovalCard(approvalId, callId, summary, table, decided: bool?)`, `SettingsCard(agent, missing)`, `ErrorItem(message, retryable)`
  - `Timeline.fromHistory(List<Map> messages)` — `GET /conversations/{id}`의 OpenAI 형식 메시지를 같은 아이템으로 복원

- [ ] **Step 1: 프로젝트 생성과 의존성** — `cd app && flutter pub add http:1.6.0 flutter_markdown_plus:1.0.12 file_selector:1.1.0`
- [ ] **Step 2: 실패하는 테스트 작성**

```dart
test('이벤트 하나가 두 조각으로 나뉘어 와도 하나로 복원한다', () async {   // [Review Focus 5]
  final frame = utf8.encode('event: text_delta\ndata: {"text":"안녕"}\n\n');
  final cut = frame.length - 5;               // 한글 바이트 중간에서 자른다
  final events = await parseSse(Stream.fromIterable([frame.sublist(0, cut), frame.sublist(cut)])).toList();
  expect(events, [('text_delta', '{"text":"안녕"}')]);
});
test('여러 이벤트가 한 조각에 붙어 와도 나눈다', ...);
test('텍스트 델타는 같은 말풍선에 이어 붙는다', ...);           // items.length == 1, text == "안녕하세요"
test('tool_result가 같은 callId의 카드를 갱신한다', ...);      // status ok, summary 반영
test('승인 대기 중에는 waitingApproval이 true', ...);         // ApprovalRequest 후 true, ToolResult 후 false
test('거절 결과는 denied로 표시', ...);                       // denied: true → status denied
test('기록에서 복원한 타임라인은 도구 카드를 포함한다', ...);
```

- [ ] **Step 3: 실패 확인** — `cd app && flutter test` → 컴파일 오류
- [ ] **Step 4: 구현**
- [ ] **Step 5: 통과 확인** — `flutter test` → All tests passed
- [ ] **Step 6: Commit** — `feat(app): Flutter 프로젝트, 호스트 클라이언트, SSE 파서와 타임라인`

---

### Task 10: 채팅 화면 (Claude 스타일)

**Files:**
- Create: `app/lib/main.dart`(교체), `app/lib/state/chat_controller.dart`, `app/lib/ui/theme.dart`, `app/lib/ui/home_page.dart`, `app/lib/ui/chat_view.dart`, `app/lib/ui/composer.dart`, `app/lib/ui/cards/tool_card.dart`, `app/lib/ui/cards/approval_card.dart`, `app/lib/ui/cards/settings_required_card.dart`, `run_app.bat`

**Interfaces:**
- Consumes: Task 9 `HostClient`, `Timeline`, `HostEvent`
- Produces: `ChatController extends ChangeNotifier` — `connected`, `conversations`, `presets`, `currentPresetId`, `timeline`, `busy`; `checkHost()`, `newConversation()`, `open(id)`, `send(text)`, `approve(approvalId, bool)`, `setPreset(id)`, `retryLast()`. Task 11이 `openSettings` 콜백으로 설정 화면을 연다.

**화면 결정** (스펙 9절): 왼쪽 사이드바 260px(새 대화 버튼, 대화 목록, 하단 설정). 본문 최대 너비 760px 가운데 정렬. 사용자 메시지는 오른쪽 둥근 말풍선, 어시스턴트는 배경 없는 마크다운. 도구 카드는 접힌 한 줄 `🔧 파일 정리기 · find_files · 완료`, 클릭하면 펼쳐 입력 JSON과 결과 표. 승인 카드는 테두리 강조 + 요약 + 접힌 표 + [거절] [승인하고 실행]. 결정 후 버튼 자리에 "승인함/거절함". 승인 대기 중이거나 `busy`면 입력창 잠금. 오류 아이템에 `retryable`이면 [다시 보내기]. 상단 바에 프리셋 드롭다운. 호스트 연결 실패 시 상단 배너 "호스트에 연결할 수 없음 · 다시 시도"와 입력창 비활성. 테마: 라이트 배경 `#F7F5F0`, 카드 `#FFFFFF`, 글자 `#14233A`, 포인트 `#5B8FD6`; 다크 배경 `#1F1E1C`, 카드 `#2A2926`, 글자 `#ECEAE4`. 시스템 테마를 따른다.

- [ ] **Step 1: 구현** — 위 결정대로. Enter 전송, Shift+Enter 줄바꿈.
- [ ] **Step 2: 분석 통과** — `cd app && flutter analyze` → `No issues found!`, `flutter test` 여전히 통과
- [ ] **Step 3: 직접 확인 (FakeLLM 없이 호스트만 켜고)** — `run_host.bat` 후 `cd app && flutter run -d windows`. 확인: 호스트를 끈 상태에서 배너가 뜨고 다시 켜면 "다시 시도"로 연결됨. 새 대화 생성, 프리셋 드롭다운 3개. 스크린샷을 `docs/screenshots/`에 남긴다
- [ ] **Step 4: Commit** — `feat(app): Claude 스타일 채팅 화면, 도구·승인 카드, 연결 배너`

---

### Task 11: 설정 화면 (스키마로 자동 생성)

**Files:**
- Create: `app/lib/ui/settings_page.dart`
- Modify: `app/lib/ui/home_page.dart` (사이드바 설정 버튼, 설정 필요 카드의 "설정 열기"가 이 화면을 연다)

**Interfaces:**
- Consumes: `HostClient.agents()`, `HostClient.saveSettings(id, values)`

**화면 결정:** 에이전트마다 섹션 하나(이름, 설명, 필수 누락이면 경고 배지). 타입별 위젯: `text` → `TextField`, `bool` → `Switch`, `choice` → `DropdownButton`, `folders` → 폴더 목록 + [폴더 추가](`file_selector`의 `getDirectoryPath`) + 각 줄 [빼기]. 저장 실패(422)면 서버 메시지를 그대로 보여준다. `failures`가 있으면 맨 위에 "불러오지 못한 에이전트" 목록과 이유.

- [ ] **Step 1: 구현**
- [ ] **Step 2: `flutter analyze` 통과, `flutter test` 통과**
- [ ] **Step 3: 직접 확인** — 파일 정리기 "다룰 폴더"에 테스트 폴더 추가 → 저장 → 다시 열어도 남아 있음. 없는 폴더를 넣는 경로는 UI상 없으므로, 호스트 422 처리는 Task 8 테스트로 갈음
- [ ] **Step 4: Commit** — `feat(app): 에이전트 설정 화면 — 스키마로 폼 자동 생성`

---

### Task 12: 실제 LLM으로 끝까지 확인

**Files:**
- Create: `docs/devlog/<실행일>.md` 항목 추가, `README.md`(실행 방법)

- [ ] **Step 1: 준비** — `host/.env`에 키와 모델 입력. 테스트용 폴더 `C:\agent-test\다운로드`에 견적서 pdf·이미지·mp3 등 10여 개 생성 후 파일 정리기 설정에 등록
- [ ] **Step 2: 시나리오 ①** "다운로드 폴더에서 견적서 찾아줘" → `find_files` 카드 → 답변에 파일 목록
- [ ] **Step 3: 시나리오 ②** "다운로드 폴더 정리해줘" → `plan_organize` → 승인 카드 → **거절** → 파일 그대로인지 탐색기로 확인 → 다시 요청 → 승인 → 하위 폴더로 이동 확인
- [ ] **Step 4: 시나리오 ③** "방금 거 되돌려줘" → 승인 → 원위치 확인
- [ ] **Step 5: 기록** — 각 시나리오 결과(성공/실패, 걸린 시간, 이상한 점)와 스크린샷을 devlog에 남기고, `README.md`에 `run_host.bat` → `run_app.bat` 실행 순서와 `.env` 설정을 적는다
- [ ] **Step 6: Commit & push** — `docs: 프로토타입 실행 방법과 실제 LLM 시나리오 결과`
