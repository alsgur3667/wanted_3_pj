# 자동화 작업 통합 브랜치 · 동시 실행 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 승인한 이슈를 동시에 돌리고, 끝난 차례로 통합 브랜치에 합쳐 다시 시험하며, 사람은 초안 PR 하나만 확인한다.

**Architecture:** 합치기는 새 모듈 `integration.py` 가 맡고 모델을 부르지 않는다. 작업 그래프에는 `qa` 뒤 `integrate` 노드 하나만 더한다. `run_night` 는 순차 반복에서 스레드 풀 스케줄러로 바뀌며, GitHub · 보고 · `running.json` 은 스케줄러 스레드만 고친다.

**Tech Stack:** Python 3.12, LangGraph, SQLite, git, gh, FastAPI, Flutter Windows, pytest, flutter_test

**Spec:** `docs/superpowers/specs/2026-11-07-automation-integration-design.md`

## Global Constraints

- 브랜치 이름: 통합 `auto/<실행ID>`, 작업 `job/<작업ID>`(지금과 같다).
- 동시 실행 수: `--parallel` 기본 2, 허용 1~3.
- 이슈 순서: `--after 36=35`, `--after 37=35,36`. 이슈 본문에서 순서를 읽지 않는다.
- 합치기 재시도: 이슈당 1회. 시도 횟수에 더한다. 이미 3회째여도 그 1회는 허용한다.
- 체크포인트 연결의 대기 시간: 30초.
- `main` 에 push 하지 않고, PR 을 병합하지 않는다. 작업자 금지 규칙(`git merge` · `git push` 포함)은 그대로다. 합치기와 push 는 호스트 코드가 한다.
- 인수 시험 코드와 실패 원문은 공개 기록 · 작업자 프롬프트 · PR 에 넣지 않는다. 실패한 이슈 번호와 시험 이름만 넘긴다.
- `run` · `resume` · `decide` 명령의 동작은 바꾸지 않는다.
- 실제 시험은 `pjh6954/quiet-space-voyage` 에서만 한다. 팀 저장소에 PR 을 열지 않는다.
- 커밋 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` 를 붙인다. push 는 사람이 요청할 때만 한다.
- 문서는 문어체, md 와 같은 이름의 html 을 함께 둔다. 측정 결과는 새 파일로 남긴다.

## Review Focus

1. **같은 저장소에 실행 둘:** 살아 있는 실행이 있으면 두 번째는 어떤 작업도 시작하지 않고 끝난다. 죽은 실행의 잠금은 넘겨받는다(Task 3).
2. **통합 브랜치 끝이 기록과 다름:** 사람이 올렸거나 강제로 바꾼 경우 합치지 않고 실행을 멈춘다(Task 3).
3. **작업 스레드의 예상 밖 예외와 push 실패:** 스케줄러가 죽지 않고 그 작업만 실패로 돌린다. 잠금이 풀리고 통합 브랜치는 움직이지 않는다(Task 3 · 5).
4. **앞 이슈의 인수 시험 실패 내용:** 재시도 프롬프트와 공개 기록에 시험 코드와 실패 원문이 없다(Task 4).
5. **충돌 표시가 남은 커밋:** 작업자가 못 풀고 끝나 `_commit_leftover` 가 표시째 커밋해도 시험 단계에서 걸린다(Task 2 · 4).

---

### Task 0: 판정이 고친 인수 시험 읽기

**Files:**
- Create: `docs/tests/results/2026-11-07-arbitrated-tests-check.md` · `.html`

- [ ] **Step 1:** #47 · #52 작업의 `.job-private` 원문에서 고치기 전과 뒤의 인수 시험을 비교한다. `%LOCALAPPDATA%\AgentHost\jobs` 에서 `runs/20261107-003424-f128/run.json` · `runs/20261107-021239-d312/run.json` 으로 작업 번호를 찾는다.
- [ ] **Step 2:** 이슈 조건마다 «고친 뒤에도 확인함 / 약해짐 / 없어짐»을 표로 적는다. 시험 코드를 옮겨 적지 않는다.
- [ ] **Step 3:** 약해진 조건이 있으면 판정 프롬프트를 Task 4 앞에서 고치고 재현 시험을 더한다. 없으면 문서만 커밋한다.

### Task 1: 동시 쓰기 결함 고치기

**Files:**
- Create: `host/tests/test_jobs_concurrency.py`, `docs/tests/results/2026-11-07-concurrency-probe.{json,md,html}`
- Modify: `host/agent_host/jobs/sealing.py`(`load_sealer`), `records.py`(`RunRecords.event`), `__main__.py`(`open_graph`)

**Interfaces:** Produces: 스레드 여러 개가 `load_sealer` · `RunRecords.event` · `open_graph` 를 동시에 불러도 안전하다.

- [ ] **Step 1: 실패하는 시험을 쓴다.** `test_열쇠를_동시에_만들어도_모두_같은_열쇠를_받는다`(스레드 6개 × 15회, 모두 성공 · 같은 키), `test_실행_사건을_동시에_써도_줄을_잃지_않는다`(스레드 6개 × 200줄, 줄 수 1,200 · 전부 JSON), `test_쓰기_잠금을_8초_쥐어도_체크포인트가_기다린다`(`open_graph` 의 연결로 확인).
- [ ] **Step 2: 실패를 본다.** Run: `host\.venv\Scripts\python -m pytest host/tests/test_jobs_concurrency.py -q`. Expected: 3개 실패. 줄 유실의 원인이 잠금 없는 덧붙이기인지 잠금만 먼저 넣어 확인한다.
- [ ] **Step 3: 고친다.** `load_sealer`: 임시 파일에 쓴 뒤 `os.link` 로 없을 때만 자리 잡고, 있으면 읽는다. `event`: `self._lock` 안에서 쓴다. `open_graph`: `sqlite3.connect(..., timeout=30)`.
- [ ] **Step 4: 통과를 본다.** 같은 명령에 `host/tests/test_jobs_records.py host/tests/test_jobs_sealing.py` 를 더한다. Expected: 모두 통과.
- [ ] **Step 5:** 스크래치의 `concurrency_probe.py` 를 고친 코드로 다시 돌려 고치기 전과 후를 결과 문서에 함께 적는다. 스크립트는 `docs/tests/scripts/concurrency_probe.py` 에 둔다. 커밋한다.

### Task 2: 안전 검사를 동시 실행에 맞추기

**Files:**
- Modify: `host/agent_host/jobs/safety.py`(`check_after`), `steps.py`(`prepare` · `submit` · `run_tests`)
- Test: `host/tests/test_jobs_safety.py`, `host/tests/test_jobs_steps.py`

**Interfaces:**
- Produces: `check_after(repo, main_at_start, job_branch, before=None, remote="origin", allowed: Callable[[], set[str]] | None = None) -> list[str]`. `allowed()` 가 돌려준 브랜치의 생성 · 변경은 문제로 보지 않는다.
- Produces: `meta.json` 의 `main_at_start`. 없으면 `base_main` 을 쓴다(옛 작업 호환).

- [ ] **Step 1: 실패하는 시험을 쓴다.** `test_허용한_브랜치의_변경은_문제가_아니다`, `test_허용_밖_브랜치의_변경은_여전히_잡는다`, `test_충돌_표시가_남은_커밋은_시험에서_걸린다`(`<<<<<<< ` 로 시작하는 줄이 변경에 있으면 `run_tests` 가 `Check(False)`, 파일 이름을 지적).
- [ ] **Step 2: 실패를 본다.** Run: `host\.venv\Scripts\python -m pytest host/tests/test_jobs_safety.py host/tests/test_jobs_steps.py -q`.
- [ ] **Step 3: 구현한다.** 표시 검사는 `git diff {base}...HEAD` 의 더한 줄로 한다. 시험 파일 안에 문자열로 든 경우를 피하려고 줄 전체가 `<<<<<<< ` · `>>>>>>> ` 로 시작하는 경우만 본다.
- [ ] **Step 4: 통과를 보고 커밋한다.**

### Task 3: 통합 브랜치 모듈

**Files:**
- Create: `host/agent_host/jobs/integration.py`, `host/tests/test_jobs_integration.py`

**Interfaces (Produces):**

```python
class RunLocked(RuntimeError): ...
class IntegrationDiverged(RuntimeError): ...

