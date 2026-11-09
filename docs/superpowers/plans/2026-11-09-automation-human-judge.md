# 사람 판단 화면 · 쉬운 전환 카드 · 이슈 없는 단계 표시 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 포기한 작업을 사람이 증거(원본 ↔ 촬영 그림 · 이유 · 바뀐 파일)를 보고 합치기 · 버리기로 정하게 하고, 전환 카드를 쉬운 말로 쓰고, 이슈 없는 단계도 «지금» 탭에 보인다.

**Architecture:** 실행기(direction_loop · __main__)가 방향 기록에 «지금 단계»를 남기고 총괄 · 실행기가 쉬운 꼴의 카드를 쓴다. 호스트(automation_view · automation_actions · automation_api)가 판단 자료와 결정 동작을 내주고, 앱(direction_bar · review_view · 새 judge_view)이 보인다.

**Tech Stack:** Python 3.13 · FastAPI · pytest(host), Flutter · flutter_test(app), gh CLI

**Spec:** `docs/superpowers/specs/2026-11-09-automation-human-judge-design.md`

## Global Constraints

- 화면 글은 한국어다. 영어 단계 이름(give_up · alternative 등)이 화면에 나오면 실패다.
- 카드 · 판단 화면 문장은 결론 첫 줄, 목록 5개까지, 이슈는 «#번호 짧은 이름».
- 그림 API 는 `SHOT_NAME` 이름 규칙과 «폴더 바로 안» 검사를 지킨다(`automation_view.shot_file` 과 같은 방식).
- 비공개 단계(acceptance · arbitrate)의 시험 코드를 판단 화면에 보이지 않는다. 판정 이유 글만.
- 합치기 · 버리기는 실행(방향이면 방향 전체)이 끝난 뒤에만. 앱은 확인 대화상자를 거친다.
- 합치기는 PR 을 여는 데까지. 실행의 main PR 이 열려 있으면 그 통합 브랜치로, 아니면 main 으로.
- 원래 기록을 고치지 않고 덧붙인다(결정은 `작업 폴더/judge.jsonl`).
- 커밋은 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` 로 끝낸다. push 하지 않는다.

## Review Focus

1. 화면 기준이 없는 이슈(촬영 그림 없음)의 판단 화면 — 그림 칸 없이 이유 · 파일만 보이고 오류가 없어야 한다. → Task 5 시험.
2. 방향이 아직 도는 중(running · waiting)일 때 결정 요청 — 409 와 «방향이 끝난 뒤에 합칠 수 있어요». → Task 5 · 6 시험.
3. 이미 버린 브랜치를 다시 버리기 · 이미 연 PR 을 다시 열기 — 500 이 아니라 지난 결정을 돌려준다. → Task 6 시험.
4. 참고 그림 이름에 경로 글자(`../x.png`) — 404. → Task 5 시험.
5. gh 실패(로그인 안 됨) — 502 와 사람이 읽을 이유, 결정은 기록하지 않는다. → Task 6 시험.

---

### Task 1: 실행기가 «지금 단계»를 방향 기록에 남긴다

**Files:**

- Modify: `host/agent_host/jobs/direction.py` (`set_phase` 추가, `wait_for` · `set_status` 에서 지우기)
- Modify: `host/agent_host/jobs/direction_loop.py` (`_plan_first` · `_after` · `_run` · `_finish`)
- Modify: `host/agent_host/jobs/__main__.py` (`run_chunk` 의 `finish_integration` 앞)
- Modify: `host/agent_host/automation_directions.py` (`detail` 의 `keep` 에 `"phase"`)
- Test: `host/tests/test_jobs_direction_loop.py`, `host/tests/test_automation_directions.py`

**Interfaces:**

- Produces: `Direction.set_phase(kind: str | None) -> None` — `data["phase"] = {"kind": kind, "at": "YYYY-MM-DDTHH:MM:SS"}` 또는 `None` 으로 저장. kind 는 `"planning" | "issues" | "checking" | "reporting"`. 방향 API 응답에 `phase` 키.

- [ ] **Step 1: 실패 시험 쓰기** — `test_총괄이_계획하는_동안_지금_단계는_계획이다`: 가짜 총괄의 `next_chunk` 가 불릴 때 `d.data["phase"]["kind"] == "planning"` 을 기록해 두고 단언. `test_덩어리를_돌릴_때는_이슈_단계다`: 가짜 `run_chunk` 안에서 `"issues"`. `test_기다리거나_끝나면_지금_단계를_지운다`: `wait_for("switch", …)` · `set_status("done")` 뒤 `d.data["phase"] is None`. `test_마무리_보고를_쓰는_동안은_보고_단계다`: 가짜 `chief.report` 안에서 `"reporting"`. API: `test_방향_상세에_지금_단계가_있다` — `GET /automation/directions/{id}` 응답 `phase` 가 기록 값과 같다.
- [ ] **Step 2: 실행해 실패 확인** — `PYTHONUTF8=1 .venv/Scripts/python -m pytest tests/test_jobs_direction_loop.py tests/test_automation_directions.py -k "지금_단계 or 보고_단계 or 이슈_단계" -q` → `AttributeError: set_phase` / `KeyError: phase`
- [ ] **Step 3: 구현** — `set_phase` 는 `_lock` 안에서 저장. `_plan_first`·`_after`(총괄 `next_chunk`·`switch_card` 앞)에서 `"planning"`, `_run` 의 `deps.run_chunk` 앞에서 `"issues"`, `_finish` 의 `chief.report` 앞에서 `"reporting"`. `__main__.run_chunk` 은 `finish_integration` 바로 앞에서 `d.set_phase("checking")`. `wait_for` 와 `set_status` 는 phase 를 `None` 으로.
- [ ] **Step 4: 실행해 통과 확인** — 같은 명령 → PASS. 이어서 `tests/test_jobs_direction*.py tests/test_automation_directions.py` 전체 PASS.
- [ ] **Step 5: 커밋** — `feat(automation): 방향 기록에 실행기의 지금 단계를 남긴다`

### Task 2: «지금» 탭 방향 줄에 이슈 없는 단계를 보인다

**Files:**

- Modify: `app/lib/ui/automation/direction_bar.dart`
- Test: `app/test/automation_direction_test.dart`

**Interfaces:**

- Consumes: 방향 상세의 `phase: {"kind", "at"} | null` (Task 1)

- [ ] **Step 1: 실패 시험 쓰기** — `testWidgets('계획 중에는 총괄이 계획하는 중을 시각과 보인다')`: 방향 `status: running`, `phase: {kind: planning, at: 2026-11-09T13:18:29}` → `find.text('총괄이 다음 묶음을 계획하는 중 · 13:18부터')` 하나. 같은 꼴로 `checking` → `'묶음 끝 점검 중(통합 리뷰 · 화면 대조) · …부터'`, `reporting` → `'방향 마무리 보고를 쓰는 중 · …부터'`. `issues` 나 `null` 이면 이 줄(`Key('direction-phase')`)이 없다.
- [ ] **Step 2: 실행해 실패 확인** — `flutter test test/automation_direction_test.dart --plain-name "계획 중에는"` → 찾지 못함
- [ ] **Step 3: 구현** — `DirectionBar` 에 `Key('direction-phase')` 한 줄. 시각은 `HH:MM`(지역 시각).
- [ ] **Step 4: 실행해 통과 확인** — `flutter test test/automation_direction_test.dart` 전체 PASS
- [ ] **Step 5: 커밋** — `feat(app): 이슈 없는 단계도 지금 탭에 보인다`

### Task 3: 카드를 쉬운 꼴로 쓴다(총괄 · 실행기)

**Files:**

- Modify: `host/agent_host/jobs/chief.py` (`switch_card`, `next_chunk` 의 switch JSON 예시 · 규칙)
- Modify: `host/agent_host/jobs/direction_loop.py` (상한 · 덩어리 수 초과 · 두 덩어리 연속 빈 카드)
- Test: `host/tests/test_jobs_chief.py`, `host/tests/test_jobs_direction_loop.py`

**Interfaces:**

- Produces: 카드 dict 에 `ask: str`(정해 달라는 것 한 문장), `issues: list[{"number": int, "name": str}]` 추가. 기존 `reason · evidence · proposal` 유지. `CARD_RULES: str`(chief.py 상수).

- [ ] **Step 1: 실패 시험 쓰기**
    - `test_전환_카드는_정할_것_한_문장과_이슈_이름을_돌려준다`: 총괄 답 JSON `{"ask": "남은 이슈 2개가 또 실패했습니다. 계속 고칠지 넘어갈지 정해 주세요", "reason": "…", "evidence": "…", "proposal": "…", "issues": [{"number": 123, "name": "이름표 배치"}]}` → 카드에 그대로. `ask` 가 비면 `"다시 쓴 이슈도 실패했습니다. 계속할지 정해 주세요"`.
    - `test_카드_프롬프트에_쉬운_말_규칙이_있다`: `switch_card` · `next_chunk` 프롬프트에 `CARD_RULES` 가 들어 있고, `"«#번호 짧은 이름»"`, `"제안대로 계속"`, `"같은 일 다시"`, `"여기서 끝내기"` 를 포함.
    - `test_덩어리_상한_카드는_쉬운_말이다`: 상한 카드 `ask == "묶음을 12개까지만 쓰기로 해서 더 계획할 수 없습니다. 여기서 끝낼지 정해 주세요"`.
- [ ] **Step 2: 실행해 실패 확인** — `pytest tests/test_jobs_chief.py tests/test_jobs_direction_loop.py -k "카드" -q` → KeyError `ask`
- [ ] **Step 3: 구현** — `CARD_RULES`: 첫 줄 `ask` 는 정해 달라는 것 한 문장, `reason` 은 무슨 일이 있었나 3줄 안, `proposal` 은 단추마다 «제안대로 계속: …», «같은 일 다시: …», «여기서 끝내기: …» 한 줄씩, 이슈는 «#번호 짧은 이름», 목록 5개까지, 영어 단계 이름 금지. 실행기 카드 세 곳에 `ask` · 쉬운 `reason` · `proposal` 을 직접 쓴다.
- [ ] **Step 4: 실행해 통과 확인** — 같은 파일 전체 PASS
- [ ] **Step 5: 커밋** — `feat(automation): 전환 카드를 정할 것 · 무슨 일 · 고르면 어떻게 되나 꼴로 쓴다`

### Task 4: 앱 전환 카드를 쉬운 꼴로 보인다

**Files:**

- Modify: `app/lib/ui/automation/direction_bar.dart` (`SwitchCard`)
- Test: `app/test/automation_direction_test.dart`

**Interfaces:**

- Consumes: 카드 `ask · reason · evidence · proposal · issues` (Task 3). Produces: `SwitchCard({ctrl, wait, onJudge})` — `onJudge(int number)` 는 Task 7 이 판단 화면으로 잇는다.

- [ ] **Step 1: 실패 시험 쓰기** — `testWidgets('카드는 정할 것을 제목으로 쉬운 단추 이름을 보인다')`: 제목 `find.text(ask)`, 단추 `제안대로 계속` · `같은 일 다시` · `여기서 끝내기`(실패 카드는 `다시 계획`), 영어 `alternative` 없음. 이슈 칩 `#123 이름표 배치` 와 `Key('judge-123')` 를 누르면 `onJudge(123)`. `ask` 가 없는 옛 카드는 지금 제목 «방향을 바꿔야 할 것 같아요». 근거(`evidence`)는 «근거 보기»를 눌러야 펼친다. 단추가 보내는 선택 값은 그대로(`alternative · retry · end`).
- [ ] **Step 2: 실행해 실패 확인** — `flutter test test/automation_direction_test.dart --plain-name "카드는 정할 것을"`
- [ ] **Step 3: 구현**
- [ ] **Step 4: 실행해 통과 확인** — 파일 전체 PASS(기존 `switch card sends choice with note` 포함, 단추 글자만 새 이름으로 고친다)
- [ ] **Step 5: 커밋** — `feat(app): 전환 카드를 쉬운 말과 단추 이름으로 보인다`

