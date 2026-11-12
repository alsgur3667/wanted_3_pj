# 자동화 작업 1단계: 실행 기록 층 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans 로 한 작업씩 진행한다. 단계는 체크박스(`- [ ]`)로 표시한다.

**목표:** 자동화 작업을 명령으로 돌려도 도구 사용 · 응답 원문 · 토큰 · 문제 · 실행 단위 기록이 남고, 실행마다 보고서가 자동으로 생겨 기록만으로 원인을 되짚을 수 있다.

**구조:** 기록을 쓰는 `records.py` 와 읽어서 숫자와 보고서를 만드는 `report.py` 를 새로 둔다. `CliWorker` 는 관찰자에게 줄과 도구 사건을 넘기고, `JobSteps` · `ProgressLog` · `run_night` 는 정해진 지점에서 기록을 부른다. 화면과 통합 브랜치는 다음 단계다.

**기술:** Python 3.12, 표준 라이브러리, 기존 `Scrubber` · `SECRET_TEXT`, pytest, `tests/fake_claude.py`.

**설계:** `docs/superpowers/specs/2026-11-06-automation-ui-design.md` 의 «실행 기록» 절.

## 지켜야 할 것

- 기록을 쓰지 못해도 작업을 멈추지 않는다. 실패는 세어 두었다가 보고서에 «기록 일부 없음»으로 밝힌다.
- 모든 기록은 파일에 쓰기 전에 가린다: 홈 경로, 사용자 이름, 로그인 메일, `SECRET_TEXT` 에 맞는 글자.
- 인수 시험이 들어 있는 호출(`acceptance`, `arbitrate`)의 원문과 도구 기록은 작업이 끝나기 전까지 작업자가 읽지 못하는 곳에 둔다. 작업 폴더가 `job_dir` 안에 있어 `job_dir` 은 안전한 곳이 아니다.
- 표준 라이브러리만 쓴다. 기존 시험의 가짜 작업자(`run(prompt, cwd, model, role, max_turns, timeout)`)는 그대로 동작해야 한다.
- 기존 파일 형식(`progress.jsonl`, `calls.jsonl` 의 기존 칸)은 바꾸지 않고 칸만 더한다.

## 파일 구조

| 파일 | 맡는 일 |
|---|---|
| `host/agent_host/jobs/records.py`(새) | `Masker`, `JobRecords`, `RunRecords`, `classify_step` |
| `host/agent_host/jobs/report.py`(새) | `build_metrics`, `render_report`, `write_report` |
| `host/agent_host/jobs/cli_worker.py` | `observer` 인자, 토큰 읽기 |
| `host/agent_host/jobs/steps.py` | `_call` 이 기록을 쓰고, 끝날 때 비공개 기록을 옮긴다 |
| `host/agent_host/jobs/progress.py` | 실패 줄을 문제 기록으로도 남긴다 |
| `host/agent_host/jobs/queue.py` | `on_event` 로 실행 사건을 알린다 |
| `host/agent_host/jobs/safety.py` | 비공개 폴더 금지 규칙 |
| `host/agent_host/jobs/__main__.py` | 실행 ID, `report` 명령 |
| `host/tests/test_jobs_records.py` · `test_jobs_report.py`(새) | 새 시험 |

## 기록 형식

- `tools.jsonl` 한 줄: `{"at","call","role","step","id","tool","target","event":"start"|"end","ok","sec"}`. `target` 은 파일 경로나 명령 앞 200자다.
- `problems.jsonl` 한 줄: `{"at","kind","step","attempt","summary","call","handled"}`. 오판 표시는 `{"at","misjudged":<줄 번호>,"note"}` 로 덧붙인다.
- `calls.jsonl` 에 더하는 칸: `"call"`(작업 안 호출 번호), `"input_tokens"`, `"output_tokens"`, `"cache_read_tokens"`, `"cache_write_tokens"`.
- `run.json`: `{"id","repo","status":"running"|"done"|"stopped"|"crashed","pid","heartbeat","started_at","ended_at","start_commit","runner_commit","models","issues":[...],"jobs":{"<번호>":"<작업ID>"}}`.
- `events.jsonl` 한 줄: `{"at","kind","issue","note"}`. kind 는 `run_start`, `job_start`, `job_end`, `limit_wait`, `run_end`, `crash` 다.

## 작업 1: 가리기와 안전한 기록 쓰기

**파일:** 새 `records.py`, 새 `tests/test_jobs_records.py`

