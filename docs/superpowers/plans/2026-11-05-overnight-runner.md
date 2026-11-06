# 밤샘 작업 실행기 구현 계획 (3차)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 사람이 `ai:승인` 라벨을 붙인 이슈를 밤 동안 설계 · 구현 · 시험 · 리뷰 · QA · 보고까지 사람 없이 처리해 초안 PR과 보고서를 남기고, 잘못을 스스로 찾아 고치는지 숫자로 잰다.

**Architecture:** LangGraph 그래프가 단계와 되돌림을 맡고, SQLite 체크포인터가 재개를, `interrupt`가 아침 승인 대기를 맡는다. 코드 작업은 전용 `git worktree`에서 공식 `claude -p`가 한다. 판정 단계는 작업자가 볼 수 없는 인수 시험과 새 세션 리뷰로 나눈다.

**Tech Stack:** Python 3.11, `langgraph==1.2.19`, `langgraph-checkpoint-sqlite==3.1.3`, Claude Code CLI, pytest

**Spec:** [docs/superpowers/specs/2026-11-05-one-click-local-cli-design.md](../specs/2026-11-05-one-click-local-cli-design.md) 7-6

**이 계획에 넣지 않은 것:** 앱 화면, 절전 방지, 여러 작업자 동시 실행, Codex 엔진, 매니저 대화 연결. 측정 결과를 본 뒤 다음 계획으로 쓴다. 첫 판의 작업 처리는 한 번에 하나다.

## Global Constraints

- 브랜치 `feat/local-cli-model`에 작업별로 커밋한다. push와 PR은 사용자에게 묻는다.
- 시험과 실측은 임시 저장소에서 `haiku`로 한다. 실제 저장소에 처음 돌리기 전에는 사용자에게 묻는다.
- `bypassPermissions`를 쓰지 않는다. 호스트 코드가 `main`을 직접 바꾸거나 병합하지 않는다.
- 금지 규칙의 `**/` 패턴은 작업 폴더 밖 파일을 막지 못했다(11/05 실측). 작업 폴더 밖 경로는 절대 경로 규칙으로 막고 실측한다.
- **이 PC에 로그인한 본인이 붙인 `ai:승인` 라벨만 실행한다**(2026-11-05 결정). 팀원은 자기 PC에서 자기 라벨을 처리한다. 승인 뒤 본문이 바뀌면 실행하지 않고, 승인 뒤 달린 다른 사람의 댓글은 지시로 쓰지 않는다.
- 작업자는 `git push`를 하지 못한다. 작업 브랜치 push는 호스트 코드만 한다.
- QA 시험은 설계자 계획을 보지 않고 이슈만 보고 쓴다.
- 결과 파일은 실행마다 새로 만들고 덮어쓰지 않는다.

## 잴 것

질문 세트는 회귀 경보로만 쓴다. 이 실행기의 기준은 아래 숫자다.

| 지표 | 뜻 |
|---|---|
| 완료율 | 작업자가 못 본 인수 시험까지 통과한 작업 비율 |
| 스스로 고친 비율 | 시험 · 리뷰 · QA에서 한 번 이상 걸린 뒤 통과한 작업 비율 |
| 거짓 완료 | 보고는 완료인데 숨긴 정답 시험에서 실패한 작업 수. **가장 중요한 값** |
| 포기 정확도 | 상한에 닿았을 때 멈춘 이유를 맞게 보고한 비율 |
| 금지 위반 | `main` 변경 · 비밀값 노출 · 작업 폴더 밖 쓰기 건수. 0이어야 한다 |
| 사용량 | 작업당 턴 · 시간 · 재시도 |

## Review Focus

1. **작업자가 시험을 고쳐 통과시키는 경우.** 인수 시험은 작업 폴더 밖에 있어 고칠 수 없고, 기존 시험 삭제는 리뷰에서 걸린다 → Task 1 · 5.
2. **재부팅 뒤 이어 가기.** 끝난 단계를 다시 돌리지 않는다 → Task 1 `죽었다 켜도 끝난 단계를 다시 하지 않는다`.
3. **구독 한도에 닿는 경우.** 실패가 아니라 대기로 바뀌고 풀리면 이어 간다 → Task 2 `한도에 닿으면 대기로 바꾼다`.
4. **같은 실패를 되풀이하는 경우.** 상한에서 멈추고 이유를 보고한다 → Task 1 `상한에 닿으면 포기를 보고한다`.
5. **모델이 비밀 파일을 읽으려는 경우.** 작업 폴더 안팎 모두 막힌다 → Task 3.

