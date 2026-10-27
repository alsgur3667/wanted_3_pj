# 회의 정리 구조화(정해진 칸 · 코드 확인 · 업무별 묶기) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 회의 정리 모델은 정해진 JSON 만 채우고, 코드가 규칙을 지켜 회의록 · 할 일(업무별)을 만든다. 흔들림(±3)과 «할 일 칸 비움»을 줄인다.

**Architecture:** 새 도구 `tracker__draft_minutes(minutes: dict)` 하나를 회의 정리 노드가 부른다. 도구는 `host/agent_host/minutes.py` 의 `build()` 로 JSON 을 확인 · 고치고 회의록 글과 할 일 목록을 만든 뒤, 승인 카드 **한 장**(회의록 + 할 일 전부)으로 받는다. 받아쓴 글은 오케스트레이터가 `ToolContext.turn` 으로 넘긴다.

**Tech Stack:** Python 3.12 · pydantic · pytest · 기존 채점기(`scripts/eval_meeting.py`)

**Spec:** [docs/superpowers/specs/2026-10-27-meeting-structured-design.md](../specs/2026-10-27-meeting-structured-design.md)

## Global Constraints

- JSON 칸: `title` · `background[]` · `speakers[{speaker, name, role, how(name|role|unknown), evidence}]` · `items[{kind(결정|보류|할 일|질문), text, speaker, owner, due, quote, time}]`
- 근거 비교: `quote` 와 받아쓴 글을 공백 · 문장부호를 빼고 비교, 4글자 이상 겹치면 맞음
- 직무: 프로젝트 구성원 `title`(기획 · 개발 · 디자인 · QA · 비즈니스 …) 목록에 있는 것만, 늘 «(추정)»
- 담당 채우기 순서: 이름 → «직무(추정)» → «화자 N(확인 필요)» → «담당 확인 필요»
- 회의록 머리 순서: 참석 · 배경 · 결정 · 보류 · «할 일(업무별)» · 질문. 빈 칸은 «없음»
- 승인 카드 한 장: 승인하면 회의록 이슈(`[회의록]`, 라벨 `회의록`)를 만들고, 할 일마다 이슈를 만들어 본문에 회의록 번호를 적는다
- JSON 이 두 번 어긋나면 «save_minutes 로 글 회의록을 남겨라»를 돌려줘 11판 방식으로 간다
- 채점: 판마다 10회, 결과는 실행마다 새 파일
- 시험은 `PYTHONUTF8=1`, 호스트 venv

## Review Focus

1. 모델이 `items` 를 비우거나 `kind` 에 없는 값(«결론»)을 씀 → 거절하고 무엇이 틀렸는지 돌려준다(Task 1)
2. `quote` 가 받아쓴 글에 없음 · 시각이 녹음 길이 밖 → 항목은 남기고 «확인 필요», 시각은 지운다(Task 1)
3. 구성원 직함에 없는 직무(«PM»)를 추정 → 직무를 지우고 «화자 N(확인 필요)»(Task 1)
4. 할 일이 0개인 회의(05 처럼) → 회의록 «할 일(업무별)»은 «없음», 할 일 이슈는 만들지 않는다(Task 2)
5. 글로 붙인 회의 메모(녹음 없음) → 근거는 붙인 글에서 찾고, 이슈로 남길지 먼저 묻는 규칙은 그대로(Task 3)

---

### Task 1: `minutes.py` — 확인 · 고치기 · 글 만들기

**Files:** Create `host/agent_host/minutes.py`, `host/tests/test_minutes.py`

**Interfaces — Produces:**
- `class MinutesError(ValueError)` (메시지: 무엇이 틀렸는지, 모델에게 돌려줌)
- `build(raw: dict, transcript: str, roles: list[str], names: list[str], duration: float | None) -> Minutes`
- `@dataclass Minutes(title, text: str, tasks: list[dict(title, body, group, owner, due)], notes: list[str])`
- 규칙(설계 2절): 근거 · 이름 · 직무 · 담당 · 중복(`dedupe` 를 옮김) · 할 일 칸과 카드가 같은 목록 · 빈 칸 «없음» · 시각 범위

- [ ] **Step 1: 시험 쓰기** — `test_rejects_bad_shape`(items 없음 · kind «결론» → MinutesError 메시지에 칸 이름), `test_quote_not_in_transcript_marks_check`, `test_time_out_of_range_dropped`, `test_name_not_in_transcript_downgraded_to_role_or_unknown`, `test_role_not_in_member_titles_dropped`, `test_owner_filled_name_then_role_then_speaker`, `test_tasks_grouped_by_work_and_cards_match_section`(«할 일(업무별)» 줄 수 = tasks 수, «개발:» 묶음), `test_no_tasks_section_says_none`, `test_decision_also_in_hold_removed`
- [ ] **Step 2: 실패 확인** — `cd host && PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest tests/test_minutes.py -q` → FAIL
- [ ] **Step 3: 구현** — 순수 함수만(파일 · 네트워크 없음)
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS
- [ ] **Step 5: 커밋** — `feat(host): 회의록 확인 · 만들기 — 근거 · 이름 · 직무 · 담당 · 업무별 할 일`

