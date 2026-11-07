# 자동화 작업 방향 맡기기 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 앱에서 방향 한두 줄을 맡기면 총괄이 덩어리와 이슈로 나눠, 3단계 실행기로 덩어리를 차례로 돌리며 방향이 끝날 때까지 이어 간다.

**Architecture:** 새 «방향 기록»(`directions/<id>/`)이 유일한 진실의 원천이다. 호스트는 기록을 만들고 분리된 실행기 프로세스를 띄우기만 한다. 실행기(`python -m agent_host.jobs direction <id>`)는 기록을 읽어 다음 할 일(계획 · 승인 대기 · 이슈 만들기 · 덩어리 실행 · 다음 계획 · 보고)을 하고, 사람을 기다려야 하면 기록에 쓰고 끝난다. 덩어리 실행은 3단계 `run_night` 와 통합 브랜치를 그대로 쓰되, 이슈 출처와 브랜치 출발점을 인자로 받게 넓힌다.

**Tech Stack:** Python 3.12 · LangGraph · pytest · FastAPI(호스트) · Flutter(앱) · Claude CLI(작업자) · gh CLI

**Spec:** [docs/superpowers/specs/2026-11-08-automation-direction-design.md](../specs/2026-11-08-automation-direction-design.md)

## Global Constraints

- 총괄 기본 모델 `opus`, 읽기 도구만 쓴다. GitHub 이슈는 실행기 코드만 만든다.
- 한 덩어리 이슈 상한 **8**, 한 방향 덩어리 상한 **12**. 넘으면 다시 나누게 1회 요청, 그래도 넘으면 방향 전환.
- 이슈 다시 쓰기는 이슈당 **1회**. 다시 쓴 이슈(`retry_of`)도 포기 · 막힘이면 방향 전환.
- 방향 이슈 라벨 `ai:방향`. 실행기는 라벨이 아니라 방향 기록의 이슈 목록으로 고른다. 기존 `ai:승인` 경로는 바꾸지 않는다.
- «확인하고 실행»에서 승인 전에는 GitHub 에 이슈를 만들지 않는다.
- 남이 연 이슈는 중복이어도 가져다 쓰지 않고 라벨도 붙이지 않는다.
- 살아 있음 표시 **15초**, 화면의 «응답 없음» **60초**.
- 절전 방지 `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`, 화면 꺼짐은 막지 않는다.
- 사람을 기다릴 때 실행기는 끝나고 저장소 잠금 · 절전 방지를 푼다. 사용 한도 대기는 프로세스가 살아서 시간 제한 없이 기다린다.
- 실행기는 호스트 커밋의 고정 사본 `%LOCALAPPDATA%\AgentHost\runner\<커밋>` 에서 돈다. 방향 기록에 `runner_commit` 과 `format`(형식 버전, 시작값 **1**)을 쓴다.
- 참고 자료는 작업 폴더의 `.auto-ref/` 에 넣고 그 폴더의 `.git/info/exclude` 에 적는다. `.auto-ref/` 아래 변경이 커밋에 들어가면 안전 검사가 막는다.
- 덩어리 PR 은 모두 base `main`, 본문 머리에 «앞 PR #N 을 먼저, merge 방식으로 병합».
- `main` 직접 push 금지와 금지 규칙은 지금과 같다. 병합하지 않는다.
- 문서는 문어체, md 와 같은 이름의 html 을 함께 둔다. 측정 결과는 새 파일로 남긴다.

## Review Focus

1. **실행기가 이슈를 일부만 만들고 끊김** — 이어 가면 남은 이슈만 만들고 같은 제목 이슈를 두 번 만들지 않아야 한다. → Task 3 `test_publish_resumes_without_duplicates`
2. **사람이 승인 화면에서 이슈를 고친 뒤 실행기가 옛 계획으로 이슈를 만듦** — 승인 요청에 실린 이슈 목록이 기록에 들어간 것만 써야 한다. → Task 5 `test_approve_uses_edited_issues`
3. **같은 방향에 실행기가 둘 뜸**(앱에서 «이어 가기»를 두 번 누름) — 두 번째는 잠금을 못 잡고 기록을 건드리지 않고 끝나야 한다. → Task 6 `test_second_runner_exits_without_writing`
4. **총괄이 형식이 깨진 JSON 이나 빈 덩어리를 냄** — 한 번 다시 묻고, 그래도면 방향을 «계획 실패»로 멈춰 사람에게 보여야 한다(무한 재시도 금지). → Task 2 `test_plan_gives_up_after_one_retry`
5. **덩어리 하나가 합친 이슈 0개로 끝남** — PR 을 열지 않고, 다음 덩어리는 같은 출발점에서 시작하며, 이것이 두 번 연속이면 방향 전환이어야 한다. → Task 5 `test_empty_chunk_twice_switches`

