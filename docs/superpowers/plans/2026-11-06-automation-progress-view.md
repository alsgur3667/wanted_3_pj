# 자동화 작업 진행 화면 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 명령으로 돌린 자동화 작업을 앱에서 지켜본다. 지금 어느 이슈가 어느 단계에서 무엇을 하는지 움직임으로 보이고, 이슈를 열면 프롬프트 · 도구 · 문제 · 원문 · 성능을 읽을 수 있다.

**Architecture:** 호스트는 `jobs` 기록 폴더를 읽기만 해 API 로 내준다. 앱의 컨트롤러는 API 를 주기적으로 읽고, 화면은 컨트롤러만 보고 그린다. 실행 상태는 고치지 않는다.

**Tech Stack:** FastAPI, Flutter Windows, pytest, flutter_test

**Spec:** `docs/superpowers/specs/2026-11-06-automation-ui-design.md` 의 «구현 순서» 2단계. 화면 시안은 사용자 목업(Main · Board · Detail · Logs · Home)이다.

## 범위

넣는다: 파일 하나로 켜기, 읽기 API, 지금 탭(A 목록 · B 칸반 · A+B), 이슈 자세히, 사이드바 · 홈 카드, 화면과 명령의 이름을 «자동화 작업»으로 바꾸기.

뺀다: 시작 · 중단 · 재시도 · 병합(4 · 5단계), 통합 브랜치 진행 줄과 총괄 줄(3 · 4단계), 기록 탭과 에이전트별 지표(6단계, 목업을 먼저 고친다). 목업에서 이 단추와 줄은 그리지 않는다. 눌러도 안 되는 단추를 두지 않기 위해서다.

## Global Constraints

- 호스트와 앱은 기록을 읽기만 한다. `run.json` · 라벨 · 체크포인트를 고치지 않는다. 죽은 실행은 읽을 때 «죽음»으로 계산하고 파일은 그대로 둔다.
- API 는 로컬 호스트에서만 켠다. `require_token` 이 켜진 서버 호스트에는 경로를 만들지 않는다. 앱에서는 서버 호스트일 때 메뉴를 숨긴다.
- 실행 · 작업 번호는 `^[A-Za-z0-9_-]+$` 만 받는다. `.job-private` · `.job-key` · `checkpoints.db` 는 어떤 경로로도 읽지 않는다.
- 갱신 주기: 도는 실행이 있으면 2초, 없으면 30초. 페이지를 보고 있지 않아도 사이드바 숫자는 30초마다 읽는다.
- 도구 기록은 `after` 이후 줄만 받는다. 파일을 통째로 다시 보내지 않는다.
- 색 · 글꼴은 `theme.dart` 를 쓰고 라이트 · 다크를 모두 확인한다. 지적 · 판정 글은 줄이지 않고 그대로 보여 준다.
- 화면 글자는 «밤샘»을 쓰지 않고 «자동화 작업»을 쓴다. 코드의 `jobs` 패키지 이름과 `night` 명령은 호환을 위해 유지하고 `auto` 를 더한다.

## Review Focus

1. **끝나기 전 비공개 단계:** 인수 시험 · 판정 호출을 여는 경우. 프롬프트와 원문 대신 «끝난 뒤 공개»가 나온다(Task 1).
2. **죽은 실행:** 프로세스가 사라졌는데 `running` 으로 남은 실행. 움직이는 표시 없이 «멈춤»으로 보인다(Task 1, 3).
3. **호스트가 꺼짐:** 읽기가 실패하면 앞의 값을 지우지 않고 «연결 끊김»을 보이며, 다시 켜지면 이어서 읽는다(Task 3).
4. **큰 기록:** 도구 1만 줄, 원문 수십 MB. 화면이 멈추지 않는다(Task 1 은 최대 크기, Task 5 는 지연 목록).
5. **쓰는 중인 파일:** 마지막 줄이 반쯤 쓰인 경우와 깨진 줄. 건너뛰고 다음 읽기에서 온전한 줄을 받는다(Task 1).

