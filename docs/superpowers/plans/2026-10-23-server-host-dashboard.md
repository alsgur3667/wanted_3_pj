# 구현 계획 — 서버 모델 서빙 · 운영 대시보드 · 서버 호스트

설계: [specs/2026-10-23-server-host-dashboard-design.md](../specs/2026-10-23-server-host-dashboard-design.md). 단계는 ① → ② → ③ 순서다. ①②는 팀원 코드(호스트 · 앱)를 고치지 않는다. ③은 호스트를 박준호가 PR로 올리고, 앱은 팀원과 정한 사람이 한다. 각 작업은 시험을 먼저 쓴다(실패를 본 뒤 구현).

## 지킬 것

- 서버 포트는 `127.0.0.1`에만 연다. 밖에서는 ssh 터널로 붙는다. 게이트웨이 8210 · 대시보드 8240 · 서버 호스트 8766
- 공용 서버: 우리 컨테이너(`oct3-*`)만 다룬다. GPU를 쓰기 전에 두 장의 사용률을 본다(10/22 장애). 서버 `.env`는 사용자 확인 없이 고치지 않는다
- 비밀 값(토큰 · 비밀번호)은 저장소 · 기록 · 대시보드에 남기지 않는다. 게이트웨이 본문 저장은 기본 «앞 500자 + 가림»
- 서버 코드는 Python 3.11에서도 돌아야 한다(서버 기본 python3). 컨테이너는 `python:3.12-slim`
- 기록은 지어내지 않는다. 학습 기록처럼 아직 없는 것은 «없음»으로 둔다

## 놓치기 쉬운 것 (각 작업의 시험에 넣는다)

1. 스트리밍 요청이 중간에 끊겨도 게이트웨이 기록이 «끊김»으로 한 줄 남는다(작업 3)
2. vLLM이 꺼져 있으면 게이트웨이가 502와 오류 기록을 남기고, 호스트의 `/status`는 «꺼짐»으로 보인다(작업 3)
3. 본문 가림: `ghp_…` · `xoxb-…` · `sk-…` · `password=` 꼴이 기록에 그대로 남지 않는다(작업 3)
4. 감시 기록에 전력 · 온도가 없는 옛 줄이 섞여도 대시보드가 깨지지 않는다(작업 5)
5. 세션 토큰 없이 남의 `X-Agency-Account`를 보내면 서버 호스트가 401을 준다. 로컬 호스트(127.0.0.1 바인딩)는 지금처럼 동작한다(작업 10)

---

## ① 모델 서빙 + 호출 기록

