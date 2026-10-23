# 카페 챗봇 스트리밍 비교 서비스 기획서

기준일: 2026-10-22 · 상태: 초안 · 근거: README.md, PRODUCT.md, PLAN.md, 2026-10-14-mochi-cafe-chatbot-design.md

> 채용 담당자 및 수업 강사가 녹화 영상으로 스트리밍 방식의 성능 차이와 기능 정합성을 실시간으로 확인할 수 있도록 한다. [F1, F2, F3, F38]

읽는 법: [F번호]는 자료에서 원문으로 확인한 사실(맨 끝 «사실 카드»), [제안]은 기획 판단, [A번호]는 가정, [D번호]는 사용자가 정할 것이다.

| 가정 | 내용 | 확인할 것 |
|---|---|---|
| A1 | SSE와 WebSocket의 스트리밍 이벤트가 동일하게 동작할 것이라 가정한다. | D1 |
| A2 | 예시 10문항 대조표 작성은 정확한 측정 기준이 존재할 것이라 가정한다. | D2 |
| A3 | 모든 기능은 `ChatService.stream_reply()`를 공유할 수 있을 것이라 가정한다. | D3 |

## 1. 한 장 요약

**SSE와 WebSocket의 스트리밍 성능을 녹화 영상으로 비교하여 기술적 판단 근거를 제시한다.**

| 항목 | 내용 |
|---|---|
| 이름 | 카페 챗봇 스트리밍 비교 서비스 |
| 해결할 문제 | 실시간 응답 미확보 · 안쪽 숨김 정보 · 응답 지연 |
| 대상 | 채용 담당자 · 수업 강사 및 동기 · 카페 챗봇 사용자 · M5 제출 대상 사용자 |
| 핵심 기능 | SSE·WS 전환 · 중지 기능 · 새로 시작 · 예시 질문 · 생성 요약 · 시간 및 토큰 표시 · 거름망 · 재연결 상태 · LLM 공급자 자동 선택 · 이벤트 형식 동일 |
| 다른 점 | 일반 챗봇이 숨기는 안쪽을 드러내는 것이 핵심이며, 스트리밍 방식의 성능 차이를 녹화 영상으로 시각화함으로써 기술적 판단 근거를 제시한다. [F4, F1, F38] |
| 기간 | 2026-10-14 ~ 2026-10-15 |

```mermaid
flowchart LR
    subgraph P["지금의 문제"]
        P1["실시간 응답 미확보"]
        P2["안쪽 숨김 정보"]
        P3["응답 지연"]
    end
    M["카페 챗봇 스트리밍 비교 서비스"]
    M --> R1["SSE·WS 전환"]
    M --> R2["중지 기능"]
    M --> R3["새로 시작"]
    M --> R4["예시 질문"]
    M --> R5["생성 요약"]
    M --> R6["시간 및 토큰 표시"]
    M --> R7["거름망"]
    M --> R8["재연결 상태"]
    M --> R9["LLM 공급자 자동 선택"]
    M --> R10["이벤트 형식 동일"]
    P1 --> M
    P2 --> M
    P3 --> M
```

## 2. 핵심 기능

**핵심 기능은 스트리밍 방식 비교 및 중지 기능으로 구성된다.**

| 키워드 | 입력 → 결과 | 무엇이 달라지나 | 이번 범위 | 근거 |
|---|---|---|---|---|
| **SSE·WS 전환** | 사용자가 선택한 스트리밍 방식 → SSE 또는 WebSocket으로 스트리밍 시작 | 서버가 두 방식 모두 처리 가능해짐 | 이번 범위 | F5, F20, F44, F74, F117 |
| **중지 기능** | 사용자가 중지 버튼 클릭 → 응답 생성 취소 및 `cancelled` 이벤트 발생 | 사용자 요청에 따라 스트리밍 중단 가능해짐 | 이번 범위 | F6, F100 |
| **새로 시작** | 새로운 대화 시작 요청 → 기존 대화 기록 초기화 및 새로운 대화 세션 생성 | 다른 질문을 시도할 수 있는 환경 제공 | 이번 범위 | F7 |
| **예시 질문** | 10개의 예시 질문 목록 요청 → 화면에 10개 질문 표시 | 사용자가 질문을 고르는 데 도움이 됨 | 이번 범위 | F8, F14 |
| **생성 요약** | 응답 생성 완료 후 → 생성된 생각 요약 표시 | 응답의 핵심을 요약해 시각화함 | 이번 범위 | F9, F18 |
| **시간 및 토큰 표시** | 응답 생성 중 → 첫 글자 시간, 총 시간, 추론 토큰 수 표시 | 성능 측정 기준이 명확해짐 | 이번 범위 | F10, F90 |
| **거름망** | 사용자 질문 → `blocked` 이벤트로 관련 없음 안내 | 비관련 질문에 대한 처리 기준 마련 | 이번 범위 | F11, F83, F84 |
| **재연결 상태** | WebSocket 연결 끊김 감지 → 재연결 시도 및 연결 상태 표시 | 서버 장애 이후 복구 가능해짐 | 이번 범위 | F12, F79 |
| **LLM 공급자 자동 선택** | 환경 변수 확인 → OpenAI, Gemini, fake 중 자동 선택 | 환경 설정에 따라 공급자 전환 가능 | 이번 범위 | F42, F46, F76 |
| **이벤트 형식 동일** | SSE와 WebSocket 요청 → 동일한 이벤트 시리즈 발생 | 두 방식이 동일한 이벤트를 생성함으로 성능 비교 가능 | 이번 범위 | F88, F110, F105, F117 |

