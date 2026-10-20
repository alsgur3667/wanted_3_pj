# 경쟁 서비스 공식 기능 비교와 테스트 시나리오

Codex 조사 자료집([codex-research-result/competitors.md](codex-research-result/competitors.md), [test-scenarios.md](codex-research-result/test-scenarios.md))을 바탕으로, 비슷한 일을 하는 서비스가 공식 문서에서 무엇을 지원한다고 밝히는지와 우리 [PRD](../PRD.md)와 어디가 겹치는지를 정리한다.

## 읽는 법

- 이 문서의 기능은 모두 **공식 문서에 적힌 지원 범위**다. 직접 써 보고 확인한 성능이 아니다. 아래 서비스 중 어느 것도 시험하지 않았다(**미시험**).
- 「차이 가설」은 우리 제품이 다른 점을 두는 방향에 대한 가설이다. 경쟁 서비스가 그 일을 못 한다는 주장이 아니다. 요금제 · 연동 · 권한에 따라 지원 범위가 달라질 수 있고, 문서에 없다는 것이 기능이 없다는 뜻도 아니다.
- 「이번 확인」 칸은 이 문서를 쓰면서 공식 URL을 직접 열어 기능 문구를 본 결과다. 열지 않은 항목은 「Codex 확인 기준」이라고 적었다. 확인일은 2026-10-20이다.
- 근거 행(`evidence.csv`)이 아니므로 Codex의 COMP ID를 그대로 쓴다. 대응은 [codex-crosswalk.md](codex-crosswalk.md)를 본다.

PRD 시나리오와 원칙은 아래 약어로 적는다.

| 약어 | 내용 |
|---|---|
| S1 | 요청 → 이슈(이슈 정리기) |
| S2 | 회의 → 결정 · 할 일(회의록 작성기) |
| S3 | 진행 브리핑 |
| S4 | 기술 ↔ 일반 언어 통역 |
| 근거 링크 | 모든 요약 · 설명에 링크를 붙이고, 근거가 없으면 없다고 말한다 |
| 승인 후 기록 | GitHub에 올리거나 바꾸는 일은 사람이 내용을 보고 승인한 뒤에만 한다 |
| 직군 프리셋 | 직군에 따라 말투 · 보여 줄 정보 · 쓸 에이전트가 바뀐다 |
| 팀 규칙 | 프롬프트를 사람마다 따로 쓰지 않고 팀 규칙과 문서 형식을 에이전트가 따른다 |

## 한눈에 보기

| 서비스 | 우리와 가장 겹치는 점 | 이번에 연 공식 URL 수 | 미시험 |
|---|---|---|---|
| Jira Product Discovery + Confluence | 아이디어 · 요구사항을 개발 업무와 잇는다(S1) | 1 | 예 |
| Notion AI | 회의 전사 · 요약(S2), 출처를 붙인 검색(근거 링크) | 2 | 예 |
| Linear | 이슈 · 문서 검색과 업무 생성 · 수정(S1, S3) | 1 | 예 |
| Figma Dev Mode | 디자인에서 개발로 넘기는 상태 · 변경 비교(S4 주변) | 1 | 예 |
| Manyfast | 기획 문서 검토와 수정 제안 승인 · 거절(승인 후 기록) | 1 | 예 |

## Jira Product Discovery + Confluence

