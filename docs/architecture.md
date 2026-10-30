# AI Agency — 시스템 아키텍처 v2

작성일: 2026-10-16 · 상태: **초안 (팀 리뷰 필요)**

> 🔴 **10/16 초안이다. 지금 구조와 크게 다르다**(Supabase · Celery · Nginx · pgvector 는 쓰지 않는다). 지금 구조는 [프로젝트 구조 설명](planning/2026-10-29-project-structure.md) · [docs/flow/README.md](flow/README.md) 를 본다. 이 문서는 처음 설계 기록으로 남겨 둔다(2026-10-30).

기준: 팀 초안 v1(Next.js 웹 대시보드 구성)을 이 프로젝트의 확정 사항에 맞게 수정한 것.

## 확정 사항

| 항목 | 결정 |
|---|---|
| 프론트엔드 | Flutter (모바일 + 데스크톱). Claude 같은 대화형 UI, 직군별 UI/UX 프리셋 |
| 백엔드 | FastAPI + Celery/Redis (Docker Compose) |
| DB·저장소·인증 | Supabase (Postgres + pgvector, Storage, Auth) |
| 모델 | OpenAI API + 부트캠프 GPU 서버(RTX 4090 ×2)의 오픈소스 모델. 설정으로 전환 |
| 로컬 파일 | FileFlow 코어를 사용자 PC의 로컬 브리지로 사용 |

## 전체 구조

![시스템 아키텍처 v2](architecture.svg)

<details>
<summary>텍스트 다이어그램 (mermaid)</summary>

```mermaid
flowchart TB
    subgraph Device["사용자 기기"]
        App["Flutter 앱<br/>대화형 UI · 직군별 프리셋<br/>촬영 · 녹음 · 업로드"]
        Bridge["로컬 브리지 (PC 전용)<br/>FileFlow 코어<br/>스캔 · 파일 전송 · 안전 이동/되돌리기"]
        App -- "localhost (데스크톱만)" --> Bridge
    end

    subgraph Server["부트캠프 서버 · Docker Compose"]
        Nginx["Nginx"]
        API["FastAPI"]
        Agent["Agent Orchestrator<br/>도구 목록 · 대화 상태 · 실행 로그"]
        Content["Content API<br/>색인 요청 · 검색"]
        Adapter["Model Adapter<br/>OpenAI 호환 인터페이스"]
        Worker["Celery Worker<br/>STT · Vision · 문서 추출 · 임베딩"]
        Redis[("Redis<br/>작업 큐")]
        GPU["GPU 서빙 (4090)<br/>vLLM · faster-whisper · 임베딩"]

        Nginx --> API
        API --> Agent
        API --> Content
        Agent --> Content
        Agent --> Adapter
        Content --> Redis --> Worker
        Worker --> Adapter
        Adapter --> GPU
    end

    OpenAI["OpenAI API<br/>(fallback · 비교용)"]

    subgraph Supa["Supabase"]
        Auth["Auth"]
        DB[("Postgres + pgvector<br/>files · chunks · jobs<br/>agent_runs · role_presets")]
        Storage[("Storage<br/>모바일 업로드 원본")]
    end

    App -- HTTPS --> Nginx
    Bridge -- HTTPS --> Nginx
    Adapter -.-> OpenAI
    API -.-> Auth
    API -.-> DB
    Worker -.-> DB
    Worker -.-> Storage
    App -.-> Storage
```

</details>

## 구성 요소

| 구성 요소 | 위치 | 역할 |
|---|---|---|
| Flutter 앱 | 사용자 기기 | 대화형 UI. 직군별 프리셋에 따라 보이는 기능과 문서 템플릿이 바뀐다. 모바일은 촬영·녹음 파일을 Storage에 올린다 |
| 로컬 브리지 | 사용자 PC | FileFlow 코어를 localhost API로 노출한다. Flutter 데스크톱은 Python을 직접 호출할 수 없으므로 필요하다. 파일을 옮기는 코드는 기존 `mover.py`만 쓴다 |
| Nginx | 서버 | API 리버스 프록시. 웹 프론트 컨테이너는 없다 |
| FastAPI | 서버 | 인증 확인, 라우팅 |
| Agent Orchestrator | 서버 (FastAPI 내부) | LLM이 도구를 골라 호출한다. 모든 실행은 `agent_runs`에 기록한다. 세부 설계는 주제 확정 후 |
| Content API | 서버 (FastAPI 내부) | 색인 요청 접수(미리보기 → 승인), 검색 |
| Celery Worker + Redis | 서버 | 오래 걸리는 색인 작업. 파일 종류별로 모델에 보낸다 |
| Model Adapter | 서버 | 모든 모델 호출이 지나가는 한 곳. OpenAI 호환 API라서 `base_url`만 바꿔 로컬 GPU와 OpenAI를 전환한다 |
| GPU 서빙 | 부트캠프 서버 GPU | vLLM(LLM·VLM), faster-whisper(STT), 임베딩 모델. 공용 서버라 사용 시간을 조율한다 |
| Supabase | 클라우드 | Auth, Postgres+pgvector, Storage |

