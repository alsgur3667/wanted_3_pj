# AI Agency — wanted_3_pj

소통 오류와 기록 누락을 줄이는, 팀 전담 AI 매니저. 비개발자의 요청은 개발자의 할 일로, 개발자의 작업은 비개발자의 언어로 바꾼다. 2인 팀 AI 서비스 포트폴리오 프로젝트 (2026-10-20 ~ 11-02).

## 시스템 아키텍처

![시스템 아키텍처 v2](docs/architecture.png)

구성 요소, 흐름, 1차 범위에서 뺀 것과 그 이유는 [docs/architecture.md](docs/architecture.md)에 있다.

## 새 PC에서 실행하기

준비물: Python 3.11 이상, 앱을 빌드할 Flutter. [uv](https://docs.astral.sh/uv/)가 있으면 설치가 빠르다(없으면 pip로 설치한다).

1. 저장소 맨 위의 `setup_host.bat`을 한 번 실행한다. `host\.venv`를 만들고 `host/requirements.txt`를 설치한다(PaddleOCR 포함 약 1GB). `host\.env`가 없으면 `.env.example`을 복사해 만든다.
2. `host\.env`를 채운다. 이 PC의 Claude Code에 본인 계정으로 로그인돼 있으면 모델 설정은 건너뛰어도 된다(앱 «모델 관리»의 «내 Claude CLI», 쓰는 조건은 [설계 4절](docs/superpowers/specs/2026-11-05-one-click-local-cli-design.md)). 그 밖에는 아래처럼 넣는다. 팀 서버 모델을 쓸 때는 SSH 터널을 연 뒤(`python server/ops.py tunnel gateway`, [docs/server.md](docs/server.md)) 아래처럼 넣는다. 서버 모델은 키를 검사하지 않으므로 `OPENAI_API_KEY`에는 빈칸이 아닌 아무 값을 넣는다. 실제 키 · 토큰은 `host\.env`에만 두고 커밋하지 않는다.
   ```
   OPENAI_BASE_URL=http://127.0.0.1:8210/v1
   OPENAI_MODEL=cyankiwi/Qwen3-VL-8B-Instruct-AWQ-4bit
   OPENAI_API_KEY=local
   ```
3. `start_app.bat`을 연다. 처음 한 번은 앱을 빌드하고, 그 뒤에는 만들어진 앱을 바로 연다. 호스트는 앱이 창 없이 켜고, 앱을 끄면 함께 끝난다. 실패하면 이유와 «다시 시도»가 앱에 보이고, 기록은 `%LOCALAPPDATA%\AgentHost\host.log`에 남는다.

개발할 때는 `run_host.bat`으로 호스트를 따로 켜고 `run_app.bat`으로 앱을 다시 빌드해 연다. 따로 켠 호스트는 앱을 닫아도 그대로 있다. `http://127.0.0.1:8765/health`가 `{"ok":true,"service":"agent-host"}`면 호스트가 떠 있는 것이다.

## 문서

| 문서 | 내용 |
|---|---|
| [docs/architecture.md](docs/architecture.md) | 시스템 아키텍처 v2 |
| [docs/server.md](docs/server.md) | GPU 서버 운영 — 배치 규칙, 운영 도구(`server/ops.py`) |
| [docs/issue-format.md](docs/issue-format.md) | 이슈 본문 형식 — 기본 칸, 팀이 형식 바꾸는 법(앱 설정 · `.agency/team.yaml`) |
| [docs/tracking/](docs/tracking/) | 일정 보드 내보내기 · 다시 채우기(`scripts/project_board.py`) |
| [docs/decisions/](docs/decisions/) | 팀이 정할 것 · 정한 것의 결정 자료 |
| [docs/superpowers/specs/](docs/superpowers/specs/) | 설계 스펙 |
| [docs/superpowers/plans/](docs/superpowers/plans/) | 구현 계획 |
| [docs/devlog/](docs/devlog/) | 날짜별 개발 기록 |
| [docs/retro/](docs/retro/) | 날짜별 회고 |
| [docs/research/README.md](docs/research/README.md) | 프로젝트 근거 자료 — 협업 · AI 활용 불편 |

## 발표 · 설명 자료

| 자료 | 무엇을 보여 주나 | 다시 만들기 |
|---|---|---|
| [docs/flow/](docs/flow/README.md) | AI 가 어떻게 동작하나 — 흐름 설명 페이지와 만드는 도구를 한 폴더에 | 페이지마다 다름([안내](docs/flow/README.md)) |
| [docs/flow/prompts/manager-prompts.html](docs/flow/prompts/manager-prompts.html) | 매니저가 질문을 처리하는 단계 — 어떤 역할의 모델(OCR · STT · LLM)이 무엇을 받고 돌려주는지, 지시문 원문, 활용하는 모델 | `python docs/flow/prompts/build/build_prompt_viewer.py` ([안내](docs/flow/prompts/README.md)) |
| [docs/planning/2026-10-29-role-results.md](docs/planning/2026-10-29-role-results.md) | 같은 일에 개발자 · 비개발자가 받는 답과 각자 얻는 것(실제 답) | — |
| [docs/tests/role-pairs/README.md](docs/tests/role-pairs/README.md) | 직군별 답 품질 측정 — 비개발자 답 20/36 → 35/36 | `python scripts/eval_roles.py` |
| [docs/planning/2026-10-27-mid-check.md](docs/planning/2026-10-27-mid-check.md) | 10/27 중간 점검 자료 — 사용자 플로우 · 데이터 · 프롬프트 | — |
