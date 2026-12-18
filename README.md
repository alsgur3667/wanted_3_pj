# AI Agency

AI Agency는 팀 채팅에서 요청과 진행 상황을 정리하는 AI 매니저다. 비개발자의 말이나 화면 캡처를 개발자가 처리할 수 있는 이슈 초안으로 바꾸고, 개발 상황을 비개발자에게 필요한 말로 전한다. 녹음을 회의록과 할 일로 바꿀 수도 있다. 2026년 10월 20일부터 11월 2일까지 진행한 2인 팀 프로젝트에서 시작했다.

[실행하기](#실행하기) · [구조](#구조) · [검증](#검증) · [문서와 발표 자료](#문서와-발표-자료)

## 실행하기

Windows에서 Python 3.11 이상과 Windows 데스크톱 빌드가 가능한 Flutter 환경을 준비한다. uv가 설치되어 있으면 호스트 의존성 설치에 사용한다.

1. [start_app.bat](start_app.bat)을 실행한다. 처음에는 `host/.venv`를 만들고 의존성을 설치한 뒤 Flutter 앱을 빌드한다.
2. 앱의 「모델 관리」에서 사용할 모델을 고른다. Claude Code에 로그인한 PC에서는 「내 Claude CLI」를 선택할 수 있다. 별도 OpenAI 호환 서버는 `host/.env`에서 `OPENAI_BASE_URL`, `OPENAI_MODEL`, `OPENAI_API_KEY`로 설정한다.
3. 요청을 보내 이슈 초안이나 확인 질문을 본다. 이슈를 실제 도구에 쓰려면 연동 설정과 사용자의 승인이 필요하다.

앱이나 호스트를 따로 실행하려면 [run_host.bat](run_host.bat)과 [run_app.bat](run_app.bat)을 각각 연다. 호스트가 준비되면 `http://127.0.0.1:8765/health`가 서비스 이름과 상태를 반환한다.

## 구조

| 위치 | 역할 |
|---|---|
| [app/lib/main.dart](app/lib/main.dart) · [app/lib](app/lib/) | Flutter 데스크톱 화면과 상태를 관리한다. 채팅, 캡처·녹음 첨부, 승인 카드를 표시한다. |
| [host/agent_host/api.py](host/agent_host/api.py) · [orchestrator.py](host/agent_host/orchestrator.py) | FastAPI 호스트가 입력을 받고, 첨부를 처리한 뒤 의도에 따라 노드와 도구를 고른다. |
| [host/agent_host/flow.py](host/agent_host/flow.py) · [host/prompts](host/prompts/) | 역할과 팀 맥락을 반영해 지시문을 구성한다. 모델이 의도·문장을 만들고, 호스트가 실행 순서와 허용 도구를 제어한다. |
| [host/agent_host/approvals.py](host/agent_host/approvals.py) · [store.py](host/agent_host/store.py) | 외부 작업을 바꿀 때 승인을 받고 대화 상태를 SQLite에 기록한다. |
| [server](server/) · [ml](ml/) | 모델 서빙과 관측 도구를 담는다. 소형 모델 의도 분류는 별도 실험이다. |

캡처는 PaddleOCR로 문자를 읽고, 녹음은 음성 인식과 화자 구분을 거쳐 회의 정리 노드로 전달한다. 작업 도구는 팀별 설정에 따라 GitHub, Jira, Notion, Slack 등을 사용한다. [현재 구현 구조](docs/planning/2026-10-29-project-structure.md) · [처리 흐름과 프롬프트](docs/flow/README.md)

## 검증

호스트를 처음 설치한 Windows에서 저장소 루트 기준으로 실행한다.

```powershell
Set-Location host
.\.venv\Scripts\python.exe -m pytest
Set-Location ../app
flutter test
```

호스트 테스트는 HTTP 경로, 승인, 프롬프트, 도구 호출 등을 확인한다. 앱 테스트는 화면 상태와 도구 연동에 쓰는 데이터 처리를 다룬다. 직군별 답 품질은 [측정 사례와 실행법](docs/tests/role-pairs/README.md)에 있다.

## 문서와 발표 자료

| 문서 | 내용 |
|---|---|
| [흐름 설명](docs/flow/README.md) · [프롬프트 보기](docs/flow/prompts/manager-prompts.html) | 입력을 받아 분류한 뒤 답과 도구 요청을 만드는 과정 |
| [역할별 결과](docs/planning/2026-10-29-role-results.md) · [중간 점검](docs/planning/2026-10-27-mid-check.md) | 개발자와 비개발자가 같은 일에서 보는 답의 차이 |
| [GPU 서버 운영](docs/server.md) · [공유용 빌드](docs/share-build.md) | 모델 서버를 실행하고 Windows 배포본을 만드는 절차 |
| [이슈 형식](docs/issue-format.md) · [일정 기록](docs/tracking/) | 팀에 맞춰 이슈 필드를 바꾸고 보드를 내보내는 방법 |
| [초기 아키텍처 초안](docs/architecture.md) · [결정 기록](docs/decisions/) · [개발 기록](docs/devlog/) · [회고](docs/retro/) | 초기 Supabase·Celery 설계와 이후 선택의 경위 |

외부 구성 요소의 고지는 [서버 공지](server/NOTICE.txt)와 [스킬 고지](skills/THIRD_PARTY_NOTICES.md)에 있다.
