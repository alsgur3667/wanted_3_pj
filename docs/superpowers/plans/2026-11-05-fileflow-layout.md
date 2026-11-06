# 파일 정리기 고도화 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 다운로드 같은 폴더의 맨 위 항목을 매니저가 폴더 밖 보낼 곳으로 제안하고, 전후 구조와 질문이 든 승인 카드에서 고친 뒤, 프로그램 · 프로젝트가 깨지지 않는 이동만 실행한다.

**Architecture:** 코드가 살펴보기(맨 위 항목 · 덩어리 판정 · 보낼 곳 후보)를 만들고, 매니저(LLM)가 제안을 도구로 넘기면 코드가 규칙을 검사해 계획을 만든다. 계획은 `ctx.state`에 두고, 승인 카드에는 `view`(전후 나무 · 질문) 한 칸을 더 실어 보낸다. 카드의 보기 답은 앱이 `/tools/fileflow/answer_layout`을 바로 불러 LLM 없이 계획을 고치고, 실행은 기존 `mover` · `journal`을 거친다.

**Tech Stack:** Python 3.12 · FastAPI · pydantic · pytest (host), Flutter · Dart (app)

**Spec:** `docs/superpowers/specs/2026-11-05-fileflow-layout-design.md`

## Global Constraints

- 정리 대상은 고른 폴더의 맨 위 한 층이다. 하위 폴더 안쪽 항목을 따로 옮기지 않는다.
- 파일 · 폴더 이름을 바꾸지 않는다. 같은 이름이 있을 때 `이름 (1).확장자` 번호 붙이기(`safety.resolve_collision`)만 쓴다.
- 지우지 않는다. 덮어쓰지 않는다. 이동은 `Path.rename` 하나로만 한다(같은 드라이브).
- 보낼 곳은 고른 폴더와 같은 드라이브만 허용한다.
- 시스템 폴더(`safety.protected_roots()`)로 보내지 않는다.
- 코드 프로젝트는 ASCII가 아닌 글자가 든 부모 경로 아래로 보내지 않는다. 프로젝트 자신의 이름은 검사하지 않는다.
- 가상환경(`pyvenv.cfg`)이 든 프로젝트는 옮기지 않고 질문으로 돌린다.
- 승인하지 않은 이동은 없다. 실행 도구는 `requires_approval=True`이고, 남은 질문이 있으면 거부한다.
- 문서 · 주석 · 사용자에게 보이는 문구는 한국어 문어체, 겹화살괄호(«») 금지.
- 기존 도구(`plan_organize` · `apply_plan` · `undo_last` · 색인 · 검색)와 그 테스트는 그대로 동작해야 한다.
- `host/agent_host/orchestrator.py`는 `_call`과 승인 요청 `yield` 두 곳만 고친다(준호 님 `feat/embed-similar`가 `_fail` · `_result` 근처를 고친다).

## Review Focus

1. 살펴본 뒤 실행 전에 사용자가 항목을 지우거나 옮김 → 그 항목만 실패로 남기고 나머지는 옮긴다(Task 4 테스트 `test_apply_items_missing_source_continues`).
2. 매니저가 없는 번호, 같은 항목을 두 번, 이동과 질문에 동시에 넣음 → 그 항목만 거절하고 이유를 돌려준다(Task 3 테스트 `test_propose_rejects_bad_items`).
3. 매니저가 후보에 없는 경로나 상대 경로 · 이름표("문서")만 보냄 → 이름표와 후보 아래 상대 경로는 풀고, 그 밖은 거절한다(Task 3 `test_target_resolution`).
4. 항목이 수백 개인 다운로드 폴더 → 맨 위 200개만 다루고 나머지는 그대로 둔다고 요약에 밝힌다(Task 2 `test_survey_caps_items`).
5. 카드 답 보내기가 실패(호스트 오류 · 계획 만료) → 앞의 구조를 유지하고 오류 문구를 보이며, 승인 버튼은 남은 질문 수에 따라서만 잠긴다(Task 7 `answer failure keeps previous view`).