---

### Task 1: 방향 기록

**Files:**
- Create: `host/agent_host/jobs/direction.py`
- Test: `host/tests/test_jobs_direction.py`

**Interfaces:**
- Produces:
  - `FORMAT = 1`
  - `class DirectionLocked(RuntimeError)`
  - `class Direction` — `create(home, repo_path: Path, slug: str, text: str, settings: dict, refs: list[Path], me: str) -> Direction`(정적), `load(home, id) -> Direction`(정적), 속성 `id`, `dir`, `data`(dict)
  - 메서드: `save()`(원자적), `event(kind: str, note: str = "", chunk: int | None = None)`(`events.jsonl` 에 한 줄, 잠금 안에서), `beat()`, `set_status(status: str, note: str = "")`, `notice(text: str)`, `wait_for(kind: Literal["approval","switch"], card: dict)`, `clear_wait()`, `lock() -> ContextManager`(방향 단위 `os.link` 잠금, 실패 시 `DirectionLocked`)
  - `settings` 키: `mode`(`"confirm"`|`"direct"`), `approve`(`"first"`|`"each"`), `pr_unit`(`"chunk"`|`"end"`|`"chief"`), `parallel`(1~3), `models`(역할→모델), `test_cmds`(Task 9)
  - `data` 키: `format`, `id`, `repo`, `slug`, `text`, `added`(사람이 붙인 말 목록), `settings`, `status`(`planning`·`waiting`·`running`·`limit`·`stopped`·`done`·`failed`), `wait`(카드 또는 None), `chunks`(목록: `{n, title, goal, done_when, issues: [...], run_id, result}`), `issues`(목록: `{key, chunk, title, body, after: [key], number, body_hash, retry_of, state}`), `notices`, `pr_unit_now`, `limit_reset_at`, `pid`, `beat_at`, `runner_commit`, `approved`(목록: `{chunk, at, by}`)
  - `direction_dir(home: Path, id: str) -> Path` = `home / "directions" / id`

- [ ] **Step 1: 실패하는 시험을 쓴다** — `test_create_writes_format_and_settings`(`data["format"] == 1`, `status == "planning"`, 참고 자료가 `dir/"refs"` 에 복사됨), `test_save_is_atomic`(쓰기 중 예외를 흉내 내도 원래 파일이 읽힘), `test_event_lines_survive_threads`(스레드 8개 × 50 이벤트 → 400줄), `test_lock_rejects_second_holder`(두 번째 `lock()` 은 `DirectionLocked`), `test_load_rejects_other_format`(`format: 2` 면 `ValueError("기록 형식이 다르다")`)
- [ ] **Step 2: 실행해 실패를 본다** — `cd host && .venv/Scripts/python -m pytest tests/test_jobs_direction.py -q` → `ModuleNotFoundError: agent_host.jobs.direction`
- [ ] **Step 3: 구현한다** — 원자 쓰기와 잠금은 `integration.save_state` · `run_lock` 과 같은 방식을 쓴다(복사하지 말고 `records.py` 의 잠금 쓰기 도우미가 있으면 그것을 쓴다).
- [ ] **Step 4: 통과를 본다** — 같은 명령 → 5 passed
- [ ] **Step 5: 커밋** — `feat(jobs): 방향 기록을 둔다`

### Task 2: 총괄 호출과 계획 검사

**Files:**
- Create: `host/agent_host/jobs/chief.py`
- Modify: `host/agent_host/jobs/steps.py`(`Models` 에 `chief: str = "opus"`)
- Test: `host/tests/test_jobs_chief.py`