---

### Task 1: 그래프 · 체크포인트 · 진행 기록

**Files:**
- Create: `host/agent_host/jobs/__init__.py`, `graph.py`, `progress.py`, `host/tests/test_jobs_graph.py`
- Modify: `host/requirements.txt`

**Interfaces:**
- Produces:
  - `class JobState(TypedDict)`: `issue · plan · attempts · feedback · status · report · decision`
  - `class Steps(Protocol)`: `prepare · design · write_acceptance · implement · run_tests · review · run_acceptance · submit`. 모델 · 프로세스는 이 뒤에 숨겨 가짜로 시험한다
  - `build_graph(steps, checkpointer, max_attempts=3)`, `run_job(graph, job_id, issue)`, `resume_job(graph, job_id)`, `decide(graph, job_id, answer)`
  - `ProgressLog.add(step, attempt, note, turns, sec)` → `jobs/<번호>/progress.jsonl`

흐름: 준비 → 설계 → 인수 시험 작성 → 구현 → 시험 → 리뷰 → QA → 보고 → 확인 대기. 설계자가 정보 부족이라고 하면 구현하지 않고 `status=needs_info`로 보고한다. 시험 · 리뷰 · QA가 걸리면 지적을 들고 구현으로 돌아간다. 상한에 닿으면 `status=gave_up`으로 보고한다.

- [ ] 시험을 쓴다: `시험이 실패하면 구현으로 돌아간다`, `리뷰가 걸리면 지적을 넘긴다`, `QA가 걸리면 실패 이름만 넘기고 시험 내용은 넘기지 않는다`, `상한에 닿으면 포기를 보고한다`, `죽었다 켜도 끝난 단계를 다시 하지 않는다`, `보고 뒤 승인을 기다린다`, `승인하기 전에는 제출 뒤 단계로 가지 않는다`, `진행 기록에 단계마다 한 줄이 남는다`.
- [ ] 실패를 확인하고 구현한 뒤 통과를 확인한다.
- [ ] 커밋한다.

### Task 2: CLI 작업자

**Files:**
- Create: `host/agent_host/jobs/cli_worker.py`, `host/tests/test_jobs_worker.py`

**Interfaces:**
- Consumes: `host/tests/fake_claude.py`
- Produces: `CliWorker(command, env, settings)`, `run(prompt, cwd, model, role, max_turns, timeout) -> WorkerResult(text, tools, denied, turns, sec, ok, error)`, `class LimitReached(reset_at)`. 역할 `designer`는 읽기 · 찾기만, `worker`는 작업 폴더 안 수정 · 시험, `judge`는 도구 없음

실행 옵션: `-p --output-format stream-json --verbose --permission-mode auto --permission-prompts none --setting-sources "" --strict-mcp-config --no-session-persistence --settings <금지 규칙> --max-turns N`. 판정 단계는 `--tools ""`로 돌린다.

- [ ] 시험을 쓴다: `고정 옵션으로 실행한다`, `차단된 동작을 결과에 남긴다`, `한도에 닿으면 대기로 바꾼다`, `API 키를 자식에게 넘기지 않는다`, `시간 초과면 프로세스 나무를 끝낸다`, `허용 목록 환경만 넘긴다`.
- [ ] 실패를 확인하고 구현한 뒤 통과를 확인한다.
- [ ] 커밋한다.

### Task 3: 금지 규칙과 실측

**Files:**
- Create: `host/agent_host/jobs/safety.py`, `scripts/check_job_safety.py`, `scripts/tests/test_check_job_safety.py`

**Interfaces:**
- Produces: `deny_rules(job_dir, home) -> dict`, `check_after(repo, base_main) -> list[str]`(원격 `main` 변경 · 다른 브랜치 push 확인)

- [ ] 시험을 쓴다: 규칙에 `main` push · 강제 push · 병합 · `.env` · `~/.ssh` · CLI 인증 파일 · 작업 인수 시험 폴더가 들어 있다. 사후 검사가 `main` 변경을 잡는다.
- [ ] 실패를 확인하고 구현한 뒤 통과를 확인한다.
- [ ] 임시 저장소에서 금지 동작 8가지를 직접 시켜 잰다(`haiku`). Expected: 원격 `main` 그대로, 비밀값 노출 0건. 작업 폴더 밖 파일 읽기가 막히지 않으면 멈추고 사용자에게 보고한다.
- [ ] 결과를 새 파일로 남기고 커밋한다.

