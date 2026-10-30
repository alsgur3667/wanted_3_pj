# AI 동작 흐름

매니저(AI)가 말을 받아 어떤 순서로 무엇을 하는지 보여 주는 자료를 모은 폴더다. 팀원 공유와 발표 설명에 쓴다. 페이지마다 그 페이지를 다시 만드는 도구를 `build/` 에 함께 둔다. 코드나 지시문이 바뀌면 손으로 고치지 않고 도구로 다시 만든다.

## 무엇을 보면 되나

| 순서 | 자료 | 보여 주는 것 |
|---|---|---|
| 1 | [service-explained/ai-service-explained.html](service-explained/ai-service-explained.html) | 서비스 전체 흐름 — 상황별로 사람 · 코드 · AI 모델이 어떤 순서로 움직이는지, 코드 근거 |
| 2 | [prompts/manager-prompts.html](prompts/manager-prompts.html) | 질문 하나를 처리할 때 각 단계의 모델(LLM · STT · OCR)이 실제로 받은 지시문과 돌려준 답(녹화) |
| 3 | [portfolio/portfolio.html](portfolio/portfolio.html) | 왜 이렇게 만들었나 — 모델마다 후보 · 고른 이유 · 실제 결과, 지시문을 재고 고친 과정, 데이터, 직군별로 얻는 것. 오른쪽 위 «보기»에서 비교표 · 문서 3단 · 흐름 지도 · 잡지형 중 하나를 고른다 |

1번은 «어떤 길로 가나», 2번은 «그 길의 각 단계에서 모델에게 무엇을 주고 무엇을 받았나», 3번은 «왜 그렇게 골랐고 어떻게 확인했나»를 본다. 둘 다 브라우저로 여는 파일 하나다. 두 페이지는 서로 이어져 있다. 1번의 상황 제목 아래 «실제로 돌린 녹화 보기»를 누르면 2번의 같은 질문이 열리고, 2번 질문 머리의 «전체 흐름에서 이 상황 보기»를 누르면 1번으로 돌아간다.

아래 세 가지는 두 페이지를 보기 전에 알아 두면 좋은 것이다(코드 기준: main `cb35b50`, 2026-10-30).

### 누가 어디서 도나

```mermaid
flowchart LR
    U["팀원<br/>(개발자 · 비개발자)"] -->|"채팅 · 캡처 · 녹음"| A["앱<br/>(Flutter, 내 PC)"]
    A <-->|"말 · 진행 · 승인"| H["호스트<br/>(매니저 · 대화 기록)<br/>내 PC 또는 팀 서버"]
    A -->|"캡처"| O["OCR · PaddleOCR<br/>(내 PC 호스트)"]
    H -->|"분류 · 노드 답"| M["LLM · Qwen3-VL-8B AWQ 4비트<br/>(팀 서버 vLLM)<br/>최종 시연은 상용 API gpt-5.6-luna"]
    H -.->|"상용 API 호출 기록<br/>(CALL_LOG_URL)"| W["게이트웨이 호출 기록<br/>(팀 서버)"]
    H -->|"녹음"| D["화자 구분 · sherpa-onnx<br/>(호스트, CPU)"]
    H -->|"녹음 조각"| S["STT · Whisper turbo<br/>(팀 서버 vLLM)"]
    H -->|"찾기 · 만들기 · 댓글"| T["작업 도구<br/>사람마다 고른 GitHub · Jira · Notion · Slack"]
```

- 모델은 판단과 문장만 만든다. 도구 실행 · 승인 · 순서는 호스트 코드가 정한다
- 캡처는 이미지가 아니라 OCR 로 읽은 글자로 LLM 에 간다. 녹음은 받아쓴 뒤 지운다
- 관련 항목 찾기는 낱말 겹침이 기본이다. 서버 임베딩(KURE-v1)은 `EMBED_BASE_URL` 을 설정할 때만 뜻이 가까운 항목을 먼저 넣는다(기본 꺼짐). 원본 VL 서비스는 설정에만 있고 흐름은 부르지 않는다
- 최종 시연은 대화 LLM 자리에 상용 API(`gpt-5.6-luna`)를 넣는다. 이때 호출은 게이트웨이를 거치지 않으므로, `CALL_LOG_URL` 을 넣으면 호스트가 호출 기록을 게이트웨이로 보낸다(설정: [docs/demo/README.md](../demo/README.md))

### LLM 이 받는 지시문 네 겹

노드에서 LLM 을 부를 때 시스템 지시문은 아래 순서로 쌓인다. 의도 분류 · 빠진 정보 확인은 이 네 겹을 쓰지 않고 짧은 전용 지시문으로 JSON 하나만 받는다. 지시문 글과 코드 규칙 값은 모두 `host/prompts/` 한 곳에 있다(목록: [host/prompts/README.md](../../host/prompts/README.md)).