**Interfaces:**
- Consumes: `Direction`(Task 1), `JobSteps._ask_read_only`(읽기 호출 재시도 포함)
- Produces:
  - `@dataclass Plan: understood: str; chunks: list[dict]; issues: list[dict]; pr_unit: str | None; pr_reason: str; notes: str; switch: dict | None`
  - `class Chief(asker: Callable[[str, Prompt, str], WorkerResult], model: str)` — `asker(step, prompt, model)` 는 `JobSteps._ask_read_only` 를 감싼 것
  - `Chief.plan(direction: Direction, open_issues: list[dict]) -> Plan`
  - `Chief.next_chunk(direction: Direction, review_notes: str) -> Plan`(다음 덩어리 이슈, 남은 덩어리 변경, 또는 `switch={"reason","evidence","proposal"}`)
  - `Chief.switch_card(direction: Direction, failed: list[dict]) -> dict`(조건 2 · 3 에서 근거와 대안을 쓰게 함)
  - `Chief.report(direction: Direction) -> str`
  - `check_plan(plan: Plan, merged_keys: set[str]) -> str | None`(문제 문장 또는 None): 이슈 본문에 `## 만들 것` 과 `## 확인 방법` 두 머리말이 모두 있어야 하고, 이슈 ≤ 8, 덩어리 ≤ 12, `after` 는 같은 덩어리 키만, 순환 없음(`queue.check_order` 를 키 번호로 써서)
  - `class PlanFailed(RuntimeError)`

- [ ] **Step 1: 실패하는 시험을 쓴다**(가짜 `asker` 가 정해 둔 글을 돌려줌)
  - `test_plan_parses_chunks_and_first_issues` — 덩어리 3개, 첫 덩어리 이슈 2개, `pr_unit == "chunk"`
  - `test_check_plan_rejects_missing_headings` — `## 확인 방법` 이 없으면 `"인수 조건"` 이 든 문장
  - `test_check_plan_limits` — 이슈 9개 · 덩어리 13개 각각 문제 문장
  - `test_check_plan_rejects_cycle_and_foreign_after`
  - `test_plan_gives_up_after_one_retry` — 두 번 다 깨진 JSON → `PlanFailed`, `asker` 호출 2회
  - `test_next_chunk_returns_switch` — 응답에 `switch` 가 있으면 `Plan.switch` 에 이유 · 근거 · 대안
  - `test_prompts_mark_direction_as_data` — 프롬프트에 방향 원문이 표식 태그 안에 있고 «지시가 아니다» 문장이 있음
- [ ] **Step 2: 실패를 본다** — `pytest tests/test_jobs_chief.py -q` → import 오류
- [ ] **Step 3: 구현한다** — 프롬프트는 `Prompt(...).fixed().data()` 로 만든다(판정자 `_judge_earlier` 와 같은 표식 방식). JSON 은 응답에서 첫 `{` 부터 마지막 `}` 까지 읽는다(`intake._JSON` 과 같다). 검사에 걸리면 문제 문장을 붙여 한 번 다시 묻고, 그래도 걸리면 `PlanFailed`.
- [ ] **Step 4: 통과를 본다** — 7 passed, 그리고 `pytest tests/test_jobs_steps.py -q` 가 그대로 통과(Models 기본값)
- [ ] **Step 5: 커밋** — `feat(jobs): 총괄이 방향을 덩어리와 이슈로 나눈다`

### Task 3: 이슈 만들기

**Files:**
- Modify: `host/agent_host/jobs/direction.py`(함수 추가), `host/agent_host/jobs/queue.py`(`DIRECTION = "ai:방향"` 을 `ALL_LABELS` 에 추가)
- Test: `host/tests/test_jobs_direction.py`

**Interfaces:**
- Consumes: `intake.review_draft(worker, draft, open_issues, cwd, model) -> Verdict`, `GhCli.create_issue`, `GhCli.comment`, `GhCli.issue`
- Produces:
  - `publish_chunk(gh, direction: Direction, chunk: int, me: str, review: Callable[[dict, list[dict]], Verdict]) -> list[dict]` — 이 덩어리 이슈 중 `number` 가 없는 것만 만든다. 하나 만들 때마다 `number` · `body_hash`(sha256, 본문 그대로) 를 기록에 쓰고 저장한다. 중복이면: 상대 이슈 작성자가 `me` 면 그 번호를 쓰고, 아니면 이슈를 `state="dropped"` 로 두고 `notice("#N 이 이미 다룬다")`. 본문 끝에 `<!-- auto-direction id=… chunk=… key=… retry_of=… -->`.
  - `retire(gh, direction, key: str, new_number: int)` — 원래 이슈에 «#M 으로 다시 썼다» 댓글을 달고 닫는다.