---

## 파일 구조

| 파일 | 책임 |
|---|---|
| `host/fileflow/destinations.py` (새) | Windows 기본 폴더 읽기, 보낼 곳 후보 모으기 |
| `host/fileflow/survey.py` (새) | 맨 위 항목 읽기, 덩어리 판정 |
| `host/fileflow/layout.py` (새) | 제안 검사, 계획, 카드 답, 카드용 `view`, mover용 항목 만들기 |
| `host/fileflow/mover.py` | 목적지 허용 범위를 고른 폴더 하나에서 여러 곳으로 넓힌 `apply_items` |
| `host/agents/fileflow/agent.py` | 도구 넷과 설정 하나 추가 |
| `host/prompts/nodes/files/prompt.md` | 새 도구로 정리하는 법 |
| `host/agent_host/orchestrator.py` · `api.py` | `view` 전달 |
| `app/lib/api/events.dart` · `state/timeline.dart` · `state/chat_controller.dart` | `view` 받기, 답 보내기, 고칠 말 보내기 |
| `app/lib/ui/cards/layout_view.dart` (새) · `approval_card.dart` | 전후 나무 · 질문 · 잠금 버튼 |

---

### Task 1: 보낼 곳 후보

**Files:**
- Create: `host/fileflow/destinations.py`
- Test: `host/tests/test_destinations.py`

**Interfaces:**
- Produces:
  - `KNOWN_LABELS: tuple[str, ...] = ("바탕화면", "문서", "사진", "동영상", "음악")`
  - `known_folders() -> dict[str, Path]` — 이름표 → 실제 경로. Windows는 `ctypes`로 `SHGetKnownFolderPath`(Desktop · Documents · Pictures · Videos · Music)를 읽고, 그 밖이거나 실패하면 `Path.home()/"Desktop"` 등. 환경 변수 `FILEFLOW_KNOWN_FOLDERS`(JSON `{"바탕화면": "경로", ...}`)가 있으면 그것을 쓴다(테스트용).
  - `@dataclass(frozen=True) class Destination: label: str; path: Path; children: tuple[str, ...]` — `children`은 `path` 기준 상대 경로(`"과제"`, `"과제/1학기"`), 두 층까지, 숨김 · 점 폴더 제외, 최대 `MAX_CHILDREN = 40`개.
  - `gather(root: Path, known: dict[str, Path], extra: list[Path]) -> tuple[Destination, ...]` — 기본 폴더 다음 추가 폴더 순서. 없는 경로, `root` 자신 · 안쪽 · 바깥 조상(`root`가 그 안에 있는 폴더는 children에서 `root`와 그 조상만 뺀다), 다른 드라이브(`Path.drive` 대소문자 무시 비교), `protected_roots()` 안쪽은 뺀다. 추가 폴더의 `label`은 그 경로 문자열.

- [ ] **Step 1: 실패하는 테스트 작성** (`tmp_path`로 가짜 기본 폴더를 만들고 `known`을 직접 넘긴다)
  - `test_gather_excludes_root_and_other_drive`: 다운로드가 `known["문서"]` 안에 있을 때 문서는 남고 children에 다운로드 경로가 없다. `extra=[Path("Z:/x")]`(다른 드라이브)는 결과에 없다.
  - `test_gather_children_two_levels`: `문서/과제/1학기/깊음`이 있으면 children은 `("과제", "과제/1학기")`, `.git` · 숨김 폴더는 없다.
  - `test_known_folders_env_override`: `FILEFLOW_KNOWN_FOLDERS`를 넣으면 그 값이 나온다.
- [ ] **Step 2:** `cd host && python -m pytest tests/test_destinations.py -q` → FAIL(모듈 없음)
- [ ] **Step 3:** 위 Interfaces대로 구현한다. 읽기만 한다.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `feat(fileflow): 보낼 곳 후보 — 기본 폴더 · 추가 폴더 · 두 층 하위 폴더`

### Task 2: 살펴보기와 덩어리 판정

