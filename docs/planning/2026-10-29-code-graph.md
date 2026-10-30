# 코드 연결 지도 — 2026-10-29

graphify(코드와 문서를 읽어 «무엇이 무엇과 이어지나»를 지도로 만드는 도구)로 프로젝트를 읽고, 그 지도를 실제 코드와 대조한 결과다. 도면을 넣은 화면판은 [2026-10-29-code-graph.html](2026-10-29-code-graph.html) 이다.

- 기준 코드: main `8322633`. 지시문을 `host/prompts/` 로 옮긴 PR #155 까지 들어 있다.
- 줄 번호: 10/30 main `cb35b50` 에서 다시 열어 맞췄다(#158 · #159 병합으로 `orchestrator.py` 줄이 밀렸다). 지도의 연결 자체는 `8322633` 기준이다.
- 도구: graphify 0.9.97. 참고 안내는 [graphify 가이드](https://wanted-dl-project.vercel.app/references/graphify/graphify-guide) 다.
- 지도 원본(`graphify-out/`)은 저장소에 올리지 않는다. 다시 만드는 방법은 8절에 있다.

## 1. 무엇을 읽었나

| 영역 | 폴더 | 파일 | 지도 노드 | 묶음 |
|---|---|---|---|---|
| 앱 | `app/lib/` | 21 | 515 | 18 |
| 호스트 코어 | `host/agent_host/` | 27 | 560 | 36 |
| 지시문 · 코드 규칙 | `host/prompts/` | 30 | 119 | 9 |
| 직원(에이전트) | `host/agents/` | 2 | 73 | 3 |
| 파일 정리 코어 | `host/fileflow/` | 12 | 160 | 9 |
| 서버 | `server/` | 12 | 332 | 27 |
| 흐름 문서 | `docs/flow/` 의 README · DESIGN · yaml | 7 | 84 | 4 |

- **노드**는 지도의 점 하나다. 함수 · 클래스 · 설정 항목 · 문서 속 개념이 각각 노드가 된다. 외부 라이브러리(`base64` 같은 것) 노드 183개는 표에서 뺐다.
- **묶음**은 서로 많이 이어진 노드를 도구가 자동으로 모은 덩어리다.
- 테스트, 페이지 생성 코드(`docs/flow/**/build/`), HTML · CSS · 그림은 읽지 않았다. 구조를 보는 데 방해가 되기 때문이다.

전체는 노드 2,026개, 연결 3,747개, 묶음 109개다. 연결의 95%는 코드에서 바로 읽은 것(import · 호출 · 정의)이다. 나머지 182개는 도구가 짐작한 **추정** 연결이다.

## 2. 영역 사이 연결

| 연결 | 지도에 있나 | 근거 |
|---|---|---|
| 앱 → 호스트 | 없음 | 앱(Dart)은 HTTP 로 호스트(Python)를 부른다. 도구는 언어가 다른 코드 사이를 잇지 않는다. `app/lib/api/host_client.dart` → `host/agent_host/api.py` |
| 호스트 코어 → 지시문 폴더 | 손으로 넣음 | 코드가 `prompts.py` 로 `host/prompts/` 의 md · yaml 을 읽는다. 도구는 파일 읽기를 연결로 잡지 못해 5절에서 보정했다 |
| 호스트 코어 ↔ 직원 | 있음 | 직원 도구는 `spec.py` 의 `ToolContext` · `tool()` 로 만든다. 작업 도구 직원은 `trackers.py` 를 부른다 |
| 직원 → 파일 정리 코어 | 있음 | 파일 정리 직원(`agents/fileflow/agent.py`)이 `fileflow/` 의 계획 · 이동 · 색인을 부른다 |
| 호스트 → 서버 | 없음 | 호스트는 HTTP 로 서버의 LLM · STT 를 부른다(`llm.py` · `transcribe.py`) |
| 흐름 문서 → 호스트 | 있음(문서에서 뽑음) | `docs/flow/README.md` 와 `host/prompts/README.md` 가 지시문 네 겹과 한 턴의 순서를 설명한다 |

지도만 보면 앱 · 호스트 · 서버가 세 섬으로 떨어져 보인다. 실제로는 HTTP 로 이어져 있다.

## 3. 호스트 안쪽 연결

오케스트레이터(`orchestrator.py`, 한 턴을 처음부터 끝까지 진행하는 부분)가 가운데 있다. 아래 숫자는 두 파일(또는 폴더) 사이의 지도 연결 수다. 12개 이상만 적었다.

| A | B | 연결 | 뜻 |
|---|---|---|---|
| 도구 규격(`spec.py`) | 작업 도구 직원(`agents/tracker/agent.py`) | 43 | 도구 함수가 `ToolContext` 를 받고 `ToolError` 를 낸다 |
| 흐름 노드(`flow.py` · `approvals.py`) | 오케스트레이터 | 36 | 분류 뒤 노드로 보내고 승인 카드를 기다린다 |
| 파일 정리 직원 | 파일 정리 코어(`fileflow/`) | 34 | 계획 · 이동 · 되돌리기 · 색인을 부른다 |
| 파일 정리 직원 | 도구 규격 | 33 | 작업 도구 직원과 같은 규격으로 도구를 만든다 |
| 흐름 노드 | 지시문 폴더(`host/prompts/`) | 27 | 노드마다 `prompt.md` · `rules.yaml` 을 읽는다. 대부분 5절에서 손으로 넣은 연결이다 |
| 호스트 HTTP API(`api.py`) | 저장소 · 프로젝트 설정(`store.py` · `project.py`) | 26 | 계정 · 대화 · 프로젝트를 읽고 쓴다 |
| 오케스트레이터 | 저장소 · 프로젝트 설정 | 22 | 대화 기록을 읽고 쓰고, 프로젝트 지시문을 가져온다 |
| 오케스트레이터 | LLM 연결(`llm.py`) | 14 | 모델을 부르고, 실패(`LLMError`)를 받는다 |
| 오케스트레이터 | 회의 받아쓰기(`transcribe.py`) | 14 | 녹음이 오면 받아쓰기를 시작한다 |
| 작업 도구 직원 | 이슈 트래커 연결(`trackers.py`) | 12 | 이슈 찾기 · 만들기 · 회의록 저장 |

## 4. 가장 많이 연결된 곳

| 순위 | 노드 | 위치 | 연결 | 하는 일 |
|---|---|---|---|---|
| 1 | `create_app()` | `host/agent_host/api.py` | 86 | 호스트 HTTP API 전체를 만든다 |
| 2 | `ToolContext` | `host/agent_host/spec.py` | 45 | 도구가 받는 실행 환경. 두 직원의 도구가 모두 쓴다 |
| 3 | `Store` | `host/agent_host/store.py` | 41 | 대화 · 계정 · 설정을 SQLite 에 저장한다 |
| 4 | `Orchestrator` | `host/agent_host/orchestrator.py` | 34 | 한 턴을 진행한다 |
| 5 | 지시문 폴더 안내 | `host/prompts/README.md` | 34 | 지시문과 코드 규칙을 어디서 고치는지 설명한다 |
| 6 | `TrackerError` | `host/agent_host/trackers.py` | 32 | 작업 도구 실패. 사용자에게 그대로 보여 준다 |
| 7 | `ToolError` | `host/agent_host/spec.py` | 26 | 도구 실패의 공통 형태 |
| 8 | `_node()` | `host/agent_host/flow.py` | 24 | 노드 하나의 지시문 · 도구 목록을 파일에서 만든다. 24개 가운데 18개는 손으로 넣은 «읽는다» 연결이다 |

[프로젝트 구조 설명](2026-10-29-project-structure.md)이 중심으로 설명한 부분(API · 오케스트레이터 · 흐름 · 도구 규격)과 같다. 도구 목록에 있던 `environment`(`server/compose.yml` 의 설정 칸)는 연결이 많을 뿐 구조의 중심이 아니어서 뺐다.

## 5. 코드와 대조한 결과

### 맞은 것

추정 연결 182개 가운데 호출 · 사용 연결 12개를 무작위로 뽑아, 도구가 적은 줄 번호를 원본에서 열어 봤다. 12개 모두 맞았다.

| 추정 연결 | 원본 줄 |
|---|---|
| `run_turn()` 이 `add_message()` 를 부른다 | `orchestrator.py:154` |
| `run_turn()` 이 `see()` 를 부른다 | `orchestrator.py:180` |
| `run_turn()` 이 `deny_all()` 을 부른다 | `orchestrator.py:326` |
| `Orchestrator` 가 `LLMError` 를 받는다 | `orchestrator.py:218` |
| `Orchestrator` 가 `Registry` 를 받는다 | `orchestrator.py:54` |
| `_write_trace()` 가 `safe_write()` 를 부른다 | `orchestrator.py:432` |
| `restore_team_project()` 가 `find_project()` 를 부른다 | `project.py:183` |
| `restore_team_project()` 가 `TeamService` 를 받는다 | `project.py:171` |
| `search_tasks()` 가 `ToolError` 를 낸다 | `agents/tracker/agent.py:129` |
| `preview_undo()` 가 `ToolContext` 를 받는다 | `agents/fileflow/agent.py:177` |
| `_plan_one()` 이 `FileEntry` 를 받는다 | `fileflow/planner.py:108` |
| `_plan_one()` 이 `CollisionError` 를 받는다 | `fileflow/planner.py:128` |

문서에서 뽑은 연결 두 가지도 코드에서 확인했다. 팀 용어 파일 `stt_terms.txt` 는 받아쓰기 처음 문맥이 된다(`transcribe.py:202-205`). 회의 정리 지시문의 빈칸 `$stt_fixes` 는 `flow.py:74` 가 채운다(`host/prompts/nodes/meeting/prompt.md:15`).

### 빠진 것과 보정

| 문제 | 원인 | 보정 |
|---|---|---|
| 코드가 `host/prompts/` 의 지시문 · 규칙 파일을 읽는데 선이 없다 | 도구는 코드가 파일을 읽는 동작을 연결로 잡지 못한다 | «읽는다» 연결 29개를 손으로 넣었다(아래 표) |
| `host/prompts/team_context/sentences.yaml` 이 지도에 없다 | 읽기는 했지만 노드가 생기지 않았다. 원인은 확인하지 못했다 | 보정하지 못했다. `project.py:46` · `team.py:91` 이 이 파일을 읽는다 |
| 앱 · 호스트 · 서버가 떨어져 보인다 | 언어가 다르고 HTTP 로만 이어진다 | 지도는 고치지 않았다. 2절 표와 HTML 도면에 손으로 그렸다 |

| 읽는 코드 | 읽는 파일 | 개수 | 근거 |
|---|---|---|---|
| `flow.py` | `classify/` · `missing/` 의 `prompt.md` · `rules.yaml`, `common.md` | 5 | `flow.py:21-22`, `26`, `34`, `47` |
| `flow.py` 의 `_node()` | 노드 9개의 `prompt.md` · `rules.yaml` | 18 | `flow.py:74-75` |
| `flow.py` 의 `_stt_fixes()` | `stt_fixes.txt` · `stt_terms.txt` | 2 | `flow.py:39-40` |
| `transcribe.py` 의 `stt_prompt()` | `stt_terms.txt` | 1 | `transcribe.py:202` |
| `orchestrator.py` | `nodes/meeting/memo_first_turn.md` | 1 | `orchestrator.py:37` |
| `api.py` 의 `create_app()` | `presets/dev.yaml` · `non_dev.yaml` | 2 | `api.py:145` |

손으로 넣은 연결에는 지도 안에서 `note: 수동 대조 보정 10-29` 를 달았다.

## 6. 이 지도로 알 수 없는 것

- **실행 순서.** 지도는 «이어져 있다»만 보여 준다. 한 턴이 어떤 순서로 도는지는 [서비스 전체 흐름](../flow/service-explained/ai-service-explained.html)을 본다.
- **지시문 내용.** 지도에는 지시문 파일과 그 안의 개념만 노드로 들어간다. 실제 지시문과 모델의 답은 [지시문과 실제 답](../flow/prompts/manager-prompts.html)을 본다.
- **HTTP 경계.** 앱 → 호스트, 호스트 → 서버 연결은 지도에 없다.
- **혼자 떨어진 노드 414개.** 대부분 Dart 위젯의 필드 이름이나 설정 칸이다. 빠진 기능을 뜻하지 않는다.

## 7. 구조에 대해 새로 보인 것

- 지시문이 `host/prompts/` 로 나오면서, 지시문 폴더를 읽는 코드가 여섯 파일로 정리됐다(`flow.py` · `orchestrator.py` · `project.py` · `team.py` · `transcribe.py` · `api.py`). 앞의 넷은 `prompts.py` 를 거쳐 읽는다. `transcribe.py:202` 와 `api.py:145` 는 경로를 직접 적는다.
- 서버 쪽 묶음이 27개로 잘게 나뉜다. 그중 13개는 `compose.yml`, 6개는 `ops.py` 에서 나왔다. compose 는 서비스마다 설정 칸이 따로 있고, `ops.py` 는 명령마다 함수가 따로 있어서 서로 이어지는 선이 적다.
- 호스트 HTTP API(`create_app()`)가 연결 86개로 가장 크다. HTTP 경로 31개가 모두 `create_app()` 한 함수 안에 있어서다(`api.py:136` 부터). 나눌지는 정하지 않았다.
- 두 직원은 모두 `spec.py`(`ToolContext` · `tool()` · `ToolError`)로 도구를 만든다. 직원을 늘릴 때도 이 규격을 그대로 쓰면 된다.

## 8. 다시 만드는 방법

1. graphify 를 설치한다: `uv tool install graphifyy`
2. 저장소 루트에서 Claude Code 를 열고 `/graphify .` 를 실행한다. 범위는 `graphify-out/.graphify_build.json` 의 `excludes` 로 정한다.
3. 결과는 `graphify-out/graph.html`(지도) · `GRAPH_REPORT.md`(요약) · `graph.json`(원본)이다.
4. 코드를 고친 뒤에는 `graphify update .` 로 코드 부분만 다시 읽는다(모델을 쓰지 않는다). 손으로 넣은 연결은 다시 넣어야 한다.

`graphify-out/` 은 `.gitignore` 가 아니라 각자 PC 의 `.git/info/exclude` 로 뺀다.
