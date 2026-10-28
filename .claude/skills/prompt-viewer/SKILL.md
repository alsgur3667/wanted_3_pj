---
name: prompt-viewer
description: Use when a team member asks to refresh or rebuild the manager prompt page — «지시문 페이지 갱신», «매니저 지시문과 답 다시 만들어 줘», «프롬프트 보기 업데이트», «/prompt-viewer» — usually after changing node prompts, presets, tool descriptions, models.yaml or notes.yaml. Rebuilds docs/flow/prompts/manager-prompts.html from a new recording.
---

# prompt-viewer — 매니저 지시문과 실제 답 페이지 갱신

`docs/flow/prompts/manager-prompts.html` 은 매니저가 질문을 처리할 때 어떤 역할의 모델(OCR · STT · LLM)이 무엇을 받고 돌려주는지를 단계 카드로 보여 준다. 실제로 돌려 녹화한 것으로 만든다. 손으로 고치지 않는다. 자세한 설명은 [docs/flow/prompts/README.md](../../../docs/flow/prompts/README.md).

## 먼저 정할 것 — 무엇이 바뀌었나

| 바뀐 것 | 할 일 | 유료 API |
|---|---|---|
| 지시문(`host/agent_host/flow.py` · `host/presets/`) · 도구 설명 · 흐름 코드 | 전부 다시 녹화 | 부른다(5분 안팎) |
| 특정 노드만 | 그 질문만 다시 녹화(`--only`) | 조금 |
| `docs/flow/prompts/models.yaml` · `notes.yaml` 만 | 녹화 없이 페이지만 | 안 부른다 |

무엇이 바뀌었는지 모르면 `git log -- host/agent_host/flow.py host/presets host/agents` 와 최근 녹화(`docs/flow/prompts/recordings/` 맨 마지막 파일의 meta.commit)를 비교해 정한다. 유료 API 를 부르기 전에 사용자에게 한 번 알린다.

## 진행 순서

1. 키를 확인한다. `SCENARIO_API_KEY` · `SCENARIO_MODEL` · `SCENARIO_REASONING_EFFORT` 환경 변수를 쓴다(값을 출력하지 않는다).
2. 실행한다.
   ```bash
   python docs/flow/prompts/build/build_prompt_viewer.py                            # 전부
   python docs/flow/prompts/build/build_prompt_viewer.py --only P-report-2:report   # 일부(«ID:직군», 쉼표로 여럿)
   python docs/flow/prompts/build/build_prompt_viewer.py --build-only               # 페이지만
   ```
   질문 목록은 `docs/flow/prompts/build/build_prompt_viewer.py` 의 `QUESTIONS` 다. 질문을 더하려면 `docs/tests/role-pairs/pairs.yaml` 이나 `docs/tests/scenarios/` 에 있는 ID 를 넣는다.
3. 확인한다.
   - 녹화가 새 파일로 생겼는가(`docs/flow/prompts/recordings/<날짜-시각>-<label>.json`). 이전 녹화는 지우지 않는다
   - 출력에 «LLM 0번»인 질문이 있으면 그 질문은 오류다(모델 연결 · 시간 초과). 그 질문만 `--only` 로 다시 녹화한다
   - 페이지를 브라우저로 열어 바뀐 노드의 카드를 눌러 본다
   - 녹화 · 페이지에 키가 없는지: `grep -c "sk-" docs/flow/prompts/recordings/*.json docs/flow/prompts/manager-prompts.html` 가 모두 0
4. `docs/flow/prompts/README.md` «녹화 목록» 표에 한 줄 더한다: 녹화 파일 · LLM 자리(시연 GPT / 팀 서버) · 코드(meta.commit) · 무엇을 바꾼 뒤인지.
5. 녹화를 보고 새로 눈에 띈 것이 있으면 사용자에게 보고한다. `notes.yaml` 에 적는 것은 사용자가 정한 뒤에 한다(결정 칸은 사람이 정한다).
6. 커밋 · push 는 사용자가 요청할 때만 한다(AGENTS.md 협업 규칙). 녹화 · 페이지 · README 를 함께 커밋한다.

## 지킬 것

- 페이지(`manager-prompts.html`)를 손으로 고치지 않는다. 틀은 `docs/flow/prompts/build/template.html`, 내용은 녹화 · `models.yaml` · `notes.yaml` 에서 온다.
- 카드에는 모델 이름이 아니라 역할(LLM — 의도 분류, STT, OCR …)을 적는다. 모델 이름은 «활용하는 모델» 탭(`models.yaml`)에만 둔다.
- 녹화 조건(LLM 자리를 시연용 GPT 로 채웠는지, OCR · STT 를 미리 정한 값으로 넣었는지)을 숨기지 않는다. 페이지가 meta 로 자동 표시한다.
- 문장은 [plain-docs](../plain-docs/SKILL.md)를 따른다.