### Task 5: 호스트가 판단 자료를 내준다

**Files:**

- Modify: `host/agent_host/automation_view.py` (`judge`, `job_image`)
- Modify: `host/agent_host/automation_api.py` (`GET /jobs/{job_id}/judge`, `GET /jobs/{job_id}/images/{kind}/{name}`)
- Test: `host/tests/test_automation_review.py`

**Interfaces:**

- Produces: `judge(home: Path, job_id: str) -> dict | None` →
  `{"job", "number", "title", "status", "branch", "target", "compare_url", "refs": [이름], "attempt": int | None, "shots": [이름], "before": [이름], "reasons": [{"step": 단계, "label": 한국어 단계, "attempt": int, "note": str}], "files": [경로], "decision": dict | None, "can_decide": bool, "why_not": str, "skipped_after": [int]}`.
  `job_image(home, job_id, kind: "ref" | "shot" | "before", name) -> tuple[Path, str] | None`.
  `target` = 실행의 main PR 상태가 열림이면 그 통합 브랜치, 아니면 `"main"`(상태는 `pr_seen.json` 이나 `merge.json` 으로 판단, 없으면 열림으로 본다). `compare_url = f"https://github.com/{repo}/compare/{target}...{branch}"`.
  `refs` 는 방향 이슈 본문(`direction.data["issues"]` 에서 번호로)의 `## 화면 기준` 그림. 방향이 아니면 `[]`. 그림 파일은 방향의 `refs/`.
  `reasons` 는 진행 기록에서 `ok is False` 인 줄을 단계마다 마지막 하나, 첫 줄이 같은 것은 한 번만. 비공개 단계는 `note` 만(지금 기록과 같음).
  `files` 는 `git -C <meta.repo> diff --name-only <meta.base_main>...<branch>`(실패하면 `[]`).
  `can_decide` 는 실행이 살아 있지 않고, 방향이면 방향 `status` 가 `done` · `stopped` 일 때만. 아니면 `why_not = "방향이 끝난 뒤에 합칠 수 있어요"`. 이미 결정했으면 `can_decide False`, `why_not = "이미 결정했어요"`.