---

### Task 1: 기록 읽기

**Files:** Create `host/agent_host/jobs/reading.py`, Test `host/tests/test_jobs_reading.py`. Modify `host/agent_host/jobs/records.py`(`jobs_home` 을 `__main__.py` 에서 옮기고 다시 내보낸다. API 가 langgraph 를 불러오지 않게 하려는 것이다).

**Interfaces:** `summary(home) -> dict` · `list_runs(home, limit=20) -> list[dict]` · `run_detail(home, run_id) -> dict | None` · `job_detail(home, job_id) -> dict | None` · `tools_after(home, job_id, after: int, limit=500) -> dict` · `problems(home, job_id) -> list[dict]` · `call_text(home, job_id, call: int, kind: "prompt"|"transcript", limit=2_000_000) -> dict`.

- [ ] **Step 1: 실패하는 시험을 쓴다.** 손으로 만든 기록 폴더로 값을 본다.
  - `test_도는_실행과_끝난_실행을_센다`: `summary` 가 `{"running": 1, "waiting": 2, "latest": ...}` 를 돌려준다. `waiting` 은 끝난 실행의 완료 · 포기 작업 중 아직 결정(`decision` 줄)이 없는 수다.
  - `test_죽은_실행은_파일을_고치지_않고_멈춤으로_계산한다`: `alive=False`, `run.json` 내용 그대로.
  - `test_번호에_경로_글자가_있으면_없는_것으로_본다`: `../x`, `.job-private`, `a/b` 는 `None`.
  - `test_지금_단계를_구간_기록에서_읽는다`: 마지막 `call` 구간이 열려 있으면 `current = {"step": "implement", "started_at": ...}`, 닫혔으면 다음 단계로 넘어가는 중이다.
  - `test_지금_도구를_마지막_시작_줄에서_읽는다`: `now = "web/space.js 고치는 중"`. `Edit` · `Write` 는 «고치는 중», `Read` · `Grep` · `Glob` 은 «읽는 중», `Bash` 는 «명령 실행 중»이다. 그 밖의 도구는 도구 이름을 쓴다.
  - `test_비공개_단계는_세부를_감춘다`: `step` 이 `acceptance` · `arbitrate` 이면 `now = "시험 작성 중(세부는 끝난 뒤 공개)"`, `call_text` 는 `{"hidden": true}`.
  - `test_도구_기록은_after_뒤만_돌려준다`: 줄 번호와 `next` 를 돌려주고, 반쯤 쓰인 마지막 줄은 세지 않는다.
  - `test_깨진_줄은_건너뛴다`, `test_큰_원문은_뒤를_자르고_밝힌다`(`truncated: true`), `test_빈_폴더는_빈_값이다`.
- [ ] **Step 2: 실패를 확인한다.** Run: `python -m pytest tests/test_jobs_reading.py -q`. Expected: 모듈 없음으로 실패.
- [ ] **Step 3: 구현한다.** `_pid_alive` · `_process_started` 로 살아 있음을 계산한다. 단계 순서는 `STEPS = ("design", "acceptance", "implement", "test", "review", "qa", "submit")` 이다. `run_detail` 의 이슈 줄은 번호, 작업, 제목(`job` 의 `progress` 없으면 번호만), 상태, 시도, 경과 시간, `current`, `now`, 끝난 단계 목록을 담는다. 제목은 `run.json` 의 `titles` 에서 읽으므로 `link_job` 에 제목 인자를 더하고 `make_night_runner` 가 `item["title"]` 을 넘긴다.
- [ ] **Step 4: 통과를 확인하고 커밋한다.** Run: 같은 명령. Expected: 모두 통과.

### Task 2: 읽기 API

**Files:** Create `host/agent_host/automation_api.py`, Test `host/tests/test_automation_api.py`. Modify `host/agent_host/api.py`(라우터 등록), `host/agent_host/jobs/__main__.py`(`auto` 명령 추가).

