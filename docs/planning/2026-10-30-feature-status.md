# 기능 현황 점검 — 최종 발표 전

기준: main `cb35b50`(2026-10-30, PR #169 까지). 점검 방법은 6절에 있다.

상태는 넷으로 나눈다.

| 상태 | 뜻 |
|---|---|
| 구현 · 검증 | 코드가 있고, 자동 시험이나 측정 기록이 있다 |
| 구현 · 검증 전 | 코드는 있는데 확인한 기록이 없다 |
| 일부 | 일부가 빠졌다(빠진 것을 적는다) |
| 안 함 | 코드가 없다 |

측정 모델 이름: `gpt-5.6-luna` 는 상용 API(시연 모델), `Qwen3-VL-8B AWQ` 는 팀 GPU 서버 모델이다. 측정 파일은 모두 `docs/tests/results/` 에 있다.

## 1. 한눈에

| 항목 | 값 |
|---|---|
| 점검한 기능 | 41개(PRD 10절 요구사항 21개 + 그 뒤 병합한 기능 20개) |
| 구현 · 검증 | 34 |
| 구현 · 검증 전 | 2(REQ-18 Windows 빌드 · REQ-20 맡은 직원 이름 표시) |
| 일부 | 3(REQ-08 보드 읽기 · REQ-19 범위 문서 · 의도 분류 소형 모델) |
| 안 함 | 2(REQ-15 문서 다듬기 · REQ-16 TTS) |
| 시연 모델 측정(luna) | 시나리오 31 / 32 · 질문 세트 26 / 26 · 회의록 틀린 항목 평균 3.33 / 19 |
| 서버 모델 측정(Qwen3-VL-8B) | 시나리오 27 ~ 30 / 32 · 질문 세트 73 / 78 · 회의록 틀린 항목 평균 14.33 / 19 |

2절 표에는 PRD 시나리오에서 온 줄 셋(할 일 한꺼번에 등록 · 회의록 PR · 하루 정리)이 더 있다. 이 셋은 41개 개수에 넣지 않았다. REQ-14 는 보고 · 통역 두 곳에 나눠 적었다.

10/30 main 에서 돌린 자동 시험:

| 묶음 | 결과 |
|---|---|
| host | 806 통과 · 1 실패(`test_safety.py::test_상한값이_실측과_맞는다`, 전부터 실패하던 시험) |
| server | 123 통과 · 1 건너뜀 · 1 실패(`test_dashboard_app.py::test_시스템_기록`, 전부터 실패하던 시험) |
| scripts | 188 통과 · 7 실패(모두 `test_alt_minutes`. host 가상환경에 `bs4` 가 없어서 난다) |
| app | `flutter analyze` 문제 없음 · `flutter test` 58 통과 |

## 2. 직원별 기능 현황

### 2-1. 접수 담당 — 요청 → 이슈

| 기능 | 상태 | 근거 |
|---|---|---|
| 요청과 캡처로 이슈 초안, 승인하면 등록(REQ-09) | 구현 · 검증 | `host/agents/tracker/agent.py`(preview_create · create_task) · `test_tracker_agent.py` · luna 시나리오 request 6 / 7(S1-4 실패: 되물어야 하는데 카드를 띄움) |
| 캡처를 붙이면 OCR 로 글자를 읽어 넣음(#78) | 구현 · 검증 | `host/agent_host/attachments.py` · `test_attachments.py` · 앱 채팅에 «읽은 글자» 줄 |
| 새 이슈 전에 비슷한 이슈를 찾아 보여 줌(REQ-10 · #86) | 구현 · 검증 | 코드가 찾아 지시문과 승인 카드에 넣는다(`orchestrator.py:346`). 닫힌 이슈 · PR 까지 찾는다 · `test_trackers.py` |
| 요청 정리 판 5 — 비슷한 이슈가 있어도 묻지 않고 카드까지, 같은 일 판단은 사람이(#154) | 구현 · 검증 | `host/prompts/nodes/request/` · 서버 주문 번호 버그 3 / 6 → 6 / 6. 임베딩(KURE-v1)은 `EMBED_BASE_URL` 을 넣을 때만 켜지고, 기본은 낱말 겹침이다 |
| 비개발자의 할 일은 개발자 도구에 이슈로, 말한 사람 도구에는 기록으로(#157) | 구현 · 검증 | `agent.py:149-171` · `test_tracker_agent.py` · PR 본문에 시연 저장소 #126 + Notion 기록 확인 |
| 비개발자에게는 «이슈» 대신 «등록한 문제»(#158) | 구현 · 검증 | `plainwords.py` · 서버 질문 세트에서 «개발 용어(비개발자)» 0 |

### 2-2. 회의 서기 — 녹음 → 회의록 → 할 일

| 기능 | 상태 | 근거 |
|---|---|---|
| 녹음 → 받아쓰기(Whisper turbo) → 결정 · 보류 · 할 일 회의록(REQ-11 · #103) | 구현 · 검증 | `transcribe.py` · `minutes.py` · `agent.py`(draft_minutes) · 06 시연 회의(6분, 클로바 더빙) 글자 오류율 2.5% |
| 화자 구분 · 정해진 칸 회의록 · 자동 채점(#112) | 구현 · 검증 | `diarize.py`(sherpa-onnx) · `scripts/eval_meeting.py`. 06 은 화자 3명을 6명으로 나눴고, 1시간 녹음은 12명으로 나눴다 |
| 할 일을 이슈로 한꺼번에 등록 | 구현 · 검증 | 회의록과 같은 승인 한 번으로 만든다(`agent.py:344-356`) |
| 회의록을 PR(문서 파일)로 남기기 | 안 함 | 회의록은 `[회의록]` 이슈로만 남는다(`agent.py:226` `MINUTES_WHERE = {"issue": …}`). PRD 4 · 13절은 «PR 로»라고 적었다 |

### 2-3. 보고 담당 — 진행 질문 · 진행 보고

| 기능 | 상태 | 근거 |
|---|---|---|
| 진행을 묻는 사람의 직군에 맞게 답(REQ-12) | 구현 · 검증 | `host/prompts/nodes/status/` · luna status 8 / 8 · 서버 24 / 24 |
| 근거 링크, 없으면 없다고(REQ-13) | 구현 · 검증 | 조회를 먼저 하게 강제한다(`orchestrator.py:267`). «지어낸 번호» luna 0. 링크가 실제 내용과 맞는 비율은 따로 잰 기록이 없다 |
| 개발자 말을 쉬운 말로 바꿔 진행 보고 보내기(REQ-14 일부) | 구현 · 검증 | `host/prompts/nodes/report/` · `send_progress_report`(승인 필요) · 서버 report 6 / 6 |
| GitHub 이슈 · PR · 보드 읽기(REQ-08) | 일부 | 이슈 · PR 은 읽는다(list_tasks · list_pulls · search_tasks). 보드(Projects)는 호스트에서 읽지 않는다 |
| 하루 정리(18:00, 사람마다 맡긴 일 · 새 이슈 · 리뷰 대기) | 안 함 | 맡은 노드 · 도구가 없다(노드 9개 중 없음). 진행 질문으로 대신 답할 수는 있다 |

### 2-4. 통역 담당 — 사정 전달 · 범위 안내

| 기능 | 상태 | 근거 |
|---|---|---|
| 기술 내용과 일반 요청을 서로의 말로(REQ-14) | 구현 · 검증 | `host/prompts/nodes/change/` · 서버 change 18 / 18 |
| 요청이 결정 · 범위와 부딪히면 근거와 선택지(REQ-21) | 구현 · 검증 | `change/` · `out_of_scope/` · luna change 4 / 4 · out_of_scope 2 / 2 |

### 2-5. 공통 — 대화 · 흐름 · 승인 · 직군

| 기능 | 상태 | 근거 |
|---|---|---|
| 답이 글자 단위로 흐름(REQ-01) | 구현 · 검증 | `orchestrator.py`(text_delta) · `app/test/sse_test.dart` |
| 대화 저장 · 다시 열면 카드까지 복원(REQ-02) | 구현 · 검증 | `store.py` · `test_store.py` · `app/test/timeline_test.dart` |
| 직원은 폴더 하나로 추가(REQ-03) | 구현 · 검증 | `registry.py` · `test_registry.py` |
| 밖에 쓰는 도구는 승인 전에 실행 안 함(REQ-04) | 구현 · 검증 | `approvals.py` · `test_approvals.py`. 카드는 «승인하고 실행» · «거절» 두 버튼이다 |
| 직군에 따라 말투 · 보여 줄 정보(REQ-05) | 구현 · 검증 | `host/prompts/presets/dev.yaml` · `non_dev.yaml` · luna 질문 세트 26 / 26 · 서버 73 / 78 |
| 직원 설정 화면 자동 생성(REQ-06) | 구현 · 검증 | `spec.py` · `test_spec.py` |
| 핵심 흐름: 의도 분류 → 노드 → 빠진 정보 되묻기(#90 · #95 · #96) | 구현 · 검증 | `flow.py` · `orchestrator.py:185-258` · `test_flow.py` · `test_flow_orchestrator.py` · luna 시나리오 31 / 32 |
| 서버 모델용 코드 규칙(#129 ~ #143) | 구현 · 검증 | 서버 질문 세트 23 → 73 / 78 |
| 지시문 · 규칙 값을 `host/prompts/` 한 곳에(#155) | 구현 · 검증 | `prompts.py` · `test_prompts_folder.py` |
| 처리 기록 보기 — 답마다 직원 · 단계 · LLM 호출 · 토큰 · 도구(#159) | 구현 · 검증 | `orchestrator.py`(_turn_log) · `test_turn_log.py` · `app/test/turn_log_view_test.dart`. 설정에서 켠다(기본 끔) |
| 어느 직원이 맡았는지 대화에 보임(REQ-20) | 구현 · 검증 전 | 도구 카드 · 승인 카드에 직원 이름이 나온다(`tool_card.dart:54`). 이것을 보는 앱 시험은 없다 |
| 의도 분류 소형 모델 KoELECTRA(#104 · #106) | 일부 | 실험만 있다(`ml/intent/`, ONNX int8 · 91.5%). 호스트 흐름에 연결하지 않았다 |

### 2-6. 팀 · 프로젝트

| 기능 | 상태 | 근거 |
|---|---|---|
| 팀 프로필(저장소 · 직군 · 지침 · 범위 문서)대로 일함(REQ-19) | 일부 | `team.py`(`.agency/team.yaml`) · `project.py` · `test_team.py`. «범위 문서» 칸이 없고(지침 글 한 칸), «팀 프로필 화면»도 따로 없다(프로젝트 만들기 창 · 사이드바 구성원 목록) |
| 슬랙 같은 채널 + 개발 · 비개발 프리셋(#68) | 구현 · 검증 | `store.py:43`(요청 · 회의 · 개발 · 진행) · `test_store.py` |
| 데모 로그인 · 프로젝트 → 채널 · 사람마다 작업 도구 GitHub / Jira / Notion / Slack · 홈(#75) | 구현 · 검증 | `trackers.py` · `test_trackers.py` · `home_page_test.dart`. Jira · Slack 실제 연결 기록은 확인하지 못했다 |

### 2-7. 모델 · 서버 운영

| 기능 | 상태 | 근거 |
|---|---|---|
| 모델을 GPU 서버와 상용 API 중 설정으로(REQ-07 · #161) | 구현 · 검증 | `llm.py` · `host/.env` · `docs/demo/README.md` · 같은 32개 시나리오를 두 모델로 잼(luna 31 · 서버 27). 응답 시간 비교 기록은 없다 |
| 호출 기록 게이트웨이(#89) | 구현 · 검증 | `server/gateway/app.py` · `test_gateway.py` · 운영 대시보드 «호출과 토큰» |
| 상용 API 로 바로 부른 호출도 기록(#162) | 구현 · 검증 | `call_log.py` · `test_call_log.py` · 10/30 서버 배포 뒤 확인(같은 기록을 다시 보내도 1줄) |
| 서버 호스트(팀 채팅 공유 · 로그인 토큰) · 운영 대시보드(#93) | 구현 · 검증 | `api.py:181-198` · `server/dashboard/` · `split_hosts_test.dart` |
| 서버 GPU 지금 보기 페이지(#131) | 구현 · 검증 | `server/gpu_now.py` · `test_gpu_now.py` |
| 호스트는 내 PC 안에서만 접속(REQ-17) | 구현 · 검증 | 기본 127.0.0.1, 바깥 바인딩이면 토큰 필수 · `test_session.py` |
| Windows 에서 개발자 모드 없이 빌드 · 실행(REQ-18) | 구현 · 검증 전 | `run_app.bat` · `run_host.bat`. 자동 시험은 없다 |

### 2-8. 파일 · 그 밖

| 기능 | 상태 | 근거 |
|---|---|---|
| 내 PC 파일 내용 찾기(OCR · PDF · 오피스 · FTS5)(#70) | 구현 · 검증 | `host/fileflow/` · `test_content_index.py` · 앱 «파일» 화면 |
| 문서를 팀 규칙에 맞게 다듬기(REQ-15) | 안 함 | 노드 · 도구 없음 |
| 진행 보고를 음성으로(REQ-16, TTS) | 안 함 | 코드 없음 |

## 3. 시연 흐름에서 만나는 빈 곳

PRD 4절(하루 시나리오) · 13절(시연 시나리오)과 10/29 하루 시나리오 두 편을 따라가면 만나는 것이다.

| # | 빈 곳 | 근거 | 영향 |
|---|---|---|---|
| 1 | 비개발자가 «언제 고쳐져요?»라고 물으면 자기 도구만 조회한다 | #157 뒤로 지수의 이슈는 현우의 GitHub 에 생긴다. 진행 답의 `list_tasks` 는 말한 사람의 도구만 본다(`agent.py:91-93`). 시연 프로젝트에서 지수의 도구는 Notion 이다(`store.py:57`) | 시연에서 지수가 진행을 물으면 GitHub 이슈 상태가 답에 안 나온다 |
| 2 | 승인 카드에서 «같은 일 고르기 → 링크만 남기기»가 없다 | 카드는 «승인하고 실행» · «거절» 두 버튼(`approval_card.dart:57-62`) | 비개발자 하루 시나리오 5단계 갈림길(S1-3)이 코드와 다르다 |
| 3 | «현우에게 넘기기»(담당 지정) 도구가 없다 | tracker 도구 7개 중 없음 | 비개발자 하루 시나리오 8단계. 그 문서의 «고칠 것 1»에 이미 적혀 있다 |
| 4 | 회의록을 PR 로 남기지 못한다 | 위 2-2 | PRD 4 · 13절 문구와 다르다 |
| 5 | 하루 정리 노드가 없다 | 위 2-3 | PRD 4절 18:00 장면 |

그 밖에 실제 팀 회의 녹음으로 검증한 기록이 없다. 측정은 6분짜리 더빙 녹음 하나다. 개발자 하루 시나리오 4단계(S4-pm-explain-03)는 문서에 «통역 담당»이라 적혔는데, 실행에서는 진행 답변으로 갔다. 이 말을 통역으로 보내는 코드 규칙은 없고 분류 모델이 고른다.

## 4. 흐름 문서 상태

| 문서 | 기준 시점 | 지금 코드와 | 어긋난 곳 |
|---|---|---|---|
| `docs/flow/README.md` | 10/29 `3b07b1b`(판 5 반영) | 조금 어긋남 | 3 |
| `docs/flow/service-explained/` | 10/29 `3b07b1b` | 많이 어긋남 | 7 |
| `docs/flow/prompts/` | 녹화 10/28 `db84df7` | 조금 어긋남 | 4 |
| `docs/flow/portfolio/` | 10/28 | 많이 어긋남 | 5 |
| `docs/planning/2026-10-29-project-structure.md` | main `2923da2`(#154 · #155 전) | 많이 어긋남 | 6 |
| `docs/planning/2026-10-29-code-graph.md` | main `8322633` | 조금 어긋남 | 2(줄 번호) |
| `docs/planning/2026-10-29-day-scenario-dev.md` | 10/29 실행 | 맞음 | 1 |
| `docs/planning/2026-10-29-day-scenario-non-dev.md` | 10/29 실행(#157 전) | 조금 어긋남 | 3 |
| `docs/architecture.md` | 10/16 초안 | 많이 어긋남 | 8(큰 차이만) |
| `docs/PRD.md` 4 · 5 · 10 · 12 · 13절 | 10/21 초안 | 많이 어긋남 | 10절 상태 칸 12줄 · 그 밖 8 |

### 4-1. 크게 어긋난 것

- **service-explained 생성기가 지금 코드에서 돌지 않는다.** 근거 목록(`build/source-manifest.json`)이 #155 로 옮겨진 `host/presets/dev.yaml` · `non_dev.yaml` 을 읽다가 멈춘다. 지금 파일은 `host/prompts/presets/` 에 있다. 페이지의 코드 근거 줄 범위 52개 중 50개가 다른 코드를 가리킨다.
- **service-explained · portfolio · project-structure 에 10/29 오후 변경이 없다.** #157(개발자 도구에 이슈 + 말한 사람 도구에 기록), #158(«등록한 문제»), #159(처리 기록), #162(상용 API 호출 기록), 시연 모델이 GPT 로 바뀐 것.
- **«GPT 는 시연 · 장애 때 예비»라는 문장이 다섯 곳에 남아 있다.** `docs/flow/README.md` 그림 · service-explained 모델 지도 · prompts `models.yaml` · portfolio `content.yaml:33` · project-structure 2절. 시연 결과는 상용 API 로 보이기로 했다(10/29 16시 피드백).
- **«임베딩은 흐름이 부르지 않는다»가 네 곳에 남아 있다.** 지금은 `EMBED_BASE_URL` 을 넣으면 부르고, 기본은 꺼짐이다. 비교 기록도 있다(켬 · 끔 모두 서버 73 / 78).
- **project-structure 의 지시문 위치 표 · LLM 호출 횟수가 옛 값이다.** 지시문은 `host/prompts/` 에 있고, 요청 한 번의 LLM 호출은 합 4번이다(문서는 5번). `docs/flow/README.md` 의 표가 맞다.
- **prompts 페이지 녹화가 요청 정리 판 4 동작을 보여 준다.** 노드가 `search_tasks` 를 부르는 장면이다. «지시문 원문» 탭은 지금 코드를 읽으므로 맞다.
- **architecture.md 는 지금 구조와 다르다.** Supabase · Celery · Nginx · pgvector 를 적었지만, 실제는 FastAPI 호스트 하나 + SQLite + 서버 compose(gateway · llm · stt · embed · dashboard · host)다.
- **PRD 10절 상태 칸이 REQ-05 · 07 · 08 · 09 · 10 · 11 · 12 · 13 · 14 · 19 · 20 · 21 에서 지금과 다르다.** 대부분 «예정»으로 남아 있다. 12절의 «자동 테스트 호스트 245개 · 앱 10개», «실제 모델로 끝까지 실행한 시나리오는 아직 없다»도 지금과 다르다.

### 4-2. 흐름이 한 곳에 정리돼 있나

아직 한 곳이 아니다. 처음 읽는 사람이 «요청 → 분류 → 노드 → 도구 → 승인 → 작업 도구»와 «녹음 → 받아쓰기 → 회의록 → 승인 → 이슈»를 끝까지 따라가기에 가장 가까운 것은 service-explained 페이지다. 회의 흐름과 실패 분기(받아쓰기 실패 · 형식 오류 · 일부 실패)는 그 페이지에만 끝까지 있다. 다만 위에서 본 것처럼 근거 줄이 밀렸고 10/29 오후 변경이 없다.

순서 요약은 `docs/flow/README.md` · `host/prompts/README.md` · project-structure 3 · 4절 세 곳에 겹쳐 있다. 그중 지금 코드와 맞는 것은 README 두 곳이다.

## 5. 발표 전에 고칠 것 · 정할 것

### 5-1. 고칠 것(문서, 코드 동작은 그대로)

| # | 할 일 | 대상 |
|---|---|---|
| 1 | 생성기 근거 경로를 `host/prompts/presets/` 로 고치고, 코드 근거 줄을 다시 맞추고, #157 · #158 · #159 · #162 · 시연 모델을 넣는다 | service-explained |
| 2 | 시연 모델 · 임베딩 · 지시문 위치 · 요청 정리 판 5 문장을 고친다(5곳) | portfolio `content.yaml` |
| 3 | `models.yaml` 의 GPT · 임베딩 줄을 고친다. 녹화를 다시 할지는 따로 정한다(유료 API) | prompts |
| 4 | 지시문 위치 표 · LLM 호출 횟수 · 폴더 그림 · 남은 약점을 고치거나, 그 절을 `docs/flow/README.md` 링크로 대신한다 | project-structure |
| 5 | GPT · 임베딩 문장 · 기준 표시를 고친다 | `docs/flow/README.md` |
| 6 | 10절 상태 칸 · 12절 숫자를 지금에 맞춘다 | PRD |
| 7 | 머리에 «10/16 초안, 지금 구조는 project-structure 참고»를 적거나, 지금 구조로 바꾼다 | architecture.md |
| 8 | 줄 번호를 지금 코드에 맞춘다 | code-graph |

### 5-2. 정할 것

| # | 정할 것 | 선택지 |
|---|---|---|
| 1 | 비개발자 진행 질문(빈 곳 1) | 진행 조회가 이슈가 생긴 개발자 도구도 보게 고친다 / 시연 계정 지수의 도구를 GitHub 로 둔다 / 그대로 두고 한계로 말한다 |
| 2 | 하루 시나리오의 «같은 일 고르기» · «넘기기»(빈 곳 2 · 3) | 문서를 지금 코드에 맞춘다 / 기능을 더한다. 시나리오 문서는 민혁 님 작업이라 함께 정한다 |
| 3 | 회의록 PR · 하루 정리(빈 곳 4 · 5) | PRD 문구를 지금 코드에 맞추고 «다음 판»으로 둔다 / 기능을 더한다 |
| 4 | S1-4 기대값(요청 정리 판 5 뒤 되물어야 하나) · `stt_fixes` 에 «CN → 시안» | 10/29 부터 남은 결정 |

## 6. 점검 방법

- 기능 상태: PRD 10절 요구사항과 병합 PR 제목으로 목록을 만들고, 기능마다 main 코드 · 시험 파일 · 측정 결과 파일을 열어 판정했다. 중요한 주장 다섯 가지(회의록 저장 위치 · 진행 조회 대상 · 노드 목록 · 승인 카드 버튼 · 시연 계정 도구)는 코드 줄을 다시 열어 확인했다.
- 흐름 문서: 문서의 문장을 해당 코드와 맞춰 봤다. prompts · portfolio 는 `scripts/tests/test_build_prompt_viewer.py` · `test_build_portfolio.py`(23개 통과)로 «올린 페이지 = 다시 만든 페이지»를 확인했다. 이 시험은 내용이 코드와 맞는지는 보지 않는다. service-explained 생성기는 저장소 파일을 덮어써서 돌리지 않았다. 대신 근거 목록의 파일 해시와 줄 범위를 따로 비교했다.
- 서버 · 유료 API 는 이 점검에서 부르지 않았다. 측정 숫자는 이미 있는 결과 파일에서 옮겼다.