**만드는 것:**
- `Masker(values)`, `.clean(text) -> str`. `Scrubber.clean` 위에 `SECRET_TEXT` 를 더 가린다.
- `default_masker(home=Path.home(), env=os.environ) -> Masker`. 홈 경로, `USERNAME`, `USER` 를 넣는다. 세 글자 미만 값은 넣지 않는다.
- `JobRecords(job_dir, private_dir, masker)`: `.add_problem(kind, step, attempt, summary, call=None, handled="")`, `.tool(row, private=False)`, `.transcript_writer(call, private=False) -> callable(line)`, `.publish_private()`, `.failures: int`.

- [ ] **시험을 쓴다**

```python
def test_기록은_쓰기_전에_가린다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker(["C:\\Users\\me"]))
    rec.add_problem("cli_error", "implement", 1, r"C:\Users\me\x 실패 ghp_" + "a" * 30)
    text = (tmp_path / "job" / "problems.jsonl").read_text(encoding="utf-8")
    assert "Users" not in text and "ghp_" not in text

def test_기록을_못_써도_예외를_내지_않고_센다(tmp_path):
    blocked = tmp_path / "job"
    blocked.write_text("파일이 폴더 자리를 막는다", encoding="utf-8")
    rec = JobRecords(blocked, tmp_path / "private", Masker([]))
    rec.add_problem("crash", "qa", 1, "x")
    assert rec.failures == 1

def test_비공개_원문은_끝난_뒤에야_작업_폴더로_옮긴다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker([]))
    rec.transcript_writer(3, private=True)('{"secret":"test code"}\n')
    assert not list((tmp_path / "job").rglob("3.jsonl"))
    rec.publish_private()
    assert "test code" in (tmp_path / "job" / "transcript" / "3.jsonl").read_text(encoding="utf-8")
    assert not (tmp_path / "private" / "transcript").exists()

def test_원문은_호출당_상한을_넘으면_잘렸다고_적는다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker([]), transcript_limit=50)
    w = rec.transcript_writer(1)
    for _ in range(10):
        w("x" * 20 + "\n")
    text = (tmp_path / "job" / "transcript" / "1.jsonl").read_text(encoding="utf-8")
    assert len(text) < 200 and "잘림" in text
```

- [ ] **실패를 확인한다.** `pytest tests/test_jobs_records.py -q` → import 실패.
- [ ] **구현한다.** 원문 상한 기본값은 `TRANSCRIPT_LIMIT = 20_000_000`. 쓰기는 줄마다 파일을 열어 덧붙여, 죽어도 앞 줄이 남게 한다. 모든 쓰기를 `try/except OSError` 로 감싸 `failures` 를 올린다. 비공개 폴더가 없으면 만들고, `publish_private` 는 파일 단위로 옮긴다(같은 번호가 있으면 뒤에 붙인다).
- [ ] **통과를 확인하고 커밋한다.** `fix` 가 아닌 `feat(jobs): 기록을 가려서 안전하게 쓴다`.

## 작업 2: CLI 작업자가 줄과 도구를 알린다

**파일:** `cli_worker.py`, `tests/test_jobs_worker.py`, 필요하면 `tests/fake_claude.py`

**만드는 것:**
- `CliWorker.run(prompt, cwd, model, role, max_turns, timeout=1800, observer=None)`
- `observer.line(text: str)`: 표준 출력 한 줄마다. `observer.tool_start(id, name, input)`, `observer.tool_end(id, ok)`. 관찰자 오류는 삼켜서 작업에 영향을 주지 않는다.
- `WorkerResult.usage: dict`: `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`. 결과 사건의 `usage` 에서 읽고 없으면 빈 사전이다.
- 클래스 속성 `CliWorker.accepts_observer = True`.

- [ ] **시험을 쓴다.** 가짜 CLI 대본에 `assistant` 의 `tool_use`(id `t1`, name `Read`), `user` 의 `tool_result`(`tool_use_id: t1`), `usage` 가 든 `result` 를 넣는다. 관찰자가 원문 줄 수, 시작 · 끝 순서, `is_error` 일 때 `ok=False` 를 받는지 본다. 관찰자가 예외를 내도 `result.ok` 가 참인 시험을 하나 더 쓴다. 토큰 값은 `usage` 칸으로 검사한다.
- [ ] **실패를 확인한다.**
- [ ] **구현한다.** 기존 `run` 의 읽기 반복 안에서 부른다. 허용되지 않은 도구로 멈추는 동작은 그대로 둔다.
- [ ] **통과를 확인한다.** `pytest tests/test_jobs_worker.py -q`
- [ ] **커밋한다.** `feat(jobs): CLI 도구 사용과 토큰을 관찰자에게 알린다`