```mermaid
flowchart LR
    I1["사용자가 선택한 스트리밍 방식"] --> K1["SSE·WS 전환"]
    K1 --> O1["SSE 또는 WebSocket으로 스트리밍 시작"]
    I2["사용자가 중지 버튼 클릭"] --> K2["중지 기능"]
    K2 --> O2["응답 생성 취소 및 `cancelled` 이벤트 발생"]
    I3["새로운 대화 시작 요청"] --> K3["새로 시작"]
    K3 --> O3["기존 대화 기록 초기화 및 새로운 대화 세션 생성"]
    I4["10개의 예시 질문 목록 요청"] --> K4["예시 질문"]
    K4 --> O4["화면에 10개 질문 표시"]
    I5["응답 생성 완료 후"] --> K5["생성 요약"]
    K5 --> O5["생성된 생각 요약 표시"]
    I6["응답 생성 중"] --> K6["시간 및 토큰 표시"]
    K6 --> O6["첫 글자 시간, 총 시간, 추론 토큰 수 표시"]
    I7["사용자 질문"] --> K7["거름망"]
    K7 --> O7["`blocked` 이벤트로 관련 없음 안내"]
    I8["WebSocket 연결 끊김 감지"] --> K8["재연결 상태"]
    K8 --> O8["재연결 시도 및 연결 상태 표시"]
    I9["환경 변수 확인"] --> K9["LLM 공급자 자동 선택"]
    K9 --> O9["OpenAI, Gemini, fake 중 자동 선택"]
    I10["SSE와 WebSocket 요청"] --> K10["이벤트 형식 동일"]
    K10 --> O10["동일한 이벤트 시리즈 발생"]
```

### 사용자 스토리

| 기능 | 스토리 | 확인 기준 |
|---|---|---|
| SSE·WS 전환 | 채용 담당자로서 SSE와 WebSocket 방식의 응답 속도 차이를 녹화 영상으로 확인하고 싶다. 그래야 기술 선택에 대한 근거를 제시할 수 있다. [F1, F20, F44, F88, F117] | SSE와 WebSocket이 동일한 질문에 대해 동일한 이벤트를 발생시키며, 시간 측정이 가능해야 한다. |
| 중지 기능 | 수업 강사로서 사용자가 중지하면 응답이 취소됨을 확인하고 싶다. 그래야 실시간 제어 기능이 제대로 작동함을 증명할 수 있다. [F6, F100, F85] | `cancelled` 이벤트가 정확히 발생하고, 응답 생성이 중단되어야 한다. |
| 예시 질문 | M5 제출 대상 사용자로서 10개의 예시 질문을 바탕으로 실험을 반복하고 싶다. 그래야 대조표를 정확히 작성할 수 있다. [F8, F14, F62, F17] | 10개의 질문이 모두 화면에 표시되고, 각각의 응답 시간이 기록되어야 한다. |

## 3. 배경

**채용 담당자와 수업 강사가 실험 결과를 실시간으로 확인할 수 있도록 설계된다.**

**자료에서 확인한 사실**

- 녹화 영상 하나로 답이 흘러나오는 스트리밍, SSE와 WebSocket의 차이, 점원 성격·지침이 지켜지는 모습, 생각 요약·로그·거름망 같은 실험을 보여 주는 것 [F1]
- 포트폴리오를 보는 채용 담당자. 짧은 시간에 «무엇을 만들었고, 어떤 기술 판단을 했는지»를 화면과 녹화 영상으로 읽는다. [F2]
- 수업 강사 · 동기(미션 제출물인 녹화 영상을 본다). [F3]
- 일반 카페 챗봇이 숨기는 «안쪽»을 드러내는 것이 이 화면의 차이다. [F4]
- 예시 질문은 10개가 있다. [F14]
- SSE와 WebSocket의 시간 비교 결과는 `docs/results/`에 있다. [F15]
- 거름망 실험은 1차와 2차로 진행되었다. [F16]
- 예시 질문 10문항에 대한 대조 결과는 `docs/results/`에 있다. [F17]
- 생성된 생각 요약 화면 결과는 `docs/results/`에 있다. [F18]
- 화면 파일은 `web/index.html`, `web/app.js`, `web/style.css` 세 개뿐이며, 빌드 도구 없이 FastAPI가 그대로 내린다. [F30]
- 실시간 응답 미확보: 사용자가 질문한 내용에 대해 정확하고 실시간으로 응답이 이루어지지 않을 수 있다. [F40]
- 안쪽 숨김 정보: 일반 카페 챗봇이 숨기는 «안쪽»을 드러내는 것이 이 화면의 핵심이다. [F4]
- 응답 지연: 스트리밍된 답변이 즉각적이지 않거나 스트리밍되지 않을 수 있다. [F69]

**기획 판단**

- SSE와 WebSocket의 스트리밍 이벤트 흐름을 동일하게 유지함으로써 비교의 정합성을 확보한다. [F36, F88, F110, F117]
- 녹화 영상에서 응답 생성 시간, 거름망, 중지 기능 등 핵심 요소를 명확히 표시하여 기술적 판단 근거를 제시한다. [F1, F10, F11, F6, F100]
- 모든 기능은 `ChatService.stream_reply()`를 공유함으로써 유지보수성과 일관성을 확보한다. [F105, F117]

## 4. 사용 장면

**사용자는 질문을 하고 응답을 실시간으로 받으며, 중지 기능을 통해 제어할 수 있다.**

| 누가 | 하는 일 | 서비스가 하는 일 | 기능 |
|---|---|---|---|
| 채용 담당자 | 녹화 영상에서 스트리밍 방식의 응답 속도와 안정성 확인 | SSE와 WebSocket의 응답 시간, 중지 및 재연결 처리를 시각화하여 비교 [F1, F2, F20, F44, F74] | SSE·WS 전환 |
| 수업 강사 | 수업자료로 사용자 제출 영상 분석 | SSE와 WebSocket의 스트리밍 이벤트 흐름을 비교 분석 [F3, F15, F17, F90] | 응답 이벤트 비교 |
| M5 제출 대상 사용자 | 녹화 영상으로 스트리밍 기능과 실험 결과 제출 | SSE와 WebSocket의 응답 시간, 거름망, 중지 기능 등이 정확히 표시됨 [F58, F63, F10, F53, F61] | 시간 및 토큰 표시 |

```mermaid
sequenceDiagram
    actor U1 as 채용 담당자
    actor U2 as 수업 강사
    actor U3 as M5 제출 대상 사용자
    participant S as 서비스
    U1->>S: 녹화 영상에서 스트리밍 방식의 응답 속도와 안정성 확인
    S-->>U1: SSE와 WebSocket의 응답 시간, 중지 및 재연결 처리를 시각화하
    U2->>S: 수업자료로 사용자 제출 영상 분석
    S-->>U2: SSE와 WebSocket의 스트리밍 이벤트 흐름을 비교 분석
    U3->>S: 녹화 영상으로 스트리밍 기능과 실험 결과 제출
    S-->>U3: SSE와 WebSocket의 응답 시간, 거름망, 중지 기능 등이 정확히
```

