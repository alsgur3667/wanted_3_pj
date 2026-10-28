# 매니저 지시문과 실제 답

매니저(AI)가 질문 하나를 처리할 때 **어떤 역할의 모델(OCR · STT · LLM)이 언제, 무엇을 받아, 무엇을 돌려주는지**를 단계 카드로 보는 페이지다. 발표 · 설명 때 «AI 가 어떻게 동작하는지»를 보여 주는 자료로 쓴다.

코드를 옮겨 적은 것이 아니라, 실제로 돌리면서 LLM 이 받은 지시문 · 도구 설명과 돌려준 답을 녹화해 만든다.

## 파일

| 파일 | 내용 | 누가 고치나 |
|---|---|---|
| [manager-prompts.html](manager-prompts.html) | 페이지. 브라우저로 연다(파일 하나) | 만들기 명령이 덮어쓴다 |
| [recordings/](recordings/) | 녹화 원본(json). 실행마다 새 파일 | 만들기 명령이 쌓는다. 지우지 않는다 |
| [models.yaml](models.yaml) | «활용하는 모델» 탭 — 역할별 모델 | 팀이 고친다 |
| [notes.yaml](notes.yaml) | «눈에 띈 것 · 다음 작업» 탭 — 녹화를 보고 적은 것과 결정 | 팀이 고친다 |

만드는 코드: [build/build_prompt_viewer.py](build/build_prompt_viewer.py)(녹화 · 페이지), 페이지 틀: [build/template.html](build/template.html). 시험은 `scripts/tests/test_build_prompt_viewer.py`.

## 페이지 탭

| 탭 | 보는 것 |
|---|---|
| 질문별 흐름 | 질문 12개. 사람(주황) · 코드(파랑) · AI 모델(보라) 단계 카드. 카드를 누르면 그 단계에서 모델이 받은 것 · 돌려준 것 |
| 활용하는 모델 | 역할별 모델: 언제 부르나, 받는 것 → 내는 것, 어디서 도나, 우리 모델, 시연 · 장애 때 대신 |
| 지시문 원문 | LLM 이 받는 네 겹 지시문(직군 말투 · 팀 맥락 · 노드 · 공통 규칙)과 의도 분류 · 빠진 정보 확인 지시문 |
| 결과물 형식 | 이슈 본문 · 진행 보고 글 · 회의록 칸을 정하는 도구 설명 |
| 눈에 띈 것 · 다음 작업 | notes.yaml |

## 다시 만들기

지시문 · 도구 · 흐름을 고친 뒤에 다시 녹화한다. 유료 API 를 부른다(질문 12개 · 5분 안팎).

```bash
# 키 · 모델: SCENARIO_API_KEY · SCENARIO_MODEL · SCENARIO_REASONING_EFFORT(run_scenarios.py 와 같다)
python docs/flow/prompts/build/build_prompt_viewer.py                     # 전부 녹화 → 페이지
python docs/flow/prompts/build/build_prompt_viewer.py --only P-report-2:report   # 일부만 다시 녹화(나머지는 최근 녹화에서)
python docs/flow/prompts/build/build_prompt_viewer.py --build-only        # 녹화 없이 페이지만(models.yaml · notes.yaml 을 고쳤을 때)
```

- 녹화 조건: 호스트를 프로세스 안에서 띄우고, 가짜 GitHub(시연 저장소 «쇼핑앱»)를 쓴다. OCR · STT 결과는 시나리오에 미리 적어 둔 값을 쓴다
- 질문 목록은 `build/build_prompt_viewer.py` 의 `QUESTIONS`(질문 본문은 `docs/tests/role-pairs/pairs.yaml` · `docs/tests/scenarios/`)
- 녹화에는 지시문 · 가짜 저장소 내용 · 답만 들어간다. 키는 남기지 않는다

## 녹화 목록

| 녹화 | LLM 자리 | 코드 | 메모 |
|---|---|---|---|
| [2026-10-27-1805-questions](recordings/2026-10-27-1805-questions.json) | 예비 모델(GPT, 시연 설정) | a4786e9 | 비개발자에게 넘기는 말 · 이슈 본문 앞부분을 넣은 뒤. 첫 녹화 |
| [2026-10-28-1033-questions](recordings/2026-10-28-1033-questions.json) | 예비 모델(GPT, 시연 설정) | db84df7 | B · C · A · D 를 넣은 뒤(진행 보고 ref · 쉬운 말 미리, 팀 맥락 짧게, 이슈 본문 형식, 재현 방법 · 앞선 말) |