## 작업 3: 단계가 호출 · 도구 · 원문을 남긴다

**파일:** `steps.py`, `safety.py`, `__main__.py`, `tests/test_jobs_steps.py`, `tests/test_jobs_safety.py`

**만드는 것:**
- `JobSteps(..., records: JobRecords | None = None)`. 없으면 `job_dir` 과 `job_dir.parent / "private" / job_id` 로 만든다.
- `_call` 은 호출 번호를 늘리고, `accepts_observer` 가 있는 작업자에만 `observer` 를 넘긴다. `step in ("acceptance", "arbitrate")` 이면 비공개로 쓴다.
- `_call` 은 `r.denied` 마다 `denied`, `r.error` 면 `cli_error` 또는 시간 초과 글이면 `timeout`, `LimitReached` 면 `limit` 문제를 남기고 예외를 다시 낸다.
- `submit` 끝에서 `records.publish_private()`.
- `deny_rules(job_dir, home, repo, private_dir=None)` 이 비공개 폴더의 읽기 · 고치기를 막는다. `BLOCKED_IN_COMMAND` 에 `private` 폴더 이름 조각을 더한다.

- [ ] **시험을 쓴다.**

```python
def test_작업_중에는_작업자가_인수_시험_원문을_볼_수_없다(world):
    seen = []
    class Spy(ObservingWorker):    # 가짜 작업자가 관찰자에게 프롬프트를 원문으로 흘린다
        def run(self, prompt, cwd, model, role, max_turns, timeout=1800, observer=None):
            if role == "worker":
                seen.append("discount(1000, 150)" in "".join(p.read_text(encoding="utf-8", errors="ignore") for p in world["job"].rglob("*") if p.is_file() and ".git" not in p.parts))
            return super().run(prompt, cwd, model, role, max_turns, timeout, observer)
    _, g, _ = make(world, Spy())
    run_job(g, "7", ISSUE)
    assert seen and not any(seen)
    assert "discount(1000, 150)" in (world["job"] / "transcript" / "2.jsonl").read_text(encoding="utf-8")
```

호출 번호가 이어지는지, `calls.jsonl` 에 토큰 칸이 있는지, `tools.jsonl` 에 시작과 끝이 쌍으로 있는지, 차단된 동작이 `denied` 문제로 남는지, `LimitReached` 가 `limit` 문제를 남기고 그대로 올라가는지 시험한다. `deny_rules` 에 비공개 폴더가 들어가는지 시험한다. 기존 가짜 작업자가 그대로 도는지는 기존 시험이 본다.

- [ ] **실패를 확인한다.**
- [ ] **구현한다.** `open_graph` 는 `private_dir=home / "private" / job_id` 를 만들어 `deny_rules` 와 `JobRecords` 에 넘긴다.
- [ ] **통과를 확인한다.** `pytest tests/test_jobs_steps.py tests/test_jobs_attacks.py tests/test_jobs_safety.py -q`. 약 20분 걸리므로 백그라운드로 돌린다.
- [ ] **커밋한다.** `feat(jobs): 호출마다 도구 · 원문 · 토큰 · 문제를 기록한다`

## 작업 4: 단계 실패를 문제로 분류한다

**파일:** `progress.py`, `records.py`, `graph.py`, `__main__.py`, 시험

**만드는 것:**
- `classify_step(step, note) -> str | None`: `test`→`test_fail`, `review`→`review_fix`, `qa`→`qa_unknown`, `implement`→`cli_error`, `give_up`→`None`. 알 수 없으면 `None`.
- `ProgressLog(job_dir, records=None)`: `ok is False` 인 줄을 분류해 `add_problem` 한다. 요약은 `note` 앞 600자다.
- `arbitrate` 줄은 `ok` 와 상관없이 `시험을 다시 썼다` · `시험이 틀렸다고` 로 시작하면 `qa_test`, `코드 쪽` 이면 `qa_code` 를 남긴다.
- `report` 노드가 끝 상태를 `handled` 와 별개로 `events` 에 넘기지 않는다. `handled` 는 보고서를 만들 때 뒤 줄로 계산한다.
- 작업 실행 중 예외는 `make_night_runner` 가 잡아 `crash` 또는 메시지에 git · gh 가 있으면 `git_error` · `github_error` 를 남기고 다시 낸다.

