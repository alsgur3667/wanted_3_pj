# 상용 API 호출 기록 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 호스트가 OpenAI 로 바로 부른 모델 호출을 게이트웨이 `calls` 표에 남긴다. 보내지 못하면 호스트에 모아 두었다가 다시 보내고, 서버는 같은 기록을 한 번만 넣는다.

**Architecture:** 게이트웨이에 `uid` 칸과 `POST /log` 를 더한다. 호스트는 새 모듈 `call_log.py` 의 `RecordingLLM` 으로 모델 연결을 감싸 호출마다 기록 한 줄을 만들고, `CallLogSender` 가 보내기 · 대기 파일 · 다시 보내기를 맡는다.

**Tech Stack:** Python 3.13 · FastAPI · httpx · sqlite3 · pytest(호스트 `host/.venv`)

**Spec:** `docs/superpowers/specs/2026-10-29-direct-call-log-design.md`

## Global Constraints

- 기록 실패가 모델 호출 · 답을 막지 않는다(게이트웨이 «지킬 것»과 같다).
- 가리기 · 길이는 게이트웨이 `mask` 규칙: prompt_head · reply_head 앞 500자, error 300자.
- 한 번에 보내는 기록 500개까지(`POST /log` 는 넘으면 413).
- 대기 파일 보관 30일(`GATEWAY_KEEP_DAYS` 기본값과 같다).
- 다시 보내는 주기 5분.
- 저장소 문서는 문어체(`~다`), 키 값은 어느 파일에도 적지 않는다.

## Review Focus

1. 서버가 답하지 않을 때(연결 시간 초과) 호출이 끝날 때마다 기다리면 답이 늦어진다 → 보내기는 뒤에서(`asyncio.create_task`) 하고 시간 제한(5초)을 둔다. Task 3 시험 `test_send_does_not_block_stream`.
2. 같은 대기 파일을 「호출 끝 보내기」와 「5분마다 다시 보내기」가 동시에 고치면 기록이 사라진다 → 잠금 하나. Task 3 시험 `test_concurrent_flush_keeps_every_record`.
3. 대기 파일 한 줄이 깨졌을 때(쓰다가 꺼짐) 다시 보내기 전체가 멈추면 안 된다 → 깨진 줄은 버리고 나머지를 보낸다. Task 3 시험 `test_broken_line_is_dropped`.
4. 도구 호출만 있는 응답(글 없음)도 첫 조각 시간과 기록이 남아야 한다 → Task 2 시험 `test_tool_only_reply_records_ttft`.
5. 모델 호출이 중간에 실패해도(`LLMError`) 기록이 남고 예외는 그대로 올라가야 한다 → Task 2 시험 `test_failed_call_is_recorded_and_reraised`.

---

### Task 1: 게이트웨이 `uid` 칸 · `POST /log`

**Files:**
- Modify: `server/gateway/app.py`(SCHEMA · `Recorder` · `create_app`)
- Test: `server/tests/test_gateway_log.py`(새)