**Interfaces:** Consumes Task 1. Produces `GET /automation/summary` · `/runs` · `/runs/{id}` · `/runs/{id}/report` · `/jobs/{id}` · `/jobs/{id}/tools?after=` · `/jobs/{id}/problems` · `/jobs/{id}/calls/{n}/prompt` · `/jobs/{id}/calls/{n}/transcript`, `GET · PUT /automation/view`(고른 보기 `a|b|ab`, `store.get_config` 에 저장).

- [ ] **Step 1: 실패하는 시험을 쓴다.** `test_서버_호스트에는_경로가_없다`(`require_token=True` 면 404), `test_없는_번호는_404`, `test_경로_글자는_거절한다`(`..%2F`), `test_보기를_기억한다`, `test_보고서는_글자로_돌려준다`, `test_X_Agent_Host_없으면_거절한다`(기존 방어 유지).
- [ ] **Step 2: 실패를 확인한다.** Expected: 404 · 경로 없음.
- [ ] **Step 3: 구현한다.** `create_automation_router(home_fn, store) -> APIRouter`. `home_fn` 은 요청마다 `jobs_home()` 을 부른다. 파일을 읽는 일은 `run_in_threadpool` 로 돌린다. `auto` 는 `night` 과 같은 함수이며 시작 줄과 끝 줄의 글자를 «자동화 작업»으로 바꾼다.
- [ ] **Step 4: 통과를 확인하고 커밋한다.**

### Task 3: 앱 컨트롤러

**Files:** Create `app/lib/state/automation_controller.dart`, Test `app/test/automation_controller_test.dart`. Modify `app/lib/api/host_client.dart`.

**Interfaces:** `class AutomationController extends ChangeNotifier { AutomationController(HostClient client, {Duration? fast, Duration? slow}); Map? summary; Map? run; Map? job; List tools; List problems; bool disconnected; String view; Future<void> refresh(); void openRun(String id); void openJob(String id); void closeJob(); Future<void> setView(String v); void dispose(); }`

- [ ] **Step 1: 실패하는 시험을 쓴다.** `FakeHost` 를 넓혀 `test_도는_실행이_있으면_짧은_주기로_읽는다`, `test_끝나면_긴_주기로_바꾼다`, `test_도구는_after_를_넘기고_뒤에_붙인다`, `test_읽기가_실패하면_값을_두고_끊김을_표시한다`, `test_다시_연결되면_끊김을_지운다`, `test_다른_이슈를_열면_도구를_비운다`, `test_늦게_온_앞_이슈의_답은_버린다`, `test_겹쳐_읽지_않는다`.
- [ ] **Step 2: 실패를 확인한다.** Run: `flutter test test/automation_controller_test.dart`.
- [ ] **Step 3: 구현한다.** 로컬 호스트 클라이언트(`ctrl.local`)를 쓴다. 도구 목록은 최근 5,000줄까지만 메모리에 둔다.
- [ ] **Step 4: 통과를 확인하고 커밋한다.**

### Task 4: 지금 탭

**Files:** Create `app/lib/ui/automation/automation_page.dart` · `run_views.dart` · `stage_bar.dart`, Test `app/test/automation_page_test.dart`.

**Interfaces:** `AutomationPage({required AutomationController ctrl})`, `StageBar({required List<String> done, String? current, required bool moving, bool failed})`.