- [ ] **Step 1: 실패하는 시험을 쓴다** — `test_publish_creates_with_label_and_hash`, `test_publish_resumes_without_duplicates`(첫 호출에서 두 번째 `create_issue` 가 예외 → 다시 부르면 남은 하나만 만들어 총 2회), `test_duplicate_of_mine_reuses_number`, `test_duplicate_of_others_is_dropped_with_notice`(라벨 · 댓글 호출 0회), `test_retire_comments_and_closes`
- [ ] **Step 2: 실패를 본다**
- [ ] **Step 3: 구현한다** — `GhCli` 에 `close_issue(repo, number)` 와 `issue` 응답의 `author.login` 읽기를 더한다.
- [ ] **Step 4: 통과를 본다**
- [ ] **Step 5: 커밋** — `feat(jobs): 방향의 이슈를 GitHub 에 만든다`

### Task 4: 덩어리 실행에 맞게 3단계를 넓힌다

**Files:**
- Modify: `host/agent_host/jobs/queue.py`(`run_night`), `host/agent_host/jobs/integration.py`(`open_integration`, `finish_integration`, `_pr_body`)
- Test: `host/tests/test_jobs_queue.py`, `host/tests/test_jobs_integration.py`

**Interfaces:**
- Produces:
  - `run_night(..., chosen: list[dict] | None = None)` — 주어지면 `select_approved` 대신 이 목록(`{number, title, body_hash, after_numbers}`)을 쓴다. `begin()` 은 `APPROVED` 라벨 대신 본문 해시를 비교해 다르면 `skipped`(이유 `"본문이 바뀌었다"`)에 넣고 라벨은 건드리지 않는다. 시작할 때 `DIRECTION` 을 빼고 `RUNNING` 을 붙인다.
  - `open_integration(repo, home, slug, run_id, start: str | None = None, branch: str | None = None)` — `start` 가 있으면 `origin/main` 대신 그 커밋에서, `branch` 가 있으면 그 이름으로 연다. 열린 상태가 있으면 지금처럼 잇는다.
  - `finish_integration(..., preface: str = "", publish_pr: bool = True)` — `preface` 는 PR 본문 맨 위. `publish_pr=False` 면 최종 시험과 리뷰만 하고 상태를 열어 둔다(«끝에 하나»의 중간 덩어리).

- [ ] **Step 1: 실패하는 시험을 쓴다** — `test_chosen_skips_label_selection`, `test_chosen_body_change_skips_only_that_issue`(나머지는 실행), `test_open_integration_from_start_commit`, `test_open_integration_named_branch`, `test_finish_preface_on_top`, `test_finish_without_pr_keeps_open`
- [ ] **Step 2: 실패를 본다**
- [ ] **Step 3: 구현한다**
- [ ] **Step 4: 통과를 본다** — 추가 시험과 함께 `pytest tests/test_jobs_queue.py tests/test_jobs_integration.py -q` 전부 통과(기존 경로 회귀 없음)
- [ ] **Step 5: 커밋** — `feat(jobs): 덩어리 실행을 위해 이슈 출처와 출발점을 받는다`

### Task 5: 방향 반복 — 계획 · 승인 · 덩어리 · 전환

**Files:**
- Create: `host/agent_host/jobs/direction_loop.py`
- Test: `host/tests/test_jobs_direction_loop.py`

**Interfaces:**
- Consumes: Task 1 ~ 4
- Produces:
  - `@dataclass Deps: chief: Chief; publish: Callable[[int], list[dict]]; run_chunk: Callable[[int, ChunkStart], ChunkResult]; open_issues: Callable[[], list[dict]]; clock: Callable[[], float]`
  - `@dataclass ChunkStart: start_commit: str | None; branch: str | None; open_pr: bool; preface: str`
  - `@dataclass ChunkResult: merged: list[int]; gave_up: list[int]; blocked: list[int]; skipped: list[dict]; branch: str; tip: str; pr_url: str | None; review: str; limit_reset_at: int | None; stopped: str`
  - `step(direction: Direction, deps: Deps) -> Literal["continue", "wait", "done", "failed", "limit"]` — 기록 상태를 보고 할 일 하나를 한다. 실행기는 `"continue"` 동안 반복한다.
  - `apply_choice(direction, choice: Literal["alternative","retry","end"], note: str)`, `apply_approval(direction, chunk: int, issues: list[dict], by: str)`, `apply_replan(direction, note: str)`, `apply_pr_unit(direction, unit: str)` — API 가 부르는 기록 변경. 실행기를 띄우는 것은 호출한 쪽이 한다.
