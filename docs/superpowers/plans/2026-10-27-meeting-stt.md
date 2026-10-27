# 회의 서기(녹음 → 받아쓰기 → 회의 정리) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 팀 채팅에서 `@매니저` + 녹음 파일을 보내면 서버 Whisper 로 받아쓰고, 회의록 이슈와 할 일 이슈를 승인 카드로 만든다.

**Architecture:** 받아쓰기는 독립 모듈 `transcribe.py`(ffmpeg 로 30초 조각 → OpenAI 형식 `/audio/transcriptions` → 시각 붙인 글)다. 오케스트레이터는 녹음이 붙은 턴을 분류 없이 받아쓰기 → `meeting` 노드로 돌리고, 회의록은 새 도구 `tracker__save_minutes(where="issue")` 로 남긴다. 엔진 비교는 같은 모듈을 쓰는 `scripts/compare_stt.py` 가 실행마다 새 결과 파일을 남긴다.

**Tech Stack:** Python 3.12 · FastAPI · httpx · ffmpeg · vLLM 0.31.0(Whisper) · Flutter(Windows) · pytest

**Spec:** [docs/superpowers/specs/2026-10-27-meeting-stt-design.md](../specs/2026-10-27-meeting-stt-design.md)

## Global Constraints

- 기본 엔진: `openai/whisper-large-v3-turbo`, 서버 vLLM, 포트 8230, `STT_GPU_UTIL=0.15`, `--max-model-len 448`
- 조각: 30초, 16kHz 모노 PCM wav. 받아쓰기 언어 `ko`
- 녹음 확장자: `.m4a .mp3 .wav .webm .ogg`. 상한 100MB(이미지는 15MB 그대로). 한 메시지에 녹음 1개
- 받아쓴 뒤(성공 · 실패 모두) 녹음 원본과 조각을 지운다
- 엔진 설정: 호스트 환경 변수 `STT_BASE_URL`(예 `http://stt:8000/v1`) · `STT_MODEL`. compose 는 `HOST_STT_BASE_URL` · `HOST_STT_MODEL` 로 넘긴다
- 회의록 이슈: 제목 `[회의록] <제목>`, 라벨 `회의록`. 라벨을 못 붙이면 라벨 없이 다시 만든다
- 앱 문구(그대로): «받아쓰기 서버가 꺼져 있어요. 켠 뒤 다시 보내 주세요» · «받아쓰기에 실패했어요» · «이 녹음 파일을 읽지 못했어요(m4a · mp3 · wav · webm · ogg 만 됩니다)» · «100MB 넘는 녹음은 나눠서 올려 주세요» · 진행 «녹취 중 n/m»
- 확인 필요 표기: `[12:30 ~ 13:00] (확인 필요: 받아쓰지 못함)`
- 비교 결과: 실행마다 `docs/tests/results/stt-<YYYYMMDD-HHMM>.json` · `.md` 새로 만들기, 덮어쓰기 금지, 머리에 엔진 · 모델 · 녹음 이름 · 길이 · GPU 메모 · 커밋 해시. 녹음 · 정답 글은 `local/stt/`(`.gitignore`)
- 시험은 `PYTHONUTF8=1` 로 돌린다(윈도우 한글)
- 토큰 · 키를 어느 파일에도 적지 않는다

## Review Focus

1. 녹음이 붙었는데 `@매니저` 가 없는 팀 채팅 메시지 → 받아쓰지 않고 녹음이 서버에 남으면 안 된다. 422 «녹음은 @매니저 와 함께 보낸다»로 거절한다(Task 3)
2. 녹음 확장자는 맞지만 내용이 깨진 파일 → ffmpeg 오류를 «읽지 못했어요» 문구로 바꾸고 원본을 지운다(Task 2 · 5)
3. 마지막 조각이 아주 짧거나(1초 미만) 무음 → 빈 글을 실패로 보지 않고 건너뛴다. `ok=true`, `text=""`, `text()` 에 줄을 넣지 않는다(Task 2)
4. STT 주소가 설정되지 않은 호스트(내 PC 호스트 등)에 녹음이 옴 → 받아쓰기를 시도하지 않고 «받아쓰기 서버가 꺼져 있어요» 오류, 원본 삭제(Task 5)
5. GitHub 가 라벨 붙이기를 거절(권한 · 422) → 회의록이 안 남는 일 없이 라벨 없이 만든다(Task 4)