- [ ] **Step 1: 실패하는 시험을 쓴다.** `test_도는_이슈마다_단계와_지금_도구가_보인다`, `test_두_이슈가_돌면_막대_둘이_함께_움직인다`(애니메이션 값이 시간에 따라 변한다), `test_죽은_실행은_움직이지_않고_멈춤을_알린다`, `test_보기를_바꾸면_목록_칸반_둘다로_바뀌고_기억한다`, `test_칸반은_대기_진행_확인_막힘_열로_나뉜다`, `test_실행이_없으면_명령_안내를_보인다`, `test_끊기면_띠를_보이고_값을_둔다`, `test_다크에서도_그린다`, `test_시작_중단_단추가_없다`.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** 목업 Main · Board 를 옮긴다. 막대는 `AnimationController(repeat)` 하나를 페이지에 두고 도는 막대가 함께 쓴다. 경과 시간은 1초마다 다시 그린다. 움직임 줄이기 설정(`MediaQuery.disableAnimations`)이면 멈춘다. 보기 전환은 목업대로 A · B · A+B 세 칸이다.
- [ ] **Step 4: 통과를 확인하고 커밋한다.** 시험은 `pumpAndSettle` 대신 `pump(Duration)` 을 쓴다. 반복 애니메이션은 끝나지 않기 때문이다.

### Task 5: 이슈 자세히

**Files:** Create `app/lib/ui/automation/job_detail.dart`, Test `app/test/automation_job_test.dart`.

- [ ] **Step 1: 실패하는 시험을 쓴다.** `test_요약_숫자가_보인다`(시도 · 호출 · 턴 · 시간 · 토큰. 토큰이 없으면 «기록 없음»), `test_탭이_진행_도구_문제_호출_성능이다`, `test_호출_탭에서_프롬프트와_원문을_고른다`, `test_비공개_호출은_끝난_뒤_공개를_보인다`, `test_지적은_줄이지_않는다`(2,000자 글이 그대로), `test_도구_1만_줄도_지연_목록으로_그린다`, `test_잘린_원문은_잘렸다고_밝힌다`, `test_뒤로_가면_지금_탭이다`.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** 설계의 «원문» 탭을 «호출» 탭으로 넓힌다. 호출을 고르면 보낸 프롬프트와 CLI 원문을 함께 본다(사용자 요청 11/06: 어떤 프롬프트로 말했는지 모니터링). 글은 고정폭 글꼴과 선택 가능한 글자로 보여 준다. PR 주소와 실행 보고서 경로를 맨 위에 둔다.
- [ ] **Step 4: 통과를 확인하고 커밋한다.**

### Task 6: 사이드바와 홈 카드

**Files:** Modify `app/lib/state/chat_controller.dart`(`Screen.automation`), `app/lib/ui/home_page.dart`, `app/lib/ui/home_view.dart`. Test `app/test/home_page_test.dart`.

- [ ] **Step 1: 실패하는 시험을 쓴다.** `test_자동화_작업이_홈_다음에_있다`, `test_도는_수와_깜빡임이_보인다`, `test_끝나면_확인이_보인다`, `test_홈_카드는_진행_중_끝남_중_하나다`, `test_기록이_없으면_홈_카드가_없다`, `test_서버_호스트면_메뉴를_숨긴다`, `test_카드를_누르면_화면으로_간다`. 기존 홈 시험이 모두 통과하는지도 본다.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** 메뉴는 `_NavTile` 을 쓰고 끝에 숫자를 붙인다. 호스트에 API 가 없으면(404) 숨긴다.
- [ ] **Step 4: 통과를 확인하고 커밋한다.**

### Task 7: 이름 바꾸기와 실제 확인

**Files:** Modify `host/agent_host/jobs/queue.py`(이슈 댓글 · 보고), `__main__.py`, 관련 시험, `docs/tests/results/` 새 파일.

