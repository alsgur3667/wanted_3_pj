# 에이전트 데스크톱 앱 프로토타입 — 설계

작성일: 2026-10-19 · 상태: **승인 대기 (사용자 리뷰)**
관련: [아키텍처 v2](../../architecture.md)

## 1. 목적

Claude 같은 대화형 데스크톱 앱에 여러 에이전트를 꽂아 쓰는 플랫폼의 **프로토타입**.
사용자는 에이전트별 설정값과 직군별 프리셋으로 자기 환경에 맞게 바꿔 쓴다.
첫 에이전트는 기존 FileFlow(파일 찾기·정리)를 재구성한 **파일 정리기**다.

**성공 기준**

1. `agents/` 아래에 폴더를 하나 추가하면 앱을 다시 켰을 때 그 에이전트를 대화에서 쓸 수 있다
2. 하나의 대화에서 LLM이 에이전트 도구를 골라 호출하고, 그 과정이 화면에 카드로 보인다
3. 파일을 바꾸는 도구는 **사용자가 승인하기 전에는 절대 실행되지 않는다**
4. 수동 시나리오 3개가 실제 OpenAI로 끝까지 동작한다 (11절)

## 2. 확정한 결정

| 항목 | 결정 | 비고 |
|---|---|---|
| UI | Flutter 데스크톱 (Windows) | 웹 UI 추천은 거절됨. 개발 중 `-d chrome`도 사용 가능 |
| 구조 | Flutter 앱 ↔ localhost Python **에이전트 호스트** | 에이전트는 Python으로 작성 |
| 에이전트 추가 | `agents/<id>/` 폴더 하나 | 도구 형식은 MCP와 같은 모양(이름·설명·JSON 스키마) |
| 호출 방식 | 대화창 하나, LLM이 도구를 골라 호출 | |
| 사용자 맞춤 | 에이전트별 설정값, 직군별 프리셋 | 에이전트 켜기/끄기, 모델 선택은 1차 제외 |
| LLM | OpenAI (모델 이름은 `.env`) | 4090 전환은 2차 |
| 저장 | 로컬 SQLite (대화, 설정) | Supabase는 2차 |
| FileFlow | 코어와 테스트를 옮기고 PySide6 화면은 버림 | 코어는 수정하지 않는 것이 원칙 |

## 3. 저장소 구조

```
wanted_3_pj/
├── host/                       Python 에이전트 호스트
│   ├── agent_host/
│   │   ├── spec.py             Agent · Setting · @tool · 스키마 생성
│   │   ├── registry.py         agents/ 폴더 훑기, 로드 실패 격리
│   │   ├── presets.py          presets/*.yaml 읽기
│   │   ├── llm.py              OpenAI 스트리밍 + 테스트용 가짜 LLM
│   │   ├── orchestrator.py     대화 한 턴: LLM ↔ 도구 ↔ 승인
│   │   ├── store.py            SQLite (대화, 메시지, 설정)
│   │   └── api.py              FastAPI 엔드포인트, SSE
│   ├── fileflow/               기존 코어 그대로 복사 (scanner·finder·planner·mover·safety·journal·categories·formatting)
│   ├── agents/
│   │   └── fileflow/agent.py   파일 정리기 에이전트 (코어를 감싸는 도구들)
│   ├── presets/                직군 프리셋 yaml
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example            OPENAI_API_KEY, OPENAI_MODEL
├── app/                        Flutter 데스크톱 앱
└── run_host.bat                호스트 실행
```

FileFlow 코어를 `host/fileflow/`에 **패키지 이름 그대로** 두는 이유: 기존 import와 테스트가 수정 없이 돈다.
옮긴 첫 커밋은 "기존 코드 임포트"로 따로 남겨, 프로젝트 기간 전 작업과 구분한다.

## 4. 에이전트 규격

```python
# host/agents/fileflow/agent.py
AGENT = Agent(
    id="fileflow",
    name="파일 정리기",
    description="PC의 파일을 이름·종류·날짜로 찾고, 폴더를 종류별로 정리합니다",
    settings=[
        Setting("roots", "다룰 폴더", type="folders", required=True),
    ],
    tools=[find_files, plan_organize, apply_plan, undo_last],
)

@tool(requires_approval=True, preview=preview_apply)
def apply_plan(ctx: ToolContext, plan_id: str, exclude: list[str] = []) -> dict:
    """정리 계획을 실행한다. 사용자가 승인한 뒤에만 불린다."""
```