- [ ] **Step 1: 실패 시험 쓰기**
    - `test_판단_자료에_원본_촬영_이유_파일이_있다`: 방향 하나(issues 에 `## 화면 기준` 그림 `orig.png`) · 작업 폴더(`shots/a3/office.png`, `shots/before-abc1234/office.png`, `look-a3.txt`, 진행 기록에 look 실패 2줄(같은 첫 줄) · qa 실패 1줄) · 방향 `status: done` → `refs == ["orig.png"]`, `attempt == 3`, `shots == ["office.png"]`, `before == ["office.png"]`, `reasons` 는 2개(화면 대조 1 · QA 1), `can_decide is True`.
    - `test_방향이_도는_중이면_결정할_수_없다`: 방향 `status: running` → `can_decide False`, `why_not == "방향이 끝난 뒤에 합칠 수 있어요"`.
    - `test_화면_기준이_없는_이슈도_판단_자료를_준다`: 촬영 폴더 없음 → `shots == []`, `refs == []`, 오류 없음.
    - `test_판단_그림은_이름_규칙과_폴더_밖을_막는다`: `GET /jobs/j/images/ref/..%2Fx.png` → 404, `images/shot/office.png` → 200 `image/png`.
- [ ] **Step 2: 실행해 실패 확인** — `pytest tests/test_automation_review.py -k "판단" -q`
- [ ] **Step 3: 구현**
- [ ] **Step 4: 실행해 통과 확인** — 파일 전체 PASS
- [ ] **Step 5: 커밋** — `feat(automation): 포기 작업의 판단 자료와 그림을 내준다`

