# 개발 기록 — 2026-10-19 서버 인프라 1차

부트캠프 GPU 서버에 서비스가 들어올 자리와 로컬 운영 도구를 만들었다. 모델 다운로드와 실행은 하지 않았다.
마일스톤: «서버 인프라 1차 — 자리 · 운영 도구» (#4~#7). 운영 방법은 [docs/server.md](../server.md).

## 한 것

### 1. 서버 현황 확인 (#4, 읽기 명령만)
- 팀 폴더 `~/WantedPotenUp/team/Oct-Proj-minhyuk-junho`는 비어 있었다
- GPU 0은 다른 작업이 약 20GB 사용 → 쓰지 않기로 함. GPU 1은 약 19GB 여유
- `vllm/vllm-openai`(0.31.0) 이미지가 이미 있어 새로 받지 않아도 된다. 도구 호출 형식 `hermes`가 들어 있다
- 82xx 포트가 비어 있다

### 2. 배치 규칙 (#5)
- 서버에는 git 없이 배포본만 둔다. 원본은 저장소 `server/`
- 포트 예약: llm 8210 · vision 8215 · embed 8220 · stt 8230, 모두 서버 `127.0.0.1`에만 연다(vLLM에 인증이 없어서)
- 이름 접두사 `oct3-`, 비밀값은 서버 `server/.env`에만

### 3. 운영 도구 `server/ops.py` (#6)
- status · up · down · restart · logs · push · pull · tunnel. 표준 라이브러리만 쓴다
- `oct3-` 밖의 컨테이너는 바꾸지 못하게 막았다. push는 커밋 안 된 변경과 `main`이 아닌 커밋을 막는다
- 시험 20개(ssh를 부르지 않고 명령 조립 · 보호 규칙 검사)를 먼저 쓰고 통과시켰다

### 4. compose 골격 (#7)
- 팀이 정한 네 모델을 서비스로 **정의만** 하고 profiles로 기본 꺼짐. 로컬 `docker compose config` 통과
- faster-whisper는 vLLM으로 띄울 수 없어 stt 이미지는 후보만 적었다

## 확인한 문제
- 네 모델을 원본 크기로 동시에 올리면 약 40GB로 GPU 1 여유를 넘는다 → 양자화 · 필요할 때만 켜기 · 시간 나눠 쓰기 중 선택 필요
- 스킬 PR(#1)에 `scripts/__pycache__/*.pyc`가 실수로 들어갔다 → 이번에 추적을 빼고 `.gitignore`에 추가

## 다음에 할 것
- [x] 서버 자리 만들기: `ops.py push --allow-unmerged`(병합 전 시험 배포, `08cd8db`) → `server/` · `models/` · `logs/`, `.env` 틀(권한 600)
- [x] 서버 compose 정의 확인(기본 실행 대상 0개), GPU 접근 확인: `--rm --gpus device=1` 컨테이너에서 GPU 1장만 보임
- [ ] 브랜치 push · PR (인프라 1차를 마친 뒤)
- [ ] «모델 서빙 연결» 마일스톤: GPU 운영 방식 결정 → 모델 내려받기 → 서비스별 실행 인자 확정 → 로컬 앱 연결(#8)