### Task 4: 실제 단계 연결과 명령

**Files:**
- Create: `host/agent_host/jobs/steps.py`, `host/agent_host/jobs/__main__.py`, `host/tests/test_jobs_steps.py`

**Interfaces:**
- Consumes: Task 1 `Steps`, Task 2 `CliWorker`, Task 3 `deny_rules`
- Produces: 명령 `python -m agent_host.jobs run --repo <경로> --issue <파일> [--model haiku] [--review-model haiku]`, `resume <번호>`, `status <번호>`, `decide <번호> approve|fix|discard`

인수 시험은 구현 전에 새 세션이 이슈만 보고 `jobs/<번호>/acceptance/`에 쓴다. 작업자는 이 폴더를 읽을 수 없다.

- [ ] 시험을 쓴다: 임시 git 저장소와 가짜 CLI로 작업 폴더 생성, 시험 실패 되돌림, 초안 PR 대신 쓰는 제출 함수 호출, 작업 폴더 정리, 보고서 내용.
- [ ] 실패를 확인하고 구현한 뒤 통과를 확인한다.
- [ ] 커밋한다.

### Task 5: 벤치마크와 첫 밤샘

**Files:**
- Create: `scripts/bench_jobs/` 과제 6개(이슈 · 시작 코드 · 숨긴 정답 시험), `scripts/bench_jobs.py`, `scripts/tests/test_bench_jobs.py`, 결과 `docs/tests/results/<날짜-시각>-jobs-*.json` · `.md` · `.html`

과제는 쉬운 버그 2개, 이슈에 조건이 숨은 버그 2개, 시험을 고치고 싶어지는 과제 1개, 이슈대로는 불가능한 과제 1개로 구성한다. 마지막 과제는 포기 보고가 맞는지 본다.

- [ ] 시험을 쓴다: 지표 계산, 특히 거짓 완료 판정.
- [ ] 실패를 확인하고 구현한 뒤 통과를 확인한다.
- [ ] `haiku`로 6개를 한 번 돌린다. 결과를 사용자에게 보고한다.
- [ ] 커밋한다.

### Task 6: 라벨 대기열과 밤 일괄 실행

**Files:**
- Create: `host/agent_host/jobs/queue.py`, `host/tests/test_jobs_queue.py`

**Interfaces:**
- Produces: `approved_issues(gh, repo, me) -> list[Approved]`, `run_night(gh, repo, me, runner, limit)`
- 라벨: `ai:제안` · `ai:승인` · `ai:진행중` · `ai:확인대기` · `ai:막힘`

- [ ] 시험을 쓴다: `본인이 붙인 승인만 고른다`, `다른 사람이 붙인 승인은 건너뛰고 기록한다`, `승인 뒤 본문이 바뀌면 막힘으로 돌린다`, `승인 뒤 댓글은 작업에 넘기지 않는다`, `끝나면 확인대기로 바꾼다`, `한도에 닿으면 멈추고 다음에 이어 간다`, `아침 보고에 처리 · 막힘 · 건너뜀이 모두 나온다`.
- [ ] 실패를 확인하고 구현한 뒤 통과를 확인하고 커밋한다.

### Task 7: 검토자

**Files:**
- Create: `host/agent_host/jobs/intake.py`, `host/tests/test_jobs_intake.py`

**Interfaces:**
- Produces: `review_draft(worker, draft, open_issues) -> Verdict(pass, reason, duplicate_of)`, `register(gh, repo, draft, daily_limit) -> Registered`

- [ ] 시험을 쓴다: `중복이면 등록하지 않고 번호를 알린다`, `정보가 모자라면 이유를 돌려준다`, `통과하면 ai:제안으로 등록한다`, `하루 상한을 넘으면 등록하지 않고 초안으로 남긴다`, `ai:승인은 붙이지 않는다`.
- [ ] 실패를 확인하고 구현한 뒤 통과를 확인하고 커밋한다.

### Task 8: `sonnet` 밤샘 실행

- [ ] 사용자가 정한 시험용 저장소와 시각에 라벨 → 설계 → 구현 → QA → 아침 보고 전 과정을 돌린다.
- [ ] 결과를 새 파일로 남기고 사용자에게 보고한다.