### Task 6: 합치기(PR 열기) · 버리기 동작과 결정 기록

**Files:**

- Modify: `host/agent_host/automation_actions.py` (`GhPr.pr_create`, `GhPr.delete_branch`, `judge_decide`)
- Modify: `host/agent_host/automation_api.py` (`POST /jobs/{job_id}/judge`)
- Modify: `host/agent_host/automation_view.py` (`history` totals 에 `"human_merged"`)
- Test: `host/tests/test_automation_review.py`

**Interfaces:**

- Consumes: `judge()` 의 `branch · target · can_decide · decision` (Task 5)
- Produces: `GhPr.pr_create(slug: str, head: str, base: str, title: str, body: str) -> str`(PR 주소), `GhPr.delete_branch(slug: str, name: str) -> None`. `judge_decide(home, job_id, decision: "merge" | "discard", gh) -> dict` → `{"decision", "pr": 주소 | None, "at"}` 을 `judge.jsonl` 에 덧붙이고 돌려준다. 결정할 수 없으면 `ActionRefused(409, why_not)`, 모르는 결정 `ActionRefused(422, …)`, gh 실패 `ActionRefused(502, "GitHub 에 … 하지 못했다: …")`(기록 안 함). 이미 결정했으면 지난 결정을 그대로 돌려준다.
  PR 제목 `"[사람 판단] #{number} {title}"`, 본문 첫 줄 `"사람이 허용 범위로 판단해 합침 · 인수 시험 또는 화면 대조는 실패한 상태"`, 다음 줄에 마지막 이유 요약. 버리기는 원격 `delete_branch` 뒤 로컬 `git branch -D`(실패해도 원격을 지웠으면 성공으로 보고 `local_left: true`).
  `history().totals["human_merged"]` = 모든 작업의 `judge.jsonl` 마지막 결정이 `merge` 인 수.