**Files:**
- Create: `host/fileflow/survey.py`
- Test: `host/tests/test_survey.py`

**Interfaces:**
- Consumes: `scanner._skip_reason(path) -> str | None`(숨김 · 시스템 · 점 · 바로가기 판정; 디렉터리 판정은 쓰지 않는다), `scanner.SkippedItem`
- Produces:
  - `CODE_MARKERS: tuple[str, ...] = (".git", "package.json", "pyproject.toml", "requirements.txt", ".vscode", "go.mod", "Cargo.toml", "pubspec.yaml")`, `CODE_GLOBS = ("*.sln", "*.csproj")`, `VENV_MARKER = "pyvenv.cfg"`, `MAX_ITEMS = 200`
  - `@dataclass(frozen=True) class Bundle: kind: Literal["code", "venv", "program"]; evidence: tuple[str, ...]` — evidence는 폴더 기준 상대 경로(`".git"`, `".venv/pyvenv.cfg"`, `"7z.exe"`, `"7z.dll"`)
  - `detect_bundle(folder: Path) -> Bundle | None` — 폴더와 그 아래 한 층(총 두 층)에서 표시 파일을 찾는다. 코드 표시가 있고 `pyvenv.cfg`도 있으면 `venv`, 코드 표시만 있으면 `code`, 폴더 맨 위에 `.exe`와 `.dll`이 함께 있으면 `program`. 점으로 시작하는 표시(`.git` · `.vscode`)는 점 파일 건너뛰기와 상관없이 찾는다.
  - `@dataclass(frozen=True) class Item: index: int; path: Path; is_dir: bool; size_bytes: int; modified_at: datetime; bundle: Bundle | None`
  - `@dataclass(frozen=True) class Survey: root: Path; items: tuple[Item, ...]; skipped: tuple[SkippedItem, ...]; left_over: int` — `index`는 1부터, 이름순(대소문자 무시). `left_over`는 `MAX_ITEMS`를 넘어 다루지 않은 수.
  - `survey(root: Path) -> Survey` — `safety.validate_root`를 거친 뒤 맨 위 항목만 읽는다. 폴더 크기는 0으로 둔다(디스크 전체를 훑지 않는다).

- [ ] **Step 1: 실패하는 테스트 작성**
  - `test_detect_code_project`: `my-app/.git/` → `Bundle("code", (".git",))`
  - `test_detect_venv_project`: `proj/pyproject.toml` + `proj/.venv/pyvenv.cfg` → kind `venv`
  - `test_detect_program_folder`: `7-Zip/7z.exe` + `7-Zip/7z.dll` → kind `program`; `exe`만 있으면 `None`
  - `test_survey_lists_files_and_folders`: 한글 이름 파일(`보고서_최종.pdf`), 평범한 폴더, 숨김 파일 → 숨김 파일은 `skipped`, 나머지는 `items`에 index 1부터
  - `test_survey_caps_items`: 파일 205개 → `len(items) == 200`, `left_over == 5`
  - `test_survey_reads_only`: 살펴보기 전후 `tmp_path` 아래 모든 경로 · 수정 시각이 같다
- [ ] **Step 2:** `python -m pytest tests/test_survey.py -q` → FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS
- [ ] **Step 5:** 커밋 `feat(fileflow): 맨 위 항목 살펴보기 · 코드 프로젝트 · 프로그램 폴더 판정`

### Task 3: 제안 검사와 계획

**Files:**
- Create: `host/fileflow/layout.py`
- Test: `host/tests/test_layout.py`