| 요소 | 규칙 |
|---|---|
| `Agent` | `id`(폴더 이름과 같음), `name`, `description`, `settings`, `tools` |
| `Setting` | `key`, `label`, `type`(`text` · `folders` · `choice` · `bool`), `required`, `default`, `choices` |
| `@tool` | 함수 이름 = 도구 이름. docstring = 설명. 타입 힌트 → JSON 스키마(pydantic). `ctx`는 스키마에서 뺀다 |
| `requires_approval` | `True`면 실행 전 승인 카드. `preview(ctx, **args)`가 카드에 보일 요약과 표를 만든다 |
| `ToolContext` | 그 에이전트의 현재 설정값(`ctx.settings`)과 에이전트 전용 메모리(`ctx.state`) |
| LLM에 보내는 도구 이름 | `<agent_id>__<tool>` (예: `fileflow__find_files`). 에이전트끼리 이름이 겹치지 않게 |

**등록**: 호스트가 시작할 때 `agents/*/agent.py`를 import해 `AGENT`를 읽는다.
import가 실패하거나 규격이 틀리면 **그 에이전트만 빼고** 시작하고, 실패 이유를 `/agents`에 담는다.

## 5. 직군 프리셋

```yaml
# host/presets/developer.yaml
id: developer
name: 개발자
system_prompt: |
  당신은 개발자의 업무를 돕는다. 답은 짧게, 근거와 함께. 불필요한 수식어를 쓰지 않는다.
agents: [fileflow]
settings:            # 에이전트 설정 기본값 (사용자가 바꾼 값이 우선)
  fileflow: {}
```

1차 프리셋: `general`(기본), `developer`, `office`(사무직). 프리셋을 바꾸면 **그 뒤 메시지부터** 시스템 프롬프트와 쓸 에이전트가 바뀐다.

## 6. 파일 정리기 에이전트 도구

| 도구 | 입력 | 하는 일 | 승인 |
|---|---|---|---|
| `find_files` | `query`, `categories?`, `modified_after?`, `min_size_mb?`, `limit=20` | 설정한 폴더를 처음 한 번 스캔해 메모리에 두고(`ctx.state`), 기존 `finder.search`로 찾는다 | 불필요 |
| `plan_organize` | `folder` | 기존 `scanner` → `planner`로 이동 계획을 만들고 `plan_id`와 요약을 돌려준다 | 불필요 |
| `apply_plan` | `plan_id`, `exclude?` | 기존 `mover.apply_plan` + `journal.record` | **필요** |
| `undo_last` | 없음 | 기존 `journal.last_batch` → `mover.undo_batch` | **필요** |

- `folder`는 설정한 `roots` **안쪽**이어야 한다 (`safety.is_inside`). 밖이면 거절하고 이유를 돌려준다
- 계획은 메모리에만 둔다. 호스트를 다시 켜면 사라지고, `apply_plan`은 "계획이 만료됨, 다시 만들어 주세요"를 돌려준다
- 도구 결과는 LLM이 읽기 좋은 요약 + 화면용 표를 함께 돌려준다. 파일 목록은 `limit`으로 자른다

## 7. 호스트 API

`http://127.0.0.1:8765` (localhost만 열림)

| 엔드포인트 | 용도 |
|---|---|
| `GET /health` | 앱이 호스트 연결을 확인 |
| `GET /agents` | 에이전트 목록, 설정 스키마, 현재 설정값, 로드 실패 목록 |
| `PUT /agents/{id}/settings` | 설정 저장 (스키마로 검증) |
| `GET /presets` | 프리셋 목록 |
| `GET /conversations` · `GET /conversations/{id}` | 대화 목록 · 메시지 |
| `POST /conversations` | 새 대화 (`preset_id`) |
| `POST /conversations/{id}/messages` | `{text, preset_id}` 전송. 프리셋이 바뀌었으면 대화의 프리셋을 갱신. 응답은 **SSE 스트림** |
| `POST /approvals/{id}` | `{"approve": true\|false}` |

**SSE 이벤트**

| 이벤트 | 내용 |
|---|---|
| `text_delta` | 응답 글자 조각 |
| `tool_call` | `call_id`, `agent`, `tool`, `args` |
| `approval_request` | `approval_id`, `call_id`, `summary`, `table` |
| `settings_required` | `agent`, 빠진 설정 항목 |
| `tool_result` | `call_id`, `ok`, `summary`, `table?`, `error?`, `denied` |
| `error` | 사람이 읽을 메시지, `retryable` |
| `done` | 한 턴 끝 |

## 8. 대화 한 턴의 흐름 (오케스트레이터)

1. 사용자 메시지를 저장하고, 프리셋의 시스템 프롬프트 + 그 프리셋 에이전트들의 도구 목록으로 LLM을 스트리밍 호출한다
2. 글자는 `text_delta`로 흘려보낸다
3. LLM이 도구를 부르면 `tool_call`을 보낸다
   - 필수 설정이 비어 있으면 실행하지 않고 `settings_required`를 보낸 뒤 LLM에 "설정 필요"를 결과로 준다
   - `requires_approval`이면 `preview`로 `approval_request`를 보내고 **응답을 기다린다**. 거절이면 "사용자가 거절함"을 결과로 준다
