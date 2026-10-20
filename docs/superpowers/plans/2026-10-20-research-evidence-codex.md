# Codex 조사 자료 통합 · 근거 보강 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `docs/research/codex-research-result/`(Codex 조사 자료집 v2.0)의 출처를 기존 근거 패키지(`docs/research/`)에 통합해 근거를 보강하고, 경쟁 서비스 비교를 새 문서로 더한다.

**Architecture:** Codex 원본 폴더는 수정하지 않는다. 새 근거는 `evidence.csv`에 기존 번호 뒤로 추가하고, 각 행에 Codex ID를 남긴다. Codex ID ↔ 우리 ID 대응은 `codex-crosswalk.md` 한 곳에 모은다. 경쟁 서비스는 근거 행이 아니라 `competitors.md`로 따로 둔다. 새 정형 수치는 작성자와 다른 에이전트가 원문과 다시 대조한다.

**Tech Stack:** Markdown, CSV(UTF-8, BOM 없음), Python 3.11 표준 라이브러리, pytest 호환 테스트

**Spec:** 채팅에서 합의(2026-10-20): ① Codex 원본 보존, 통합은 별도 파일과 `evidence.csv` 추가 행으로 ② 2023년 이전 자료는 「기준 밖 참고」로 표시해 넣는다 ③ 경쟁 서비스 · 테스트 시나리오를 통합 범위에 넣는다(`competitors.md`) ④ 커밋은 로컬만, push · PR 없음. 이전 계획: [2026-10-19-research-evidence.md](2026-10-19-research-evidence.md)

## Global Constraints

- 이전 계획의 Global Constraints를 그대로 따른다(정형 수치는 원문에서 직접 본 것만 `확인`, URL · 확인일 필수, 로그인 페이지 제외, 닉네임 미기재, 인용 2문장 이내 · 번역, 문어체)
- Codex의 `status`(주장 · 본문 대조)는 우리 `verified=확인`의 근거가 되지 않는다. 정형 행은 Task 4에서 다시 대조하기 전까지 `미확인`으로 넣는다. 비정형 인용은 작성 에이전트가 원문을 열어 문구를 확인했을 때만 `확인`
- Codex 본문 미확보 자료(V-006, V-007)는 넣지 않는다
- 「기준 밖 참고」: 2023-01-01 이전 발행 자료는 `links`에 `기준밖참고` 토큰을 넣는다. 이 토큰이 있을 때만 2023년 이전 `published`를 허용한다. 발표용 핵심 근거에는 쓰지 않는다
- 새 id: 협업 `C-37`~, AI `A-53`~. 기존 id는 바꾸지 않는다. `source` 칸 끝에 `(Codex Q-001)` 형식으로 Codex ID를 붙인다
- Codex 주장표 ID(C-01~C-07)는 우리 문서에서 `CX-C-01`로 적는다
- 커밋 메시지 끝: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` · `Claude-Session: https://claude.ai/code/session_01PGLLEzgukUsbikTwsyPNWw`

## Review Focus

1. **Codex의 「주장 · 본문 대조」를 우리 `확인`으로 그대로 옮긴다** → 정형은 `미확인`으로 넣고 Task 4 대조 후에만 바꾼다
2. **같은 원문을 두 번 넣는다** → URL 정규화 비교로 중복을 찾고, 겹치면 행을 만들지 않고 crosswalk에만 적는다
3. **기준 밖 자료가 발표 요약에 섞인다** → `기준밖참고` 행은 요약 · 핵심 5개에서 제외(Task 5 리뷰)
4. **Codex가 이미 바로잡은 해석을 되돌린다** (Microsoft 275건은 24시간 · 상위 20%, KR-011은 구성된 설명 사례, KR-010은 번역, KR-008은 자기보고) → Codex `note` · audit-summary의 보정을 claim에 반영
5. **경쟁 서비스 공식 기능을 성능처럼 쓴다** → 「공식 문서상 지원」과 「미시험」을 구분해 적는다

---

### Task 1: 기준 밖 참고 허용 (검사 스크립트)

**Files:** Modify `scripts/check_evidence.py` · Test `scripts/tests/test_check_evidence.py`