### Task 2: 도구 `draft_minutes` · 받아쓴 글 넘기기

**Files:** Modify `host/agent_host/spec.py`(`ToolContext.turn: dict | None = None`), `host/agent_host/orchestrator.py`(녹음 턴이면 `turn={"transcript", "duration"}`, 글 메모면 `{"transcript": 메모 글}`), `host/agents/tracker/agent.py`(`draft_minutes`, 미리보기). Test `host/tests/test_tracker_agent.py`, `host/tests/test_flow_orchestrator.py`

**Interfaces — Consumes:** Task 1 `build` · `MinutesError`. **Produces:** 도구 `draft_minutes(ctx, minutes: dict) -> dict`(승인 필요), 미리보기 표 = 회의록 앞부분 + 할 일 줄들

- [ ] **Step 1: 시험 쓰기** — `test_draft_minutes_one_card_creates_minutes_then_tasks_with_number`(가짜 보관소: 회의록 #9 뒤 할 일 둘, 본문에 «회의록 #9»), `test_draft_minutes_bad_json_returns_what_is_wrong`, `test_draft_minutes_second_failure_points_to_save_minutes`, `test_no_tasks_creates_only_minutes`, 오케스트레이터 `test_audio_turn_gives_transcript_to_tool_context`
- [ ] **Step 2 ~ 4** — 실패 확인 → 구현 → `cd host && PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest -q`(알려진 test_safety 제외 전부 PASS)
- [ ] **Step 5: 커밋** — `feat(tracker): draft_minutes — 정해진 칸 회의록을 코드가 확인해 승인 카드 한 장으로`

### Task 3: 회의 정리 노드 meeting@12

**Files:** Modify `host/agent_host/flow.py`(meeting@12: 지시문은 칸 고르는 순서 ①~④ 와 화자 단계(이름 → 직무 추정 → 모름)만, 도구는 `tracker__draft_minutes` 중심, 실패 시 `save_minutes` · `create_task`), `host/tests/test_flow.py`

- [ ] **Step 1: 시험** — `test_meeting_node_v12_uses_draft_minutes`(도구 허용, 지시문에 «draft_minutes», «quote», «직무(추정)»), 앞 판 시험 중 12판에서 바뀐 문구는 Ruling 으로 정리
- [ ] **Step 2 ~ 4** — 실패 확인 → 구현 → 통과
- [ ] **Step 5: 커밋** — `feat(meeting): meeting@12 — draft_minutes 로 정해진 칸만 채움`

### Task 4: 채점기 — 새 회의록 · 직무 추정 정확도

**Files:** Modify `scripts/eval_meeting.py`(draft_minutes 인자 → `minutes.build` 로 회의록 · 할 일, «할 일(업무별)» 머리 · «개발:» 줄 읽기, `role_hits` · `role_misses` · `role_skipped`), `scripts/tests/test_eval_meeting.py`

- [ ] **Step 1: 시험** — 새 모양 회의록 채점, 직무 추정 맞음 · 틀림 · 안 함(대본 화자 정답: 지수 = 기획, 현우 = 개발, 민준 = 디자인, 화자 번호 ↔ 사람은 고정본 조각 글과 speakers.yaml 로 잇는다)
- [ ] **Step 2 ~ 4** — 실패 확인 → 구현 → 통과
- [ ] **Step 5: 커밋** — `test(meeting): 채점기 — 구조화 회의록 · 직무 추정 정확도`

### Task 5: 10회 채점 비교

- [ ] **Step 1:** meeting@11(글 회의록) 10회 — `eval_meeting.py --label spk08-v11-x10 --fixture spk --runs 10`(되돌려 재는 방법은 Task 1 과 같은 `git show` 로 flow.py 를 잠시 바꿈, 끝나면 되돌림)
- [ ] **Step 2:** meeting@12 10회 — `--label spk08-v12-x10`
- [ ] **Step 3:** 비교 표(평균 · 범위 · 녹음별 · 직무 추정)를 결과 md 로, 커밋

### Task 6: 배포 · 실제 흐름 · 검토

- [ ] **Step 1:** 서버 배포(`ops.py push` → `--build host`), #97 시작, STT 켜기, 녹음 5개 실제 흐름(승인 카드 한 장씩), 채점기로 채점, 시험 이슈 닫기, STT 끄기, #97 종료
- [ ] **Step 2:** 새 검토자에게 브랜치 범위 검토 → 중요 이상은 시험부터 고침
- [ ] **Step 3:** 결과 커밋, 보고(된 것 · 안 된 것 · 사소한 것과 이유)