- [ ] **시험을 쓴다.** 끝내 못 고치는 작업에서 `qa_unknown` 3건과 판정의 `qa_code`, 시험을 다시 쓴 작업에서 `qa_test`, 리뷰 반려에서 `review_fix`, 프로젝트 시험 실패에서 `test_fail` 이 남는지 본다. QA 문제 요약에 시험 코드가 없는지 본다(`discount(1000, 150)` 없음). 성공한 작업에는 문제가 없는지 본다.
- [ ] **실패를 확인한다.**
- [ ] **구현한다.**
- [ ] **통과를 확인하고 커밋한다.** `feat(jobs): 단계 실패를 문제 종류로 분류해 남긴다`

## 작업 5: 실행 단위 기록

**파일:** `records.py`, `queue.py`, `__main__.py`, 시험

**만드는 것:**
- `RunRecords(home, run_id, masker)`: `.start(repo, models, start_commit, runner_commit)`, `.beat()`, `.event(kind, issue=None, note="")`, `.link_job(number, job_id)`, `.finish(status)`. `run.json` 은 임시 파일에 쓰고 바꿔치기해 반쯤 쓴 파일이 없게 한다.
- `run_night(..., on_event=None)`: `job_start`, `job_end`(결과 상태), `limit_wait`(풀리는 시각), `crash`.
- `night()` 은 실행 ID `YYYYMMDD-HHMMSS-<4자>` 를 만들고, 15초 주기 스레드로 `beat()` 을 부르고, 끝에 `finish` 와 보고서를 쓴다. 강제 종료된 실행은 `status: running` 으로 남고, 다음 실행이 프로세스가 없음을 보면 `crashed` 로 고친다(`mark_dead_runs(home)`).
- `make_night_runner` 는 `job_id` 를 `link_job` 한다.

- [ ] **시험을 쓴다.** 가짜 `gh` 로 이슈 2개를 돌려 `run.json` · `events.jsonl` 순서와 작업 연결을 본다. 한도 대기 사건, 러너 예외의 `crash` 사건을 본다. 살아 있지 않은 프로세스 번호의 실행이 `crashed` 가 되고, 살아 있는 번호(현재 프로세스)는 그대로인지 본다. `run.json` 읽기가 언제나 유효한 JSON 인지 쓰기를 여러 번 하며 본다.
- [ ] **실패를 확인한다.**
- [ ] **구현한다.** 기존 `reports/` 보고는 그대로 둔다.
- [ ] **통과를 확인하고 커밋한다.** `feat(jobs): 실행 단위로 상태와 사건을 기록한다`

## 작업 6: 실행 보고서와 숫자

**파일:** 새 `report.py`, `__main__.py`, 새 `tests/test_jobs_report.py`

**만드는 것:**
- `build_metrics(run_dir, jobs_home) -> dict`: 실행 시간, 이슈별 상태 · 시도 · 시간 · 호출 · 턴 · 토큰, 역할 · 모델별 호출 · 평균 시간 · 토큰, 문제 종류별 수, 기록 실패 수, 첫 시도 통과 수.
- `render_report(run, metrics, problems) -> str`: 결론, 이슈별 결과, 문제와 원인, 성능, 실행 조건 순서의 markdown. 요청 · 계획 · 총괄 제안 칸은 파일이 있을 때만 넣는다(4단계에서 채운다).
- `write_report(run_dir, jobs_home)`: `report.md`, 같은 이름의 `report.html`, `metrics.json`, `runs/index.jsonl` 한 줄. 같은 실행을 다시 만들면 index 를 중복하지 않는다.
- `python -m agent_host.jobs report <실행ID>`: 언제든 다시 만든다.
- 보고서 작성 실패가 실행의 끝 상태를 바꾸지 않는다.

- [ ] **시험을 쓴다.** 손으로 만든 기록 폴더로 숫자를 정확히 검사한다(호출 3회 · 토큰 합, 첫 시도 통과 1, 문제 종류별 수). 토큰이 없는 옛 작업에서 토큰을 «기록 없음»으로 쓰는지, 기록 일부가 깨진 줄이 있어도 보고서가 나오고 «기록 일부 없음»을 밝히는지, html 이 글자를 이스케이프하는지 본다.
- [ ] **실패를 확인한다.**
- [ ] **구현한다.** html 은 표 · 제목 · 목록만 옮기는 작은 변환기로 만들고, 스타일은 파일 안에 넣는다. 외부 글꼴을 쓰지 않는다.
- [ ] **통과를 확인하고 커밋한다.** `feat(jobs): 실행 보고서와 숫자를 자동으로 만든다`