4. 도구를 실행하고 `tool_result`를 보낸 뒤, 결과를 LLM에 넣고 1로 돌아간다
5. LLM이 도구 없이 답을 끝내면 `done`

**한도**: 한 턴에 도구 호출은 최대 8번. 넘으면 멈추고 `error`.

## 9. Flutter 앱 화면

| 영역 | 내용 |
|---|---|
| 사이드바 | 새 대화, 날짜별 대화 목록, 설정 |
| 상단 | 직군 프리셋 드롭다운 |
| 메시지 | 마크다운, 스트리밍 |
| 도구 카드 | 접힌 한 줄(에이전트 · 도구 · 진행/성공/실패). 펼치면 입력과 결과 표 |
| 승인 카드 | 요약 + 미리보기 표 + [거절] [승인하고 실행]. 응답 전까지 입력창 잠금 |
| 설정 필요 카드 | 빠진 항목 + "설정 열기" |
| 입력창 | 하단 고정, Enter 전송, Shift+Enter 줄바꿈 |
| 설정 화면 | 에이전트별로 `settings` 스키마를 보고 폼을 자동 생성. `folders`는 윈도우 폴더 선택 대화상자 |
| 연결 배너 | 호스트가 꺼져 있으면 "호스트에 연결할 수 없음 · 다시 시도", 입력창 비활성 |

**디자인**: Claude처럼 따뜻한 크림색 배경, 절제된 색, 넉넉한 여백. 라이트·다크. 포인트 색은 포스터의 네이비·하늘색.
**상태 관리**: Flutter 기본 `ChangeNotifier`. 화면이 몇 개 안 되므로 상태 관리 라이브러리는 쓰지 않는다.
**SSE → 화면 상태** 변환은 순수 Dart 클래스로 분리해 단위 테스트한다.

## 10. 오류 처리

| 상황 | 동작 |
|---|---|
| 호스트 꺼짐 | 연결 배너, 입력창 비활성 |
| OpenAI 키 없음 · 한도 초과 · 네트워크 | `error` 이벤트(`retryable`), 화면에 "다시 보내기". 키 없음은 `.env` 안내 |
| 도구 실행 중 예외 | 그 도구만 실패. `tool_result.ok=false`, 오류 내용을 LLM에 전달. 호스트는 계속 동작 |
| 필수 설정 누락 | 실행 전 차단, `settings_required` |
| 승인 대기 중 연결 끊김 · 앱 종료 | 그 승인은 **자동 거절** |
| 승인과 실행 사이 파일 변경 | 기존 FileFlow 규칙 그대로 (건너뛰고 이유 기록, 덮어쓰지 않음) |
| 에이전트 로드 실패 | 그 에이전트만 제외, `/agents`에 이유 |

## 11. 테스트

| 대상 | 방법 |
|---|---|
| FileFlow 코어 | 기존 코어 테스트를 옮겨 그대로 통과 (PySide6 화면 테스트와 `conftest.py`의 Qt 부분은 제외) |
| 에이전트 규격 | 함수 → 스키마 생성, `ctx` 제외, 폴더 자동 등록, 로드 실패 격리 |
| 오케스트레이터 | **가짜 LLM**(미리 정한 도구 호출·글자를 돌려줌)으로 OpenAI 없이: 도구 호출, 설정 누락, 승인·거절, 예외 전달, 호출 한도 |
| 승인 안전성 | 승인 전에는 `apply_plan`이 실행되지 않는다. 승인 검사를 지우는 버그를 넣어 테스트가 잡는지 확인 |
| 파일 정리기 도구 | 임시 폴더로 찾기, 계획, 실행, 되돌리기, `roots` 밖 거절, 만료된 계획 |
| 호스트 API | FastAPI TestClient로 SSE 이벤트 순서 |
| Flutter | SSE → 화면 상태 변환 단위 테스트. 화면은 직접 띄워 확인 |
| 실제 LLM (수동) | ① "다운로드 폴더에서 견적서 찾아줘" ② "다운로드 폴더 정리해줘" → 승인 ③ "방금 거 되돌려줘" |

## 12. 1차 범위에서 뺀 것

| 항목 | 다시 넣을 시점 |
|---|---|
| 내용 기반 검색 (이미지·음성·문서) | 콘텐츠 서버(아키텍처 v2 ①) 이후 |
| 4090 모델 전환 | 프로토타입 동작 확인 후 |
| Supabase (대화·설정 동기화) | 모바일 또는 여러 기기가 필요할 때 |
| 앱이 호스트를 자동 실행 | 배포 패키징 단계 |
| 에이전트 켜기/끄기, 모델 선택 UI | 사용자 요청 시 |
| 모바일 | 데스크톱 프로토타입 이후 |
| MCP 서버로 노출 | 도구 모양을 맞춰 두었으므로 필요할 때 어댑터 추가 |