**Interfaces:**
- Consumes: Task 1 `Destination`, Task 2 `Survey` · `Item` · `Bundle`, `safety.protected_roots` · `exceeds_path_limit` · `resolve_collision` · `taken_key` · `is_inside`, `planner.MoveItem` · `STATUS_OK` · `STATUS_RENAMED`
- Produces:
  - `KEEP = "그대로 두기"`
  - `@dataclass class Question: id: int; item: int; text: str; options: list[str]; choice: int | None = None` — `options`는 보낼 곳 문자열(4.2의 풀이 규칙) 또는 `KEEP`. `id`는 1부터.
  - `@dataclass class LayoutPlan: plan_id: str; survey: Survey; destinations: tuple[Destination, ...]; moves: dict[int, Path]; questions: list[Question]; kept: dict[int, str]; extra_allowed: set[str]; retried: bool = False` — `moves`는 항목 번호 → 보낼 폴더(그 안에 항목 이름 그대로 들어간다). `kept`는 항목 번호 → 그대로 두는 이유. `extra_allowed`는 카드에서 고른 후보 밖 새 위치(`taken_key` 형식).
  - `resolve_target(text: str, destinations) -> Path | None` — `"문서"` 같은 이름표 → 그 경로, `"문서/과제"` → 이름표 경로 아래, 절대 경로 → 그대로. 풀 수 없으면 `None`.
  - `check(plan: LayoutPlan, item: Item, target: Path) -> str | None` — 규칙 위반 이유(한국어 한 문장) 또는 `None`. 순서: 대상이 후보 경로 안이거나 `extra_allowed` 안인지 → 같은 드라이브 → 시스템 폴더 아님 → 자기 자신 · 안쪽 아님 → `venv`는 항상 거절 → `code`는 `target`(부모 경로)에 ASCII가 아닌 글자가 있으면 거절 → `target / item.path.name` 길이 제한.
  - `propose(plan: LayoutPlan, moves: list[tuple[int, str]], questions: list[tuple[int, str, list[str]]]) -> list[str]` — 받아들인 것은 계획에 넣고, 거절 이유 목록을 돌려준다. 없는 번호, 같은 항목 두 번, 이동과 질문 동시, 풀 수 없는 경로는 거절. 질문의 보기 중 후보 밖 절대 경로는 허용한다(고르면 `extra_allowed`에 들어간다). `venv` 항목을 이동으로 넣으면 거절한다. 두 번째 호출(`retried=True`)에서도 거절된 항목은 `kept`에 이유와 함께 넣고, 이유 목록 앞에 `"다시 제안해도 어긴 항목은 그대로 둔다"`를 붙인다. 제안에 없는 항목은 `kept`에 `"제안 없음"`으로 둔다. 다시 제안할 때 이미 답한 질문(`choice`가 있는 것)은 유지한다.
  - `answer(plan: LayoutPlan, question_id: int, option: int) -> None` — 보기를 고르면 `KEEP`은 `kept`, 그 밖은 `moves`. 후보 밖 경로면 `extra_allowed`에 넣고 `check`를 다시 거친다. 위반이면 `ValueError(이유)`.
  - `open_questions(plan) -> int`
  - `move_items(plan: LayoutPlan) -> tuple[MoveItem, ...]` — `moves`를 `planner.MoveItem`으로. 목적지는 `resolve_collision(target / name, taken)`, `category`에는 보낼 폴더 문자열을 넣는다.
  - `view(plan: LayoutPlan) -> dict` — 카드용 JSON:

```json
{"plan_id": "ab12cd34", "root": "C:\\Users\\u\\Downloads",
 "before": [{"name": "my-app", "dir": true, "mark": "bundle", "note": "코드 프로젝트(.git)", "item": 7}],
 "after": [{"name": "문서", "path": "C:\\Users\\u\\Documents", "dir": true, "mark": null,
            "children": [{"name": "회의록", "dir": true, "mark": "new", "children": [{"name": "회의록_1103.hwp", "item": 2}]}]},
           {"name": "다운로드", "path": "C:\\Users\\u\\Downloads", "dir": true, "mark": "remain", "children": [{"name": "data.zip", "item": 4, "mark": "ask"}]}],
 "questions": [{"id": 1, "item": 4, "text": "…", "options": ["문서/압축", "그대로 두기"], "choice": null}],
 "open": 1, "summary": "5개 이동 · 폴더 2개 새로 만듦 · 덩어리 2개 · 확인할 것 1개"}
```

  `mark` 값은 `new`(아직 없는 폴더) · `bundle` · `ask`(답 안 한 질문 항목) · `keep`(그대로 두는 항목) · `remain`(고른 폴더 자신) · `null`. `note`는 덩어리 근거나 그대로 두는 이유.

