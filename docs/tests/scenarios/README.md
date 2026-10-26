# 시나리오 세트 — 핵심 처리 흐름 검증

설계: [핵심 처리 흐름](../../superpowers/specs/2026-10-26-core-flow-design.md) 6절. 10/23 발표 피드백(«실제 업무와 분리된 역할 · 상황을 미리 정하고 검증하라»)에 따라 만들었다. **기대 결과는 팀이 정한다.** AI 페르소나는 같은 상황의 다른 말투를 늘리는 데만 쓴다.

무대: PRD의 가상 «쇼핑앱팀». 역할 다섯 — 지수(기획) · 현우(개발) · 서연(디자인) · 민지(QA) · 태호(비즈니스).

| 파일 | 노드 | 개수 |
|---|---|---|
| [1-intake.yaml](1-intake.yaml) | 접수(S1) · 되묻기 | 5 |
| [2-minutes.yaml](2-minutes.yaml) | 회의 서기(S2) | 2 |
| [3-status-progress.yaml](3-status-progress.yaml) | 보고 · 진행 알림(S3) | 5 |
| [4-interpret.yaml](4-interpret.yaml) | 통역(S4) | 4 |
| [5-chat-out.yaml](5-chat-out.yaml) | 대화 · 범위 안내 | 5 |

10/23 실제 모델에서 본 세 문제는 `tags`로 표시했다: `10-23-조언에-이슈`(C-pm-advice-01) · `10-23-지어내기`(S3P-dev-progress-01) · `10-23-완료-보고`(S3P-dev-progress-02).
10/26 시연 시험(민혁, 실제 GitHub 데모 저장소)에서 본 두 문제도 같은 방식으로 표시했다: `10-26-목록-누락`(S3-dev-status-03) · `10-26-근거없는-다음단계`(S1-pm-bug-05).

## 칸

| 칸 | 뜻 |
|---|---|
| `account` | 말하는 사람(아이디 · 이름 · 직무 dev / non_dev · 직함) |
| `situation` | 상황 10가지(`scripts/scenarios.py`의 `SITUATIONS`) |
| `turns` | 사람이 하는 말(여러 턴이면 차례로) |
| `expect` | 기대 경로: 의도 · 노드 · 승인 카드가 뜨는지 |
| `must` · `forbid` | 답 · 도구 인자에 들어가야 할 말 · 나오면 안 되는 말(지어내기 · 판정) |
| `human_check` | 코드로 못 재는 것. 사람이 결과를 보고 확인한다 |
| `tracker` | 선택. `issues`(번호 · 제목)를 깔아 둔 가짜 GitHub 에 말한 사람을 연결한다. 새 이슈는 다음 번호를 받는다 |

## 검사 · 실행

```bash
uv run --no-project --with pyyaml python scripts/scenarios.py      # 형식 검사 · 빠진 노드 · 상황
```

실행 · 채점: `scripts/run_scenarios.py`, 결과는 [docs/tests/results/](../results/README.md).
