# 회의 서기 품질(자동 채점 · 화자 구분 · 이름 잇기 · 용어 문맥) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 회의록 품질을 같은 기준으로 다시 잴 수 있게 하고(자동 채점), 화자 구분 · 이름 잇기 · 용어 문맥으로 틀린 항목 수를 줄인다.

**Architecture:** 채점기는 받아쓴 글 고정본을 시나리오 실행기로 회의 정리 노드에 넣고 정답 YAML 과 비교한다. 화자 구분은 `diarize.py`(sherpa-onnx, CPU)가 화자 구간을 내고, `transcribe.split` 이 그 경계에서 자르며 `Segment.speaker` 를 붙인다. 이름 잇기는 meeting@7 지시문이, 용어 문맥은 받아쓰기 요청의 `prompt` 칸이 맡는다.

**Tech Stack:** Python 3.12 · sherpa-onnx 2.0.1(+numpy) · ffmpeg · vLLM Whisper turbo · pytest

**Spec:** [docs/superpowers/specs/2026-10-27-meeting-quality-design.md](../specs/2026-10-27-meeting-quality-design.md)

## Global Constraints

- 화자 구분 엔진: sherpa-onnx 2.0.1, 분할 `sherpa-onnx-pyannote-segmentation-3-0/model.onnx`, 화자 특징 `3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx`, `FastClusteringConfig(num_clusters=-1, threshold=0.5)`, `min_duration_on=0.3`, `min_duration_off=0.5`, `num_threads=8`(10/27 내 PC 실측: 82초 녹음 8.7초, 화자 2명)
- 모델 위치: 서버 `models/diarize/`(호스트 컨테이너에 읽기 전용 `/models/diarize`), 내 PC 는 `local/diarize/`. 저장소에 넣지 않는다
- 설정: `DIARIZE=sherpa|off`(기본 sherpa, 모델이 없으면 off 처럼), `DIARIZE_MODELS`(기본 `/models/diarize`), `DIARIZE_SPEAKERS`(비우면 자동)
- 받아쓴 글 모양: `[mm:ss] 화자 N: 글`. 화자 번호는 1부터 나온 순서대로 다시 매긴다(엔진 번호 0 · 2 → 1 · 2). 앞 줄과 화자가 같으면 «화자 N:»을 붙이지 않는다
- 조각 규칙: 화자 구간 경계에서 자른다 · 같은 화자의 이어진 구간은 30초까지 합친다 · 30초 넘는 구간은 쉼(choose_cuts)으로 다시 자른다 · 1초보다 짧은 구간은 앞 조각에 붙인다
- 용어 문맥: `docs/tests/stt/glossary.txt` + 프로젝트 구성원 이름. 요청의 `prompt` 칸, 224 토큰을 넘지 않게 200자까지
- 채점 결과: `docs/tests/results/meeting-eval-<YYYYMMDD-HHMM>-<label>.json · .md`, 실행마다 새로 만들기, 머리에 커밋 · 노드 판 · 모델 · 고정본 이름
- 서버 GPU · STT 를 켜고 끌 때 이슈 #97 에 «시작 · 종료». 시험 이슈는 닫는다
- 시험은 `PYTHONUTF8=1`, 호스트 venv(`host/.venv/Scripts/python.exe`)로 돌린다

## Review Focus

1. 화자 구분이 한 명만 내거나 아무 구간도 내지 않음 → 쉼 자르기로 돌아가고 «화자 N:»을 붙이지 않는다(Task 3)
2. 화자 구간이 30초보다 훨씬 긴 독백(3분) → 쉼으로 다시 잘려 30초를 넘는 조각이 없다(Task 3)
3. 정답 `keys` 가 회의록의 다른 칸 문장에 우연히 들어 있음(예: «보류»라는 낱말) → 칸 판정은 항목 줄 단위로 한다(Task 1)
4. vLLM 이 `prompt` 칸을 4xx 로 거절 → 그 뒤 요청은 prompt 없이 보내고 받아쓰기는 실패하지 않는다(Task 6)
5. 화자 구분 모델이 없는 호스트(내 PC · 모델 받기 전 서버) → 받아쓰기가 지금처럼 돈다(Task 3)

---

### Task 1: 자동 채점 — 고정본 · 정답 · 채점기 · 기준선