- [ ] **Step 1: 실패하는 테스트 작성**(가짜 `Survey` · `Destination`을 `tmp_path`에 만든다)
  - `test_target_resolution`: `"문서"` · `"문서/과제"` · 절대 경로 · `"없는곳"` → 경로, 경로, 경로, `None`
  - `test_check_rules`: 다른 드라이브 · 시스템 폴더(`monkeypatch`로 `protected_roots`) · 자기 안쪽 · `venv` · 한글 부모 경로의 `code` 항목은 각각 이유 문자열, 한글 이름 `code` 항목을 ASCII 부모 아래로는 `None`, 평범한 폴더를 한글 부모 아래로는 `None`
  - `test_propose_rejects_bad_items`: 번호 99, 같은 번호 두 번, 이동 · 질문 동시 → 이유 3개, 나머지는 `moves`에 들어감
  - `test_second_rejection_keeps_item`: 같은 위반을 두 번 제안 → 그 항목이 `kept`에 있고 이유가 남는다
  - `test_answer_updates_and_new_location`: 후보 밖 `C:/dev`(테스트에서는 `tmp_path/"dev"`) 보기를 고르면 `moves`에 들어가고 `open_questions == 0`
  - `test_view_marks`: 위 계획의 `view`에서 새 폴더는 `new`, 덩어리는 `bundle`과 근거 `note`, 답 안 한 항목은 `ask`, `open` 수가 맞다
  - `test_move_items_collision`: 보낼 폴더에 같은 이름이 있으면 목적지가 `이름 (1).확장자`이고 상태 `STATUS_RENAMED`
- [ ] **Step 2:** `python -m pytest tests/test_layout.py -q` → FAIL
- [ ] **Step 3:** 구현. 디스크를 쓰지 않는다.
- [ ] **Step 4:** PASS
- [ ] **Step 5:** 커밋 `feat(fileflow): 정리 제안 검사 · 카드 답 · 전후 구조 view`

### Task 4: 고른 폴더 밖으로 옮기기

**Files:**
- Modify: `host/fileflow/mover.py` (`apply_plan` · `_apply_one`)
- Test: `host/tests/test_mover.py`

**Interfaces:**
- Produces: `apply_items(root: Path, items: Sequence[MoveItem], allowed: Sequence[Path]) -> MoveReport` — `_apply_one`의 안쪽 검사를 `any(is_inside(a, item.destination) for a in allowed)`로 바꾸고, `apply_plan`은 `apply_items(plan.root, plan.items, [plan.root])`를 부른다(동작 그대로). 폴더도 같은 `rename`으로 옮긴다. `undo_batch`의 순서 주석은 "원본은 모두 고른 폴더의 맨 위 항목이고 목적지는 그 밖"으로 고친다.

- [ ] **Step 1: 실패하는 테스트 작성**
  - `test_apply_items_moves_folder_outside_root`: `Downloads/my-app/.git`를 `Docs/dev/`로 → 폴더째 옮겨지고 `journal.record` 뒤 `undo_batch`로 원래 자리
  - `test_apply_items_refuses_outside_allowed`: 허용 목록 밖 목적지 → `RESULT_FAILED`, 디스크 그대로
  - `test_apply_items_missing_source_continues`: 항목 둘 중 하나를 실행 전에 지움 → 하나는 실패, 하나는 옮김
- [ ] **Step 2:** `python -m pytest tests/test_mover.py -q` → 새 테스트 FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** `python -m pytest tests/test_mover.py tests/test_planner.py tests/test_safety.py -q` → PASS(기존 테스트 포함)
- [ ] **Step 5:** 커밋 `feat(fileflow): 허용한 여러 위치로 옮기기(apply_items), 폴더째 이동`

### Task 5: 정리기 도구 · 설정 · 지시문

