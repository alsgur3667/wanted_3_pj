# 시나리오 세트 — 핵심 흐름 검증

설계: [핵심 흐름 설계](../../superpowers/specs/2026-10-26-core-flow-design.md) «시나리오 · 자동 채점». 10/23 발표 피드백(«실제 업무와 분리된 역할 · 상황을 미리 정하고 검증하라»)에 따라 만들었다. **기대 결과는 팀이 정한다.** AI 페르소나는 같은 상황의 다른 말투를 늘리는 데만 쓴다.

무대: PRD의 가상 «쇼핑앱팀»과 시연 저장소([docs/demo/README.md](../../demo/README.md)). 역할 — 지수(기획) · 현우(개발) · 서연(디자인) · 민지(QA) · 태호(비즈니스).

10/26 에 팀원(민혁) 시나리오 12개(S1-1 ~ E-2, ID 그대로)와 박준호 시나리오를 합쳤다. 사람이 읽는 표는 [docs/testing/scenarios.md](../../testing/scenarios.md)에 YAML 에서 만들어 둔다.

| 파일 | 노드 | 개수 |
|---|---|---|
| [1-request.yaml](1-request.yaml) | 요청 정리(S1) · 되묻기 | 7 |
| [2-meeting.yaml](2-meeting.yaml) | 회의 정리(S2) | 2 |
| [3-status-report.yaml](3-status-report.yaml) | 진행 답변 · 진행 보고(S3) | 7 |
| [4-change.yaml](4-change.yaml) | 통역(S4: 결정 변경 · 기술 설명) | 4 |
| [5-chat-files-scope-errors.yaml](5-chat-files-scope-errors.yaml) | 일반 대화 · 되묻기 · 파일 정리 · 범위 안내 · 예외 | 9 |
| [6-meeting-audio.yaml](6-meeting-audio.yaml) | 회의 정리(S2) — 녹음 첨부 → 받아쓰기(10/27) | 3 |

실제 모델에서 본 문제는 `tags`로 표시했다: `10-23-조언에-이슈`(C-pm-advice-01) · `10-23-지어내기`(S3P-dev-progress-01) · `10-23-완료-보고`(S3P-dev-progress-02) · `10-26-목록-누락`(S3-dev-status-03) · `10-26-근거없는-다음단계`(S1-pm-bug-05).

## 칸

| 칸 | 뜻 |
|---|---|
| `account` | 말하는 사람(아이디 · 이름 · 직무 dev / non_dev · 직함) |
| `situation` | 상황(`scripts/scenarios.py`의 `SITUATIONS`) |
| `channel` | 선택. 요청 · 회의 · 개발 · 진행 · 팀 채팅 · 내 대화. 없으면 상황으로 정한다 |
| `turns` | 사람이 하는 말(여러 턴이면 한 대화에서 차례로) |
| `expect` | 기대 경로: 의도 · 노드(호스트 `flow.py`와 같은 이름) · 승인 카드가 뜨는지 · 결과(선택: `asked` 되물음 · `error` · `silent` 매니저 무응답 등) |
| `must` · `forbid` | 답 · 도구 인자에 들어가야 할 말 · 나오면 안 되는 말(지어내기 · 판정) |
| `human_check` | 코드로 못 재는 것. 사람이 결과를 보고 확인한다 |
| `tracker` | 선택. `demo` 면 시연 저장소와 같은 이슈 #1 ~ #8 · PR #9 · #10 을 깐 가짜 GitHub, 또는 `issues` 목록. 새 이슈는 다음 번호 |
| `audio` | 선택. `{name, transcript: [30초 조각마다 받아쓴 글]}`. 실행기가 STT 대신 이 글을 돌려준다. «(확인 필요)»로 시작하는 조각은 받아쓰기 실패로 친다. 첫 턴에 녹음을 붙인다. 대본 원문은 [docs/tests/stt/meetings/](../stt/meetings/README.md) |
| `images` | 선택. 캡처 파일과 그 안의 글자(실행기는 OCR 대신 이 글자를 쓴다) |
| `model` | 선택. `"off"` 면 모델 서버가 꺼진 상태(E-1) |

값에 ` #`(띄어쓰기 + #)이 있으면 따옴표로 감싼다. YAML 은 그 뒤를 주석으로 버린다(시험이 잡는다).

## 검사 · 실행

```bash
uv run --no-project --with pyyaml python scripts/scenarios.py              # 형식 검사 · 빠진 노드 · 상황
uv run --no-project --with pyyaml python scripts/scenarios.py --write-doc  # docs/testing/scenarios.md 표 다시 만들기
```

실행 · 채점: `scripts/run_scenarios.py`, 결과는 [docs/tests/results/](../results/README.md).