**Files:**
- Create: `docs/tests/stt/meetings/NN-이름.gold.yaml` 5개, `docs/tests/stt/meetings/NN-이름.transcript.yaml` 5개
- Create: `scripts/eval_meeting.py`, `scripts/tests/test_eval_meeting.py`
- Modify: `docs/tests/stt/README.md`(채점기 사용법)

**Interfaces:**
- Produces:
  - 고정본 모양: `{name, source, chunks: [{start, end, speaker?, text}]}` — 10/27 서버 DB(3차, `041d872`)의 받아쓴 글에서 만든다
  - 정답 모양: `{items: [{section, keys: [str], owner?, owner_named?: bool}]}`
  - `score(gold: dict, minutes: str, tasks: list[dict]) -> dict` — `{missing, misplaced, invented_tasks, wrong_owner, errors, details: [...]}`
  - `sections(minutes: str) -> dict[str, list[str]]` — 「## 결정」 · 「결정」 두 모양의 머리를 모두 읽는다(`dedupe_minutes` 와 같은 규칙)
  - `run(fixtures, runs, label, llm) -> dict`, 명령 `python scripts/eval_meeting.py --label <이름> [--runs 3] [--only 01-coupon]`

- [ ] **Step 1: 시험 쓰기**
  - `test_score_counts_missing_misplaced_invented_owner`: 손으로 만든 회의록 하나로 네 지표가 하나씩 세진다
  - `test_section_judgement_is_per_line`: 정답 «보류 · 다크 모드»가 결정 줄 «… 보류 …»에 낱말만 걸려도 칸 틀림이 아니라 보류 줄을 찾는다(Review Focus 3)
  - `test_unnamed_owner_accepts_check_needed`: `owner_named: false` 면 «담당 확인 필요» · «화자 2(확인 필요)»를 맞음으로 본다
  - `test_results_written_new_each_time`: 같은 label 두 번 → 파일 두 쌍
  - `test_gold_files_parse_and_cover_scripts`: 저장소의 gold 5개가 읽히고 항목 수가 대본 표 줄 수와 같다
- [ ] **Step 2: 실패 확인** — `PYTHONUTF8=1 host/.venv/Scripts/python.exe -m pytest scripts/tests/test_eval_meeting.py -q` → FAIL
- [ ] **Step 3: 구현** — 실행은 `run_scenarios._run_one` 을 시나리오 하나(`channel: 팀 채팅`, `audio.transcript` = 고정본 조각 글)로 불러 재사용한다. `save_minutes` 인자의 body 가 회의록, `create_task` 인자가 할 일
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS
- [ ] **Step 5: 기준선** — `SCENARIO_MODEL=gpt-5.6-luna SCENARIO_REASONING_EFFORT=none python scripts/eval_meeting.py --label baseline-v6 --runs 3` → 결과 파일. 3차 사람 판정(10)과 차이가 3 이상이면 gold `keys` 를 고친다(Ruling 으로 남김)
- [ ] **Step 6: 커밋** — `test(meeting): 회의록 자동 채점 — 정답 YAML · 받아쓴 글 고정본 · 기준선(meeting@6)`

### Task 2: 화자 구분 모듈

**Files:**
- Create: `host/agent_host/diarize.py`, `host/tests/test_diarize.py`
- Modify: `host/requirements.txt`, `host/Dockerfile`(`sherpa-onnx==2.0.1`, numpy 는 의존으로 따라온다)

**Interfaces:**
- Produces:
  - `@dataclass Turn(start: float, end: float, speaker: int)`
  - `class Diarizer(Protocol): def __call__(self, wav: Path) -> list[Turn]`
  - `class SherpaDiarizer(models: Path, speakers: int | None = None, threads: int = 8)` — 모델이 없으면 생성자에서 `DiarizeUnavailable`
  - `diarizer_from_env(env) -> Diarizer | None` — `DIARIZE=off` 거나 모델이 없으면 None
  - `renumber(turns) -> list[Turn]` — 나온 순서대로 1부터

