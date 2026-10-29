# 지시문 · 코드 규칙 — host/prompts/

매니저가 모델에게 주는 지시문과, 모델 대신 코드가 지키는 규칙 값을 이 폴더 한 곳에 둔다. 동작마다 폴더가 하나다. `prompt.md`는 모델에게 하는 말이고, `rules.yaml`은 코드가 정하거나 막는 값이다. 규칙을 어떻게 적용하는지는 코드(`host/agent_host/`)에 남고, 숫자 · 낱말 목록 · 노드 목록 같은 값은 이 폴더에 있다.

2026-10-29 강사 피드백("지시문이 코드와 여러 파일에 흩어져 있어 설명 · 수정이 어렵다")에 따라 `flow.py` · `orchestrator.py` · `project.py` · `team.py` · `host/presets/`에서 옮겼다. 글자와 값은 옮기기 전과 같다(`host/tests/test_prompts_folder.py`가 확인한다).

## 한 턴에 쓰이는 순서

| 순서 | 동작 | 지시문 | 코드 규칙 | 읽는 코드 |
|---|---|---|---|---|
| 1 | 의도 분류 | [classify/prompt.md](classify/prompt.md) | [classify/rules.yaml](classify/rules.yaml): 의도 9가지 · 되묻기 기준 확신도 0.6 · 가리키는 말만 있으면 되묻기 | `flow.py` `classify` |
| 2 | 빠진 정보 확인(요청일 때) | [missing/prompt.md](missing/prompt.md) | [missing/rules.yaml](missing/rules.yaml): 보는 칸 · 질문 · 종류별 필수 칸 · 2개까지 · 묻는 순서 · 앞선 말 3개 · 글에서 바로 찾는 기기 · 빈도 | `flow.py` `check_missing` · `ask_missing` |
| 3 | 노드 실행 | `nodes/<노드>/prompt.md`(아래 표) | `nodes/<노드>/rules.yaml`: 쓸 수 있는 도구 등 | `flow.py` `NODES` · `orchestrator.py` |
| 4 | 승인 · 결과 | — | 승인 카드는 코드가 띄운다 | `orchestrator.py` · `approvals.py` |

## 노드 지시문에 쌓이는 네 겹

모델이 노드에서 받는 시스템 지시문은 아래 순서로 이어 붙는다.

| 겹 | 무엇 | 파일 | 팀이 바꾸나 |
|---|---|---|---|
| 1 | 직군 말투 | [presets/dev.yaml](presets/dev.yaml) · [presets/non_dev.yaml](presets/non_dev.yaml) | 바꾼다(말투 · 바꿔 쓸 용어) |
| 2 | 팀 맥락 | [team_context/sentences.yaml](team_context/sentences.yaml): 문장 틀. 구성원 · 채널 · 팀 지침은 앱 설정 · `.agency/team.yaml`에서 채운다 | 내용은 바꾼다, 문장 틀은 고정 |
| 3 | 노드 지시문 | `nodes/<노드>/prompt.md` | 고정(측정으로 확인한 것) |
| 4 | 공통 규칙 | [common.md](common.md): 조회하지 않은 사실은 쓰지 않음 · 모르면 확인 필요 · 한 일만 했다고 말함 | 고정 |

의도 분류 · 빠진 정보 확인은 네 겹을 쓰지 않고 자기 지시문 하나만 쓴다. 답은 JSON 하나다.

## 노드