@dataclass(frozen=True)
class MergeResult:
    ok: bool
    kind: str = ""      # conflict · tests · acceptance · push · ""
    detail: str = ""    # 작업자에게 넘겨도 되는 글
    sha: str = ""

def run_lock(home: Path, slug: str) -> ContextManager[None]: ...   # 살아 있으면 RunLocked, 죽은 것은 넘겨받는다
def open_integration(repo: Path, home: Path, slug: str, run_id: str, project_tests) -> "Integration": ...

class Integration:
    branch: str
    base: str                       # 시작한 main 커밋
    merged: list[dict]              # {"number", "job", "sha"}
    def tip(self) -> str: ...
    def add_job_branch(self, name: str) -> None: ...
    def known_branches(self) -> set[str]: ...
    def merge(self, number: int, job: str, branch: str, acceptance: str, project_tests, run_acceptance, load_acceptance) -> MergeResult: ...
    def mark_opened(self, url: str) -> None: ...
```

`project_tests(folder) -> (실패 frozenset, 출력 끝, 시간 초과)`, `run_acceptance(code, folder) -> Junit | None` 는 `JobSteps` 의 같은 이름 메서드다. `load_acceptance(job) -> str` 은 먼저 합친 작업의 시험을 체크포인트에서 읽는다.

- [ ] **Step 1: 실패하는 시험을 쓴다.** 임시 bare 원격과 clone 으로 실제 git 을 쓴다.
  - `test_처음_열면_main에서_브랜치를_만들어_올리고_기준_실패를_적는다`
  - `test_다시_열면_같은_브랜치를_잇는다`, `test_PR을_연_기록이면_새_브랜치를_만든다`
  - `test_원격_끝이_기록과_다르면_멈춘다`(`IntegrationDiverged`)
  - `test_push_뒤_기록_전에_끊겼으면_합친_것으로_친다`
  - `test_충돌없이_두_작업을_합치면_이슈별_합치기_커밋이_남는다`(첫 부모가 통합 브랜치, `--no-ff`)
  - `test_충돌이면_통합_브랜치가_그대로다`(`kind="conflict"`, 충돌 파일 이름만 `detail`)
  - `test_기준에_없던_시험_실패면_합치지_않는다`, `test_기준에_있던_실패는_막지_않는다`
  - `test_앞_이슈_인수_시험이_깨지면_합치지_않고_내용을_숨긴다`(`kind="acceptance"`, `detail` 에 이슈 번호와 시험 이름만)
  - `test_push_실패면_기록과_통합_브랜치가_그대로고_잠금이_풀린다`
  - `test_동시에_합쳐도_차례로_되고_둘_다_남는다`(스레드 2개)
  - `test_살아_있는_실행의_잠금은_거절한다`, `test_죽은_실행의_잠금은_넘겨받는다`
- [ ] **Step 2: 실패를 본다.** Run: `host\.venv\Scripts\python -m pytest host/tests/test_jobs_integration.py -q`.
- [ ] **Step 3: 구현한다.** 상태 파일은 `<home>/integration/<소유자--이름>.json`, 쓰기는 임시 파일 뒤 `os.replace`. 합치기 잠금은 객체 안의 `threading.Lock`. 합치기 폴더는 `<home.parent>/job-work/<실행ID>/integration` 에 detached worktree 로 두고 합칠 때마다 `git reset --hard <끝>` 으로 맞춘다. 커밋 신원과 훅 차단은 `_commit_leftover` 와 같게 한다. 잠금 파일에는 pid 와 시작 시각을 적고, `records._pid_alive` · `_process_started` 로 살아 있는지 본다.
- [ ] **Step 4: 통과를 보고 커밋한다.**

### Task 4: 그래프에 합치기 노드 넣기

**Files:**
- Modify: `host/agent_host/jobs/graph.py`, `steps.py`
- Test: `host/tests/test_jobs_graph.py`, `host/tests/test_jobs_steps.py`

**Interfaces:**
- Consumes: Task 3 의 `Integration.merge` · `MergeResult`.
- Produces: `Steps.integrate(state) -> Check`, `JobState.merges: int`, `JobSteps(..., integration: Integration | None = None)`. `integration` 이 없으면 `integrate` 는 `Check(True)` 이고 아무것도 하지 않는다.
- Produces: `prepare` 는 `integration` 이 있으면 `integration.tip()` 을 기준으로 삼고 `add_job_branch` 를 부르며, `meta.json` 에 `main_at_start` 를 적는다.

- [ ] **Step 1: 실패하는 시험을 쓴다.**
  - 그래프: `test_QA를_통과하면_합치고_보고한다`, `test_합치기_실패는_한_번만_구현으로_돌아간다`, `test_다시_실패하면_포기한다`, `test_시도를_다_썼어도_합치기_재시도는_한_번_한다`, `test_합치기_뒤에_끊겨도_다시_합치지_않는다`.
  - 단계: `test_통합이_있으면_통합_브랜치_끝에서_시작한다`, `test_충돌이면_표시를_둔_채_작업자에게_넘긴다`, `test_재시도_뒤_기준이_통합_브랜치_끝으로_바뀐다`(`diff` 가 이 이슈 변경만 보인다), `test_앞_이슈_시험_실패_내용이_프롬프트와_공개_기록에_없다`, `test_통합이_있으면_이슈별_PR을_열지_않는다`, `test_통합이_없으면_지금과_같다`.
- [ ] **Step 2: 실패를 본다.** Run: `host\.venv\Scripts\python -m pytest host/tests/test_jobs_graph.py host/tests/test_jobs_steps.py -q`. 기존 시험의 가짜 Steps 에는 `integrate` 를 더한다.
- [ ] **Step 3: 구현한다.**
  - `qa` 통과 → `integrate`. 성공 → `report`. 실패이고 `merges == 0` → `implement`(`merges + 1`). 그 밖 → `give_up`.
  - `JobSteps.integrate`: 작업 브랜치를 push 하고 `merge` 를 부른다. 실패하면 호스트가 작업 폴더에서 `git merge --no-edit <통합 끝>` 을 실행하고 `meta.json` 의 `base_main` 을 그 끝으로 바꾼다. 충돌 표시는 그대로 두고 이어 간다.
  - `after_implement` 등 기존 경로의 시도 상한은 그대로다. 3회째에 합치기 재시도로 들어와 다시 실패하면 그대로 `give_up` 으로 간다.
  - `_feedback_source` 와 `STEP_WORDS` 에 합치기를 더한다.
- [ ] **Step 4: 통과를 본다.** Run: `host\.venv\Scripts\python -m pytest host/tests -q -k jobs`. Expected: `jobs` 시험 모두 통과.
- [ ] **Step 5: 커밋한다.**

### Task 5: 동시 실행 스케줄러

**Files:**
- Modify: `host/agent_host/jobs/queue.py`
- Test: `host/tests/test_jobs_queue.py`

**Interfaces (Produces):**

```python
def parse_after(values: list[str]) -> dict[int, set[int]]: ...     # "36=35,34" 형식이 틀리면 ValueError
def check_order(after: dict[int, set[int]], numbers: set[int], merged: set[int]) -> str | None: ...  # 범위 밖 · 순환이면 이유
def run_night(gh, repo, me, runner, state_dir, limit=NIGHT_LIMIT, until=None, clock=time.time, sleep=time.sleep, on_event=None,
              parallel: int = 1, after: dict[int, set[int]] | None = None, merged: set[int] | None = None) -> dict: ...