## 5. 화면 구성

**화면은 예시 질문, 응답 시간, 요약, 거름망 상태를 포함한 다층적 구성이다.**

| 화면 | 들어가는 것 | 상태 |
|---|---|---|
| index.html | SSE 및 WebSocket 스트리밍 화면 · 예시 질문 목록 · 생성 요약 표시 · 시간 및 토큰 표시 · 중지 버튼 · 새로 시작 버튼 · 거름망 상태 표시 | 자료에 있음 [F13, F27, F30, F78] |
| app.js | SSE와 WebSocket 연결 로직 · 이벤트 처리 함수 · 중지 및 새로 시작 기능 · LLM 공급자 자동 선택 로직 | 자료에 있음 [F31, F51, F76] |
| style.css | 화면 레이아웃 · 말풍선 스타일 · 칩 스타일 · 버튼 스타일 · 반응형 스타일 | 자료에 있음 [F30, F32, F33] |

```mermaid
flowchart LR
    APP["카페 챗봇 스트리밍 비교 서비스"]
    APP --> S1["index.html"]
    S1 --> S1P1["SSE 및 WebSocket 스트리밍 화면"]
    S1 --> S1P2["예시 질문 목록"]
    S1 --> S1P3["생성 요약 표시"]
    S1 --> S1P4["시간 및 토큰 표시"]
    APP --> S2["app.js"]
    S2 --> S2P1["SSE와 WebSocket 연결 로직"]
    S2 --> S2P2["이벤트 처리 함수"]
    S2 --> S2P3["중지 및 새로 시작 기능"]
    S2 --> S2P4["LLM 공급자 자동 선택 로직"]
    APP --> S3["style.css"]
    S3 --> S3P1["화면 레이아웃"]
    S3 --> S3P2["말풍선 스타일"]
    S3 --> S3P3["칩 스타일"]
    S3 --> S3P4["버튼 스타일"]
    classDef given fill:#dcfce7,stroke:#15803d
    classDef proposed fill:#fef3c7,stroke:#b45309,stroke-dasharray:5 3
    class S1 given
    class S2 given
    class S3 given
```

초록은 자료에 있는 화면, 노랑 점선은 기획 제안이다.

## 6. 개발 계획

**개발 계획은 기능 설계, 구현, 녹화 제출 순서로 진행된다.**

| 순서 | 무엇 | 왜 |
|---|---|---|
| 1 | SSE와 WebSocket의 스트리밍 이벤트 동일성 확보 | 성능 비교의 기초가 되며, 이벤트가 다를 경우 실험 결과가 무의미해진다. [F88, F110, F117] |
| 2 | 중지 기능과 `cancelled` 이벤트 처리 | 사용자 제어 기능의 핵심이며, 실험에서의 정합성을 높인다. [F6, F100, F85] |
| 3 | 예시 10문항 대조표 작성 및 기록 | M5 제출 조건이며, 실험 결과의 정당성을 뒷받침한다. [F61, F62, F17, F53] |

**이번에 하지 않는 것**

- 배포, DB, RAG, 실제 주문 처리 기능 [F45, F75, F55]
- 음성(STT · TTS), Jev 판정 기능 [F50]
- 실제 손님 후기, 사진, 로고 이미지 사용 [F22, F29]

```mermaid
gantt
    dateFormat YYYY-MM-DD
    axisFormat %m/%d
    section 일정
    기능 설계 및 기능 정의 완료 :s1, 2026-10-14, 2026-10-14
    SSE와 WebSocket 스트리밍 기능 개발 :s2, 2026-10-14, 2026-10-15
    녹화 및 실험 기록 제출 준비 :s3, 2026-10-15, 2026-10-15
```

### 위험과 대응

| 위험 | 대응 |
|---|---|
| SSE와 WebSocket의 성능 차이를 정확히 측정하기 어려울 수 있다. | 10개의 동일한 질문을 대상으로 첫 글자 시간과 총 시간을 측정하고, 결과를 `docs/results/`에 기록한다. [F49, F90, F15] |
| 휴대폰 너비에서 화면이 깨질 수 있다. | 반응형 스타일을 적용하고, 최소한의 브라우저에서 테스트를 수행한다. [F28, F32] |
| 로컬 LLM에서 도구 호출이 실패할 경우 사용자 경험에 영향을 줄 수 있다. | v4 계획에서 도구 호출 기능을 포함하되, 실패 시 `fake` 공급자로 대체하도록 설계한다. [F56, F55, F42] |

## 7. 정할 것 — 사용자가 채울 칸

**SSE와 WebSocket의 응답 이벤트 형식이 동일하게 유지되는 것이 핵심이다.**

| 번호 | 정할 것 | 왜 필요한가 | 고를 수 있는 안 | 권장 |
|---|---|---|---|---|
| D1 | M5 단계에서 녹화 안내의 형식은 어떻게 정할 것인가? | 녹화 영상의 기준이 되며, 제출 성패에 영향을 준다. | 영상 내에 텍스트 안내 포함 / README에 설명 기재 / 화면에 타이머 또는 안내 문구 표시 | 화면에 타이머 또는 안내 문구 표시 |
| D2 | SSE와 WebSocket의 응답 이벤트 형식이 동일하게 유지될 수 있는가? | 성능 비교의 핵심이므로 이벤트 형식이 다를 경우 실험 결과가 무효가 된다. | `data: {json}\n\n` 형식 동일 유지 / SSE는 `data:` 형식, WebSocket은 객체 형식 / 양쪽 모두 `json` 형식으로 통일 | `data: {json}\n\n` 형식 동일 유지 |
| D3 | LLM 공급자 중 어떤 것이 가장 성능이 좋은지 어떻게 결정할 것인가? | 성능 비교 기준이 되며, 실험 결과의 신뢰성을 높이기 위해 필요하다. | 모든 공급자로 실험 후 평균 비교 / 사전에 성능이 높은 공급자 선택 / 모든 실험에서 `fake` 공급자 사용 | 사전에 성능이 높은 공급자 선택 |

## 사실 카드 (자료에서 원문 인용으로 확인)