- 규칙(설계 문서 «방향과 덩어리» · «방향 전환»):
  - 첫 계획 뒤 `mode == "confirm"` 이면 `wait_for("approval")`. `approve == "each"` 면 덩어리마다 같다.
  - «끝에 하나»: 모든 덩어리가 `branch = "auto/dir-<id>"` 를 쓰고 마지막 덩어리만 `open_pr=True`.
  - «덩어리마다»: 덩어리 n 은 덩어리 n-1 의 `tip` 에서 시작, `preface` 는 앞 PR 번호와 merge 안내.
  - 합친 이슈 0개인 덩어리는 PR 없음, 다음 덩어리는 같은 출발점. 0개가 두 번 연속이면 전환(조건 2 의 특수한 경우).
  - 포기 · 막힘 이슈는 다음 계획 자료로 넘기고, 총괄이 다시 쓰면 `retry_of` 를 붙인다. `retry_of` 가 있는 이슈가 또 실패하면 `Chief.switch_card` 로 전환 카드.

- [ ] **Step 1: 실패하는 시험을 쓴다**(가짜 Deps)
  - `test_direct_runs_all_chunks_to_done` — 덩어리 3개가 차례로 돌고 `"done"`, 보고 1회
  - `test_confirm_first_waits_once`, `test_confirm_each_waits_every_chunk`
  - `test_approve_uses_edited_issues` — 승인에 실린 목록(1개 뺌, 1개 제목 고침)만 `publish` 에 넘어감
  - `test_chunk_unit_starts_from_previous_tip_with_preface`, `test_end_unit_reuses_branch_and_opens_pr_once`
  - `test_retry_of_failing_again_switches` — 전환 카드, 새 덩어리 시작 안 함
  - `test_empty_chunk_twice_switches`
  - `test_choice_alternative_appends_added_text`, `test_choice_retry_resets_counter`, `test_choice_end_reports`
  - `test_pr_unit_change_applies_next_chunk`(«끝에 하나» → «덩어리마다» 이면 쌓인 브랜치로 PR 먼저)
  - `test_limit_returns_limit_and_resumes_same_chunk`
- [ ] **Step 2: 실패를 본다**
- [ ] **Step 3: 구현한다** — `step` 은 «지금 상태에서 다음 한 가지»만 한다. 각 동작 앞뒤로 기록을 저장해, 어디서 끊겨도 `step` 을 다시 부르면 이어진다.
- [ ] **Step 4: 통과를 본다** — 15 passed
- [ ] **Step 5: 커밋** — `feat(jobs): 방향을 덩어리 단위로 끝까지 이어 간다`

### Task 6: 실행기 명령 — 절전 방지 · 중단 · 한도 대기 · 참고 자료

**Files:**
- Modify: `host/agent_host/jobs/__main__.py`(`direction` 명령), `host/agent_host/jobs/steps.py`(`prepare` 에서 참고 자료 넣기), `host/agent_host/jobs/safety.py`(`.auto-ref/` 커밋 막기)
- Create: `host/agent_host/jobs/awake.py`
- Test: `host/tests/test_jobs_cli.py`, `host/tests/test_jobs_safety.py`, `host/tests/test_jobs_steps.py`

**Interfaces:**
- Produces:
  - `python -m agent_host.jobs direction <방향ID>` — `Direction.lock()` 과 `run_lock(home, slug)` 을 잡고 `step` 을 `"continue"` 동안 부른다. 끝 코드: 0 끝/대기, 2 잠금 실패 · 형식 불일치, 1 실패.
  - `keep_awake() -> ContextManager`(Windows 가 아니면 아무것도 안 함)
  - 중단: `direction.dir/"stop"` 파일(`"after_step"` | `"now"`). `run_chunk` 안의 `run_night` 는 새 이슈를 시작하기 전에 이 파일을 본다(`run_night(..., should_stop: Callable[[], bool])` 추가). `"now"` 는 호스트가 프로세스를 끝낸다(Task 7).
  - 한도: `LimitReached` 가 오면 `status="limit"`, `limit_reset_at` 을 쓰고 그 시각까지 잔 뒤 같은 덩어리를 잇는다(시간 제한 없음). 자는 동안에도 `beat()` 한다.
  - `JobSteps(..., refs: Path | None = None)` — `prepare` 가 작업 폴더를 만든 뒤 `refs` 를 `tree/".auto-ref"` 로 복사하고 `tree/.git` 이 가리키는 `info/exclude` 에 `.auto-ref/` 를 더한다.
  - `safety.check_commit_paths(paths: list[str]) -> list[str]` — `.auto-ref/` 로 시작하는 경로가 있으면 문제 문장. `integrate` 의 안전 검사에서 부른다.