| # | 작업 | 파일 | 확인 |
|---|---|---|---|
| 0 | `ops.py`가 Python 3.11에서 문법 오류로 안 도는 것 고치기(f-string 안 따옴표, PR #68에서 발견) | `server/ops.py` | `python3.11 -m py_compile server/ops.py`, `server/tests` 통과 |
| 1 | 감시 기록에 GPU 전력 · 온도 더하기(`power.draw` · `temperature.gpu`) | `server/monitor.sh` | `test_monitor.py`: 가짜 nvidia-smi 출력 → 한 줄에 `power_w` · `temp_c` |
| 2 | 게이트웨이: OpenAI 호환 중계 + 호출 기록(SQLite) + 본문 가림 + 보관 30일 | 새 `server/gateway/app.py` · `Dockerfile` | 새 `server/tests/test_gateway.py`(가짜 vLLM): 일반 · 스트리밍 · 끊김 · vLLM 꺼짐 · 가림 |
| 3 | compose: `gateway` 서비스(127.0.0.1:8210), `llm`은 내부망만. vLLM 인자에 `--enable-prefix-caching`, 문맥 길이 · 동시 처리 상한을 환경 변수로 | `server/compose.yml` | `docker compose config` 확인, `test_ops.py`에 서비스 목록 |
| 4a | 호스트가 모델 호출에 헤더 붙이기(`X-Agency-Client` · `Account` · `Role` · `Task` · `Conversation`). 기본 동작 그대로, 작은 PR로 팀원 검토 | `host/agent_host/llm.py` · `orchestrator.py` | 새 시험: 호출 한 번에 헤더 다섯 개, 계정이 없으면 헤더 생략 |
| 4 | 서버 배포 · 연결: main 기준 배포(10/21 시험 배포 덮어쓰기), LLM 모델 정하기(도구 호출 되는 모델, 후보: 지금 받아 둔 Qwen3-VL-8B · 30B-A3B), 로컬 호스트 `OPENAI_BASE_URL`을 터널 주소로 | 서버 · 각자 `host/.env` | PR #75 «확인 전» 두 가지(`@매니저` 답 · 진행 보고)를 실제 모델로, 호출 기록이 한 줄씩 쌓임 |

인터페이스(작업 2 → 5가 씀): 게이트웨이 DB 표 `calls(id, ts, client, account, role, task, conversation, model, prompt_tokens, completion_tokens, ttft_ms, total_ms, status, error, prompt_head, reply_head)`.

## ② 운영 대시보드 (앱과 별도 웹)

| # | 작업 | 파일 | 확인 |
|---|---|---|---|
| 5 | 읽기 모듈: 감시 기록(jsonl) · 게이트웨이 DB · vLLM `/metrics` · 부팅 목록 · 평가 결과 파일을 화면용 JSON으로 | 새 `server/dashboard/sources.py` | 새 `test_dashboard_sources.py`: 예시 파일로 GPU 시계열, 토큰 합계(전체 · 날짜 · 요청별 · 작업별 · 직무별 · 계정 · 모델별), 많이 쓴 요청 순위, p50 · p95, 헤더 없는 호출은 «모름», 옛 줄 섞임 |
| 6 | 화면: 개요 · 시스템 · 모델 · 성능 · 토큰 사용량 · 호출 기록 · 평가 비교 · 학습 기록(없음) | 새 `server/dashboard/app.py` · `static/` | 시험 데이터로 브라우저 확인(390px 휴대폰 폭 포함) |
| 7 | 부하 시험: 가상 사용자 1 · 3 · 5명이 동시에 대화 요청 → 첫 글자 시간 · 초당 토큰 · 대기 수를 결과 파일로 | 새 `server/loadtest.py` | 실제 서버에서 실행, 결과가 대시보드 «평가 · 비교»에 보임 |
| 8 | compose `dashboard` 서비스(127.0.0.1:8240), `ops.py tunnel`에 대시보드 포트 | `server/compose.yml` · `server/ops.py` · `docs/server.md` | 터널로 브라우저에서 열림 |

## ③ 서버 호스트 (팀원과 PR 협의)

| # | 작업 | 파일 | 확인 |
|---|---|---|---|
| 9 | 설정으로 빼기: 바인딩 · 포트 · DB 위치(`AGENT_HOST_BIND` · `AGENT_HOST_PORT` · `AGENT_HOST_DB`), 켤 직원(`AGENT_HOST_AGENTS`), 모델 호출에 `X-Agency-Client` · `X-Agency-Account` 붙이기. 기본값은 지금과 같음 | `host/agent_host/__main__.py` · `registry.py` · `llm.py` | `host` 시험 전체 통과(지금 362), 새 시험: 환경 변수 없을 때 지금과 같음 |
| 10 | 로그인 세션 토큰: `/login`이 토큰을 주고, 바인딩이 127.0.0.1이 아니면 토큰 없는 요청은 401 | `host/agent_host/api.py` · `store.py` | 새 시험: 토큰으로 계정 확인, 남의 헤더만 보내면 401, 로컬 바인딩은 지금처럼 |
| 11 | 요청 기록(누가 · 어느 API · 시간 · 결과) | `api.py` | 시험: 요청 한 번에 한 줄 |
| 12 | 서버 호스트 실행: Dockerfile, compose `host` 서비스(127.0.0.1:8766, DB는 팀 폴더) | 새 `host/Dockerfile`, `server/compose.yml` | 서버에서 PC 두 대가 같은 팀 채팅을 봄 |
| 13 | 앱: 호스트 주소 둘(팀 서버 · 내 PC), 로그인 토큰 저장 · 첨부. 기본값은 둘 다 127.0.0.1:8765 | `app/lib/api/host_client.dart` 외 | `flutter test` · `flutter analyze`, 기본값으로 지금 시연이 그대로 됨 |
| 14 | 로컬 정리 요약 보내기: 로컬에 쌓고 앱을 닫을 때 · 하루 한 번 요약(오류 종류 · 시간 · 직원 · 승인 / 거절)만 서버로. 설정에서 끔 | `host/fileflow/journal.py` 근처 · 서버 호스트 수신 API · 앱 설정 | 시험: 끄면 안 감, 보내는 내용에 파일 이름 · 경로 없음 |
| 15 | 작업 도구 토큰: 기본은 언제나 팀 전용(가), 로컬에 개인 토큰이 있는 사람만 가 + 다. «서버 → 로컬 호스트» 실행 경로 | — | **시작 전에 따로 설계**(일을 나누는 규칙, 개인 토큰 · 로컬 호스트가 없을 때 팀 토큰으로 돌리기, 결과 되돌리기) |

## 일정 (제안)

| 날짜 | 할 일 |
|---|---|
| 10/23(오늘 발표 뒤) ~ 10/24 | ① 작업 0 ~ 4(4a 포함) |
| 10/25 ~ 10/27 | ② 작업 5 ~ 8 |
| 10/28 ~ 10/30 | ③ 작업 9 ~ 14(팀원 접수 · 회의 서기 작업과 파일이 겹치지 않게 조율) |
| 그 뒤 | 작업 15 설계 · 구현, 동시 요청 지연 개선(이슈) |