- [ ] **Step 1: 시험 쓰기** — `renumber([0,2,0,2] 순) → [1,2,1,2]`, `diarizer_from_env({"DIARIZE": "off"}) is None`, 모델 폴더가 없으면 None, 모델이 `local/diarize/` 에 있으면(없으면 skip) 사람 녹음 01 에서 화자 2명 · 구간 20개 이상
- [ ] **Step 2: 실패 확인** — `cd host && PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest tests/test_diarize.py -q` → FAIL
- [ ] **Step 3: 구현** — Global Constraints 의 설정 값 그대로. wav 는 16kHz 모노 int16 을 float32 로
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS
- [ ] **Step 5: 커밋** — `feat(host): 화자 구분 모듈 — sherpa-onnx(CPU), 모델이 없으면 끔`

### Task 3: 화자 경계에서 자르기 · 화자 표시

**Files:**
- Modify: `host/agent_host/transcribe.py`(`plan_chunks`, `split`, `Segment`, `Transcript.text`, `transcribe`)
- Modify: `host/agent_host/orchestrator.py` · `api.py`(diarizer 를 넘긴다), `server/compose.yml`(host 에 `../models/diarize:/models/diarize:ro`)
- Test: `host/tests/test_transcribe.py`, `host/tests/test_flow_orchestrator.py`, `server/tests/test_ops.py`

**Interfaces:**
- Consumes: Task 2 `Turn` · `diarizer_from_env`
- Produces:
  - `plan_chunks(duration, turns, silences) -> list[tuple[float, float, int | None]]` — 조각 규칙(Global Constraints)
  - `Segment.speaker: int | None = None`
  - `transcribe(path, client, on_progress=None, stop=None, diarizer=None) -> Transcript` · `Transcript.speakers() -> int`
  - `Transcript.text()` 줄 모양 `[mm:ss] 화자 N: 글`

- [ ] **Step 1: 시험 쓰기**
  - `test_plan_chunks_cuts_at_turns_and_merges_same_speaker`: 화자 1(0~10) · 1(10.5~20) · 2(20~28) → `[(0,20,1),(20,28,2)]`
  - `test_plan_chunks_splits_long_monologue`(Review Focus 2): 화자 1(0~180), 쉼 25 · 55 · 80 … → 모든 조각 ≤ 30초, 화자 1
  - `test_plan_chunks_attaches_short_turn`: 0.6초 구간은 앞 조각에 붙는다
  - `test_one_speaker_or_none_falls_back`(Review Focus 1): 화자 한 명 · 빈 목록 → 지금 쉼 자르기와 같은 조각, speaker None
  - `test_text_labels_speaker_changes_only`: `[00:00] 화자 1: 가` / `[00:20] 화자 2: 나` / 같은 화자 다음 줄은 «화자» 없이
  - `test_diarizer_error_falls_back`(Review Focus 5): diarizer 가 예외 → 받아쓰기 성공, speaker None
  - orchestrator: `test_audio_turn_passes_diarizer_and_notes_fallback` — diarizer 실패 시 LLM 지시문에 «화자 구분 없이 받아썼어요»
  - ops: `test_compose_host_mounts_diarize_models`
- [ ] **Step 2: 실패 확인** — `cd host && PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest tests/test_transcribe.py tests/test_flow_orchestrator.py -q` → FAIL
- [ ] **Step 3: 구현** — `split` 은 전체 wav 를 만든 뒤 diarizer 가 있으면 화자 구간을 받아 `plan_chunks`, 없으면 `choose_cuts`. 화자 번호는 `renumber`
- [ ] **Step 4: 통과 확인** — host 전체 · server 전체 → PASS(알려진 실패 test_safety 1 제외)
- [ ] **Step 5: 커밋** — `feat(host): 화자 경계에서 자르기 · [mm:ss] 화자 N: 표시, 화자 구분 실패 시 쉼 자르기`

### Task 4: 화자 정확도

**Files:**
- Create: `docs/tests/stt/meetings/NN-이름.speakers.yaml` 5개(줄 순서대로 화자 이름 — 대본에서 만든다)
- Modify: `scripts/compare_stt.py`(`speaker_acc`, `--diarize`), `scripts/tests/test_compare_stt.py`

**Interfaces:**
- Produces: `speaker_acc(ref_lines: list[tuple[str, str]], segments: list[dict]) -> float | None` — 정답 줄(화자, 글)마다 가장 많이 겹치는 받아쓴 조각의 화자를 찾고, 화자 번호 ↔ 이름 짝은 가장 많이 맞는 쪽으로 이어 맞은 줄의 비율

