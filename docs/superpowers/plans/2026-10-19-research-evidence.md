# 프로젝트 근거 자료 수집 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 중간 발표에서 「왜 이 서비스가 필요한가」를 보여 줄 근거를 두 주제(① 개발자·비개발자 협업 불편, ② AI 활용 불편과 필요성)로 정형 · 비정형 자료로 모은다.

**Architecture:** 근거 1건을 `docs/research/data/evidence.csv`의 한 행으로 기록하고, 주제별 문서가 그 행 ID를 인용한다. 팀원 의견 11건은 1차 자료로 원문을 보존한다. CSV 형식은 `scripts/check_evidence.py`로 검사하고, 정형 수치는 별도 검증자가 원문과 대조한다.

**Tech Stack:** Markdown, CSV(UTF-8, BOM 없음), Python 3.11 표준 라이브러리(`csv`, `re`, `datetime`), pytest 9.1.1

**Spec:** 채팅에서 합의한 설계(2026-10-19). 목적 · 두 주제 · 산출물 구조 · 출처 범위(2023년 이후, 국내 · 해외)는 이 문서의 아래 절에 옮겨 적는다.

## Global Constraints

- 브랜치: `docs/research-evidence` (main `0fb9490`에서 분기). 커밋 · push는 사용자가 요청할 때만 한다
- 출처 범위: 2023-01-01 이후 발행. 국내 · 해외 모두. 발표용 요약은 국내 자료를 먼저 놓는다
- 정형 수치는 원문 페이지(또는 원문 PDF)에서 직접 확인한 것만 `verified=확인`으로 적는다. 기사 · 블로그의 2차 인용은 `verified=미확인`
- 모든 외부 근거에 URL과 확인일(`accessed`, YYYY-MM-DD)을 남긴다
- 로그인이 필요한 페이지(블라인드 등)는 수집하지 않는다. 커뮤니티 글은 작성자 닉네임 · 개인 정보를 적지 않는다
- 인용은 원문 그대로 짧게(한 근거당 2문장 이내) 쓰고, 해외 인용은 원문 아래 번역을 붙인다
- 저장소 문서는 문어체(`~다`), `plain-docs` Skill 기준을 따른다
- 커밋 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`

## evidence.csv 형식

| 컬럼 | 값 |
|---|---|
| `id` | `T-01`~(팀원 의견), `C-01`~(주제 ① 협업), `A-01`~(주제 ② AI) |
| `topic` | `collab` · `ai` · `both` |
| `kind` | `정형` · `비정형` |
| `claim` | 근거가 말하는 내용 한 문장 |
| `value` | 수치(정형만). 예 `62` |
| `unit` | 예 `%`, `시간/주` |
| `sample` | 조사 대상 · 표본 수. 예 `전 세계 개발자 65,000명` |
| `source` | 기관 · 매체 · 보고서 이름 |
| `url` | 원문 주소 (`T-` 행은 비워도 된다) |
| `published` | YYYY 또는 YYYY-MM 또는 YYYY-MM-DD |
| `accessed` | YYYY-MM-DD |
| `links` | 연결 대상. 팀원 의견 번호 · PRD 시나리오 · 후보 에이전트를 `;`로 잇는다. 예 `T-08;S1;이슈 정리기` |
| `verified` | `확인` · `미확인` · `불일치` |

## Review Focus

1. **2차 인용 수치를 원문 수치처럼 쓴다** → 원문을 열지 못했으면 `미확인`, 발표 요약에는 `확인` 행만 쓴다 (Task 5, 6)
2. **표본 · 대상을 빼고 일반화한다** (예: 미국 지식노동자 조사를 「개발자 전체」로) → `sample` 필수, 문서에 대상을 함께 적는다 (Task 2 검사)
3. **주제와 관계없는 AI 일반 통계를 넣는다** (시장 규모 등) → 각 행은 팀원 의견 또는 PRD 시나리오 중 하나 이상과 `links`로 이어져야 한다 (Task 2 검사)
4. **팀원 의견 문구를 다듬어 바꾼다** → 원문 보존, 정리 문장은 별도 열에 둔다 (Task 1)
5. **2023년 이전 자료가 섞인다** → `published` 연도 검사 (Task 2 검사)

---

### Task 1: 팀원 의견 1차 자료 정리

**Files:**
- Create: `docs/research/primary/team-opinions-2026-10-16.md`

- [ ] **Step 1:** 사용자가 채팅으로 준 11건을 번호 · 구분(개발자/비개발자/대학원 등) · 원문 · 「문제의 해결 고민」 그대로 옮긴다. 9번은 YouTube 링크만 있으므로 영상 제목을 확인해 적고, 내용은 「링크만 제공됨」으로 둔다
- [ ] **Step 2:** 표 하나를 덧붙인다: 의견 번호 → 불편 한 줄 요약 → 주제(①/②) → PRD 연결(2절 · S1~S4) → 후보 에이전트. 사용자가 밝힌 방향(「작은 에이전트 여러 개 + 오케스트레이터로 공용 시스템」)은 「팀 가설」 절에 그대로 적는다
- [ ] **Step 3:** 11건을 `T-01`~`T-11`로 `evidence.csv`에 넣는다(`kind=비정형`, `source=팀원 수집 의견(2026-10-16)`, `verified=확인`)

### Task 2: evidence.csv 형식 검사 스크립트

**Files:**
- Create: `scripts/check_evidence.py`
- Test: `scripts/tests/test_check_evidence.py`

**Interfaces:**
- Produces: `check_rows(rows: list[dict[str, str]]) -> list[str]` (오류 메시지 목록, 비면 통과), CLI `python scripts/check_evidence.py [경로]` → 오류가 있으면 출력 후 종료 코드 1

- [ ] **Step 1: 실패하는 테스트 작성** — 테스트 이름은 한국어 문장
  - `test_필수_컬럼이_없으면_오류` — 헤더에서 `sample` 제거 → 오류에 `sample` 포함
  - `test_외부_근거에_URL이_없으면_오류` — `id=C-01`, `url=""` → 오류
  - `test_팀원_의견은_URL이_없어도_통과` — `id=T-01`, `url=""` → 오류 없음
  - `test_2023년_이전_자료는_오류` — `published=2022-11` → 오류
  - `test_정형인데_수치나_표본이_없으면_오류` — `kind=정형`, `value=""` → 오류
  - `test_links가_비어_있으면_오류`
  - `test_허용되지_않은_값은_오류` — `topic=etc`, `verified=맞음` → 오류 2건
  - `test_id가_중복되면_오류`
- [ ] **Step 2:** `python -m pytest scripts/tests/test_check_evidence.py -v` → 모두 FAIL
- [ ] **Step 3:** `check_rows` 구현. 허용 값은 위 「evidence.csv 형식」 표 그대로, `accessed`는 `YYYY-MM-DD`
- [ ] **Step 4:** 테스트 PASS 확인, Task 1 결과에 `python scripts/check_evidence.py` 실행 → 오류 0

### Task 3: 주제 ① 협업 불편 수집

**Files:**
- Create: `docs/research/collab-friction.md`
- Modify: `docs/research/data/evidence.csv` (`C-` 행 추가)

- [ ] **Step 1: 정형 수집** — 우선 후보: Atlassian(State of Teams · Developer Experience), Stack Overflow Developer Survey 2024 · 2025, JetBrains Developer Ecosystem, Slack Workforce Index, Microsoft Work Trend Index(협업 · 회의 · 정보 찾기 시간), 국내 SPRi · 채용 플랫폼 협업 설문. 대상 질문: 요청 전달 · 이슈 관리 부담, 문서 · 기록 누락, 회의 뒤 정리, 정보 찾는 시간, 직군 간 소통 어려움
- [ ] **Step 2: 비정형 수집** — 국내 기술 블로그의 기획 · QA ↔ 개발 협업 사례, GeekNews · OKKY · Hacker News · Reddit 글. 팀원 의견 T-05~T-08과 같은 불편을 말하는 글을 우선한다
- [ ] **Step 3: 문서 작성** — 절 구성: 요약(핵심 수치 3개, `확인` 행만) → 불편 유형별 근거(정형 표 + 비정형 인용) → 팀원 의견과의 일치 → 한계(표본 · 국가 차이)
- [ ] **Step 4:** `python scripts/check_evidence.py` → 오류 0. 목표: 정형 8건 이상, 비정형 8건 이상

### Task 4: 주제 ② AI 활용 불편 · 필요성 수집

**Files:**
- Create: `docs/research/ai-usage-pain.md`
- Modify: `docs/research/data/evidence.csv` (`A-` 행 추가)

- [ ] **Step 1: 정형 수집** — 우선 후보: Stack Overflow Developer Survey AI 절(신뢰도 · 정확도 불만), Microsoft Work Trend Index(BYOAI · 업무 AI 사용률), 과기정통부 · NIA 인터넷이용실태조사 · AI 활용 조사, SPRi AI 활용 실태, 할루시네이션 · 인용 오류 측정 연구(논문 근거 조작 포함). 대상 질문: 결과를 못 믿음 · 근거 부족, 사람마다 다른 프롬프트와 결과 품질 편차, 비용 · 사용량 한도, 데이터를 매번 넣는 번거로움, 사내 규칙 · 문서 형식 미준수
- [ ] **Step 2: 비정형 수집** — 사용자 후기 · 커뮤니티 글 · 기사. 팀원 의견 T-01~T-04, T-10과 같은 불편을 우선한다
- [ ] **Step 3: 문서 작성** — Task 3과 같은 절 구성
- [ ] **Step 4:** 검사 오류 0. 목표는 Task 3과 같다

### Task 5: 근거 매트릭스와 발표용 요약

**Files:**
- Create: `docs/research/README.md`

- [ ] **Step 1:** 목적 · 수집 기준 · 파일 안내 · `verified` 표기 규칙을 쓴다
- [ ] **Step 2:** 근거 매트릭스 — 행: 불편(팀원 의견 기준으로 묶음), 열: 팀원 의견 · 외부 정형 · 외부 비정형 · PRD 시나리오 · 후보 에이전트. 칸에는 CSV `id`만 적는다
- [ ] **Step 3:** 발표용 핵심 근거 5개(주제별 2~3개, `확인` 행만)를 한 줄씩 정리한다
- [ ] **Step 4:** README에서 `docs/research/`를 링크한다(`README.md` 문서 표에 한 줄 추가)

### Task 6: 독립 검증

- [ ] **Step 1:** 작성에 참여하지 않은 에이전트가 `kind=정형` 행 전부를 원문 URL에서 다시 확인한다. 수치 · 표본 · 연도가 다르면 `verified=불일치`로 바꾸고 이유를 보고한다
- [ ] **Step 2:** `불일치`가 발표 요약(Task 5 Step 3)에 있으면 빼거나 고친다
- [ ] **Step 3:** `python scripts/check_evidence.py` · `python -m pytest scripts/tests -q` → 모두 통과
- [ ] **Step 4:** 사용자에게 결과를 보고하고, 커밋 여부를 묻는다