- [ ] 테스트 `test_기준밖참고_표시가_있으면_2023년_이전도_통과`(`published=2014-10-01`, `links=C-99;기준밖참고;S1` → 오류 없음), `test_기준밖참고_표시가_없으면_2023년_이전은_여전히_오류`
- [ ] 실패 확인 → `links`를 `;`로 나눈 토큰에 `기준밖참고`가 있으면 연도 하한 검사만 건너뛰도록 구현 → 통과 · 전체 14+2개 통과 · 기존 `evidence.csv` 검사 OK
- [ ] 커밋 `feat(scripts): check_evidence 기준 밖 참고 표시 허용`

### Task 2: Codex 출처 대응표와 근거 행 추가

**Files:** Create `docs/research/codex-crosswalk.md` · Modify `docs/research/data/evidence.csv`

- [ ] Codex `sources.tsv` 60개 ID를 전부 분류한다: 새 행 추가 / 기존 행과 같은 원문(우리 id 기재) / 별칭(alias_of) / 제외(이유: 본문 미확보, 경쟁 서비스는 Task 3) — 60개 모두 표에 있어야 한다
- [ ] 새 행: 협업은 `C-37`~, AI는 `A-53`~. topic · kind는 Codex `kind`와 내용으로 정한다. 정형 = 수치가 있는 설문 · 실험 · 조사, 나머지는 비정형. Codex `note`와 audit-summary 보정을 claim · sample에 반영. `links`는 자기 id; 팀원 의견 T-xx(해당 시); PRD S1~S4; 후보 에이전트
- [ ] Codex 문제 분류 P-01~P-06 → 우리 README 매트릭스 행 대응표, Codex 주장표 `CX-C-01`~`CX-C-07` → 관련 우리 id 대응표를 crosswalk에 넣는다
- [ ] `python scripts/check_evidence.py` OK → 커밋 `docs(research): Codex 출처 대응표와 근거 행 추가`

### Task 3: 경쟁 서비스 · 테스트 시나리오 문서

**Files:** Create `docs/research/competitors.md`

- [ ] 서비스별(Jira Product Discovery · Confluence, Notion AI, Linear, Figma Dev Mode, Manyfast): 공식 지원 기능(COMP ID와 URL) / 우리 PRD 시나리오(S1~S4) · 원칙(근거 링크 · 승인 후 기록 · 직군 프리셋 · 팀 규칙)과 겹치는 점 / 차이 가설 / 미시험 표시
- [ ] Codex 테스트 시나리오 T-01~T-05를 PRD 시나리오와 연결한 표, 결과 양식(`codex-research-result/test-results-template.tsv`) 링크. 실행 결과는 「미실행」으로 둔다
- [ ] 공식 문서 URL 5개 이상을 직접 열어 기능 문구를 확인하고 확인 여부를 표에 적는다
- [ ] 커밋 `docs(research): 경쟁 서비스 공식 기능 비교와 테스트 시나리오`

### Task 4: 새 정형 행 독립 대조

- [ ] 작성에 참여하지 않은 에이전트가 Task 2의 새 `kind=정형` 행 전부를 원문에서 대조한다 → `verify-codex.md`(작업 폴더)
- [ ] 일치 행은 `확인`, 2차 인용은 `미확인`, 다르면 고친 뒤 `확인` 또는 `불일치`. 커밋 `docs(research): Codex 정형 근거 독립 검증 반영`

### Task 5: 주제 문서 · README 갱신

**Files:** Modify `collab-friction.md` · `ai-usage-pain.md` · `README.md` · 루트 `README.md`(필요 시)

- [ ] 두 주제 문서의 해당 유형 절에 새 행을 넣는다. 국내 협업 경험담(Codex KR-*)은 협업 문서 「국내 자료」 절에 정리한다. 기준 밖 참고 행은 별도 소절 「기준 밖 참고」에 둔다
- [ ] README: 근거 매트릭스에 새 id, 파일 안내에 `codex-crosswalk.md` · `competitors.md` · `codex-research-result/`, 통계 표 재계산(스크립트), 검증 결과에 Codex 묶음 추가, 발표용 핵심 근거 5개 재검토(확인 · 기준 안 행만, 국내 먼저)
- [ ] 커밋 `docs(research): Codex 근거 통합 반영 — 주제 문서 · 매트릭스 · 핵심 근거`

### Task 6: 최종 리뷰와 PC 반영

- [ ] 브랜치 전체(이번 통합분) 최종 리뷰 → 지적 반영 1회 → 재리뷰
- [ ] 변경 파일을 PC 저장소에 복사하고 Task 단위와 같은 내용으로 로컬 커밋. push · PR 하지 않는다