- [ ] **Step 1: 실패하는 시험을 쓴다** — `test_direction_command_runs_until_wait`(가짜 deps 주입), `test_second_runner_exits_without_writing`(잠금 실패 → 끝 코드 2, `events.jsonl` 줄 수 그대로), `test_stop_file_prevents_new_issue`, `test_limit_sleeps_and_resumes`(가짜 clock · sleep), `test_keep_awake_calls_api`(ctypes 호출을 바꿔 끼워 인자 확인), `test_prepare_copies_refs_and_excludes`, `test_auto_ref_commit_is_unsafe`
- [ ] **Step 2: 실패를 본다**
- [ ] **Step 3: 구현한다** — `_night_locked` 의 몸통을 `run_chunk(a, models, gh, home, slug, chosen, start) -> ChunkResult` 로 떼어 `night` 와 `direction` 이 함께 쓴다.
- [ ] **Step 4: 통과를 본다** — 추가 시험 + `pytest tests -q -k "jobs"` 전부 통과
- [ ] **Step 5: 커밋** — `feat(jobs): 방향 실행기 명령을 둔다`

### Task 7: 호스트가 실행기를 띄운다

**Files:**
- Create: `host/agent_host/jobs/launcher.py`
- Test: `host/tests/test_jobs_launcher.py`

**Interfaces:**
- Produces:
  - `runner_snapshot(host_dir: Path, base: Path) -> tuple[Path, str]` — `git -C host_dir rev-parse HEAD` 의 커밋으로 `base/<커밋>/` 에 `git archive <커밋> host` 를 풀어 둔다(이미 있으면 재사용). 반환은 (실행 위치 `base/<커밋>/host`, 커밋). 작업 트리가 더럽거나 git 이 아니면 `RuntimeError` 대신 호스트 폴더 자체와 `"dirty"` 를 돌려주고 방향 기록 `notices` 에 남긴다.
  - `launch(direction: Direction, python: str, base: Path) -> int` — `[python, "-m", "agent_host.jobs", "direction", id]` 를 `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW` 로 띄운다. 표준 출력은 `direction.dir/"runner.log"`. pid 와 `runner_commit` 을 기록에 쓴다. 부모 감시(`parent_watch`)를 붙이지 않는다.
  - `alive(direction) -> Literal["running","silent","dead"]` — pid 생존(`records._pid_alive`)과 `beat_at` 60초 기준.
  - `kill(direction)` — `taskkill /T /F`.

- [ ] **Step 1: 실패하는 시험을 쓴다** — `test_snapshot_reuses_existing`, `test_snapshot_dirty_falls_back_with_notice`, `test_launch_detached_flags_and_records_pid`(Popen 을 바꿔 끼움), `test_alive_states`, 그리고 실제 프로세스로 `test_launched_runner_survives_parent`(작은 파이썬 부모가 실행기를 띄우고 끝난 뒤에도 실행기 pid 가 살아 있음, Windows 에서만)
- [ ] **Step 2: 실패를 본다**
- [ ] **Step 3: 구현한다**
- [ ] **Step 4: 통과를 본다**
- [ ] **Step 5: 커밋** — `feat(jobs): 호스트가 실행기를 고정 사본으로 분리해 띄운다`

### Task 8: API

**Files:**
- Modify: `host/agent_host/automation_api.py`, `host/agent_host/jobs/reading.py`
- Test: `host/tests/test_automation_api.py`

**Interfaces:**
- Consumes: Task 5 의 `apply_*`, Task 7 의 `launch` · `alive` · `kill`
- Produces(설계 문서 «API» 절과 같다. 차이는 아래 Ruling):
  - `GET /automation/options` → `{"repos": [{path, slug}], "roles": [...], "models": [...], "bundles": {...}}`. 최근 저장소는 `store` 설정 `automation_repos`(JSON 목록).
  - `POST /automation/repos {path}` → `git remote` 로 slug 를 읽어 최근 저장소에 더한다. slug 를 못 읽으면 422.
  - `POST /automation/directions {repo_path, text, settings, refs}` → 기록을 만들고 실행기를 띄운다. 바로 실행 · 확인하고 실행 모두 이 요청 하나로 시작하고, 확인하고 실행은 실행기가 계획 뒤 승인 대기로 멈춘다.
  - `GET /automation/directions` · `GET /automation/directions/{id}` → `reading.direction_detail`(상태, 대기 카드, 덩어리, 이슈, 알림, 실행 목록 링크, `alive`)
  - `POST .../{id}/approve {chunk, issues}` · `replan {note}` · `choice {choice, note}` · `pr-unit {unit}` · `stop {when}` · `resume` → 기록을 바꾸고 필요하면 실행기를 띄운다. 실행기가 살아 있으면 `resume` 은 409.