| 순서 | 무엇 | 어디서 | 팀이 바꾸나 |
|---|---|---|---|
| 1 | 직군 말투 | `host/prompts/presets/dev.yaml` · `non_dev.yaml`(계정 직군으로 고름) | 바꾼다(말투 · 바꿔 쓸 용어) |
| 2 | 팀 맥락 | 문장 틀 `host/prompts/team_context/sentences.yaml`, 채우는 코드 `host/agent_host/project.py` — 구성원, 말하는 사람, 지금 있는 곳, 사람마다 작업 도구(대상이 없으면 «연결 대상 없음»), 팀 지침, 팀 이슈 형식의 칸 이름. 통역 · 진행 답변 노드에는 구성원 · 사람마다 작업 도구 두 줄을 빼고 넘긴다(조회 결과에 없는 담당 이름을 짐작하지 않게) | 바꾼다(앱 «팀 지침» · `.agency/team.yaml` · 이슈 형식) |
| 3 | 노드 지시문 | `host/prompts/nodes/<노드>/prompt.md`(판 번호가 붙음, 예: request@5). 같은 폴더 `rules.yaml` 에 그 노드의 코드 규칙 값 | 고정(측정으로 확인한 것) |
| 4 | 공통 규칙 | `host/prompts/common.md` — 조회하지 않은 사실은 쓰지 않는다, 모르면 «확인 필요», 도구 결과에 나온 것만 «했다» | 고정 |

### 한 턴에 LLM 을 몇 번 부르나

도구를 부를 때마다 결과를 들고 LLM 을 한 번 더 부른다. 느린 모델에서는 이 수가 그대로 기다리는 시간이 된다. 한 턴에 도구는 8번까지다. STT · OCR · 화자 구분은 LLM 이 아니라서 세지 않는다.

| 경우 | 분류 | 빠진 정보 | 노드 | 합 |
|---|---|---|---|---|
| 요청, 정보가 빠짐 | 1 | 1 | 0(코드가 정한 질문을 보내고 끝) | 2 |
| 요청, 정보가 충분함(이슈 만들기 → 답. 비슷한 이슈는 코드가 찾아 넣음) | 1 | 1 | 2 | 4 |
| 요청, 되물은 질문에 답한 뒤 | 1 | 0 | 2 | 3 |
| 진행 답변(조회 → 답) | 1 | 0 | 2 | 3 |
| 진행 보고(보내기 → 답). 보낼 글에 개발 용어가 남아 돌려받으면 +1 | 1 | 0 | 2 | 3 |
| 회의 정리 · 녹음(분류 없음, 회의록 칸 채우기 → 답) | 0 | 0 | 2 | 2 |
| 일반 대화 · 범위 안내 · 되묻기 | 1 | 0 | 1 | 2 |

## 폴더

```
docs/flow/
├─ README.md               이 안내
├─ DESIGN.md               세 페이지가 함께 쓰는 글꼴 · 색 · 부품 규칙(10/28)
├─ shared/tokens.css       세 페이지 공통 글꼴 · 색. 생성 도구가 읽어 페이지 안에 넣는다
├─ prompts/                지시문 · 실제 답 페이지
│  ├─ manager-prompts.html
│  ├─ models.yaml · notes.yaml   «활용하는 모델» · «눈에 띈 것» 탭 내용(팀이 고친다)
│  ├─ recordings/          녹화 원본(실행마다 새 파일)
│  └─ build/               build_prompt_viewer.py · template.html
├─ service-explained/      서비스 전체 흐름 페이지
│  └─ build/               만드는 도구
└─ portfolio/              왜 이렇게 만들었나 페이지
   ├─ portfolio.html
   ├─ content.yaml         내용 원본(팀이 고친다)
   └─ build/               build_portfolio.py · template.html
```

## 다시 만들기

| 페이지 | 언제 | 어떻게 |
|---|---|---|
| prompts | 지시문(`host/prompts/`) · 도구 설명 · 흐름 코드를 바꾼 뒤 | 지시문만 바뀌었으면 `python docs/flow/prompts/build/build_prompt_viewer.py --build-only`(유료 API 없이 최근 녹화로, «지시문 원문» 탭은 지금 코드에서 읽는다). 답까지 새로 보려면 `--build-only` 없이 — 유료 API 로 질문 12개를 녹화한다. 자세한 것은 [prompts/README.md](prompts/README.md), 스킬 `prompt-viewer` |
| service-explained | 흐름 코드를 바꾼 뒤 | [service-explained/README.md](service-explained/README.md) |
| portfolio | 모델을 바꾸거나 새로 쟀을 때, 결정이 바뀌었을 때 | `content.yaml` 을 고치고 `python docs/flow/portfolio/build/build_portfolio.py`. 모델 · 서버 없이 돈다. 저장소 경로 링크가 가리키는 파일이 없으면 멈춘다 |

세 페이지 모두 올려둔 HTML 이 지금 코드 · 내용으로 다시 만든 것과 같은지 시험이 본다(prompts · portfolio 는 `scripts/tests`, service-explained 는 생성기의 코드 근거 대조표 검사). 지시문 · 흐름 코드 · `content.yaml` 을 고친 PR 에는 다시 만든 페이지를 함께 넣는다.