```

`parallel=1` 에 `after` 없음이면 지금 동작과 같고 기존 시험을 그대로 통과한다. `report` 의 `skipped` 항목은 `{"number","title","reason"}` 이다.

- [ ] **Step 1: 실패하는 시험을 쓴다.**
  - `test_동시_수를_넘지_않는다`(최대 동시 수를 잰다), `test_앞_이슈가_끝나야_뒤_이슈를_시작한다`, `test_앞_이슈가_실패하면_뒤_이슈를_건너뛰고_무관한_이슈는_계속한다`, `test_건너뛴_이슈는_승인_라벨을_그대로_둔다`.
  - `test_한도에_닿으면_새_작업을_시작하지_않고_돌던_작업을_기다린다`, `test_한도가_풀리면_멈춘_작업부터_잇는다`, `test_한도_대기가_until을_넘으면_끝낸다`.
  - `test_두_번_연속_실패면_새_작업을_멈추고_돌던_작업은_끝낸다`, `test_작업_스레드의_예상밖_예외는_그_작업만_실패다`.
  - `test_라벨과_running_json은_스케줄러_스레드만_쓴다`(가짜 GitHub 가 부른 스레드를 기록), `test_순서가_틀리면_아무것도_시작하지_않는다`, `test_parse_after_형식`.
- [ ] **Step 2: 실패를 본다.** Run: `host\.venv\Scripts\python -m pytest host/tests/test_jobs_queue.py -q`.
- [ ] **Step 3: 구현한다.** `ThreadPoolExecutor(parallel)` 와 `concurrent.futures.wait(FIRST_COMPLETED)` 로 스케줄러 한 곳에서 시작 · 결과 처리 · 라벨 · 보고를 한다. 시작 직전의 승인 재확인은 지금 코드를 함수로 빼서 그대로 쓴다.
- [ ] **Step 4: 통과를 보고 커밋한다.**

### Task 6: 끝내기와 명령 연결

**Files:**
- Modify: `host/agent_host/jobs/integration.py`, `steps.py`, `__main__.py`, `report.py`
- Test: `host/tests/test_jobs_integration.py`, `host/tests/test_jobs_cli.py`, `host/tests/test_jobs_report.py`

**Interfaces:**
- Consumes: Task 3 · 4 · 5 전부.
- Produces: `finish_integration(integration, issues: list[dict], left: list[dict], steps: JobSteps, publish: Callable[[str, str, str], str]) -> dict` 이 `{"url", "final_failed", "review", "main_conflict"}` 을 돌려준다.
- Produces: `JobSteps.review_integration(issues_text: str, folder: Path) -> str`. 첫 줄 `OK` 면 지적 없음, `FIX` 면 다음 줄부터 지적이다. 답을 알아볼 수 없으면 «통합 리뷰를 읽지 못했다»를 지적으로 돌려준다.
- Produces: `gh_integration_pr(repo)` 는 `gh pr create --draft --base main --head <통합 브랜치>` 를 부른다.
- Produces: 명령 인자 `auto --parallel N --after 번호=번호,번호`.

- [ ] **Step 1: 실패하는 시험을 쓴다.**
  - `test_끝내면_최종_시험과_리뷰_뒤_초안_PR_하나를_연다`, `test_PR_본문에_Closes와_못_합친_이유가_있다`, `test_최종_시험_실패와_리뷰_지적이_맨_위에_있다`, `test_합친_이슈가_없으면_PR을_열지_않는다`, `test_main이_바뀌었으면_합치고_충돌이면_본문에_적는다`.
  - `test_PR을_열면_합친_이슈에_주소를_남긴다`, `test_병합하지_않는다`, `test_리뷰_답을_못_읽으면_지적으로_남긴다`.
  - 명령: `test_auto가_통합_브랜치로_돌고_이슈별_PR을_열지_않는다`, `test_같은_저장소에_두_번째_실행은_거절한다`, `test_끊긴_실행을_다시_켜면_같은_통합_브랜치를_잇는다`, `test_PR을_열기_전에_끊기면_다음_실행이_PR을_연다`, `test_after_형식이_틀리면_시작하지_않는다`, `test_parallel_범위`.
  - 보고서: `test_보고서에_합친_이슈와_비교_링크와_건너뜀이_있다`.
- [ ] **Step 2: 실패를 본다.** Run: `host\.venv\Scripts\python -m pytest host/tests/test_jobs_integration.py host/tests/test_jobs_cli.py host/tests/test_jobs_report.py -q`.
- [ ] **Step 3: 구현한다.** 통합 리뷰 기록은 `<home>/integration-<실행ID>/` 에 다른 작업과 같은 형식으로 남긴다. 리뷰어에게 줄 변경은 `DIFF_LIMIT` 까지이고 나머지는 파일을 읽게 한다. `night()` 는 `run_lock` 안에서 `open_integration` · `run_night` · `finish_integration` 순으로 부른다. 한도로 멈춘 실행은 끝내지 않고 다음 실행이 잇는다. 끝내기 결과를 `run.json` 과 `events.jsonl` 에 남긴다.
- [ ] **Step 4: 통과를 본다.** Run: `host\.venv\Scripts\python -m pytest host/tests -q -k jobs`.
- [ ] **Step 5: 커밋한다.**

### Task 7: 읽기 API

**Files:**
- Modify: `host/agent_host/jobs/records.py`(`RunRecords.set_plan`), `reading.py`, `__main__.py`
- Test: `host/tests/test_jobs_reading.py`, `host/tests/test_automation_api.py`

**Interfaces (Produces):**
- `run.json`: `plan: [{"number","title","after":[...]}]`, `integration: {"branch","merged":[번호],"merging":번호|null,"pr":주소|null}`.
- `run_detail`: 시작 전 이슈를 `state="queued"` · `after` 와 함께 `issues` 에 넣고, 건너뛴 이슈를 `state="skipped"` · `reason` 으로 넣으며, `integration` 을 돌려준다.
- `reading.STEPS` 에 `submit` 앞 `integrate` 를 더한다.

- [ ] **Step 1: 실패하는 시험을 쓴다.** `test_시작_전_이슈가_대기로_보인다`, `test_건너뛴_이슈가_이유와_보인다`, `test_통합_진행이_보인다`, `test_옛_실행_기록도_읽는다`(`plan` · `integration` 없음), `test_합치기_단계가_막대에_있다`.
- [ ] **Step 2: 실패를 보고, 구현하고, 통과를 본 뒤 커밋한다.** Run: `host\.venv\Scripts\python -m pytest host/tests/test_jobs_reading.py -q`.

### Task 8: 진행 화면

**Files:**
- Modify: `app/lib/ui/automation/automation_page.dart`, `stage_bar.dart`, `app/lib/state/automation_controller.dart`
- Test: `app/test/automation_page_test.dart`

**Interfaces:** Consumes: Task 7 의 응답.

- [ ] **Step 1: 실패하는 시험을 쓴다.** `대기 이슈가 대기 열에 앞 이슈와 함께 보인다`, `합치기 단계가 막대에 보인다`, `통합 줄이 합친 수와 맡은 수를 보인다`, `건너뛴 이슈가 내가 볼 것에 이유와 보인다`, `옛 실행은 통합 줄을 보이지 않는다`.
- [ ] **Step 2: 실패를 본다.** Run: `flutter test test/automation_page_test.dart`(폴더 `app`). 빌드 경로 문제가 나면 앞서 쓴 대로 빈 드라이브 문자로 연결해 돌린다.
- [ ] **Step 3: 구현하고 통과를 본다.** 기존 색 · 간격 토큰을 쓴다. 대기 정보가 늘어나도 칸반이 잘리지 않는지 1100px · 800px 에서 잰다.
- [ ] **Step 4: 실제 화면을 찍어 확인하고 커밋한다.** 가짜 실행 기록을 임시 기록 폴더에 넣고 `start_app.bat` 로 켠다.

### Task 9: 실제 시험과 결과 문서

**Files:**
- Create: `docs/tests/results/2026-11-07-automation-integration.{md,html}`, `docs/tests/results/<날짜-시각>-automation-integration.json`

- [ ] **Step 1:** 실행기 고정 사본을 지금 커밋으로 맞춘다(`.worktrees/runner`). 그 뒤의 코드 수정이 도는 실행에 섞이지 않게 한다.
- [ ] **Step 2:** 시험 저장소에 설계 문서 «시험» 표의 이슈 A~G 를 쓰고 `ai:승인` 을 붙인다. 이슈 A 는 성운의 실 구조를 실제 관측 사진에 가깝게 고치는 것이다. 특정 게임의 이름 · 그림 · 설정을 쓰지 않는다.
- [ ] **Step 3:** 돌린다. Run: `python -m agent_host.jobs auto --repo <시험 저장소> --github pjh6954/quiet-space-voyage --publish --parallel 2 --designer-model opus --worker-model sonnet --judge-model haiku --until-hours 10 --after <순서>`. 백그라운드로 돌리고 끝 알림을 받는다.
- [ ] **Step 4:** 실행 중 앱에서 대기 · 합치기 · 통합 줄을 찍는다. 합치기 단계가 지난 뒤 강제 종료하고 다시 켜서 같은 통합 브랜치를 잇는지 본다.
- [ ] **Step 5:** 깨끗한 폴더에서 PR 브랜치의 시험을 돌린다. 화면을 Whale 로 찍어 성운을 판단한다. 통합 리뷰 지적의 맞고 틀림을 적는다.
- [ ] **Step 6:** 시험 저장소 PR 을 `--squash` 로 병합하기 전에 알리고, `gh pr merge` 를 단독으로 실행한다. 병합한 `main` 에서 시험을 다시 돌린다.
- [ ] **Step 7:** 호스트 전체 시험과 앱 전체 시험을 돌리고 결과 문서를 쓴다. 호스트의 `test_상한값이_실측과_맞는다` 는 11/07 기록대로 이 PC 설정으로 실패한다. 그 밖의 실패가 있으면 원인을 찾아 고친다.
- [ ] **Step 8:** 독립 검토(가장 큰 모델의 새 에이전트)에 브랜치 전체와 위 Review Focus 를 맡긴다. 치명 · 중요 지적은 재현 시험을 먼저 쓰고 고친다. 경미한 지적은 결과 문서에 적는다.
- [ ] **Step 9:** 11/06 설계 문서의 «위험과 미해결» 중 해결한 줄을 고치고 커밋한다. 사용자에게 보고하고 push 여부를 묻는다.