## 작업 6-1: 보낸 프롬프트를 호출 전에 남긴다

**파일:** 새 `prompts.py`, `steps.py`, `records.py`, 시험

**이유:** CLI 출력에는 보낸 프롬프트가 나오지 않는다(2.1.314 에서 확인). 호출이 멈추거나 죽어도 무엇을 보냈는지 남아야 한다.

**만드는 것:**
- `Prompt(name)`, `.fixed(text)`, `.data(part, text)`, `.text`, `.version`, `.parts`. `version` 은 고정 글만 합친 sha256 앞 12자다. 이슈 · 계획 · 지적 같은 자료가 바뀌어도 버전은 그대로이고, 틀을 고치면 저절로 바뀐다. 사람이 올리는 번호를 쓰지 않아 빠뜨릴 일이 없다.
- `parts` 한 칸: `{"part","kind":"fixed"|"data","chars","sha256"}`. 잘린 자료는 `"cut_from": 원래 글자 수` 를 더한다.
- 다섯 호출 지점(`design`, `acceptance`, `implement`, `review`, `arbitrate`)을 `Prompt` 로 옮긴다. **보내는 글은 한 글자도 바뀌지 않아야 한다.**
- `JobRecords.save_prompt(call, prompt, private)`: 호출 전에 `prompts/<호출>.txt` 를 쓴다. `AGENT_JOBS_SAVE_PROMPTS=0` 이면 본문만 빼고 해시와 조각은 남긴다.
- `calls.jsonl` 에 `prompt_template`, `prompt_version`, `prompt_sha256`, `prompt_chars`, `prompt_parts`, `prompt_saved` 를 더한다. 호출이 끝나기 전에도 볼 수 있게 `call_start` 줄을 `spans.jsonl` 에 쓴다.

**시험:** 옮기기 전후 프롬프트 글자가 같다(가짜 작업자가 받은 글 비교). 고정 글을 바꾸면 버전이 바뀌고 자료를 바꾸면 안 바뀐다. 호출 도중 예외가 나도 프롬프트 파일이 있다. 인수 시험이 든 호출의 프롬프트는 작업 중 `job_dir` 에 없고 끝난 뒤 옮겨진다. 가리기가 적용된다. 설정을 끄면 본문이 없고 해시는 있다.

## 작업 6-2: 나무 구조와 호출 조건

**파일:** `records.py`, `steps.py`, `cli_worker.py`, `graph.py`, 시험