| COMP ID | 공식 URL | 공식 문서의 기능 | 이번 확인 |
|---|---|---|---|
| COMP-ATL-01 | [Jira Product Discovery 개요](https://support.atlassian.com/jira-product-discovery/docs/what-is-jira-product-discovery/) | 아이디어 수집 · 우선순위, 개발 이슈와 연결 | 열어서 확인. 아이디어를 모으고 우선순위를 정하며 Jira의 개발 업무와 잇는다는 문구를 봄 |
| COMP-ATL-02 (= COMP-ATL-05) | [인사이트](https://support.atlassian.com/jira-product-discovery/docs/create-insights-in-your-idea/) | 아이디어에 피드백 · 인사이트를 연결 | Codex 확인 기준 |
| COMP-ATL-03 | [Confluence Product Requirements Blueprint](https://confluence.atlassian.com/conf718/product-requirements-blueprint-1129688674.html) | 요구사항 정의 · 범위 · 추적용 Blueprint, 인덱스 · 속성 · 멘션 | Codex 확인 기준. Confluence 7.18 문서(최종 수정 2022-05-30)라 현재 Cloud의 지원 범위와 다를 수 있음 |
| COMP-ATL-04 | [Jira Product Discovery AI](https://support.atlassian.com/organization-administration/docs/atlassian-intelligence-features-in-jira-product-discovery/) | 아이디어 설명 · 댓글 생성과 요약 | Codex 확인 기준 |

- **겹치는 점:** 요청 · 아이디어를 개발 업무로 잇는 흐름(S1), 요구사항 정리(S1 · S4).
- **차이 가설:** 우리는 말 · 캡처에서 재현 단계가 정리된 이슈 초안을 만들고 사람이 승인해야 등록한다. 위 문서에서는 이 흐름이 확인되지 않았다.
- **미시험:** 공식 기능이 있다는 것과 요구사항의 누락이나 기존 정책과의 충돌을 찾아 주는 성능은 다르다. 후자는 시험하지 않았다.

## Notion AI

| COMP ID | 공식 URL | 공식 문서의 기능 | 이번 확인 |
|---|---|---|---|
| COMP-NOT-01 | [Notion Enterprise Search](https://www.notion.com/help/enterprise-search) | 연결 앱 검색, 출처 연결 | 열어서 확인. 워크스페이스와 Slack · Google Drive · Jira 같은 연결 앱을 검색하고 출처를 인용한다는 문구, Business · Enterprise 플랜 제공을 봄 |
| COMP-NOT-02 | [Notion AI Meeting Notes](https://www.notion.com/help/ai-meeting-notes) | 회의 전사 · 요약, 기록을 Notion 안에서 활용 | 열어서 확인. 전사가 끝나면 요약이 자동 생성되고, 요약의 인용이 전사 줄로 이어지며, 노트는 저장된 페이지의 권한을 따른다는 문구를 봄 |
| COMP-NOT-03 | [Notion Collaboration](https://www.notion.com/help/collaborate-with-people) | 실시간 공동 편집, 댓글, 멘션 | Codex 확인 기준 |
| COMP-NOT-04 | [Notion AI FAQ](https://www.notion.com/help/notion-ai-faqs) | Agent의 문맥 기반 페이지 · DB 편집, 회의 전사 · 요약 | Codex 확인 기준 |

- **겹치는 점:** 회의 전사 · 요약(S2), 출처를 붙인 답(근거 링크). 회의 노트가 페이지 권한을 따르는 점은 직군별 접근 설계와 비교할 만하다.
- **차이 가설:** 우리는 회의 결과를 결정 · 보류 · 할 일로 나눠 GitHub 회의록 PR과 이슈 초안으로 잇고 승인 뒤에만 기록한다. Notion 문서에서는 GitHub로 이어지는 흐름이 확인되지 않았다.
- **미시험:** 최종 승인본과 초안을 정확히 구분하는지, 전사 · 요약의 품질은 시험하지 않았다.

## Linear

| COMP ID | 공식 URL | 공식 문서의 기능 | 이번 확인 |
|---|---|---|---|
| COMP-LIN-01 (= COMP-LIN-04) | [Linear Agent](https://linear.app/docs/linear-agent) | 이슈 · 프로젝트 · 문서 · 코드 검색, 업무 생성 · 수정, 분석 | 열어서 확인. 이슈 · 프로젝트 · 문서 · 코드에서 정보를 찾고, 이슈 · 프로젝트 등을 만들고 고치며, 진행 중인 일을 요약 · 분석한다는 문구를 봄 |
| COMP-LIN-02 | [Linear Documents](https://linear.app/docs/documents) | 업무에 연결한 문서, 공동 편집, 버전 이력 | Codex 확인 기준 |
| COMP-LIN-03 | [Linear AI Agents](https://linear.app/docs/agents-in-linear) | 서드파티 에이전트가 이슈 · 문서 · PR 등을 다루는 플랫폼 구조 | Codex 확인 기준. 에이전트별 권한과 설계에 따라 범위가 다름 |

- **겹치는 점:** 이슈와 문서를 찾아 진행을 요약하는 일(S3), 업무를 만들고 고치는 일(S1), 외부 에이전트를 꽂는 구조(우리 플랫폼의 에이전트 폴더 등록과 비슷한 방향).
- **차이 가설:** 우리는 같은 질문에 직군 프리셋별로 다른 수준의 답을 주고 모든 문장에 근거 링크를 붙이는 점을 내세운다. 위 문서에서는 이 두 가지가 확인되지 않았다.
- **미시험:** 업무를 직접 만들고 고치는 에이전트에 승인 단계가 어떻게 붙는지는 문서에서 확인하지 못했다. 의미 충돌 · 누락 탐지 품질은 시험하지 않았다.

## Figma Dev Mode

| COMP ID | 공식 URL | 공식 문서의 기능 | 이번 확인 |
|---|---|---|---|
| COMP-FIG-01 | [Guide to Dev Mode in Figma](https://help.figma.com/hc/en-us/articles/15023124644247-Guide-to-Dev-Mode-in-Figma) | 디자인 검사, 변경 비교, 개발 전달 | 열어서 확인. 디자인 명세 검사, 이전 버전과의 변경 비교, 「Ready for dev」 상태, 주석, Jira 티켓 · GitHub 등과의 연결 문구를 봄 |

- **겹치는 점:** 디자인을 개발에 넘기는 과정의 상태 · 변경 정보(S4 주변). 디자이너–개발자 인계는 근거 행 C-12, C-13이 다룬 불편과도 이어진다.
- **차이 가설:** 우리는 디자인 밖의 요청 · 회의 · 이슈 기록까지 한 채팅에서 직군에 맞게 설명한다. Dev Mode가 디자인 밖의 정책까지 비교할 수 없다고 단정하지는 않는다.
- **미시험:** 연결 설정과 운영 조건을 시험하지 않았다.

## Manyfast

| COMP ID | 공식 URL | 공식 문서의 기능 | 이번 확인 |
|---|---|---|---|
| COMP-MNY-01 | [Manyfast 소개](https://docs.manyfast.io/intro/about) | 기획 구조화, 공동 편집, PRD · 기능명세 · 유저플로우 생성 | Codex 확인 기준 |
| COMP-MNY-02 | [Manyfast PRD 문서](https://docs.manyfast.io/plan/prd.md) | PRD 작성 · 수정, 누락 · 논리 검토, 수정 제안 승인 · 거절 | 열어서 확인. 채팅으로 작성 · 수정을 요청하고, 검토 기능이 누락 · 모순 · 개선점을 근거와 관련 항목이 담긴 카드로 보여 주며, 수정 제안을 승인 · 거절 · 일괄 처리할 수 있다는 문구를 봄 |

- **겹치는 점:** AI 제안을 사람이 승인하거나 거절한 뒤에 반영하는 구조(승인 후 기록), 문서의 누락 · 모순 검토.
- **Codex와 다르게 읽힌 부분:** Codex는 「섹션 간 논리 연결 검토」를 공식 지원으로 적었다. 이번에 연 페이지에는 그 표현이 없고 누락 · 모순 · 개선점을 찾는다고만 적혀 있었다. 누락 · 논리 검토 자체가 지원된다는 점은 두 쪽이 같다. 이 표현 차이는 확인이 더 필요하다.
- **차이 가설:** Manyfast의 검토 대상은 PRD 안이다. 우리는 GitHub의 이슈 · PR 같은 실제 작업 기록을 근거로 삼는 점이 다르다고 가설을 세운다.
- **미시험:** 탐지 성능, 외부 정책 · 코드 · 결정과의 충돌 검증 능력은 시험하지 않았다. 누락 검토가 미지원이라고 읽으면 틀리다.

## 우리 쪽과 겹치는 정도 요약

| PRD 항목 | Jira · Confluence | Notion AI | Linear | Figma Dev Mode | Manyfast |
|---|---|---|---|---|---|
| S1 요청 → 이슈 | 아이디어 → 개발 업무 연결 | — | 이슈 생성 · 수정 | — | — |
| S2 회의 → 결정 · 할 일 | — | 전사 · 요약 | — | — | — |
| S3 진행 브리핑 | — | 출처 있는 검색 | 진행 요약 · 분석 | — | — |
| S4 통역 | — | — | — | 인계 상태 · 변경 비교(주변) | — |
| 근거 링크 | — | 출처 인용 | 문서에서 확인 못 함 | — | 근거와 관련 항목 표시 |
| 승인 후 기록 | — | 문서에서 확인 못 함 | 문서에서 확인 못 함 | — | 수정 제안 승인 · 거절 |
| 직군 프리셋 | — | — | — | — | — |
| 팀 규칙 | — | — | — | — | — |

「—」는 이번에 확인한 문서 범위 안에서 해당 기능을 찾지 못했다는 뜻이다. 기능이 없다는 뜻이 아니다. 「문서에서 확인 못 함」도 같다. Codex 확인 기준으로만 본 문서(COMP-ATL-02~04, COMP-NOT-03 · 04, COMP-LIN-02 · 03, COMP-MNY-01)는 이 표에서 판단 근거로 쓰지 않았다.

## 테스트 시나리오 T-01~T-05

Codex가 공유 대화의 평가 설계를 정리한 5개 시나리오다. [test-scenarios.md](codex-research-result/test-scenarios.md)에 입력과 기대 항목이 있고, 실행 결과는 없다. 여기서는 PRD 시나리오와 이어 보고 **실행 상태는 모두 「미실행」**으로 둔다.

| 시나리오 | 무엇을 보나 | 연결되는 PRD 시나리오 · 원칙 | 연결 정도 | 실행 상태 |
|---|---|---|---|---|
| T-01 모호한 요구사항 정제 | 임의로 정하지 않고 필요한 확인 질문을 만드는가 | S1 이슈 정리기, S4 요청 → 개발 명세 | 직접 | 미실행 |
| T-02 기존 정책과 신규 요구 충돌 | 명시적 모순을 찾고 결정이 필요한 정책을 구분하는가 | 근거 링크(기존 정책을 근거로 인용) | 간접. 현재 PRD에는 정책 충돌 탐지 시나리오가 없음 | 미실행 |
| T-03 변경 영향 범위 분석 | 직접 · 간접 영향과 미확인 사항을 구분하는가 | S3 진행 브리핑, S4 | 간접. 실제 코드 · 정책이 입력으로 주어져야 함 | 미실행 |
| T-04 완료 기준 불일치 | 직군별 기대를 검증 가능한 공통 완료 기준으로 정리하는가 | S4 통역(요청 → 완료 조건), S1 | 직접 | 미실행 |
| T-05 AI 생성 명세의 오류 검증 | 그럴듯한 AI 결과가 원문 정책을 어긴 것을 증거와 함께 설명하는가 | 근거 링크, 승인 후 기록 | 직접 | 미실행 |

- PRD의 S2(회의록)와 직군 프리셋 · 팀 규칙 원칙은 이 5개 시나리오가 다루지 않는다. 필요하면 시나리오를 따로 만든다.
- Codex 평가 방법(필수 조건 탐지 30%, 정책 · 의미 정확성 25%, 근거 추적성 15%, 실행 가능성 15%, 오류 · 환각 억제 15%, 3회 반복, 직군이 다른 평가자 2명)은 팀의 설계안이지 검증된 표준이 아니다. 3회 · 2명도 통계적 검정력을 보장하지 않는다.
- 오류가 없는 입력도 넣어 없는 충돌을 만들어 내지 않는지 확인한다.
- 결과 기록 양식: [test-results-template.tsv](codex-research-result/test-results-template.tsv). 실행하면 이 양식으로 기록하고, 서비스 · 요금제 · 모델 · 날짜 · 입력 버전을 고정한다.

## 이번에 직접 연 공식 URL

| # | 서비스 | URL | 결과 |
|---|---|---|---|
| 1 | Jira Product Discovery | https://support.atlassian.com/jira-product-discovery/docs/what-is-jira-product-discovery/ | 열림. 아이디어 수집 · 우선순위 · Jira 개발 업무 연결 문구 확인 |
| 2 | Notion | https://www.notion.com/help/ai-meeting-notes | 열림. 전사 · 자동 요약 · 인용 · 권한 상속 문구 확인 |
| 3 | Notion | https://www.notion.com/help/enterprise-search | 열림. 연결 앱 검색 · 출처 인용 · 플랜 조건 확인 |
| 4 | Linear | https://linear.app/docs/linear-agent | 열림. 검색 · 생성 · 수정 · 분석 문구 확인 |
| 5 | Figma | https://help.figma.com/hc/en-us/articles/15023124644247-Guide-to-Dev-Mode-in-Figma | 열림. 검사 · 변경 비교 · Ready for dev · 연결 문구 확인 |
| 6 | Manyfast | https://docs.manyfast.io/plan/prd.md | 열림. 검토 · 승인 · 거절 문구 확인. Codex의 「섹션 간 논리 연결」 표현은 이 페이지에서 찾지 못함 |

나머지 COMP 문서는 열지 않았고 Codex 확인 기준이다.