## 모델 전환 규칙

| 모델 | 기본 | 전환 |
|---|---|---|
| LLM · Vision · STT | 4090 GPU (vLLM, faster-whisper) | 설정으로 OpenAI 전환 가능 |
| 임베딩 | **KURE-v1 고정** (4090 GPU) | 전환 불가. 모델마다 벡터 공간이 달라 섞을 수 없다. 바꾸면 전체 재색인 |

임베딩을 GPU 서버로 고정했으므로 **GPU 서버가 내려가면 색인과 검색이 함께 멈춘다.**
`chunks`에 임베딩 모델 이름을 기록해 다른 모델로 만든 벡터가 섞이지 않게 한다.

## 파일 위치 표기

색인은 파일이 어디에 있든 같은 표에 쌓인다. 파일 자체는 원래 자리에 둔다.

| 출처 | `location` 값 | 원본 위치 |
|---|---|---|
| 모바일 업로드 | `storage:<key>` | Supabase Storage |
| PC 파일 | `device:<기기 id>:<경로>` | 사용자 PC (서버에는 내용 요약과 임베딩만 저장) |

## 주요 흐름

**내용 색인 (PC 폴더)**
1. 사용자가 폴더를 고르고 "내용 색인"을 누른다
2. 로컬 브리지가 폴더를 스캔하고, 서버가 대상 파일 수와 예상 비용을 돌려준다
3. 사용자가 승인하면 브리지가 바뀐 파일만 서버로 보낸다
4. Worker가 종류별로 처리한다: 이미지 → VLM 캡션·글자, 음성 → STT, 문서 → 본문 추출
5. 결과를 조각내고 임베딩해서 `chunks`에 저장한다

**검색**
1. 사용자가 대화창에 찾는 내용을 말하거나 적는다
2. 질문을 임베딩해 pgvector에서 가까운 조각을 찾는다
3. 결과마다 근거(어느 파일의 어느 부분)를 함께 보여준다

**파일 정리 (PC)**
LLM은 이동 계획만 제안한다. 실행은 기존 FileFlow 흐름(미리보기 → 승인 → `mover` → `journal`)을 그대로 거친다.

## 하위 프로젝트와 순서

| 순서 | 하위 프로젝트 | 범위 | 의존 |
|---|---|---|---|
| 1 | 콘텐츠 서버 | Content API, Worker, Model Adapter, Supabase 스키마 | 없음 |
| 2 | 로컬 브리지 | FileFlow 코어 → localhost API | 1 |
| 3 | Flutter 앱 | 대화형 UI, 직군별 프리셋, 업로드 | 1, 2 (API 명세만 있으면 병렬 가능) |
| 4 | Agent Orchestrator | 도구 호출 에이전트 | 주제 확정 |

## v1 초안에서 바꾼 것

| v1 | v2 | 이유 |
|---|---|---|
| Next.js 웹 대시보드 + 프론트 컨테이너 | Flutter 앱, 프론트 컨테이너 없음 | 회의에서 모바일+데스크톱 앱으로 결정 |
| 외부 AI Provider만 | 4090 GPU 서빙 추가 | 부트캠프 서버 사용, 외부 토큰 절감 |
| 사용자 PC 파일 접근 경로 없음 | 로컬 브리지(FileFlow) 추가 | 웹·Docker는 사용자 PC 파일을 볼 수 없다 |
| "에이전트 실행"이 라우터 설명에만 있음 | Agent Orchestrator를 별도 구성 요소로 | 프로젝트의 중심 |
| Vision: CLIP, YOLO | Vision: VLM(캡션·글자 인식) | YOLO는 물체 위치 탐지용이라 내용 검색에 맞지 않는다 |
| DB에 벡터 검색 없음 | pgvector | 내용 검색 |
| 직군별 설정 저장 위치 없음 | `role_presets` 테이블 | 직군별 UI/UX 컨셉 |

## 1차 범위에서 뺀 것

| 항목 | 이유 | 다시 넣을 시점 |
|---|---|---|
| Prometheus / Grafana | 실행 로그는 `agent_runs` 테이블로 충분하다 | 실제 운영 트래픽이 생길 때 |
| CI/CD, 클라우드 배포 | 개발·시연은 부트캠프 서버에서 한다 | 기능이 완성된 뒤 시간이 남으면 |
| Claude · ElevenLabs · Gemini · HF API | 보유 키는 OpenAI뿐 | 어댑터에 자리만 남겨두고 필요할 때 |
| 영상 색인 | 가장 무겁고 복잡하다 | 이미지·음성·문서가 끝난 뒤 |

## 열린 질문

- 서버 외부 접근 방식: Tailscale만 쓸지, Nginx를 공개할지
- 공용 GPU 사용 시간 조율 규칙
- 부트캠프 종료 후 GPU 서버 사용 가능 여부 (불가하면 OpenAI 모드로 운영)