**Interfaces:**
- Produces: `POST /log` — 몸통 `list[dict]`(칸: `uid` 필수, `ts` 필수, 나머지는 `CallInfo` 칸 이름). 응답 `{"added": int, "skipped": int, "uids": list[str]}`. 500개 초과 413, `uid` · `ts` 빠진 줄이 있으면 422
- Produces: `Recorder.write_many(rows: list[dict]) -> tuple[int, int]`(added, skipped)

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_log_inserts_rows(tmp_path):            # added 2, calls 에 2줄, model 이 gpt-5.6-luna
def test_same_uid_twice_is_skipped(tmp_path):    # 두 번째 응답 added 0 · skipped 1, 줄은 1개
def test_log_masks_secret_in_prompt_head(tmp_path):  # "sk-" 키가 든 prompt_head → "[가림]"
def test_old_db_without_uid_gets_column(tmp_path):   # uid 칸 없는 calls 표를 미리 만든 뒤 create_app → uid 칸 생김, 원래 줄 그대로
def test_too_many_rows_is_413(tmp_path):        # 501줄 → 413, 아무것도 안 들어감
def test_row_without_uid_is_422(tmp_path):
```

- [ ] **Step 2: 시험을 돌려 실패를 본다**

Run: `cd server && ../host/.venv/Scripts/python.exe -m pytest tests/test_gateway_log.py -q`
Expected: FAIL(404 또는 `uid` 칸 없음)

- [ ] **Step 3: 구현한다**

SCHEMA 에 `uid TEXT` 를 더하고 `CREATE UNIQUE INDEX IF NOT EXISTS calls_uid ON calls(uid) WHERE uid IS NOT NULL`. `Recorder.__init__` 에서 `PRAGMA table_info(calls)` 로 `uid` 가 없으면 `ALTER TABLE calls ADD COLUMN uid TEXT` 후 색인. `write_many` 는 `write` 와 같은 가리기를 거쳐 `INSERT OR IGNORE`, `changes()` 로 added 를 센다. 몸통의 모르는 칸은 버린다.

- [ ] **Step 4: 시험을 돌려 통과를 본다**

Run: `cd server && ../host/.venv/Scripts/python.exe -m pytest tests/test_gateway_log.py tests/test_gateway.py tests/test_gateway_hardening.py -q`
Expected: PASS(기존 게이트웨이 시험 포함)

- [ ] **Step 5: 커밋**

```bash
git add server/gateway/app.py server/tests/test_gateway_log.py
git commit -m "feat(gateway): POST /log — 호스트가 보낸 상용 API 호출 기록을 uid 로 한 번만 넣는다"
```

### Task 2: 호스트 `RecordingLLM`

**Files:**
- Create: `host/agent_host/call_log.py`
- Test: `host/tests/test_call_log.py`

**Interfaces:**
- Consumes: `agent_host.llm.TurnEnd`(`text` · `tool_calls` · `usage`), `LLMError`
- Produces: `class RecordingLLM(llm, sink: Callable[[dict], None], client: str)` — `stream(messages, tools, meta=None)` 는 감싼 모델의 조각을 그대로 내보내고, 끝나면(성공 · 실패 모두) `sink(row)` 를 한 번 부른다. 그 밖의 속성은 감싼 모델 것(`__getattr__`)
- Produces: 기록 `row` 칸 — `uid`(uuid4 hex) · `ts`(UTC ISO) · `client` · `account` · `role` · `task` · `conversation`(meta, 없으면 «모름») · `path="chat/completions"` · `model`(llm.model) · `prompt_tokens` · `completion_tokens` · `ttft_ms` · `total_ms` · `status`(`ok` | `error`) · `error` · `prompt_head` · `reply_head`(각 500자)

- [ ] **Step 1: 실패하는 시험을 쓴다** — `FakeLLM` 으로

```python
def test_stream_parts_pass_through_unchanged():   # 조각 목록이 감싸지 않은 것과 같다
def test_row_has_meta_tokens_and_heads():         # meta 칸 · usage 토큰 · 마지막 user 메시지 · 답 글
def test_tool_only_reply_records_ttft():          # 글 없이 도구 호출만 → ttft_ms 가 숫자, reply_head ""
def test_failed_call_is_recorded_and_reraised():  # LLMError → row status "error", 예외가 그대로 올라감
def test_sink_failure_does_not_break_stream():    # sink 가 예외를 내도 조각은 끝까지
```

- [ ] **Step 2: 시험을 돌려 실패를 본다**

Run: `cd host && .venv/Scripts/python.exe -m pytest tests/test_call_log.py -q`
Expected: FAIL(모듈 없음)

- [ ] **Step 3: `RecordingLLM` 을 구현한다** — prompt_head 는 게이트웨이 `_prompt_text` 와 같은 규칙(마지막 user 메시지, 목록이면 text 를 잇고 이미지는 «[이미지]»)

- [ ] **Step 4: 시험을 돌려 통과를 본다** — 같은 명령, Expected: PASS

- [ ] **Step 5: 커밋** — `feat(host): RecordingLLM — 상용 API 호출마다 게이트웨이와 같은 기록 한 줄`

### Task 3: 호스트 `CallLogSender` · 대기 파일

**Files:**
- Modify: `host/agent_host/call_log.py`
- Test: `host/tests/test_call_log.py`

**Interfaces:**
- Produces: `class CallLogSender(url: str, outbox: Path, http: httpx.AsyncClient | None = None, keep_days: int = 30, timeout: float = 5.0)`
  - `submit(row: dict) -> None` — 대기 파일에 붙이고 뒤에서 `flush()` 를 건다(부르는 쪽을 기다리게 하지 않는다)
  - `async flush() -> int` — 대기 파일을 500개씩 `POST {url}/log`. 응답 `uids` 에 든 줄만 지운다. 4xx 면 보낸 묶음을 지우고 로그. 5xx · 연결 실패면 그대로 둔다. 30일 지난 줄 · 깨진 줄은 버린다. 돌려주는 값은 지운 줄 수
  - `async run_forever(every: float = 300)` — 켤 때 한 번, 그 뒤 5분마다 `flush()`

- [ ] **Step 1: 실패하는 시험을 쓴다** — `httpx.MockTransport` 로 서버 흉내

```python
def test_flush_sends_and_removes_accepted(tmp_path):       # 2줄 → 서버 uids 2개 → 파일 비움
def test_server_down_keeps_outbox(tmp_path):               # ConnectError → 파일 그대로
def test_only_returned_uids_are_removed(tmp_path):         # 서버가 uids 1개만 → 1줄 남음
def test_4xx_drops_batch(tmp_path):                        # 422 → 파일 비움
def test_old_rows_are_dropped(tmp_path):                   # ts 31일 전 → 안 보내고 지움
def test_broken_line_is_dropped(tmp_path):                 # 깨진 JSON 줄 + 정상 1줄 → 정상 1줄만 보냄
def test_batches_of_500(tmp_path):                         # 1,001줄 → 요청 3번
def test_concurrent_flush_keeps_every_record(tmp_path):    # flush 두 개 동시 + submit → 잃는 줄 없음, 서버에 중복 없이
def test_send_does_not_block_stream(tmp_path):             # 서버가 느려도 submit 은 바로 돌아온다
```

- [ ] **Step 2: 시험을 돌려 실패를 본다** — Expected: FAIL(`CallLogSender` 없음)
- [ ] **Step 3: 구현한다** — 대기 파일 고치기는 `asyncio.Lock` 하나 안에서. 남길 줄은 임시 파일에 쓴 뒤 바꿔 넣는다(`os.replace`)
- [ ] **Step 4: 시험을 돌려 통과를 본다** — Expected: PASS
- [ ] **Step 5: 커밋** — `feat(host): CallLogSender — 보내지 못한 호출 기록은 모아 두었다가 다시 보낸다`

### Task 4: 호스트에 연결 · 설정

**Files:**
- Modify: `host/agent_host/call_log.py`(`call_log_from_env`) · `host/agent_host/__main__.py` · `host/.env.example`
- Modify: `docs/demo/README.md`(«시연 모델» 절에 기록 설정 한 단락)
- Test: `host/tests/test_call_log.py`

**Interfaces:**
- Produces: `call_log_from_env(env: Mapping[str, str], llm, db_path: Path) -> tuple[llm_or_wrapped, CallLogSender | None]` — `OPENAI_BASE_URL` 이 비어 있고 `CALL_LOG_URL` 이 있을 때만 감싼다. 대기 파일은 `db_path.parent / "call-outbox.jsonl"`, client 는 `AGENT_HOST_CLIENT`(없으면 `local-host`)

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_wraps_only_when_direct_and_url_set(tmp_path):   # BASE_URL 비고 CALL_LOG_URL 있음 → RecordingLLM, sender
def test_gateway_route_is_not_wrapped(tmp_path):         # BASE_URL 있음 → 원래 llm, None
def test_no_url_is_not_wrapped(tmp_path):                # CALL_LOG_URL 없음 → 원래 llm, None
```