**만드는 것:**
- `spans.jsonl` 한 줄: `{"at","trace_id","span_id","parent_span_id","kind":"run"|"job"|"step"|"call"|"chat"|"tool","name","event":"start"|"end","ok","sec", ...}`. 칸 이름은 OpenTelemetry GenAI 규약에 맞춰 `gen_ai.operation.name`(`invoke_agent` · `chat` · `execute_tool`), `gen_ai.agent.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.conversation.id`, `gen_ai.tool.name`, `gen_ai.tool.call.id`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` 를 쓴다. 규약이 개발 단계라 `schema: 1` 로 표시한다.
- `trace_id` 는 작업 ID, 부모는 단계 → 호출 → 모델 응답 · 도구 순서다.
- 호출 조건: 인자(프롬프트 제외), 금지 규칙 sha256, 작업 폴더, 그 시점 커밋, `session_id`, 첫 `request_id`.
- 관찰자에 `meta(event)` 를 더해 `system` · `assistant` · `result` 사건에서 세션 · 요청 · 응답별 토큰, `total_cost_usd`, `duration_api_ms` 를 읽는다.
- 도구 기록에 `parent_tool_use_id`(하위 에이전트), 결과 크기, 허용 · 차단 구분, 원문의 줄 위치를 더한다.

**시험:** 가짜 CLI 대본으로 나무를 복원해 부모가 모두 있고 고아가 없다. 재시작 뒤에도 구간 ID 가 겹치지 않는다. 메시지 사건이 없어도 호출 구간은 끝난다. 큰 입력이 잘린다.

## 작업 6-3: 에이전트 넘김 기록

**파일:** `records.py`, `steps.py`, 시험

**만드는 것:** `handoffs.jsonl` 한 줄: `{"at","from","to","reason","artifact","attempt","chars","sha256","prompt_call"}`.
- 이슈 → 설계, 이슈 → 인수 시험, 계획 → 구현, 시험 실패 · 리뷰 지적 · QA 이름 → 구현, 변경 → 리뷰, 시험 실패 → 판정, 판정 → 인수 시험 또는 구현.
- `reason` 은 `plan`, `test_fail`, `review_fix`, `qa_fail`, `arbitrate_test`, `arbitrate_code`, `retry_request` 다.

**시험:** 리뷰 지적 뒤 구현 2회차의 프롬프트 조각 `feedback` 해시가 넘김 기록의 해시와 같다. 넘김 기록에 인수 시험 코드가 없다.

## 작업 6-4: 보고서에 넣는다

`report.py`: 프롬프트 틀 버전별 호출 · 토큰 · 지적 수, 가장 큰 프롬프트 조각, 재시도 때 넘어간 말, 비용 참고값. 구독은 실제 청구액이 아니라고 적는다. `metrics.json` 에 같은 값을 넣는다.

## 작업 7: 실제로 돌려 확인한다

- [ ] 작업 시험 전체와 호스트 전체를 돌린다. 기존 `test_safety` 실패 외에 새 실패가 없어야 한다.
- [ ] 시험 저장소에서 실제 이슈 1개를 돌린다. 3D 작업과 겹치지 않을 때 한다.
- [ ] 기록만으로 확인한다: 쓴 도구와 대상, 토큰, 문제 종류, 응답 모델. 비밀값 낱말과 홈 경로를 전체 기록에서 찾아 없어야 한다.
- [ ] 강제 종료를 한 번 넣어 `crashed` 표시와 이어 가기 뒤 기록이 이어지는지 본다.
- [ ] 결과를 `docs/tests/results/` 에 새 파일(json · md · html)로 남기고 커밋한다.
- [ ] 브랜치 전체를 독립 검토자에게 맡기고, 중요한 지적을 시험부터 고친다.

## 구현하며 정한 것

- **비공개 폴더 이름:** 금지 규칙에서 낱말로 막을 수 있게 `private` 대신 `.job-private` 로 했다. `private` 은 코드에 흔해 명령을 잘못 막는다.
- **`implement` 는 분류에서 뺐다:** 작업자 호출 실패는 `_call` 이 `cli_error` · `timeout` 으로 이미 남긴다. 두 번 세지 않는다.
- **`limit_stop` 사건을 더했다:** 기다리는 경우와 멈추는 경우를 구분해야 화면이 다르게 보여 줄 수 있다.
- **상태 판단은 프로세스 번호로 한다:** `mark_dead_runs` 는 살아 있음 표시 시각이 아니라 프로세스 존재로 본다. 시각은 화면의 «응답 없음» 판단에 쓴다.
- **시험 저장소의 관찰(11/06 #23):** 인수 시험 다시 쓰기 2회를 다 쓰면 남은 실패가 시험 탓이어도 작업자가 시도를 소진하고 포기한다. 이 단계에서는 고치지 않고 3단계 전에 다시 본다.

## 다루지 않는 것

화면과 읽기 API(2단계), 통합 브랜치 · 동시 실행(3단계), 시작 창 · 총괄(4단계), 재시도 · 병합(5단계), 기록 탭 · 오판 표시 API · 보관 정리(6단계). 동시 실행 전까지 작업은 하나씩 도므로 잠금은 넣지 않는다.

## 검토 때 특히 볼 것

- 작업자가 비공개 폴더에 닿는 다른 길: 상대 경로 명령, 작업 폴더의 심볼릭 링크.
- 큰 출력: 한 줄이 아주 긴 원문, 도구 입력이 큰 경우 `target` 자르기와 메모리 사용.
- 가리기의 빈틈: JSON 이스케이프된 경로, 대소문자가 다른 경로, 두 조각에 걸친 토큰(줄 단위로 가리므로 줄을 넘는 경우).
- 기록이 판정에 끼어드는지: 기록 실패 · 관찰자 오류가 작업 결과를 바꾸면 안 된다.
- 재시작 뒤 호출 번호: 이어 갈 때 번호가 겹쳐 원문을 덮어쓰면 안 된다.