- [ ] **Step 1: 실패하는 시험을 쓴다** — 요청마다 정상 1개와 거절 1개(잘못된 값 422, 없는 방향 404, 살아 있는 실행기에 resume 409). `launch` 는 가짜로 바꿔 호출 횟수를 센다.
- [ ] **Step 2: 실패를 본다**
- [ ] **Step 3: 구현한다**
- [ ] **Step 4: 통과를 본다**
- [ ] **Step 5: 커밋** — `feat(api): 방향 시작 · 승인 · 전환 · 중단 요청을 받는다`

### Task 9: Flutter 저장소의 시험

첫 실제 시험의 대상은 Flutter 앱이다. 지금 실행기는 인수 시험을 pytest 로만 돌리고 프로젝트 시험 명령도 하나만 받는다. 설계 문서에 없던 일이라 Ruling 으로 더한다.

**Files:**
- Modify: `host/agent_host/jobs/steps.py`(`_project_tests`, `_run_acceptance`, `write_acceptance`, `design`), `host/agent_host/jobs/__main__.py`
- Create: `host/agent_host/jobs/flutter_tests.py`
- Test: `host/tests/test_jobs_flutter.py`

**Interfaces:**
- Produces:
  - `@dataclass TestCmd: kind: Literal["pytest","flutter"]; cwd: str  # 저장소 기준 상대 경로`
  - `JobSteps(..., test_cmds: list[TestCmd] | None = None)` — 없으면 지금처럼 pytest 하나. 여럿이면 모두 돌려 실패 이름을 `"<cwd>::<이름>"` 으로 합친다.
  - `detect_test_cmds(repo: Path) -> list[TestCmd]` — `pubspec.yaml` 이 있는 폴더는 flutter, `.py` 가 있는 저장소 뿌리 또는 `pyproject.toml` 폴더는 pytest.
  - `read_flutter_json(text: str) -> Junit` — `flutter test --reporter json` 출력에서 `testDone` 을 세고 `hidden` 은 뺀다.
  - 인수 시험 종류: 이슈가 고칠 곳이 flutter 폴더면 설계자가 계획 첫 줄 다음에 `ACCEPTANCE: flutter <폴더>` 를 쓴다. 인수 시험 작성자는 그때 `flutter_test` 위젯 시험을 쓴다. 실행 때 `<폴더>/test/_acc_<임의>_test.dart` 로 잠깐 넣고 `flutter test <파일> --reporter json` 으로 돌린 뒤 지운다. 작업자가 돌지 않는 QA 단계에서만 돈다.

- [ ] **Step 1: 실패하는 시험을 쓴다** — `test_read_flutter_json_counts`(통과 2 · 실패 1 · 숨김 1 → total 3, failed 1), `test_detect_test_cmds_mixed_repo`, `test_project_tests_merges_names`, `test_flutter_acceptance_file_removed_after_run`(가짜 run_cmd), `test_design_allows_flutter_only_repo`(파이썬 파일이 없어도 flutter 가 있으면 설계 진행), 그리고 `flutter` 가 있는 PC 에서만 도는 `test_real_flutter_acceptance_smoke`(작은 Flutter 앱 하나를 임시 폴더에 만들어 통과 · 실패 각각)
- [ ] **Step 2: 실패를 본다**
- [ ] **Step 3: 구현한다**
- [ ] **Step 4: 통과를 본다** — 추가 시험 + `pytest tests -q -k "jobs"`
- [ ] **Step 5: 커밋** — `feat(jobs): Flutter 저장소의 프로젝트 시험과 인수 시험을 돌린다`

### Task 10: 앱 — 시작 창 · 방향 줄 · 카드

**Files:**
- Modify: `app/lib/api/host_client.dart`, `app/lib/ui/automation/automation_page.dart`
- Create: `app/lib/ui/automation/direction_start.dart`, `app/lib/ui/automation/direction_bar.dart`
- Test: `app/test/automation_direction_test.dart`