- [ ] **Step 1: 시험 쓰기** — 화자 둘이 번갈아 말한 정답 4줄 · 조각 4개 → 1.0, 번호가 뒤바뀌어도 1.0, 한 줄이 틀리면 0.75, 정답 파일이 없으면 None
- [ ] **Step 2 ~ 4:** 실패 확인 → 구현(글 겹침은 공백 · 문장부호를 뺀 글자 기준) → 통과 확인(`pytest scripts/tests/test_compare_stt.py -q`)
- [ ] **Step 5: 커밋** — `feat(stt): 화자 정확도 — 대본 화자 정답과 받아쓴 조각 화자 비교`

### Task 5: 이름 잇기(meeting@7) · 화자 붙은 고정본

**Files:**
- Modify: `host/agent_host/flow.py`(meeting@7), `host/tests/test_flow.py`
- Create: `docs/tests/stt/meetings/NN-이름.transcript-spk.yaml` 5개(Task 3 흐름으로 만든 화자 붙은 고정본)
- Modify: `scripts/eval_meeting.py`(`--fixture spk`)

- [ ] **Step 1: 시험 쓰기** — `test_meeting_node_v7_speaker_names`: 지시문에 «참석:», «단서», «화자 N(확인 필요)», 짐작 금지
- [ ] **Step 2 ~ 4:** 실패 확인 → 지시문(설계서 3절 문장 그대로) → 통과 확인
- [ ] **Step 5: 고정본 만들기** — 내 PC 에서 diarizer(`local/diarize/`) + 서버 STT(터널 8230)로 사람 녹음 5개를 받아써 `transcript-spk.yaml` 로 저장(#97 시작 · 종료)
- [ ] **Step 6: 채점** — `eval_meeting.py --fixture spk --label spk-v7 --runs 3` → baseline-v6 과 비교 표를 결과 md 에 둔다
- [ ] **Step 7: 커밋** — `feat(meeting): meeting@7 화자 → 이름 잇기, 화자 붙은 고정본 채점`

### Task 6: 용어 문맥(prompt)

**Files:**
- Create: `docs/tests/stt/glossary.txt`
- Modify: `host/agent_host/transcribe.py`(`SttClient(prompt=)`, 4xx 면 prompt 없이 다시), `host/agent_host/orchestrator.py`(프로젝트 구성원 이름 + 용어로 prompt), `scripts/compare_stt.py`(`--prompt`)
- Test: `host/tests/test_transcribe.py`

- [ ] **Step 1: 확인** — STT 를 켜고 `curl -F prompt=... /v1/audio/transcriptions` 가 200 인지 본다. 거절하면 이 작업은 «vLLM 미지원»으로 기록하고 Step 2 의 4xx 처리만 넣는다(Ruling)
- [ ] **Step 2: 시험 쓰기** — 요청 multipart 에 `prompt` 가 들어감, 200자를 넘지 않음, 첫 요청 400 → 다음 요청부터 prompt 없음 · 받아쓰기 성공(Review Focus 4)
- [ ] **Step 3 ~ 4:** 구현 → 통과 확인
- [ ] **Step 5: 실측** — `compare_stt.py --only turbo --prompt docs/tests/stt/glossary.txt` 로 사람 녹음 5개 CER 을 prompt 없는 결과(stt-20261027-101450)와 비교
- [ ] **Step 6: 커밋** — `feat(stt): 받아쓰기 용어 문맥 — 팀 용어 · 구성원 이름, 거절되면 빼고 다시`

### Task 7: 서버 배포 · 실제 흐름 확인

- [ ] **Step 1:** 서버 `models/diarize/` 에 모델 두 개를 받는다(`server/ops.py` 를 쓰지 않고 curl, 출처는 sherpa-onnx GitHub 릴리스)
- [ ] **Step 2:** `ops.py push --allow-unmerged` → `docker compose -p oct3 --profile host up -d --build host` → 컨테이너 안에서 `python -c "import sherpa_onnx"` 와 모델 경로 확인
- [ ] **Step 3:** #97 «시작» → `stt` 켜기 → 사람 녹음 5개를 서버 호스트 API 로(시험 스크립트) → 회의록 · 할 일 확인 → 화자 구분 처리 시간(서버 CPU) 기록 → 시험 이슈 닫기 → `stt` 끄기 → #97 «종료»
- [ ] **Step 4:** 결과(`meeting-<날짜-시각>.md · .json`, 사람 판정 표)를 커밋