**Files:**
- Modify: `host/agents/fileflow/agent.py`, `host/prompts/nodes/files/prompt.md`
- Test: `host/tests/test_fileflow_agent.py`

**Interfaces:**
- Consumes: Task 1 `known_folders` · `gather`, Task 2 `survey`, Task 3 전부, Task 4 `apply_items`
- Produces(도구, 모두 `ctx.state["layouts"][plan_id]`에 `LayoutPlan`을 둔다):
  - 설정 `Setting("destinations", "보낼 수 있는 곳", type="folders")`
  - `survey_folder(ctx, folder: str) -> dict` — 고른 폴더는 `roots` 안이어야 한다. 후보가 없으면 `ToolError("같은 드라이브에 보낼 곳이 없어요. 설정의 보낼 수 있는 곳에 이 드라이브의 폴더를 추가해 주세요")`. 돌려주는 값: `summary`(계획 번호, 항목 수, `left_over`, 보낼 곳 후보와 children을 줄마다), `table`(`번호 · 이름 · 종류(파일/폴더) · 덩어리(근거) · 수정일`), `plan_id`
  - `class ProposedMove(BaseModel): item: int; to: str` / `class ProposedQuestion(BaseModel): item: int; text: str; options: list[str]`
  - `propose_layout(ctx, plan_id: str, moves: list[ProposedMove], questions: list[ProposedQuestion] = []) -> dict` — `layout.propose` 결과를 `summary`에(받아들인 수, 거절 이유 줄마다, 다시 제안할 수 있는지). 승인 없음.
  - `answer_layout(ctx, plan_id: str, question: int, option: int) -> dict` — `{"summary": view["summary"], "table": None, "view": view}`. 앱이 `/tools`로 바로 부른다. 지시문에서 매니저에게는 쓰지 말라고 한다.
  - `preview_layout(ctx, plan_id: str) -> dict` → `{"summary", "table": None, "view"}`
  - `@tool(requires_approval=True, preview=preview_layout) apply_layout(ctx, plan_id: str) -> dict` — 남은 질문이 있으면 `ToolError("확인할 것이 N개 남아 있어 정리하지 않는다")`. 실행 직전 `check`를 항목마다 다시 거치고, 어긴 항목은 빼고 결과 표에 이유를 남긴다. `apply_items(survey.root, move_items(plan), allowed=[후보 경로들] + extra_allowed)` → `journal.record` → 계획 삭제 · `index` 캐시 비우기. 결과 `summary`는 기존 `apply_plan`과 같은 꼴.
  - `AGENT.tools`에 넷을 더한다. 기존 도구는 그대로 둔다.
- 지시문(`prompt.md`)에 넣을 규칙: "폴더를 정리해 달라"면 `survey_folder` → `propose_layout` → `apply_layout` 순서. 보낼 곳은 살펴보기의 후보와 하위 폴더에서 고르고, 맞는 자리가 없을 때만 후보 아래 새 폴더. 덩어리는 폴더째로. 가상환경 프로젝트와 고르기 애매한 항목은 질문(보기 2~3개, 마지막은 "그대로 두기"). 거절 이유를 받으면 한 번만 고쳐 다시 제안. `answer_layout`은 부르지 않는다. 승인 카드가 거절되고 사용자 말이 오면 같은 `plan_id`로 다시 제안한다. 종류별로 이 폴더 안에서 나눠 달라고 할 때만 `plan_organize`.