| 노드 | 이름 | 판 | 직원 | 지시문 | 코드 규칙 |
|---|---|---|---|---|---|
| request | 요청 정리 | 5 | 접수 담당 | [prompt.md](nodes/request/prompt.md) | [rules.yaml](nodes/request/rules.yaml): 도구 `create_task` |
| status | 진행 답변 | 4 | 보고 담당 | [prompt.md](nodes/status/prompt.md) | [rules.yaml](nodes/status/rules.yaml): 조회 도구 · 규칙 ⑤ 구성원 빼기 · 첫 호출 도구 필수 · 목록 질문 낱말 · 일정 없음 한 줄 |
| change | 통역 | 3 | 통역 담당 | [prompt.md](nodes/change/prompt.md) | [rules.yaml](nodes/change/rules.yaml): 검색 도구 · 규칙 ⑤ · 첫 호출 도구 필수 |
| report | 진행 보고 | 4 | 보고 담당 | [prompt.md](nodes/report/prompt.md) | [rules.yaml](nodes/report/rules.yaml): 도구 `send_progress_report` |
| meeting | 회의 정리 | 13 | 회의 서기 | [prompt.md](nodes/meeting/prompt.md) · 글 메모 첫 턴 [memo_first_turn.md](nodes/meeting/memo_first_turn.md) | [rules.yaml](nodes/meeting/rules.yaml): 회의록 도구 · 글 메모 첫 턴에 빼는 도구. 받아쓰기 바로잡기 [stt_fixes.txt](nodes/meeting/stt_fixes.txt) · 팀 용어 [stt_terms.txt](nodes/meeting/stt_terms.txt) |
| files | 파일 정리 | 1 | (내 PC 전용) | [prompt.md](nodes/files/prompt.md) | [rules.yaml](nodes/files/rules.yaml): `fileflow` 도구 전부 |
| out_of_scope | 범위 안내 | 1 | 접수 창구 | [prompt.md](nodes/out_of_scope/prompt.md) | [rules.yaml](nodes/out_of_scope/rules.yaml): 도구 없음 |
| chat | 일반 대화 | 1 | 접수 창구 | [prompt.md](nodes/chat/prompt.md) | [rules.yaml](nodes/chat/rules.yaml): 도구 없음 |
| unclear | 되묻기 | 1 | 접수 창구 | [prompt.md](nodes/unclear/prompt.md) | [rules.yaml](nodes/unclear/rules.yaml): 도구 없음 |

판 번호와 판마다 바꾼 이유는 각 `prompt.md` 맨 위에 있다.

## 파일 모양

- `prompt.md`: 맨 위 `---` 사이에 `name` · `staff`(맡는 직원, 처리 기록에 보임) · `version`(노드만)을 둔다. 코드가 채우는 빈칸은 `$이름`이다. `$common`은 공통 규칙, `$examples`는 개발 용어 바꿔 쓰기 예시(`agent_host/plainwords.py`), `$intents` · `$fields`는 같은 폴더 `rules.yaml`의 목록, `$stt_fixes`는 받아쓰기 바로잡기 줄이다. 빈칸을 채우지 않으면 호스트가 뜰 때 오류가 난다.
- `rules.yaml`: 값과 그 값을 정한 이유(주석)를 함께 둔다. 낱말 규칙은 정규식이고, `{pattern, ignore_case: true}`는 대소문자를 가리지 않는다.

## 고칠 때

1. 지시문을 고치면 그 `prompt.md`의 `version`을 올리고, 맨 위 주석에 판 번호와 이유를 한 줄 더한다.
2. 같은 질문 세트로 다시 잰다: `scripts/eval_roles.py` · `scripts/run_scenarios.py`([측정 README](../../docs/tests/role-pairs/README.md)).
3. 일부러 바꾼 것이면 비교 기준을 다시 만든다: `host`에서 `python -m tests.prompt_snapshot`.
4. 지시문 페이지([manager-prompts.html](../../docs/flow/prompts/manager-prompts.html))를 다시 녹화한다(`prompt-viewer` Skill).

## 이 폴더에 없는 것

| 무엇 | 위치 | 이유 |
|---|---|---|
| 모델이 읽는 도구 설명 | `host/agents/tracker/agent.py` · `host/agents/fileflow/agent.py` | 도구 함수 정의에 붙어 있다. 옮기는 일은 따로 한다 |
| 개발 용어 바꿔 쓰기 예시 · 쉬운 말 검사 낱말 | `host/agent_host/plainwords.py` | 지시문(`$examples`)과 보낼 글 검사에 함께 쓴다 |
| 받아쓰기 처음 문맥 | `host/agent_host/transcribe.py` `stt_prompt` | 구성원 이름 + 위 팀 용어 파일로 만든다 |
| 이슈 본문 형식 | `host/agent_host/issue_format.py`, 팀별은 `.agency/team.yaml` | 모델이 아니라 코드가 칸을 본문으로 만든다 |