- [ ] **Step 1: 실패 시험 쓰기**(FakeGh 에 `pr_create` · `delete_branch` 추가, 부른 인자를 기록)
    - `test_이대로_합치기는_통합_브랜치로_PR_을_열고_기록한다`: 실행 main PR 열림 → `pr_create(slug, head="job/j", base="auto/r2", …)`, 본문 첫 줄 위 문구, `judge.jsonl` 한 줄, 응답 `pr`.
    - `test_main_PR_이_병합됐으면_main_으로_연다`: `merge.json` 있음 → `base == "main"`.
    - `test_버리기는_원격_브랜치를_지우고_기록한다`.
    - `test_도는_중에는_결정을_거절한다`: 409, 기록 없음.
    - `test_이미_결정했으면_지난_결정을_돌려준다`: 두 번째 요청에 gh 를 부르지 않는다.
    - `test_gh_가_실패하면_502_이고_기록하지_않는다`.
    - `test_기록_탭에_사람이_합친_포기를_센다`: `history()["totals"]["human_merged"] == 1`.
- [ ] **Step 2: 실행해 실패 확인** — `pytest tests/test_automation_review.py -k "합치기 or 버리기 or 결정 or gh_가 or 사람이_합친" -q`
- [ ] **Step 3: 구현**
- [ ] **Step 4: 실행해 통과 확인** — 파일 전체 PASS
- [ ] **Step 5: 커밋** — `feat(automation): 포기 작업을 사람이 합치기(PR) · 버리기로 정한다`

### Task 7: 앱 판단 화면과 들어가는 길

**Files:**