- [ ] **Step 1: 실패하는 테스트 작성**(가짜 기본 폴더는 `FILEFLOW_KNOWN_FOLDERS`, 기록은 `FILEFLOW_JOURNAL`을 `tmp_path`로)
  - `test_layout_flow_end_to_end`: 다운로드 픽스처(한글 이름 파일 · `.git` 프로젝트 · `.venv` 프로젝트 · exe+dll 폴더 · 평범한 폴더 · 같은 이름 파일 · 숨김 파일) → `survey_folder` → `propose_layout`(venv는 질문) → `preview_layout`의 `view["open"] == 1` → `apply_layout`이 `ToolError` → `answer_layout`로 그대로 두기 → `apply_layout` 성공 → 파일들이 보낼 곳에 있고 venv 프로젝트는 다운로드에 남음 → `undo_last` 뒤 모두 원래 자리
  - `test_survey_no_destination_same_drive`: 후보를 모두 다른 드라이브로 → `ToolError` 문구 일치
  - `test_apply_layout_rechecks`: 제안 뒤 `extra_allowed`가 아닌 곳으로 `plan.moves`를 직접 바꿔도 실행이 그 항목을 옮기지 않는다
  - `test_agent_tools_registered`: `AGENT.tool_specs()` 이름에 넷이 있고 `apply_layout`만 `requires_approval`
  - `test_propose_schema_inlined`: `propose_layout`의 `parameters`에 `$ref` · `$defs`가 없다. pydantic은 중첩 모델을 `$defs`로 빼는데, 서버 모델(vLLM)이 참조를 따라가지 못할 수 있다. 그래서 `host/agent_host/spec.py`의 `_schema`에서 `$defs`를 제자리에 펼친다(다른 도구 스키마는 그대로 나와야 한다 — `tests/test_spec.py`가 있으면 함께 돌린다)
- [ ] **Step 2:** `python -m pytest tests/test_fileflow_agent.py -q` → FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** `python -m pytest tests -q` → 모두 PASS
- [ ] **Step 5:** 커밋 `feat(fileflow): 보낼 곳 제안 정리 도구 · 보낼 수 있는 곳 설정 · 지시문`

### Task 6: 승인 카드에 view 싣기

**Files:**
- Modify: `host/agent_host/orchestrator.py` (`_call` 끝, 승인 요청 `yield`), `host/agent_host/api.py` (`/tools/{agent_id}/{tool_name}` 반환)
- Test: `host/tests/test_orchestrator.py`, `host/tests/test_api.py`

**Interfaces:**
- Produces: 승인 요청 이벤트 `{"type": "approval_request", ..., "summary", "table", "view": dict | None}`. `/tools` 응답 `{"summary", "table", "view": out.get("view")}`. `_call`은 `out`에 `view`가 있을 때만 결과 dict에 `"view"`를 더한다. 대화 기록(`_save_result`)에는 `view`를 넣지 않는다(미리보기는 저장하지 않으므로 지금도 들어가지 않는다 — 테스트로 고정).

- [ ] **Step 1: 실패하는 테스트**
  - `test_approval_request_carries_view`: preview가 `view`를 돌려주는 가짜 도구 → 이벤트에 같은 `view`
  - `test_approval_request_view_none_by_default`: 기존 도구 → `"view": None`
  - `test_tools_endpoint_returns_view`(test_api): `answer_layout` 같은 가짜 도구 → 응답에 `view`
- [ ] **Step 2:** `python -m pytest tests/test_orchestrator.py tests/test_api.py -q` → FAIL
- [ ] **Step 3:** 구현(두 곳만)
- [ ] **Step 4:** `python -m pytest tests -q` → PASS
- [ ] **Step 5:** 커밋 `feat(host): 승인 요청 · 도구 바로 부르기에 view 한 칸`

### Task 7: 앱 — 전후 나무 · 질문 · 잠금 버튼

**Files:**
- Modify: `app/lib/api/events.dart` (`ApprovalRequest`에 `final Map<String, dynamic>? view`), `app/lib/state/timeline.dart` (`ApprovalCard`에 `Map<String, dynamic>? layout`, `bool answering = false`, `String? layoutError`), `app/lib/state/chat_controller.dart`, `app/lib/ui/cards/approval_card.dart`
- Create: `app/lib/ui/cards/layout_view.dart`
- Test: `app/test/layout_view_test.dart`, `app/test/approval_card_test.dart`, `app/test/chat_controller_test.dart`