- [ ] **Step 2: 실패를 본다** · **Step 3: 구현한다**(`__main__` 은 감싼 llm 을 `create_app` 에 넘기고, 앱 lifespan 에서 `sender.run_forever()` 를 띄운다) · **Step 4: 호스트 시험 전체를 돌린다**

Run: `cd host && .venv/Scripts/python.exe -m pytest -q`
Expected: 지금과 같은 수 + 새 시험 통과(알려진 실패 `test_safety.py::test_상한값이_실측과_맞는다` 1개만)

- [ ] **Step 5: 커밋** — `feat(host): CALL_LOG_URL — OpenAI 로 바로 갈 때 호출 기록을 게이트웨이로`

### Task 5: 실제 확인(배포 전)

- [ ] **Step 1:** 내 PC 에 고친 게이트웨이를 임시 DB 로 띄운다 — `GATEWAY_DB=<scratch>/gw.db GATEWAY_UPSTREAM=http://127.0.0.1:9 uvicorn gateway.app:from_env --factory --port 8299`(`server/` 에서)
- [ ] **Step 2:** `call_log_from_env`(GPT 설정 + `CALL_LOG_URL=http://127.0.0.1:8299`)로 감싼 모델 연결을 `run_scenarios.run_one` 에 넘겨 시나리오 S1-1 을 한 번 돌린다(호스트를 실제로 띄우는 것과 같은 감싸기를 쓴다). 스크립트는 scratch 에 둔다
- [ ] **Step 3:** 임시 DB `calls` 에 `model=gpt-5.6-luna` · `uid` 가 있는 줄이 생겼는지 본다
- [ ] **Step 4:** 게이트웨이를 끄고 말 한 번 → 대기 파일 1줄 → 게이트웨이를 켜고 `flush` 를 기다림 → `calls` 에 들어가고 대기 파일이 비었는지, 같은 `uid` 가 두 줄이 아닌지 본다
- [ ] **Step 5:** 결과를 PR 본문에 적는다. 임시 DB · 대기 파일은 지운다