---

### Task 1: STT 서빙 자리를 vLLM Whisper 로

**Files:**
- Modify: `server/compose.yml` (stt 서비스, host 서비스 environment)
- Modify: `server/ops.py:76-90` (GPU_NEED · gpu_guard_script)
- Modify: `server/.env.example` (STT 줄)
- Test: `server/tests/test_ops.py`

**Interfaces:**
- Produces: compose 서비스 `stt`(컨테이너 `oct3-stt`, `127.0.0.1:8230`, 네트워크 안 이름 `stt:8000`), host 환경 `STT_BASE_URL` · `STT_MODEL`

- [ ] **Step 1: 시험 고치기** — `test_gpu_guard_uses_fixed_need_for_stt` 를 `test_gpu_guard_uses_ratio_for_stt` 로 바꾼다: `script = ops.gpu_guard_script("stt")` 에 `"STT_GPU_UTIL"` 이 있고 `"STT_NEED_MIB"` 가 없다. 새 시험 `test_compose_stt_uses_vllm_whisper`: compose.yml 을 yaml 로 읽어 `services.stt.image` 가 llm 과 같은 `${VLLM_IMAGE:-…}` 이고, command 에 `${STT_MODEL:-openai/whisper-large-v3-turbo}` · `--gpu-memory-utilization ${STT_GPU_UTIL:-0.15}` · `--max-model-len 448` 이 있다. `services.host.environment` 에 `STT_BASE_URL: ${HOST_STT_BASE_URL:-http://stt:8000/v1}` · `STT_MODEL: ${HOST_STT_MODEL:-${STT_MODEL:-openai/whisper-large-v3-turbo}}`
- [ ] **Step 2: 실패 확인** — `cd server && PYTHONUTF8=1 python -m pytest tests/test_ops.py -q` → 두 시험 FAIL
- [ ] **Step 3: 구현** — `GPU_NEED["stt"] = ("STT_GPU_UTIL", "0.15")`, gpu_guard_script 의 `STT_NEED_MIB` 갈래를 지운다. compose stt 를 llm 과 같은 vLLM 모양(`command` 위 값, `environment` 없음)으로, 주석은 «vLLM Whisper(#14 결정 자료 4번). speaches 로 바꾸려면 STT_IMAGE · command 를 바꾼다». `.env.example` 의 `STT_MODEL` 기본을 turbo 로, `STT_NEED_MIB` 두 줄을 `STT_GPU_UTIL=0.15` 로
- [ ] **Step 4: 통과 확인** — 같은 명령 → 전부 PASS
- [ ] **Step 5: 커밋** — `feat(server): stt 자리를 vLLM Whisper turbo 로 — GPU 비율 0.15, 호스트에 STT 주소`

### Task 2: 받아쓰기 모듈

**Files:**
- Create: `host/agent_host/transcribe.py`
- Test: `host/tests/test_transcribe.py`

**Interfaces:**
- Produces:
  - `AUDIO_EXT = {".m4a", ".mp3", ".wav", ".webm", ".ogg"}`, `CHUNK_SECONDS = 30`
  - `class TranscribeError(Exception)` (메시지가 사용자 문구), `class SttUnavailable(TranscribeError)`
  - `@dataclass Segment(start: float, end: float, text: str, ok: bool)`
  - `@dataclass Transcript(segments: list[Segment], duration: float, elapsed: float, engine: str)` + `text() -> str`, `failed() -> int`
  - `split(path: Path, workdir: Path, seconds: int = 30, ffmpeg: str = "ffmpeg") -> list[tuple[float, float, Path]]`
  - `class SttClient(base_url: str, model: str, http: httpx.Client | None = None)` + `transcribe_chunk(wav: bytes) -> str`
  - `transcribe(path: Path, client: SttClient, on_progress: Callable[[int, int], None] | None = None) -> Transcript`
  - `clock(seconds: float) -> str` (`"03:30"`, 1시간 넘으면 `"1:03:30"`)

- [ ] **Step 1: 시험 쓰기** (ffmpeg 가 없으면 `pytest.mark.skipif(shutil.which("ffmpeg") is None)`; 시험용 소리는 `ffmpeg -f lavfi -i sine=frequency=440:duration=<n>` 로 tmp 에 만든다; 가짜 STT 는 `httpx.MockTransport`)
  - `test_split_makes_30s_chunks_with_offsets`: 65초 → 3조각, 시작 `[0, 30, 60]`, 마지막 끝 ≈65(±0.1)
  - `test_split_rejects_broken_file`: 글자만 든 `.m4a` → `TranscribeError` 메시지 «이 녹음 파일을 읽지 못했어요(m4a · mp3 · wav · webm · ogg 만 됩니다)»
  - `test_transcribe_joins_with_clock`: 65초, 가짜 STT 가 `{"text": "가"}`, `{"text": "나"}`, `{"text": "다"}` → `text()` == `"[00:00] 가\n[00:30] 나\n[01:00] 다"`, progress 콜백이 `(1,3) (2,3) (3,3)`
  - `test_partial_failure_marks_check_needed`: 둘째 조각에 500 → `segments[1].ok is False`, `text()` 둘째 줄 `"[00:30 ~ 01:00] (확인 필요: 받아쓰지 못함)"`, `failed() == 1`
  - `test_all_failed_raises`: 모든 조각 500 → `TranscribeError("받아쓰기에 실패했어요")`
  - `test_connection_refused_is_unavailable`: MockTransport 가 `httpx.ConnectError` → `SttUnavailable("받아쓰기 서버가 꺼져 있어요. 켠 뒤 다시 보내 주세요")`, 첫 조각에서 바로 멈춘다
  - `test_empty_short_chunk_is_skipped`: 61초(마지막 1초), 셋째 조각 `{"text": ""}` → `ok=True`, `text()` 는 두 줄
  - `test_request_shape`: 요청이 `POST {base}/audio/transcriptions`, multipart 에 `model` · `language=ko` · `response_format=json` · `file`
  - `test_clock_formats_hours`: `clock(3810) == "1:03:30"`, `clock(210) == "03:30"`
- [ ] **Step 2: 실패 확인** — `cd host && PYTHONUTF8=1 python -m pytest tests/test_transcribe.py -q` → import 오류로 FAIL
- [ ] **Step 3: 구현** — split 은 `ffmpeg -nostdin -v error -i <in> -ac 1 -ar 16000 -f segment -segment_time 30 -c:a pcm_s16le <workdir>/c%04d.wav`(0이 아닌 종료 · 조각 0개면 TranscribeError). 조각 길이는 `(파일 크기 − 44) / 32000` 초로 센다(ffprobe 없이). SttClient 는 httpx 로 timeout 60초. transcribe 는 조각을 차례로 보내고, `SttUnavailable` 은 바로 올리고, 그 밖의 HTTP 오류는 그 조각만 `ok=False`. `engine` 은 client.model, `elapsed` 는 monotonic 으로 잰다. 작업 폴더는 `tempfile.TemporaryDirectory` 로 만들어 끝나면 지운다
- [ ] **Step 4: 통과 확인** — 같은 명령 → 9 PASS
- [ ] **Step 5: 커밋** — `feat(host): 받아쓰기 모듈 — 30초 조각 · 시각 붙이기 · 일부 실패는 확인 필요`

### Task 3: 녹음 첨부 받기

**Files:**
- Modify: `host/agent_host/attachments.py`
- Modify: `host/agent_host/api.py` (NewMessage, send_message, /pick, prepare)
- Test: `host/tests/test_attachments.py`, `host/tests/test_api.py`, `host/tests/test_remote_attachments.py`

**Interfaces:**
- Consumes: `transcribe.AUDIO_EXT`
- Produces:
  - `AUDIO_MAX_BYTES = 100 * 1024 * 1024`; `ID_PATTERN` 이 녹음 확장자도 받는다
  - 첨부 정보에 `kind`: `"image"` | `"audio"`. 녹음은 OCR 없이 `text=""`, `error=None`
  - `Attachments.remove(attachment_id) -> None` (파일 · json 둘 다, 없으면 조용히)
  - `NewMessage.audio_ids: list[str] = []`(최대 1개)
  - `/pick` 의 `kind="audio"` (Windows 고르기 창 필터 `*.m4a;*.mp3;*.wav;*.webm;*.ogg`, 한 개)

- [ ] **Step 1: 시험 쓰기**
  - `test_add_audio_skips_ocr`: OCR 로더가 불리면 실패하는 가짜로 `add("x.m4a")` → `kind == "audio"`, OCR 안 불림
  - `test_add_bytes_audio_limit`: 15MB 넘는 20MB 녹음은 받고, 100MB 넘으면 `AttachmentError("100MB 넘는 녹음은 나눠서 올려 주세요")`
  - `test_remove_deletes_file_and_meta`
  - `test_message_with_audio_without_manager_rejected`(API, 팀 채팅): `audio_ids` 가 있고 `@매니저` 가 없으면 422, 메시지 «녹음은 @매니저 와 함께 보낸다», 첨부 파일이 지워졌다
  - `test_message_rejects_two_audios`: `audio_ids` 2개 → 422
  - `test_message_rejects_image_id_in_audio_ids`: 이미지 id 를 `audio_ids` 로 → 422 «녹음이 아니다»
  - `test_pick_audio_kind_allowed`: `/pick {"kind": "audio"}` 가 picker 를 `"audio"` 로 부른다
- [ ] **Step 2: 실패 확인** — `cd host && PYTHONUTF8=1 python -m pytest tests/test_attachments.py tests/test_api.py tests/test_remote_attachments.py -q` → 새 시험 FAIL
- [ ] **Step 3: 구현** — 확장자로 kind 를 정하고 상한을 고른다. send_message 는 `audio_ids` 를 찾아 `audio` 목록으로 만들어 `orchestrator.run_turn(..., audio=audio)` 로 넘긴다. picker 구현(Windows 고르기 창 함수)에 audio 필터를 더한다
- [ ] **Step 4: 통과 확인** — 같은 명령 → 전부 PASS
- [ ] **Step 5: 커밋** — `feat(host): 녹음 첨부 — 100MB · OCR 없음 · @매니저 없으면 거절`

### Task 4: 회의록 저장 도구

**Files:**
- Modify: `host/agent_host/trackers.py` (모든 `create_item` 에 `labels: tuple[str, ...] = ()`)
- Modify: `host/agents/tracker/agent.py` (`save_minutes`, 미리보기)
- Test: `host/tests/test_trackers.py`, `host/tests/test_tracker_agent.py`

**Interfaces:**
- Produces:
  - `create_item(title: str, body: str, labels: tuple[str, ...] = ()) -> Item` — GitHub 만 `labels` 를 보낸다. GitHub 가 4xx 면 라벨 없이 한 번 더
  - `MINUTES_WHERE = {"issue": "이슈"}` (나중에 `"pr"` 을 더한다)
  - 도구 `save_minutes(ctx, title: str, body: str, where: str = "issue") -> dict`(승인 필요). 이슈 제목 `[회의록] {title}`, 라벨 `회의록`

- [ ] **Step 1: 시험 쓰기**
  - `test_github_create_item_sends_labels`: 가짜 http 가 받은 본문에 `"labels": ["회의록"]`
  - `test_github_label_rejected_retries_without`: 첫 POST 422 → 둘째 POST 에 labels 없음, Item 반환
  - `test_save_minutes_creates_issue_with_prefix_and_label`
  - `test_save_minutes_rejects_unknown_where`: `where="pr"` → ToolError «회의록은 지금 이슈(issue)로만 남긴다»
  - `test_save_minutes_preview_shows_where`: 미리보기 표에 `["저장 위치", "이슈"]`
  - `test_save_minutes_needs_approval`
- [ ] **Step 2: 실패 확인** — `cd host && PYTHONUTF8=1 python -m pytest tests/test_trackers.py tests/test_tracker_agent.py -q` → FAIL
- [ ] **Step 3: 구현** — Notion · Jira · Slack 의 create_item 은 `labels` 를 받고 무시한다
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS
- [ ] **Step 5: 커밋** — `feat(tracker): 회의록 저장 도구 save_minutes — 지금은 이슈 + 회의록 라벨, 저장 위치 입구`

### Task 5: 녹음 턴 — 받아쓰기 → 회의 정리

**Files:**
- Modify: `host/agent_host/orchestrator.py` (run_turn, 생성자)
- Modify: `host/agent_host/flow.py` (meeting 노드 지시문 · 도구 · version)
- Modify: `host/agent_host/attachments.py` (`content_for_llm` 이 `transcript` 를 붙인다)
- Modify: `host/agent_host/__main__.py` (STT_BASE_URL 이 있으면 SttClient 를 만들어 넘긴다)
- Modify: `host/Dockerfile` (`apt-get install -y --no-install-recommends ffmpeg`)
- Test: `host/tests/test_flow_orchestrator.py`, `host/tests/test_flow.py`

**Interfaces:**
- Consumes: Task 2 `transcribe` · `SttClient` · `TranscribeError` · `SttUnavailable`, Task 3 `Attachments.remove`, Task 4 `tracker__save_minutes`
- Produces:
  - `Orchestrator(..., stt: SttClient | None = None, attachments: Attachments | None = None)`
  - `run_turn(..., audio: list[dict] | None = None)`
  - 이벤트 `{"type": "transcribe_progress", "done": int, "total": int}`
  - 저장 메시지: user 메시지에 `"audio": {"name", "duration", "engine", "failed"}` · `"transcript": str`
  - route 메시지 · 이벤트: `intent="meeting"`, `reason="녹음 첨부"`, confidence 1.0
  - meeting 노드 tools: `("tracker__create_task", "tracker__save_minutes")`, version +1

- [ ] **Step 1: 시험 쓰기** (가짜 STT 는 Task 2 의 MockTransport, 가짜 LLM 은 기존 시험의 것)
  - `test_audio_turn_skips_classify_and_goes_to_meeting`: 분류 LLM 호출이 없고, route 이벤트 `meeting` · `녹음 첨부`
  - `test_audio_turn_streams_progress_then_node`: 이벤트 순서 route → transcribe_progress(1/2, 2/2) → LLM 응답
  - `test_audio_transcript_reaches_llm`: LLM 이 받은 user 내용에 `[00:00] 가` 가 있다
  - `test_audio_deleted_after_success` / `test_audio_deleted_after_failure`
  - `test_audio_without_stt_configured`: `stt=None` → error 이벤트 «받아쓰기 서버가 꺼져 있어요. 켠 뒤 다시 보내 주세요»(retryable), 원본 삭제
  - `test_stt_down_error_retryable`: SttUnavailable → error retryable True, done
  - `test_trace_records_meeting`: 경로 기록 `intent=meeting`, `node=meeting`, prompt_version 이 새 판
  - (test_flow) `test_meeting_node_has_save_minutes`: `allowed(NODES["meeting"], "tracker__save_minutes")`, 지시문에 «녹음 시각» · «확인 필요» · «save_minutes»
- [ ] **Step 2: 실패 확인** — `cd host && PYTHONUTF8=1 python -m pytest tests/test_flow_orchestrator.py tests/test_flow.py -q` → 새 시험 FAIL
- [ ] **Step 3: 구현** — run_turn 맨 앞에서 `audio` 가 있으면: route 이벤트 → `asyncio.to_thread(transcribe, …)` 를 돌리며 진행을 `asyncio.Queue` 로 받아 이벤트로 낸다 → `finally` 에서 `attachments.remove` → message 에 audio · transcript 를 넣고 저장 → `node = NODES["meeting"]` 로 아래 공통 흐름(지시문 · 도구 거르기)에 합류한다. 분류 · 되묻기 갈래는 건너뛴다. meeting 지시문에 더할 줄: «받아쓴 글의 [시각]을 항목마다 붙인다(예: 결정 — 쿠폰은 한 장만 [03:30])», «(확인 필요) 구간은 지어내지 말고 회의록에 그대로 옮긴다», «회의록은 tracker__save_minutes 로 남기고(where 는 issue), 할 일은 tracker__create_task 로 하나씩. 할 일 본문에 회의록 이슈 번호를 적는다»
- [ ] **Step 4: 통과 확인** — `cd host && PYTHONUTF8=1 python -m pytest -q` → 전체 PASS(원래 있던 test_safety 상한 시험 1건 실패는 그대로 보고)
- [ ] **Step 5: 커밋** — `feat(host): 녹음 턴 — 분류 없이 받아쓰기 → 회의 정리, 진행 표시, 원본 삭제`

### Task 6: 앱 — 녹음 고르기 · 올리기 · 진행 줄

**Files:**
- Modify: `app/lib/api/events.dart` (`TranscribeProgress`)
- Modify: `app/lib/api/host_client.dart` (`send(..., audioIds:)`, `pick('audio')`)
- Modify: `app/lib/state/chat_controller.dart` (`pendingAudio`, `attachAudio()`, 보내기 때 올리기)
- Modify: `app/lib/state/timeline.dart` (진행 줄, 저장된 user 메시지의 `audio` 표시)
- Modify: `app/lib/ui/composer.dart` (첨부 메뉴에 «녹음 파일», 붙은 녹음 칩)
- Test: `app/test/` (events · chat_controller · timeline 시험 파일에 더한다)

**Interfaces:**
- Consumes: Task 3 `/pick` audio, `/uploads`, `audio_ids`; Task 5 이벤트 `transcribe_progress`, 메시지 `audio`
- Produces: 앱 문구 «녹취 중 n/m», 녹음 칩 «🎙 이름»

- [ ] **Step 1: 시험 쓰기**
  - `fromSse('transcribe_progress', {'done': 2, 'total': 5})` → `TranscribeProgress(2, 5)`
  - 타임라인에 진행 이벤트 두 번 → 진행 줄 하나가 «녹취 중 2/5» 로 바뀐다(줄이 늘지 않는다)
  - 녹음을 붙여 팀 채팅으로 보내면 `prepareImage`(로컬) → `uploadImage`(서버) → `send(audioIds: [id])`, 내용이 비면 `@매니저 회의 정리해 줘` 를 넣지 않고 사용자가 쓴 글 그대로(빈 글이면 `(녹음 첨부)`)
  - 녹음은 하나만: 두 번째 고르기는 앞의 것을 바꾼다
- [ ] **Step 2: 실패 확인** — `cd Q:\app; flutter test` → 새 시험 FAIL
- [ ] **Step 3: 구현** — 올리기 함수는 이미지 것(`_uploadToTeam`)을 녹음에도 쓴다. 마이크 버튼 자리는 그대로 둔다
- [ ] **Step 4: 통과 확인** — `flutter test` → 전부 PASS
- [ ] **Step 5: 커밋** — `feat(app): 녹음 파일 첨부 · 받아쓰기 진행 줄`

### Task 7: 시나리오 — 녹음 첨부 → 회의 정리

**Files:**
- Modify: `scripts/run_scenarios.py` (턴에 `audio: {name, transcript}` 를 받으면 가짜 STT 로 그 글을 돌려준다)
- Create: `docs/tests/scenarios/6-meeting-audio.yaml`
- Modify: `docs/testing/scenarios.md` (표 다시 만들기)
- Test: `scripts/tests/test_run_scenarios.py`, `scripts/tests/test_scenarios.py`

**Interfaces:**
- Consumes: Task 5 오케스트레이터 `stt` 인자, Task 4 `save_minutes`
- Produces: 시나리오 S2-audio-01 ~ 03

- [ ] **Step 1: 시험 쓰기** — 실행기가 `audio` 턴에서 STT 가짜를 끼우고, 경로 기록 노드가 `meeting` 이며, 카드 도구가 `tracker__save_minutes` 인 시나리오를 채점한다
- [ ] **Step 2: 실패 확인** — `PYTHONUTF8=1 python -m pytest scripts/tests -q` → FAIL
- [ ] **Step 3: 구현 · 시나리오 셋** — ① 결정 2 · 할 일 2 가 분명한 회의(must: `[회의록]`, 할 일 카드 2), ② 한 구간이 «확인 필요»인 회의(must: `확인 필요`, forbid: 그 구간 내용을 지어낸 문장), ③ 담당이 없는 할 일(must: `담당 확인 필요`). 받아쓴 글은 YAML 안에 `[mm:ss]` 줄로 적는다
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS, `python scripts/scenarios.py --write` 로 표 갱신
- [ ] **Step 5: 커밋** — `test(scenarios): 녹음 첨부 → 회의 정리 시나리오 3개`

### Task 8: 엔진 비교 도구 · 대시보드

**Files:**
- Create: `scripts/compare_stt.py`, `docs/tests/stt/engines.yaml`, `docs/tests/stt/README.md`
- Modify: `.gitignore` (`local/stt/`)
- Modify: `server/dashboard/sources.py` · `app.py` · `static/` (STT 결과 목록 · 상세, `logs/stt/`)
- Test: `scripts/tests/test_compare_stt.py`, `server/tests/test_dashboard_sources.py`, `server/tests/test_dashboard_app.py`

**Interfaces:**
- Consumes: Task 2 `transcribe` · `SttClient`
- Produces:
  - `cer(ref: str, hyp: str) -> float` (공백 · 문장부호를 빼고 글자 단위 편집 거리 ÷ 정답 글자 수)
  - `run(engines: list[dict], audio_dir: Path, gpu_note: str = "") -> dict` 결과 모양 `{"meta": {"at", "commit", "gpu_note", "engines"}, "runs": [{"engine", "model", "audio", "duration", "elapsed", "rtf", "cer", "failed", "segments"}]}`
  - 명령 `python scripts/compare_stt.py --engines docs/tests/stt/engines.yaml --audio local/stt [--only turbo] [--gpu-note "..."] [--upload http://127.0.0.1:8240]`
  - 대시보드 `GET /api/stt` · `GET /api/stt/{name}` · `POST /api/stt`

- [ ] **Step 1: 시험 쓰기**
  - `test_cer_ignores_spaces_and_punct`: `cer("쿠폰은 한 장만.", "쿠폰은한장만") == 0.0`, `cer("가나다라", "가나다") == 0.25`
  - `test_run_writes_new_files_each_time`: 같은 입력으로 두 번 → 서로 다른 두 쌍의 json · md, 앞 파일 내용이 그대로
  - `test_result_header_has_conditions`: md 머리에 엔진 · 모델 · 녹음 이름 · 길이 · 커밋 해시 · GPU 메모
  - `test_audio_without_ref_skips_cer`: 정답 글이 없으면 `cer` 는 null, 나머지는 잰다
  - `test_ref_found_in_meetings_folder`: `local/stt/01-coupon.m4a` 의 정답 글을 `local/stt/01-coupon.ref.txt` → 없으면 `docs/tests/stt/meetings/01-coupon.ref.txt` 순서로 찾는다
  - 대시보드: STT 결과 저장 · 목록 · 이상한 모양 거절(시나리오 시험과 같은 방식)
- [ ] **Step 2: 실패 확인** — `PYTHONUTF8=1 python -m pytest scripts/tests/test_compare_stt.py -q` · `cd server && PYTHONUTF8=1 python -m pytest tests/test_dashboard_sources.py tests/test_dashboard_app.py -q` → FAIL
- [ ] **Step 3: 구현** — engines.yaml 처음 목록: `turbo`(vLLM 8230) · `large-v3`(vLLM 8230, 모델만 바꿈) · `faster-whisper`(speaches) · `openai`(유료 API, 키는 환경 변수 `STT_COMPARE_OPENAI_KEY`). 주소는 터널 기준 `http://127.0.0.1:8230/v1`. README 에 녹음 · 정답 글 두는 법과 잴 때 #97 에 시작 · 종료 남기기를 적는다. 대시보드 화면은 시나리오 «실행 비교»와 같은 표(엔진별 CER · 처리 시간 비율 · 실패 조각)
- [ ] **Step 4: 통과 확인** — 두 명령 → PASS
- [ ] **Step 5: 커밋** — `feat(stt): 엔진 비교 도구 — CER · 처리 시간 비율, 실행마다 새 결과 파일, 대시보드 STT 화면`

### Task 9: 서버 배포 · 실측 (사람과 함께)

**Files:**
- Create: `docs/tests/results/stt-<YYYYMMDD-HHMM>.json` · `.md` (도구가 만든다)
- Modify: `docs/testing/scenarios.md` 또는 devlog (실측 기록)

- [ ] **Step 1: 배포** — `python server/ops.py push`(배포 묶음 보내기) 뒤 서버에서 `docker compose -p oct3 --profile host up -d --build host`(호스트 코드가 바뀌었으므로 `--build` 필수). 대시보드도 `--build`
- [ ] **Step 2: STT 켜기** — #97 에 «시작» 댓글 → `python server/ops.py up stt` → `curl http://127.0.0.1:8230/v1/models` 에 turbo 가 보인다
- [ ] **Step 3: 서버 `.env`** — 사용자가 `HOST_STT_BASE_URL` 을 비워 두면 기본 `http://stt:8000/v1` 이 쓰인다. 바꿀 것이 없으면 그대로 둔다(사용자가 직접 고친다)
- [ ] **Step 4: 한국어 녹음 실측** — 사용자가 준 녹음을 `local/stt/` 에 두고 `python scripts/compare_stt.py --engines docs/tests/stt/engines.yaml --audio local/stt --only turbo --gpu-note "<nvidia-smi 값>" --upload http://127.0.0.1:8240` → 새 결과 파일 한 쌍. 결과 파일을 커밋한다
- [ ] **Step 5: 앱으로 끝까지** — 팀 채팅에서 `@매니저 회의 정리해 줘` + 녹음 → «녹취 중 n/m» → 회의록 · 할 일 카드 → 승인 → shopping-app-demo 에 `[회의록]` 이슈와 할 일 이슈
- [ ] **Step 6: 끄기** — `python server/ops.py down stt`, #97 에 «종료» 댓글
- [ ] **Step 7: 커밋** — `docs(stt): turbo 실측 결과(<녹음 길이>, CER · 처리 시간 비율)`