- [ ] **Step 1: 시험을 고친 뒤 글자를 바꾼다.** 「밤샘 작업 완료」→「자동화 작업 완료」, 「밤샘 끝」→「자동화 작업 끝」, 보고 제목. Expected: `grep -rn 밤샘 host/agent_host/jobs` 에 화면 · 댓글 글자가 없다.
- [ ] **Step 2: 호스트와 앱의 전체 시험을 돌린다.** Run: `python -m pytest tests -q`, `flutter test`, `flutter analyze`. Expected: 기존 `test_safety::test_상한값이_실측과_맞는다` 외 실패 없음. 실패가 있으면 이름을 적어 보고한다.
- [ ] **Step 3: 실제 작업을 앱에서 지켜본다.** 시험 저장소 이슈를 명령으로 돌리고, Windows 앱을 빌드해 켠다. PowerShell 로 창을 찍어 단계 이동 · 움직임 · 도구 표시 · 끝난 뒤 상태를 라이트와 다크에서 확인한다. 앱과 호스트를 닫았다 다시 열어도 작업이 계속되는지 본다.
- [ ] **Step 4: 끊긴 경우를 본다.** 도중에 호스트를 끄고 켠다. 실행기를 강제 종료해 «멈춤»으로 바뀌는지 본다.
- [ ] **Step 5: 결과를 새 파일(json · md · html)로 남기고 커밋한다.**

### Task 8: 파일 하나로 켜기(사용자 요청 11/06)

사용자는 `start_app.bat` 하나만 연다. 첫 설치, 의존성 갱신, 다시 빌드, 호스트 켜기를 그 파일이 판단해 처리한다. 앱은 이미 호스트를 스스로 켠다(`host_supervisor.dart`).

**Files:** Modify `start_app.bat`, `setup_host.bat`, `README.md`. Create `scripts/launcher_check.ps1`(무엇을 할지 판단), Test `host/tests/test_launcher.py`.

**판단 표:**

| 상황 | 동작 |
|---|---|
| `host\.venv` 없음 | 멈춤 없이 `setup_host.bat` 을 돌린다 |
| `requirements.txt` 가 설치 표시 파일보다 새로움 | 의존성을 다시 설치한다 |
| 실행 파일 없음, 또는 `app\lib` · `pubspec.yaml` 이 실행 파일보다 새로움 | `run_app.bat` 으로 빌드한다 |
| Flutter 가 없는데 실행 파일은 있음 | 있는 실행 파일을 연다 |
| Flutter 도 실행 파일도 없음 | 할 일을 적어 보여 주고 창을 남긴다 |
| 다 준비됨 | 빌드 없이 바로 연다. 검은 창은 바로 닫힌다 |

- [ ] **Step 1: 실패하는 시험을 쓴다.** 임시 폴더에 파일 상황을 만들어 판단 스크립트의 출력(`setup` · `deps` · `build` · `open` · `stop`)을 본다.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** `setup_host.bat` 에 멈추지 않는 인자(`/quiet`)를 더한다. README 의 첫 실행 안내를 «`start_app.bat` 을 연다» 하나로 줄인다. 다른 `.bat` 은 개발용으로 남긴다.
- [ ] **Step 4: 실제로 켠다.** 호스트가 꺼진 상태에서 `start_app.bat` 한 번으로 앱과 호스트가 함께 켜지고, 앱을 닫으면 호스트도 꺼지는지 본다. 코드를 고친 뒤에는 다시 빌드되는지, 고치지 않았으면 바로 열리는지 본다.
- [ ] **Step 5: 커밋한다.**

## 오늘 밤 시험(화면 구현과 별개)

최신 실행기로 이슈 여러 개를 하룻밤 맡겨 본다. 통합 브랜치가 3단계이므로 지금은 이슈마다 `main` 에서 시작한다. 그래서 고치는 파일이 겹치지 않는 이슈를 고른다. 밤에는 #35 · #36 · #37 을 돌린다. 사실성 이슈(#34 · 별 · 행성)는 모두 `web/space.js` 의 셰이더를 고쳐 겹치므로, 낮에 하나씩 돌려 화면을 보고 병합한 뒤 다음을 시작한다. 재는 것은 끝까지 도는지, 사용 한도에 닿았을 때 기다렸다 이어 가는지, 작업당 시간 · 토큰, 판정 단계가 몇 번 도는지다.

## 끝난 뒤 보고할 것

브랜치는 `feat/automation-progress`(`feat/automation-records` 위)이다. 시험 결과와 화면, 판단한 내용과 그 비용을 함께 보고한 뒤 push · PR 을 묻는다.