| 번호 | 종류 | 사실 | 원문 | 출처 |
|---|---|---|---|---|
| F1 | 목표 | 녹화 영상 하나로 답이 흘러나오는 스트리밍, SSE와 WebSocket의 차이, 점원 성격·지침이 지켜지는 모습, 생각 요약·로그·거름망 같은 실험을 보여 주는 것 | «성공은 녹화 영상 하나로 다음 네 가지가 보이는 것이다: 답이 흘러나오는 스트리밍, SSE 와 WebSocket 의 차이, 점원 성격 · 지침이 지켜지는 모습, 생각 요약 · 로그 · 거름망 같은 실험.» | PRODUCT.md |
| F2 | 사용자 | 포트폴리오를 보는 채용 담당자. 짧은 시간에 «무엇을 만들었고, 어떤 기술 판단을 했는지»를 화면과 녹화 영상으로 읽는다. | «주 사용자: 포트폴리오를 보는 채용 담당자. 짧은 시간에 «무엇을 만들었고, 어떤 기술 판단을 했는지»를 화면과 녹화 영상으로 읽는다.» | PRODUCT.md |
| F3 | 사용자 | 수업 강사 · 동기(미션 제출물인 녹화 영상을 본다). | «함께 보는 사람: 수업 강사 · 동기(미션 제출물인 녹화 영상을 본다).» | PRODUCT.md |
| F4 | 문제 | 일반 카페 챗봇이 숨기는 «안쪽»을 드러내는 것이 이 화면의 차이다. | «일반 카페 챗봇이 숨기는 «안쪽»을 드러내는 것이 이 화면의 차이다.» | PRODUCT.md |
| F5 | 기능 | SSE · WS 전환 기능이 있다. | «기능(바꾸지 않음): SSE · WS 전환, 중지, 대화 새로 시작, 예시 질문 10개(자료 §9), 생각 요약(받을 수 있는 모델만), 시간 · 추론 토큰 표시, 거름망 막힘 표시, WS 재연결 · 연결 상태.» | PRODUCT.md |
| F6 | 기능 | 중지 기능이 있다. | «기능(바꾸지 않음): SSE · WS 전환, 중지, 대화 새로 시작, 예시 질문 10개(자료 §9), 생각 요약(받을 수 있는 모델만), 시간 · 추론 토큰 표시, 거름망 막힘 표시, WS 재연결 · 연결 상태.» | PRODUCT.md |
| F7 | 기능 | 대화 새로 시작 기능이 있다. | «기능(바꾸지 않음): SSE · WS 전환, 중지, 대화 새로 시작, 예시 질문 10개(자료 §9), 생각 요약(받을 수 있는 모델만), 시간 · 추론 토큰 표시, 거름망 막힘 표시, WS 재연결 · 연결 상태.» | PRODUCT.md |
| F8 | 기능 | 예시 질문 10개를 제공하는 기능이 있다. | «기능(바꾸지 않음): SSE · WS 전환, 중지, 대화 새로 시작, 예시 질문 10개(자료 §9), 생각 요약(받을 수 있는 모델만), 시간 · 추론 토큰 표시, 거름망 막힘 표시, WS 재연결 · 연결 상태.» | PRODUCT.md |
| F9 | 기능 | 생성된 생각 요약을 표시하는 기능이 있다. | «기능(바꾸지 않음): SSE · WS 전환, 중지, 대화 새로 시작, 예시 질문 10개(자료 §9), 생각 요약(받을 수 있는 모델만), 시간 · 추론 토큰 표시, 거름망 막힘 표시, WS 재연결 · 연결 상태.» | PRODUCT.md |
| F10 | 기능 | 첫 글자 시간과 전체 시간, 추론 토큰 수를 표시하는 기능이 있다. | «기능(바꾸지 않음): SSE · WS 전환, 중지, 대화 새로 시작, 예시 질문 10개(자료 §9), 생각 요약(받을 수 있는 모델만), 시간 · 추론 토큰 표시, 거름망 막힘 표시, WS 재연결 · 연결 상태.» | PRODUCT.md |
| F11 | 기능 | 거름망 막힘 여부를 표시하는 기능이 있다. | «기능(바꾸지 않음): SSE · WS 전환, 중지, 대화 새로 시작, 예시 질문 10개(자료 §9), 생각 요약(받을 수 있는 모델만), 시간 · 추론 토큰 표시, 거름망 막힘 표시, WS 재연결 · 연결 상태.» | PRODUCT.md |
| F12 | 기능 | WebSocket 재연결 및 연결 상태를 표시하는 기능이 있다. | «기능(바꾸지 않음): SSE · WS 전환, 중지, 대화 새로 시작, 예시 질문 10개(자료 §9), 생각 요약(받을 수 있는 모델만), 시간 · 추론 토큰 표시, 거름망 막힘 표시, WS 재연결 · 연결 상태.» | PRODUCT.md |
| F13 | 정의 | 화면 파일은 `web/index.html`, `web/app.js`, `web/style.css` 세 개이며, FastAPI가 그대로 내린다. | «화면 파일은 `web/index.html` · `web/app.js` · `web/style.css` 세 개이고 FastAPI 가 그대로 내준다. 빌드 도구 없음.» | PRODUCT.md |
| F14 | 수치 | 예시 질문은 10개가 있다. | «예시 질문 10개(자료 §9)» | PRODUCT.md |
| F15 | 수치 | SSE와 WebSocket의 시간 비교 결과는 `docs/results/`에 있다. | «측정 결과: `docs/results/`(SSE · WS 시간 비교, 거름망 1 · 2차, 예시 10문항 대조, 생각 요약 화면).» | PRODUCT.md |
| F16 | 수치 | 거름망 실험은 1차와 2차로 진행되었다. | «측정 결과: `docs/results/`(SSE · WS 시간 비교, 거름망 1 · 2차, 예시 10문항 대조, 생각 요약 화면).» | PRODUCT.md |
| F17 | 수치 | 예시 질문 10문항에 대한 대조 결과는 `docs/results/`에 있다. | «측정 결과: `docs/results/`(SSE · WS 시간 비교, 거름망 1 · 2차, 예시 10문항 대조, 생각 요약 화면).» | PRODUCT.md |
| F18 | 수치 | 생성된 생각 요약 화면 결과는 `docs/results/`에 있다. | «측정 결과: `docs/results/`(SSE · WS 시간 비교, 거름망 1 · 2차, 예시 10문항 대조, 생각 요약 화면).» | PRODUCT.md |
| F19 | 날짜 | 녹화 순서는 README «녹화»에 따라 진행된다. | «녹화 순서는 README «녹화».» | PRODUCT.md |
| F20 | 범위-한다 | SSE와 WebSocket 전송 방식을 모두 구현한다. | «같은 질문을 두 전송 방식(SSE · WebSocket)으로 보내고, 같은 이벤트 흐름(start · thought · delta · done · blocked · cancelled · error)과 시간(첫 글자 · 전체 · 추론 토큰)을 나란히 보여 준다.» | PRODUCT.md |
| F21 | 범위-한다 | LLM 공급자(OpenAI · Gemini · 가짜)를 바꿔 끼워도 화면과 서비스 경로가 같다. | «LLM 공급자(OpenAI · Gemini · 가짜)를 바꿔 끼워도 화면과 서비스 경로가 같다. 일반 카페 챗봇이 숨기는 «안쪽»을 드러내는 것이 이 화면의 차이다.» | PRODUCT.md |
| F22 | 범위-안한다 | 실제 손님 후기, 사진, 로고 이미지를 사용하지 않는다. | «없음: 실제 손님 후기 · 사진 · 로고 이미지. 지어내지 않는다.» | PRODUCT.md |
| F23 | 결정 | 서버는 로컬에서만 동작한다. | «로컬에서만 돈다(`uv run uvicorn mochi_cafe.app:app --port 8002`). 배포하지 않는다.» | PRODUCT.md |
| F24 | 결정 | 결과물은 데스크톱 화면 녹화로 제출한다. | «결과물은 데스크톱 화면 녹화(Win + Alt + R)다. 녹화 순서는 README «녹화».» | PRODUCT.md |
| F25 | 결정 | 서버 터미널에는 질문마다 기록 한 줄이 찍힌다. | «서버 터미널에는 질문마다 기록 한 줄이 찍힌다. 녹화 때 터미널을 함께 띄울 수 있다.» | PRODUCT.md |
| F26 | 미정 | 휴대폰 너비에서 화면이 깨지 않으면 된다. | «데스크톱 녹화가 기준이다. 휴대폰 너비는 깨지지만 않으면 된다.» | PRODUCT.md |
| F27 | 화면 | 화면은 `web/index.html`, `web/app.js`, `web/style.css`로 구성된다. | «화면 파일은 `web/index.html` · `web/app.js` · `web/style.css` 세 개이고 FastAPI 가 그대로 내준다. 빌드 도구 없음.» | PRODUCT.md |
| F28 | 위험 | 휴대폰 너비에서 화면이 깨질 수 있다. | «데스크톱 녹화가 기준이다. 휴대폰 너비는 깨지지만 않으면 된다.» | PRODUCT.md |
| F29 | 위험 | 실제 손님 후기나 사진, 로고 이미지가 없어 인상이 덜할 수 있다. | «없음: 실제 손님 후기 · 사진 · 로고 이미지. 지어내지 않는다.» | PRODUCT.md |
| F30 | 제약 | 화면 파일은 `web/index.html`, `web/app.js`, `web/style.css` 세 개뿐이며, 빌드 도구 없이 FastAPI가 그대로 내린다. | «화면 파일은 `web/index.html` · `web/app.js` · `web/style.css` 세 개이고 FastAPI 가 그대로 내준다. 빌드 도구 없음.» | PRODUCT.md |
| F31 | 제약 | 서버 이벤트 형식과 요소 ID는 시험(`tests/test_web.py`)과 `app.js` 가 쓴다. | «서버 이벤트 형식과 요소 id(`mode` · `stop` · `reset` · `badge` · `ws-state` · `chat` · `form` · `input` · `send`, 예시 버튼 `data-q`)는 시험(`tests/test_web.py`)과 `app.js` 가 쓴다.» | PRODUCT.md |
| F32 | 제약 | 데스크톱 녹화가 기준이며, 휴대폰 너비는 깨지 않으면 된다. | «데스크톱 녹화가 기준이다. 휴대폰 너비는 깨지지만 않으면 된다.» | PRODUCT.md |
| F33 | 제약 | 실습용 가상 매장이므로 주소나 매장을 실제처럼 소개하지 않는다. | «실습용 가상 매장이다. 주소 · 매장을 실제처럼 소개하지 않는다.» | PRODUCT.md |
| F34 | 제약 | 점원 말투는 친절하고 짧은 존댓말이며, 이모지는 한 답에 하나까지 허용된다. | «매장 이름 «모찌 카페», 점원 이름 «모찌». 점원 말투는 친절하고 짧은 존댓말, 이모지는 한 답에 하나까지(`config.yaml` persona).» | PRODUCT.md |
| F35 | 제약 | LLM 공급자로 OpenAI, Gemini, 가짜를 사용할 수 있다. | «LLM 공급자(OpenAI · Gemini · 가짜)를 바꿔 끼워도 화면과 서비스 경로가 같다.» | PRODUCT.md |
| F36 | 제약 | SSE와 WebSocket의 이벤트 흐름은 동일하게 유지된다. | «같은 질문을 두 전송 방식(SSE · WebSocket)으로 보내고, 같은 이벤트 흐름(start · thought · delta · done · blocked · cancelled · error)과 시간(첫 글자 · 전체 · 추론 토큰)을 나란히 보여 준다.» | PRODUCT.md |
| F37 | 제약 | 모든 기능은 바꾸지 않는다. | «기능(바꾸지 않음): SSE · WS 전환, 중지, 대화 새로 시작, 예시 질문 10개(자료 §9), 생각 요약(받을 수 있는 모델만), 시간 · 추론 토큰 표시, 거름망 막힘 표시, WS 재연결 · 연결 상태.» | PRODUCT.md |
| F38 | 목표 | 수업 미션 «카페 챗봇 만들기»를 학습 및 포트폴리오용으로 만든다. | «수업 미션 «카페 챗봇 만들기»(기한 2026-10-15)를 학습 · 포트폴리오용으로 만든다.» | PLAN.md |
| F39 | 사용자 | 카페 챗봇을 사용하는 사용자로, 질문을 하고 응답을 받는다. | «카페 자료만 근거로 답하는 챗봇 웹 페이지(로컬 실행)» | PLAN.md |
| F40 | 문제 | 사용자가 질문한 내용에 대해 정확하고 실시간으로 응답이 이루어지지 않을 수 있다. | «서비스가 이벤트 순서대로 답한다» | PLAN.md |
| F41 | 기능 | SSE와 WebSocket 두 방식으로 스트리밍을 제공한다. | «스트리밍 두 방식: SSE(`POST /chat/sse`) · WebSocket(`/ws/chat`), 사용자 경로는 `ChatService` 하나» | PLAN.md |
| F42 | 정의 | LLM 공급자로 openai(`gpt-5.4-nano`), gemini, fake를 사용하며 키 유무로 자동 선택한다. | «LLM 공급자 교체: openai(`gpt-5.4-nano`) · gemini · fake. 키 유무로 자동 선택» | PLAN.md |
| F43 | 날짜 | 과제 기한은 2026년 10월 15일이다. | «수업 미션 «카페 챗봇 만들기»(기한 2026-10-15)를 학습 · 포트폴리오용으로 만든다.» | PLAN.md |
| F44 | 범위-한다 | SSE와 WebSocket을 사용한 스트리밍 구현이 포함된다. | «스트리밍 두 방식: SSE(`POST /chat/sse`) · WebSocket(`/ws/chat`), 사용자 경로는 `ChatService` 하나» | PLAN.md |
| F45 | 범위-안한다 | 배포, DB, RAG, 실제 주문 처리는 포함되지 않는다. | «**하지 않는 것**: 배포 · DB · RAG · 실제 주문 처리» | PLAN.md |
| F46 | 결정 | LLM 공급자 선택은 키 유무에 따라 자동으로 결정된다. | «키 유무로 자동 선택» | PLAN.md |
| F47 | 미정 | LLM 공급자 중 어떤 것이 가장 성능이 좋을지 아직 결정되지 않았다. | «LLM 공급자 교체: openai(`gpt-5.4-nano`) · gemini · fake. 키 유무로 자동 선택» | PLAN.md |
| F48 | 화면 | 화면에서 SSE로 질문하면 글자가 흘러나오고 중지된다. | «화면에서 SSE 로 질문하면 글자가 흘러나오고 중지된다» | PLAN.md |
| F49 | 위험 | SSE와 WebSocket의 성능 차이를 정확히 측정하기 어려울 수 있다. | «실험: SSE 와 WS 시간 비교 · Decision API 질문 거름망» | PLAN.md |
| F50 | 제약 | 음성(STT · TTS) 및 Jev 판정은 추가로 하지 않는다. | «추가로 하지 않는 것**: 음성(STT · TTS) · Jev 판정(차후 개선)» | PLAN.md |
| F51 | 사용자 | v4 계획에서는 로컬 LLM을 사용하는 사용자가 포함된다. | «v4 — 도구 · 구조화 출력 · 로컬 LLM (2026-10-16)» | PLAN.md |
| F52 | 기능 | 말풍선 아래 칩에 합계 금액과 쓴 메뉴가 보인다. | «말풍선 아래 칩에 합계 금액과 쓴 메뉴가 보인다. 카드 만들기가 실패해도 답이 나온다» | PLAN.md |
| F53 | 수치 | 결과 기록 파일은 `docs/results/2026-10-16-local-llm-and-tools.md`에 저장된다. | «측정은 [결과 기록](docs/results/2026-10-16-local-llm-and-tools.md).» | PLAN.md |
| F54 | 날짜 | v4 계획의 날짜는 2026년 10월 16일이다. | «v4 — 도구 · 구조화 출력 · 로컬 LLM (2026-10-16)» | PLAN.md |
| F55 | 범위-한다 | v4 계획에서는 도구 호출 기능이 포함된다. | «M6 도구 / 14 · 15 · 16 / ollama 로 「아메리카노 두 잔 얼마」를 물으면 `tool` 이벤트가 찍히고 3,500 × 2 = 7,000 으로 답한다» | PLAN.md |
| F56 | 위험 | 로컬 LLM에서 도구 호출이 실패할 경우 사용자 경험에 영향을 줄 수 있다. | «카드 만들기가 실패해도 답이 나온다» | PLAN.md |
| F57 | 목표 | M5 정리 · 제출 단계에서 STEP 문서, README 실행, 녹화 안내, 예시 10문항 대조표를 제출한다. | «M5 정리 · 제출 / 10 / STEP 문서 · README 실행 · 녹화 안내, 예시 10문항 대조표» | PLAN.md |
| F58 | 사용자 | M5 단계에서는 제출 대상 사용자가 포함된다. | «M5 정리 · 제출 / 10 / STEP 문서 · README 실행 · 녹화 안내, 예시 10문항 대조표» | PLAN.md |
| F59 | 문제 | 예시 10문항의 대조표를 정확히 작성하지 못할 경우 제출이 어려워질 수 있다. | «예시 10문항 대조표가 `docs/results/` 에 있고, STEP6 으로 설계 의도와 플로우를 설명할 수 있다» | PLAN.md |
| F60 | 기능 | M5 단계에서는 STEP 문서를 작성하고 README를 실행한다. | «M5 정리 · 제출 / 10 / STEP 문서 · README 실행 · 녹화 안내, 예시 10문항 대조표» | PLAN.md |
| F61 | 정의 | 예시 10문항 대조표는 `docs/results/` 폴더에 저장된다. | «예시 10문항 대조표가 `docs/results/` 에 있고, STEP6 으로 설계 의도와 플로우를 설명할 수 있다» | PLAN.md |
| F62 | 수치 | 예시 10문항 대조표는 10개의 질문에 대해 비교된다. | «예시 10문항 대조표가 `docs/results/` 에 있고, STEP6 으로 설계 의도와 플로우를 설명할 수 있다» | PLAN.md |
| F63 | 날짜 | M5 단계의 완료 조건은 2026년 10월 15일 이전에 완료되어야 한다. | «수업 미션 «카페 챗봇 만들기»(기한 2026-10-15)를 학습 · 포트폴리오용으로 만든다.» | PLAN.md |
| F64 | 범위-한다 | M5 단계에서는 STEP 문서, README 실행, 녹화 안내, 예시 10문항 대조표 제출이 포함된다. | «M5 정리 · 제출 / 10 / STEP 문서 · README 실행 · 녹화 안내, 예시 10문항 대조표» | PLAN.md |
| F65 | 미정 | M5 단계에서 녹화 안내의 형식은 아직 결정되지 않았다. | «M5 정리 · 제출 / 10 / STEP 문서 · README 실행 · 녹화 안내, 예시 10문항 대조표» | PLAN.md |
| F66 | 위험 | 예시 10문항 대조표를 잘못 작성할 경우 제출이 불가능할 수 있다. | «예시 10문항 대조표가 `docs/results/` 에 있고, STEP6 으로 설계 의도와 플로우를 설명할 수 있다» | PLAN.md |
| F67 | 목표 | 가상 매장 «모찌 카페»의 안내 자료(`data/cafe_info.md`)만 근거로 답하는 챗봇 웹 페이지를 만든다. | «가상 매장 «모찌 카페»의 안내 자료(`data/cafe_info.md`)만 근거로 답하는 챗봇 웹 페이지다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F68 | 사용자 | 모찌 카페를 이용하고자 하는 사람으로, 질문을 통해 정보를 얻고자 한다. | «가상 매장 «모찌 카페»의 안내 자료(`data/cafe_info.md`)만 근거로 답하는 챗봇 웹 페이지다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F69 | 문제 | 사용자가 모찌 카페의 정보를 정확히 얻지 못할 수 있으며, 질문에 대한 응답이 즉각적이지 않거나 스트리밍되지 않을 수 있다. | «스트리밍으로 서비스 / SSE(`POST /chat/sse`) · WebSocket(`/ws/chat`)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F70 | 기능 | SSE와 WebSocket을 모두 지원하여 스트리밍된 답변을 실시간으로 제공한다. | «스트리밍으로 서비스 / SSE(`POST /chat/sse`) · WebSocket(`/ws/chat`)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F71 | 정의 | SSE는 서버가 클라이언트로 이벤트를 스트리밍하는 방식으로, `data: {json}\n\n` 형식의 메시지를 사용한다. | «SSE 는 `data: {json}\n\n` 한 줄씩, WS 는 텍스트 프레임 하나에 JSON 하나.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F72 | 수치 | 입력 최대 길이 제한은 500자이다. | «입력 / 앞뒤 공백 제거 후 빈 입력 거절, `max_input_chars`(500) 초과 거절» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F73 | 날짜 | 기획서는 2026년 10월 14일에 작성되었다. | «작성 2026-10-14 · 출처: 수업 미션 «카페 챗봇 만들기»(기한 2026-10-15) · 상태: 승인 대기» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F74 | 범위-한다 | SSE와 WebSocket 양방향 스트리밍을 제공하고, 스트리밍된 답변을 실시간으로 보여준다. | «스트리밍으로 서비스 / SSE(`POST /chat/sse`) · WebSocket(`/ws/chat`)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F75 | 범위-안한다 | 배포, DB, RAG, 실제 주문, 결제, 예약, 취소 기능을 포함하지 않는다. | «하지 않는 것: 배포, DB, RAG(자료가 짧아 통째로 넣는다), 실제 주문 · 결제.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F76 | 결정 | 공급자 선택은 `OPENAI_API_KEY` 유무에 따라 자동 결정되며, 둘 다 없으면 fake를 사용한다. | «공급자 고르기(`provider: auto`): `OPENAI_API_KEY` 가 있으면 openai, 없고 `GEMINI_API_KEY` 가 있으면 gemini, 둘 다 없으면 fake.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F77 | 제약 | 모델은 openai `gpt-5.4-nano`로 고정되어 있으며, gemini는 키로 모델 목록을 조회해 `config.yaml`에 기입한다. | «모델: openai `gpt-5.4-nano`(수업과 같음). gemini 모델 이름은 키로 모델 목록을 조회해 `config.yaml` 에 적는다(추측하지 않는다).» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F78 | 화면 | SSE와 WebSocket을 비교하기 위해 둘 다 화면에서 사용 가능한 방식으로 스트리밍을 시각화한다. | «로컬에서만 실행하고, 스트리밍되는 장면을 화면 녹화로 제출한다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F79 | 위험 | 서버가 끊어지면 생성 중인 응답이 중단될 수 있으며, 클라이언트는 재연결이 필요하다. | «끊기면 작업 취소 · 화면은 끊기면 재연결» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F80 | 제약 | `.env` 파일은 커밋하지 않으며, `.env.example`만 저장한다. | «.env 는 커밋하지 않는다. `.env.example` 만 둔다» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F81 | 수치 | 응답 생성 시간 제한은 30초이다. | «시간 제한 `timeout_s`(30)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F82 | 정의 | SSE는 서버가 클라이언트로 이벤트를 스트리밍하는 방식으로, `data: {json}\n\n` 형식의 메시지를 사용한다. | «SSE 는 `data: {json}\n\n` 한 줄씩, WS 는 텍스트 프레임 하나에 JSON 하나.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F83 | 기능 | 질문 거름망을 통해 모찌 카페와 관련된 질문인지 판단하고, 관련이 없으면 `blocked` 이벤트로 안내를 보낸다. | «질문 거름망: OpenAI Decision API(`gpt-6-luna`, 수업 08_3) predicate «모찌 카페 이용 · 메뉴 · 매장 정보에 관한 질문인가»로 판정한다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F84 | 수치 | 질문 거름망의 임계값은 0.5이다. | «확률이 `guard.threshold`(0.5) 미만이면 LLM 을 부르지 않고 정해진 안내를 `blocked` 로 보낸다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F85 | 문제 | 사용자가 중지하면 생성이 취소되며, 이에 따라 `cancelled` 이벤트가 발생한다. | «생성 중 새 질문은 `busy` · `cancel` 메시지로 생성 취소» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F86 | 정의 | LLM 공급자는 `stream(instructions, messages)` 메서드 하나만 구현한다. | «LLM 마다 다른 부분은 `providers/` 안에만 둔다. 공급자는 `stream(instructions, messages)` 하나만 구현한다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F87 | 수치 | 대화 기록은 최근 6턴만 유지한다. | «대화 기록은 최근 `history_turns`(6)턴만 넣는다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F88 | 기능 | SSE와 WebSocket을 모두 지원하며, 둘 다 같은 질문에 대해 동일한 이벤트를 발생시킨다. | «사용자 경로는 하나다. SSE 와 WS 는 둘 다 `ChatService.stream_reply()` 를 부른다. 같은 질문에 같은 이벤트가 나온다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F89 | 정의 | SSE는 `POST /chat/sse`로 스트리밍을 시작한다. | «SSE(`POST /chat/sse`) · WebSocket(`/ws/chat`)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F90 | 기능 | SSE와 WebSocket의 스트리밍 시간을 비교하기 위해 10개의 질문을 동일하게 보내고, 첫 글자 시간과 총 시간을 측정한다. | «1. **SSE 와 WS 비교**: 같은 10개 질문의 첫 글자 시간 · 전체 시간을 재서 `docs/results/` 에 표로 남긴다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F91 | 수치 | SSE는 `Cache-Control: no-cache`와 `X-Accel-Buffering: no`를 사용한다. | «`Cache-Control: no-cache` · `X-Accel-Buffering: no`» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F92 | 제약 | WebSocket 연결마다 별도의 대화 기록이 유지된다. | «연결마다 대화 기록 · 생성 중 새 질문은 `busy` · `cancel` 메시지로 생성 취소» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F93 | 결정 | 모든 응답은 글자 조각 단위로 스트리밍된다. | «답은 글자 조각 단위로 흘려 보낸다(스트리밍).» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F94 | 정의 | WebSocket은 `/ws/chat` 경로를 통해 연결된다. | «SSE(`POST /chat/sse`) · WebSocket(`/ws/chat`)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F95 | 범위-안한다 | RAG 기반 검색이나 대용량 자료 처리를 하지 않는다. | «RAG(자료가 짧아 통째로 넣는다)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F96 | 기능 | LLM의 응답을 생성할 때, `instructions`에 정의된 지침에 따라 행동한다. | «챗봇 성격 커스텀 + 추가 지침 / 점원 «모찌» 성격 + 지침 목록을 `instructions` 로 넣는다(§4)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F97 | 수치 | SSE와 WebSocket의 응답 이벤트는 `data: {json}\n\n` 형식으로 전송된다. | «SSE 는 `data: {json}\n\n` 한 줄씩, WS 는 텍스트 프레임 하나에 JSON 하나.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F98 | 결정 | 모든 응답 이벤트는 `id` 필드를 포함한다. | «/ type / 필드 / 뜻 /» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F99 | 수치 | SSE와 WebSocket의 응답에서 `done` 이벤트는 총 응답 시간을 포함한다. | «`done` / `id`, `text`(전체), `thought`, `first_token_ms`, `total_ms`, `reasoning_tokens` / 정상 끝» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F100 | 기능 | 응답 생성 중에 사용자가 중지하면 `cancelled` 이벤트를 발생시킨다. | «생성 중 새 질문은 `busy` · `cancel` 메시지로 생성 취소» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F101 | 정의 | SSE와 WebSocket의 `error` 이벤트는 `code`와 `message` 필드를 포함한다. | «`error` / `id`, `code`, `message` / `empty` · `too_long` · `busy` · `provider` · `bad_request`(WS 메시지 형식 오류)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F102 | 범위-한다 | SSE와 WebSocket을 통해 스트리밍된 응답을 화면 녹화로 제출한다. | «로컬에서만 실행하고, 스트리밍되는 장면을 화면 녹화로 제출한다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F103 | 수치 | SSE는 `no-cache`와 `X-Accel-Buffering: no`를 사용한다. | «`Cache-Control: no-cache` · `X-Accel-Buffering: no`» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F104 | 결정 | 모든 응답은 `ChatProvider`를 통해 생성되며, `Guard`를 거친다. | «ChatService.stream_reply() ─▶ Guard(선택) ─▶ ChatProvider» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F105 | 제약 | SSE와 WebSocket은 동일한 `ChatService.stream_reply()`를 공유한다. | «사용자 경로는 하나다. SSE 와 WS 는 둘 다 `ChatService.stream_reply()` 를 부른다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F106 | 정의 | SSE의 이벤트는 `data: {json}\n\n` 형식으로 전송된다. | «SSE 는 `data: {json}\n\n` 한 줄씩, WS 는 텍스트 프레임 하나에 JSON 하나.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F107 | 기능 | SSE와 WebSocket은 `start`, `thought`, `delta`, `done`, `blocked`, `cancelled`, `error` 이벤트를 지원한다. | «/ type / 필드 / 뜻 /» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F108 | 수치 | SSE와 WebSocket의 `blocked` 이벤트는 정해진 안내 메시지를 포함한다. | «`blocked` / `id`, `text`(정해진 안내), `reason` / 거름망이 막음(LLM 을 부르지 않음)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F109 | 정의 | SSE는 서버가 끊어지면 생성 중단을 감지한다. | «서버는 끊김을 감지하면 생성 중단» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F110 | 결정 | SSE와 WebSocket의 응답은 동일한 질문에 대해 동일한 이벤트를 발생시킨다. | «같은 질문에 같은 이벤트가 나온다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F111 | 수치 | SSE의 `start` 이벤트는 `id`, `provider`, `model` 필드를 포함한다. | «`start` / `id`, `provider`, `model` / 답 생성 시작» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F112 | 정의 | WebSocket은 `AsyncOpenAI` 등의 비동기 클라이언트를 사용한다. | «WS / `AsyncOpenAI` 등 비동기 클라이언트(수업 코드의 «async 안 동기 호출»은 서버 전체를 멈춘다)» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F113 | 수치 | SSE는 `no-cache`와 `X-Accel-Buffering: no`를 사용한다. | «`Cache-Control: no-cache` · `X-Accel-Buffering: no`» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F114 | 기능 | SSE와 WebSocket은 `Cache-Control: no-cache`를 사용하여 캐시 방지한다. | «`Cache-Control: no-cache` · `X-Accel-Buffering: no`» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F115 | 수치 | SSE의 `done` 이벤트는 `total_ms` 필드를 포함한다. | «`done` / `id`, `text`(전체), `thought`, `first_token_ms`, `total_ms`, `reasoning_tokens` / 정상 끝» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F116 | 범위-한다 | SSE와 WebSocket을 통해 스트리밍된 응답을 화면 녹화로 제출한다. | «로컬에서만 실행하고, 스트리밍되는 장면을 화면 녹화로 제출한다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
| F117 | 결정 | SSE와 WebSocket은 동일한 `ChatService.stream_reply()`를 사용한다. | «사용자 경로는 하나다. SSE 와 WS 는 둘 다 `ChatService.stream_reply()` 를 부른다.» | 2026-10-14-mochi-cafe-chatbot-design.md |
