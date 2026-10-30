# 시연용 가상 팀 — 쇼핑앱팀

최종 발표 시연(PRD 4절 «쇼핑앱팀 매니저의 하루», 13절 시연 순서)에 쓰는 가상 팀 자료다. 이슈 #64.

## 구성

| 자료 | 위치 | 만드는 방법 |
|---|---|---|
| GitHub 저장소(비공개) | [alsgur3667/shopping-app-demo](https://github.com/alsgur3667/shopping-app-demo) | `python scripts/seed_demo_repo.py` |
| 버그 캡처 3장 | [captures/](captures/) | `python scripts/make_demo_captures.py` |
| 앱 계정 · 프로젝트 | 데모 계정 지수 · 현우 · 서연, 프로젝트 «쇼핑앱» | 호스트가 처음 켜질 때 넣는다 |

### 저장소에 들어 있는 것

| 번호 | 내용 | 상태 | 시연에서 쓰는 곳 |
|---|---|---|---|
| #1 | 장바구니 수량을 바꾸면 합계가 바로 안 바뀜 | 닫힘(PR #9 병합) | 지난 기록 |
| #2 | 쿠폰을 쓰면 배송비까지 할인됨 | 닫힘 | 쿠폰 버그 접수 때 «비슷한 이슈» 안내(S1) |
| #3 | 상품 상세 이미지 확대 | 열림 · 금요일 배포 | 캡처 2와 같은 요청 |
| #4 | 결제 완료 화면 디자인 개선 | 열림 · 금요일 배포 | 서연(디자인)의 일 |
| #5 | 로그인 유지 | 열림 | 범위 밖 요청 |
| #6 | 주문 내역 정렬 | 열림 · 금요일 배포 | PR #10 리뷰 대기 — «어디까지 됐어?»(S3) |
| #7 | 회원가입 약관 문구 정리 | 닫힘 | 지난 기록 |
| #8 | 쿠폰 여러 장 같이 쓰기 | 열림 · 보류 | 회의 결정으로 답하기(S4) |

회의록 `docs/meetings/2026-10-20-weekly.md`에 결정(쿠폰 1장만 · 10/30 금요일 배포) · 보류 · 할 일이 있다.

### 캡처

| 파일 | 장면 | 시연 |
|---|---|---|
| `01-checkout-coupon.png` | 5,000원 쿠폰인데 10,000원이 빠짐 | 지수가 «쿠폰 쓰면 금액이 이상해요»와 함께 붙인다. #2와 비슷하다는 안내 뒤 새 이슈 초안 |
| `02-product-image.png` | 상품 사진을 눌러도 커지지 않음 | 이미 있는 #3을 먼저 보여 준다 |
| `03-orders-error.png` | 주문 내역 오류 E-503 | 새 버그 이슈 초안 |

로컬 PaddleOCR로 세 장 모두 글자를 읽는 것을 확인했다(2026-10-26). 캡처 3의 «!» 아이콘만 «2»로 읽힌다.

## 연결

1. `host/.env`의 `GITHUB_TOKEN`이 이 비공개 저장소를 읽고 쓸 수 있어야 한다. 특정 저장소만 고른 토큰이면 `shopping-app-demo`를 더한다(Issues · Pull requests 읽기 · 쓰기).
2. 앱에서 현우로 로그인 → 설정 «내 작업 도구» → 프로젝트 «쇼핑앱»의 GitHub 연결 대상에 `alsgur3667/shopping-app-demo`를 넣는다.

## 시연 모델 — 상용 LLM API

10/29 16시 강사 피드백에서 시연 결과에는 상용 LLM API 를 쓰고, 로컬 LLM(팀 서버 Qwen3-VL-8B)은 시도한 과정만 따로 소개하기로 했다([회의록](../meetings/2026-10-29/1600-피드백.md)). 같은 지시문 · 같은 채점으로 잰 결과는 아래와 같다.

| 측정 | GPT `gpt-5.6-luna`(추론 강도 none) | 팀 서버 Qwen3-VL-8B AWQ | 결과 파일 |
|---|---|---|---|
| 질문 세트(13문항 × 직군 2) | 26 / 26(1번) | 73 / 78(3번, #154 · #158 기준) | `2026-10-29-1900-roles-roles-luna-demo` |
| 시나리오 32개 | 31 / 32(1번) | 27 ~ 30 / 32 | `2026-10-29-1903-luna-demo` |
| 7분 회의 정리(06, 정답 19항목) | 틀림 3.3(3번) | 틀림 14.3(3번) | `meeting-eval-20261029-1755-…-luna-rescore` · `…-1625-…-r2-rescore` |

시나리오에서 하나 실패한 S1-4(서연의 디자인 요청)는 GPT 가 되묻지 않고 바로 승인 카드를 띄운 경우다. 시나리오는 카드가 뜨지 않기를 기대한다. 요청 정리 판 5(#154)에서 «같은 일인지는 사람이 카드에서 정한다»로 바뀐 뒤라 기대값을 고칠지는 정하지 않았다.

모델 호출 수 · 토큰(GPT, 위 1번씩):

| 측정 | 모델 호출 | 입력 토큰 | 출력 토큰 | 한 문항(시나리오)당 |
|---|---|---|---|---|
| 질문 세트 26문항 | 75 | 62,904 | 5,042 | 호출 2.9번 · 입력 약 2,400 · 출력 약 190 |
| 시나리오 32개 | 88 | 87,444 | 7,561 | 호출 2.8번 · 입력 약 2,700 · 출력 약 240 |

토큰은 `docs/tests/results/2026-10-29-*-tokens-*.json` 에 문항별로 있다. 측정 스크립트를 고치지 않고 모델 연결만 감싸 센 값이다(정식 도구는 «테스트별 토큰» 작업에서 만든다). GPT 로 바로 가면 팀 서버 게이트웨이를 거치지 않는다. 이 측정 때는 게이트웨이 기록 · 대시보드에 호출이 남지 않았다. 지금은 `CALL_LOG_URL` 을 넣으면 남는다(아래 «호출 기록을 서버에 남기기»). 앱의 «처리 기록 보기»(#159)는 답마다 호출 수 · 토큰을 보여 준다. 비용은 모델 단가를 확인한 뒤 적는다.

### 바꾸는 법

1. `host/.env` 를 연다. 이 파일은 git 이 무시한다(`host/.gitignore`).
2. 세 값을 바꾸고 한 값을 더한다.
   ```
   OPENAI_API_KEY=<OpenAI 키>
   OPENAI_MODEL=gpt-5.6-luna
   OPENAI_BASE_URL=
   OPENAI_REASONING_EFFORT=none
   ```
   `OPENAI_BASE_URL` 을 비우면 OpenAI 로 간다.
3. `run_host.bat` 으로 호스트를 다시 켠다.
4. 앱 홈 오른쪽 모델 상태가 «gpt-5.6-luna · api.openai.com · 응답함»이면 바뀐 것이다(10/29 내 PC 에서 확인).

회의 녹음 받아쓰기(STT)와 비슷한 이슈 찾기(임베딩)는 그대로 팀 서버를 쓴다. 회의 녹음을 시연하려면 서버 STT 를 켜고(`python server/ops.py up stt`, #97 에 시작 · 종료 기록) `STT_BASE_URL` 터널을 연다.

### 호출 기록을 서버에 남기기

GPT 호출도 팀 서버 게이트웨이 기록(`calls` 표 · 대시보드)에 남기려면 `host/.env` 에 한 줄을 더한다.

```
CALL_LOG_URL=http://127.0.0.1:8210
```

1. 서버 게이트웨이를 켠다(`python server/ops.py up gateway`, #97 에 시작 · 종료 기록). 게이트웨이는 GPU 를 쓰지 않는다.
2. 게이트웨이 터널을 연다(`python server/ops.py tunnel gateway`).
3. 호스트를 다시 켠다.

호스트는 호출마다 기록 한 줄을 호스트 DB 옆 `call-outbox.jsonl` 에 먼저 쓰고 게이트웨이로 보낸다. 게이트웨이가 꺼져 있거나 터널이 없으면 이 파일에 모아 두었다가 다음 호출 때 · 호스트를 켤 때 · 5분마다 다시 보낸다. 30일이 지난 기록은 버린다. 서버는 이미 받은 기록(`uid`)을 다시 넣지 않는다. `CALL_LOG_URL` 을 비우면 보내지 않는다. 서버 모델로 되돌려 게이트웨이를 거칠 때는 게이트웨이가 직접 기록하므로 이 값은 쓰이지 않는다. 설계는 `docs/superpowers/specs/2026-10-29-direct-call-log-design.md`.

### 서버 모델로 되돌리는 법

`OPENAI_API_KEY=EMPTY` · `OPENAI_MODEL=cyankiwi/Qwen3-VL-8B-Instruct-AWQ-4bit` · `OPENAI_BASE_URL=http://127.0.0.1:8210/v1`(게이트웨이 터널)로 되돌리고 `OPENAI_REASONING_EFFORT` 줄을 지운 뒤 호스트를 다시 켠다.

### 키 다루기

- 키는 `host/.env` 에만 둔다. 문서 · 이슈 · PR · 채팅에 붙여 넣지 않는다.
- 측정 스크립트(`eval_roles.py` · `run_scenarios.py` · `eval_meeting.py`)는 `SCENARIO_API_KEY` · `SCENARIO_MODEL` · `SCENARIO_REASONING_EFFORT` · `SCENARIO_BASE_URL` 환경 변수를 읽는다. `local/eval.env` 에 두고 터미널에서 불러 쓴다. 이 파일은 팀 `.gitignore` 에 있다. Git Bash 에서는 `set -a; . <(tr -d '\r' < local/eval.env); set +a` 로 불러온다.

## 다시 만들기

스크립트는 같은 제목의 파일 · 이슈 · PR이 있으면 건너뛴다. 시연 중 매니저가 만든 이슈를 지우고 처음 상태로 돌리려면 저장소를 지우고 빈 저장소를 다시 만든 뒤 스크립트를 돌린다.

```bash
gh repo create alsgur3667/shopping-app-demo --private
python scripts/seed_demo_repo.py --dry-run
python scripts/seed_demo_repo.py
```

회의 녹음은 시연용 대본 [06-release-check](../tests/stt/meetings/06-release-check.md)을 클로바 더빙으로 만든 파일을 쓴다(저장소 밖 `local/stt/`).

뺀 것: 서연(Slack) 연결(Slack 토큰이 필요하다).
