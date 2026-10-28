# AI 동작 흐름

매니저(AI)가 말을 받아 어떤 순서로 무엇을 하는지 보여 주는 자료를 모은 폴더다. 팀원 공유와 발표 설명에 쓴다. 페이지마다 그 페이지를 다시 만드는 도구를 `build/` 에 함께 둔다. 코드나 지시문이 바뀌면 손으로 고치지 않고 도구로 다시 만든다.

## 무엇을 보면 되나

| 순서 | 자료 | 보여 주는 것 |
|---|---|---|
| 1 | [service-explained/ai-service-explained.html](service-explained/ai-service-explained.html) | 서비스 전체 흐름 — 상황별로 사람 · 코드 · AI 모델이 어떤 순서로 움직이는지, 코드 근거 |
| 2 | [prompts/manager-prompts.html](prompts/manager-prompts.html) | 질문 하나를 처리할 때 각 단계의 모델(LLM · STT · OCR)이 실제로 받은 지시문과 돌려준 답(녹화) |

1번은 «어떤 길로 가나», 2번은 «그 길의 각 단계에서 모델에게 무엇을 주고 무엇을 받았나»를 본다. 둘 다 브라우저로 여는 파일 하나다.

## 폴더

```
docs/flow/
├─ README.md               이 안내
├─ prompts/                지시문 · 실제 답 페이지
│  ├─ manager-prompts.html
│  ├─ models.yaml · notes.yaml   «활용하는 모델» · «눈에 띈 것» 탭 내용(팀이 고친다)
│  ├─ recordings/          녹화 원본(실행마다 새 파일)
│  └─ build/               build_prompt_viewer.py · template.html
└─ service-explained/      서비스 전체 흐름 페이지
   └─ build/               만드는 도구
```

## 다시 만들기

| 페이지 | 언제 | 어떻게 |
|---|---|---|
| prompts | 지시문(`host/agent_host/flow.py` · `host/presets/`) · 도구 설명 · 흐름 코드를 바꾼 뒤 | `python docs/flow/prompts/build/build_prompt_viewer.py` — 유료 API 로 질문 12개를 녹화한다. 자세한 것은 [prompts/README.md](prompts/README.md), 스킬 `prompt-viewer` |
| service-explained | 흐름 코드를 바꾼 뒤 | [service-explained/README.md](service-explained/README.md) |