- Create: `app/lib/ui/automation/judge_view.dart`
- Modify: `app/lib/api/host_client.dart` (`automationJudge`, `automationJudgeDecide`, `automationJobImage`), `app/lib/state/automation_controller.dart` (같은 이름 위임)
- Modify: `app/lib/ui/automation/review_view.dart` («내가 볼 것» 줄에 «판단하기»), `app/lib/ui/automation/automation_page.dart` (`_judge` 상태, `SwitchCard.onJudge` 연결), `app/lib/ui/automation/history_view.dart` («사람이 합친 포기» 숫자)
- Test: `app/test/automation_screens_test.dart`, `app/test/automation_controller_test.dart`(FakeAutomation 에 판단 응답)

**Interfaces:**

- Consumes: Task 5 · 6 의 API. Produces: `JudgeView({ctrl, jobId, onBack, backLabel})`.

- [ ] **Step 1: 실패 시험 쓰기**
    - `testWidgets('포기 줄에서 판단하기를 누르면 원본과 촬영을 나란히 보인다')`: «끝난 뒤»의 `Key('judge-24')` → `JudgeView`, `Key('judge-ref-orig.png')` · `Key('judge-shot-office.png')` 그림, 이유 «화면 대조 · 시도 3», 바뀐 파일 목록, «GitHub 에서 비교 보기», `skipped_after: [134]` 이면 «이 이슈를 기다리다 건너뛴 이슈: #134».
    - `testWidgets('이대로 합치기는 확인을 받고 보낸다')`: 단추 → 대화상자 «PR 을 열까요?» → 확인 → `POST /automation/jobs/job-24/judge {decision: merge}`, 결과 PR 주소 연결.
    - `testWidgets('결정할 수 없으면 단추 대신 이유를 보인다')`: `can_decide false` → «방향이 끝난 뒤에 합칠 수 있어요», 합치기 · 버리기 단추 없음.
    - `testWidgets('카드의 이슈 칩에서 판단 화면으로 간다')`: `SwitchCard` 의 `judge-123` → 해당 작업의 `JudgeView`(번호 → 작업은 방향 issues 와 실행 jobs 로 찾는다).
    - `testWidgets('기록 탭에 사람이 합친 포기 수가 보인다')`: totals `human_merged: 2` → «사람이 합친 포기 2».
    - 390px 폭 넘침 없음.
- [ ] **Step 2: 실행해 실패 확인** — `flutter test test/automation_screens_test.dart --plain-name "판단"`
- [ ] **Step 3: 구현** — 그림은 `automationJobImage(job, kind, name)` 바이트로 `Image.memory`. 넓으면 좌우, 좁으면 위아래.
- [ ] **Step 4: 실행해 통과 확인** — `flutter test` 전체 PASS
- [ ] **Step 5: 커밋** — `feat(app): 포기 작업 판단 화면`

### Task 8: 실제 앱으로 확인하고 기록한다

**Files:**

- Modify: `.superpowers/sdd/…/progress.md`(원장), `docs/superpowers/plans/2026-11-09-automation-human-judge.md` 체크

- [ ] **Step 1:** host 전체 시험(`pytest tests -q`)과 app 전체 시험(`flutter test`) — 새 실패 없음(알려진 환경 실패 test_diarize · test_safety 상한값만).
- [ ] **Step 2:** `C:\Users\user\work\auto-view` 를 이 커밋으로 맞추고 앱을 다시 빌드(`--dart-define=HOST_URL=http://127.0.0.1:8796 …`), 보기 호스트 8796 을 다시 띄운다.
- [ ] **Step 3:** 실제 기록으로 캡처해 직접 확인: 11-08 21:28 방향(끝남) → 덩어리 11 → #124 «판단하기» → 원본 ↔ 촬영 고양이가 나란히, 이유 · 파일 · 비교 링크. «기록» 탭 «사람이 합친 포기 0». 합치기 · 버리기는 실제로 누르지 않는다(체험 저장소에 PR 이 생김) — 대화상자가 뜨는 데까지만.
- [ ] **Step 4:** 원장에 결과 · 캡처 경로를 남기고 커밋.