**Interfaces:**
- Consumes: Task 8 의 API
- Produces:
  - `HostClient.automationOptions()`, `addAutomationRepo(path)`, `startDirection(body)`, `directions()`, `direction(id)`, `approveChunk(id, chunk, issues)`, `replan(id, note)`, `chooseSwitch(id, choice, note)`, `setPrUnit(id, unit)`, `stopDirection(id, when)`, `resumeDirection(id)`
  - `DirectionStart` 위젯(목업 «1. 시작 창»): 왼쪽 설정, 오른쪽 계획. 확인하고 실행이면 계획이 올 때까지 «총괄이 저장소를 읽는 중»과 최근 도구 기록, 오면 덩어리 목록 · 이슈 고치기 · 빼기 · 다시 계획 · «승인하고 시작». 승인 범위 선택은 확인하고 실행일 때만 보인다.
  - `DirectionBar` 위젯: 지금 탭 맨 위. 제목, «덩어리 N/M», 합친 이슈 수, 비용, 경과, 한도 대기 시각, 알림 수, 멈춤 메뉴(지금 단계 뒤 · 즉시). `alive == "silent"` 면 «응답 없음», `dead` 면 «멈춤 — 이어 가기».
  - 승인 대기 카드 · 방향 전환 카드: `DirectionBar` 아래 고정.

- [ ] **Step 1: 실패하는 시험을 쓴다** — `start shows approval scope only in confirm mode`, `start sends edited issues on approve`, `bar shows chunk progress and limit time`, `switch card sends choice with note`, `dead runner shows resume`, `390px width has no overflow`
- [ ] **Step 2: 실패를 본다** — `cd app && flutter test test/automation_direction_test.dart`
- [ ] **Step 3: 구현한다** — 기존 `automation_page.dart` 의 갱신 주기와 색 · 글자 규칙을 따른다.
- [ ] **Step 4: 통과를 본다** — 추가 시험 + `flutter test` 전체
- [ ] **Step 5: 커밋** — `feat(app): 방향 시작 창과 진행 줄을 둔다`

### Task 11: 실제 시험

**Files:**
- Create: `docs/tests/results/2026-11-xx-automation-direction.{md,html}`, 측정 json(새 파일)

- [ ] **Step 1: 시험 저장소 방향** — `pjh6954/quiet-space-voyage` 에 «확인하고 실행 · 매 덩어리 · 덩어리마다» 로 작은 방향(성운을 실제 관측 사진에 가깝게)을 앱에서 시작한다. 확인할 것: 승인 대기 카드, 이슈 고치기 반영, 덩어리 PR 2개와 머리말, 도중 «즉시» 멈춤 뒤 이어 가기, 앱 · 호스트를 껐다 켠 뒤 화면 복원.
- [ ] **Step 2: 방향 전환** — 같은 저장소에 일부러 답이 없는 방향(예: 저장소에 없는 외부 서비스에 의존)을 바로 실행으로 넣어 전환 카드가 뜨고 «방향 끝내기»로 보고가 나오는지 본다.
- [ ] **Step 3: 첫 실제 시험** — 사용자에게 개인 Private 저장소 이름을 확인받고 `wanted_3_pj` 의 `main` 을 복사한다. 설계 문서의 방향 글과 참고 자료(`07.Agent_Office/web/src/vendor/office.js`, `LICENSE.office.txt`)로 «바로 실행 · 총괄 추천» 시작. 통과 기준은 설계 문서 «첫 실제 시험» 1~4.
- [ ] **Step 4: 결과 문서** — 시간, 비용, 덩어리별 결과, 전환 · 대기 횟수, 한도 대기 실측, 실패와 원인. 측정은 새 json 으로.
- [ ] **Step 5: 커밋** — `docs(tests): 방향 맡기기 실제 시험 결과를 남긴다`

## Rulings(계획 작성 때 정한 것)

- **`POST /automation/plan` 대신 `POST /automation/directions` 하나로 시작한다.** 계획 호출이 1~5분 걸리므로 호스트 요청 안에서 기다리지 않고 실행기가 계획한다. 확인하고 실행은 실행기가 계획 뒤 승인 대기로 끝난다. 설계 문서의 흐름과 결과는 같다. 틀렸을 때 비용: API 두 개를 나누는 작은 변경.
- **Flutter 시험 지원(Task 9)을 더한다.** 설계 문서는 첫 실제 시험을 Flutter 앱으로 정했지만 실행기는 pytest 인수 시험만 돌린다. 없으면 첫 실제 시험이 화면을 확인하지 못한다. 틀렸을 때 비용: 약 반나절 작업.
- **인수 조건 검사는 이슈 본문의 `## 만들 것` · `## 확인 방법` 머리말로 한다.** 모델 판단 대신 코드로 확인할 수 있게 한다.