**Interfaces:**
- Consumes: Task 6 이벤트의 `view`, Task 3의 `view` JSON, `HostClient.runTool`
- Produces:
  - `ChatController.answerLayout(ApprovalCard card, int question, int option) -> Future<void>` — `card.answering = true` → 승인과 같은 호스트(`conversationId == null ? client : _hostFor(conversationId!)`)의 `runTool('fileflow', 'answer_layout', {plan_id, question, option})` → 성공하면 `card.layout = out['view']`, 실패하면 `card.layoutError = '답을 반영하지 못했어요: …'`(앞 구조 유지) → `answering = false` → 화면 갱신
  - `ChatController.reviseLayout(ApprovalCard card, String text) -> Future<void>` — `approve(card.approvalId, false)` 뒤 `text`를 보통 메시지로 보낸다(지금 보내기 함수 그대로)
  - `LayoutView({required Map<String, dynamic> view, required bool pending, required bool answering, String? error, required void Function(int question, int option) onAnswer, required void Function(String text) onRevise})`
    - 넓으면(가로 600 이상) 전 · 후 나무 나란히, 좁으면 위아래
    - 나무 줄 표시: `new` 초록 굵게, `bundle` 자물쇠 아이콘과 `note`, `ask` 노란 바탕, `keep` 흐리게 + `note`, `remain` 흐리게
    - 질문: 번호 · 문장 · 보기 칩(고른 것은 채움). `pending`이 아니거나 `answering`이면 칩을 누를 수 없다
    - 입력칸 안내 문구: `그 밖에 고칠 부분을 말해 주세요`; 보내면 `onRevise`
  - `ApprovalCardView`: `card.layout != null`이면 요약 아래에 `LayoutView`를 그리고 표 펼치기는 숨긴다. 승인 버튼 문구는 `이대로 정리`, 남은 질문이 있으면 `이대로 정리 (질문 N개 남음)`이고 `open > 0 || answering`이면 비활성. `layout == null`이면 지금과 똑같다.

- [ ] **Step 1: 실패하는 위젯 · 상태 테스트**
  - `layout_view_test`: 위 JSON 예시로 그렸을 때 `문서` · `회의록_1103.hwp` · `코드 프로젝트(.git)` 문구가 보이고, 칩 `그대로 두기`를 누르면 `onAnswer(1, 1)`
  - `approval_card_test`: `open: 1`이면 `이대로 정리 (질문 1개 남음)` 버튼이 비활성, `open: 0`이면 활성. `layout == null` 카드는 기존 문구 `승인하고 실행`
  - `chat_controller_test`: `answer failure keeps previous view` — `runTool`이 예외를 던지면 `card.layout`이 바뀌지 않고 `layoutError`가 생기며 `answering == false`
- [ ] **Step 2:** `cd app && flutter test test/layout_view_test.dart test/approval_card_test.dart test/chat_controller_test.dart` → FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** `flutter test` → 모두 PASS, `flutter analyze` → 새 경고 없음
- [ ] **Step 5:** 커밋 `feat(app): 파일 정리 승인 카드 — 전후 구조 · 매니저 질문 · 질문 남으면 잠금`

### Task 8: 실제로 돌려 보기

- [ ] **Step 1:** `tmp` 아래가 아닌 시험용 폴더(예: `%TEMP%\fileflow-demo\Downloads`와 가짜 기본 폴더 `FILEFLOW_KNOWN_FOLDERS`)에 Task 5 픽스처와 같은 항목을 만든다. 진짜 다운로드 폴더는 쓰지 않는다.
- [ ] **Step 2:** 이 작업 폴더의 호스트와 앱 웹 빌드를 띄우고, 정리기 설정의 다룰 폴더를 시험용 폴더로 둔다.
- [ ] **Step 3:** 채팅에 "다운로드 정리해 줘" → 카드에 전후 나무와 질문이 나오는지, 칩을 누르면 정리 후 나무가 바뀌는지, 질문이 남으면 버튼이 잠기는지, 승인 뒤 파일 위치와 되돌리기를 화면 캡처와 디스크 확인으로 남긴다.
- [ ] **Step 4:** 모델이 제안을 잘못하는 경우(거절 이유를 받고 다시 제안)를 한 번 이상 기록해 PR 본문에 적는다.
