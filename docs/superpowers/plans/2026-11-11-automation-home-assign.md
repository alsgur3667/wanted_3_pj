# 자동화 홈 · 이슈 맡기기 · 작업 묶음 대기열 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 앱에서 이슈를 골라 맡기고, 저장소가 바쁘면 대기열에 세우며, 결정을 기다리는 방향은 자리를 내주게 한다. 자동화 화면은 «홈 · 진행 · 기록 · 사무실» 탭으로 바꾼다.

**Architecture:** 호스트에 저장소별 대기열 파일(`jobs_home()/queue/<저장소>.json`)과 대기열 실행기(`python -m agent_host.jobs queue`)를 더한다. 실행기는 맡긴 묶음을 기존 밤 실행으로, 방향을 기존 방향 걸음으로 돌린다. 통합 상태 파일은 묶음 주인마다 나눈다. 앱은 `GET /automation/home` 한 번으로 홈을 그리고, 맡기기 창은 새 API 셋을 쓴다.

**Tech Stack:** Python 3 · FastAPI · pytest(호스트), Flutter · Dart(앱), `gh` CLI.

**Spec:** `docs/superpowers/specs/2026-11-10-automation-home-assign-design.md`

## Global Constraints

- 작업 위치: worktree `.worktrees/automation-home`, 브랜치 `feat/automation-home`(`feat/automation-integration` `9cc2db2` 에서 갈라짐). push 하지 않는다. `main` 에 직접 올리지 않는다.
- 호스트 시험: `cd host; uv run pytest -q <파일>`. 전체는 2시간 넘게 걸릴 수 있다(`timeout` 을 넉넉히). `test_diarize` 실패 2개는 원래 있던 것이다.
- 앱 시험: `cd app; flutter test <파일>`. 분석은 `dart analyze lib test`(`flutter analyze` 는 한글 경로에서 죽는다).
- 둥근 상자는 `glass()` 로 그린다(`app/test/glass_test.dart` 의 `allowed` 를 늘리지 않는다).
- 화면 글은 스펙 문구를 그대로 쓴다: «n개 맡기기», «n개 대기열에 넣기», «이 저장소는 지금 다른 작업이 도는 중이에요(이슈 k개, m분째). 대기열에 넣으면 앞 작업이 끝나는 대로 시작해요. 앱을 꺼 둬도 이어서 돌아요.», «결정 대기 — 내가 할 일에서 결정하면 다시 차례가 와요», «지금 도는 실행이 없어요», «할 일이 없어요».
- 시험을 먼저 쓰고 실패를 본 뒤 구현한다.
- 문서(md)를 고치면 같은 이름 html 판도 다시 만든다.
- 커밋 메시지 끝: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- **«맡기기» 두 번이 거의 동시에 오면** 대기열 실행기가 하나만 떠야 한다. → Task 4 의 `test_실행기는_저장소마다_하나만_돈다`.
- **결정을 누른 때 다른 묶음이 도는 중이면** 그 묶음은 끊기지 않고, 방향은 맨 앞 «대기» 가 된다. → Task 6 의 `test_다른_묶음이_도는_중에_결정하면_방향이_맨_앞에_선다`.
- **터미널 `auto` 실행이 잠금을 쥐고 있을 때** 실행기는 항목을 버리지 않고 기다린다. → Task 4 의 `test_다른_실행이_잠금을_쥐면_기다렸다_돈다`.
- **이미 대기열에 있거나 도는 이슈를 또 맡기면** 409 로 거절한다. → Task 7 의 `test_대기열에_있는_이슈를_또_맡기면_409`.
- **호스트를 다시 켰는데 «도는 중» 항목의 실행기가 죽어 있으면** 그 항목을 맨 앞 «대기» 로 돌리고 실행기를 다시 띄운다. → Task 5 의 `test_죽은_실행기의_도는_항목을_되돌리고_다시_띄운다`.

---

## 파일 구조

| 파일 | 할 일 |
|---|---|
| `host/agent_host/jobs/integration.py` | 통합 상태 파일을 주인별로 (Task 1) |
| `host/agent_host/jobs/queue.py` | `run_night` 의 고른 이슈 라벨 (Task 2) |
| `host/agent_host/jobs/repo_queue.py` 새 파일 | 대기열 파일 읽기 · 쓰기 (Task 3) |
| `host/agent_host/jobs/__main__.py` | `_night_locked` 인자, 방향 한 번 돌리기, `queue` 명령 (Task 2 · 4) |
| `host/agent_host/jobs/queue_launcher.py` 새 파일 | 호스트가 대기열 실행기를 띄우고 살아 있는지 본다 (Task 5) |
| `host/agent_host/automation_directions.py` | 방향 시작 · 결정 · 멈춤을 대기열로 (Task 6) |
| `host/agent_host/automation_assign.py` 새 파일 | 이슈 목록 · 만들기 · 맡기기 · 대기열 API (Task 7) |
| `host/agent_host/automation_home.py` 새 파일 | 홈 네 칸 모으기 (Task 8) |
| `host/agent_host/automation_api.py` · `automation_view.py` · `api.py` | 라우터 연결, «확인» 기준 (Task 5 · 7 · 8) |
| `app/lib/api/host_client.dart` · `app/lib/state/automation_controller.dart` | 새 API 부르기 (Task 9) |
| `app/lib/ui/automation/header.dart` · `automation_page.dart` | 탭 넷 (Task 10) |
| `app/lib/ui/automation/home_view.dart` 새 파일 | 홈 네 칸 (Task 11) |
| `app/lib/ui/automation/assign_dialog.dart` 새 파일 | 이슈 맡기기 창 (Task 12) |

---

### Task 1: 통합 상태를 묶음 주인마다 나눈다

**Files:**
- Modify: `host/agent_host/jobs/integration.py:59-60, 184-185, 451-492`
- Modify: `host/agent_host/jobs/__main__.py:240-245`
- Test: `host/tests/test_jobs_integration.py`

**Interfaces:**
- Produces: `state_path(home: Path, slug: str, owner: str | None = None) -> Path` — 주인이 없으면 지금 이름(`<slug>.json`), 있으면 `<slug>--<owner>.json`. `save_state(home, slug, data)` 는 `data.get("owner")` 로 파일을 고른다. `open_integration(..., owner: str | None = None)` 는 그 주인의 파일만 본다. 상태 사전에 `"owner"` 를 더하고, 방향이면 지금처럼 `"direction"` 도 둔다.

- [ ] **Step 1: 실패하는 시험을 쓴다** (`world` 고정물은 이 파일의 것을 쓴다)

```python
def test_다른_주인의_열린_통합이_있어도_새_주인은_자기_브랜치를_연다(world):
    a = open_integration(world.repo, world.home, SLUG, "r1", owner="dir-a")
    b = open_integration(world.repo, world.home, SLUG, "r2", owner="q-b")
    assert a.branch != b.branch and state_path(world.home, SLUG, "dir-a").exists() and state_path(world.home, SLUG, "q-b").exists()

def test_같은_주인이_다시_열면_자기_브랜치를_잇는다(world):
    a = open_integration(world.repo, world.home, SLUG, "r1", owner="q-b")
    again = open_integration(world.repo, world.home, SLUG, "r9", owner="q-b")
    assert again.branch == a.branch

def test_예전_공용_파일의_방향_상태를_자기_파일로_옮긴다(world):
    old = {"state": "open", "branch": "auto/dir-x", "direction": "x", ...}   # 지금 형식 그대로
    save_state_legacy(world.home, SLUG, old)        # 시험 도우미: <slug>.json 에 바로 쓴다
    got = open_integration(world.repo, world.home, SLUG, "r1", owner="x")
    assert got.branch == "auto/dir-x" and not state_path(world.home, SLUG).exists()
```

- [ ] **Step 2: 실패를 본다** — Run: `uv run pytest -q tests/test_jobs_integration.py -k "주인 or 공용"` / Expected: `IntegrationOwned` 또는 인자 오류로 FAIL
- [ ] **Step 3: 구현한다** — `state_path` 에 `owner` 인자, `open_integration` 은 `state_path(home, slug, owner)` 만 읽는다. 주인 파일이 없고 공용 파일이 `state == "open"` · `direction == owner` 면 그 내용을 주인 파일로 옮기고 공용 파일을 지운다. `IntegrationOwned` 를 내는 검사(482-485)와 `__main__.py:240-245` 의 «방향이 쓰는 중» 거절을 지운다(`IntegrationOwned` 클래스와 `run_direction_chunk` 의 `except IntegrationOwned` 도 함께 정리).
- [ ] **Step 4: 통과를 본다** — Run: `uv run pytest -q tests/test_jobs_integration.py tests/test_jobs_direction_cli.py tests/test_jobs_direction_loop.py` / Expected: 모두 PASS(지운 거절을 기대하던 시험은 «주인이 다르면 따로 연다» 로 고친다)
- [ ] **Step 5: 커밋** — `feat(jobs): 통합 상태를 묶음 주인마다 나눈다`

### Task 2: 고른 이슈로 밤 실행을 돌릴 수 있게 한다

**Files:**
- Modify: `host/agent_host/jobs/queue.py:128-132, 233-238`
- Modify: `host/agent_host/jobs/__main__.py:254-306`
- Test: `host/tests/test_jobs_queue.py`, `host/tests/test_jobs_cli.py`

**Interfaces:**
- Consumes: Task 1 의 `open_integration(..., owner=)`.
- Produces:
  - `run_night(..., chosen_label: str = DIRECTION)` — 고른 이슈를 시작할 때 `remove=[chosen_label]` 로 뗀다. 맡긴 묶음은 `APPROVED` 를 넘긴다.
  - `_night_locked(a, models, gh, home, slug, after, chosen: list[dict] | None = None, owner: str | None = None) -> tuple[int, dict]` — `(종료 코드, run_night 보고)`. `chosen` 이 있으면 `run_night(chosen=chosen, chosen_label=APPROVED)`, `open_integration(..., owner=owner)`. `night()` 는 코드만 쓴다.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_맡긴_이슈는_시작할_때_승인_라벨을_떼고_진행중을_붙인다(...):   # test_jobs_queue.py, 기존 FakeGh 사용
    run_night(gh, "me/r", "me", runner, tmp, chosen=[{"number": 68, "title": "t", "body_hash": body_hash("b"), "approved_at": "x"}], chosen_label=APPROVED)
    assert ("set_labels", 68, (RUNNING,), (APPROVED,)) in gh.calls

def test_고른_이슈만_돌고_승인_라벨_이슈는_돌지_않는다(...):   # test_jobs_cli.py: #61 은 ai:승인, #68 만 고름
    code, report = cli._night_locked(a, models, gh, home, "me/r", {}, chosen=[c68], owner="q-1")
    assert [d["number"] for d in report["done"]] == [68] and code == 0
```

- [ ] **Step 2: 실패를 본다** — Run: `uv run pytest -q tests/test_jobs_queue.py tests/test_jobs_cli.py -k "맡긴 or 고른_이슈만"` / Expected: `chosen_label` · `chosen` 인자 오류로 FAIL
- [ ] **Step 3: 구현한다** (위 Interfaces 그대로)
- [ ] **Step 4: 통과를 본다** — Run: `uv run pytest -q tests/test_jobs_queue.py tests/test_jobs_cli.py` / Expected: PASS
- [ ] **Step 5: 커밋** — `feat(jobs): 고른 이슈로 밤 실행을 돌린다`

### Task 3: 대기열 파일

**Files:**
- Create: `host/agent_host/jobs/repo_queue.py`
- Test: `host/tests/test_jobs_repo_queue.py`

**Interfaces:**
- Produces(모두 `home: Path, slug: str` 를 먼저 받는다):
  - 항목 사전: `{"id": str, "kind": "bundle" | "direction", "state": "waiting" | "running" | "decision", "repo": str, "added_at": float, "issues": [{"number", "title", "body_hash"}], "models": dict, "parallel": int, "direction": str | None}`
  - `queue_path(home, slug) -> Path` — `home/"queue"/f"{slug를 -- 로}.json"`
  - `read_queue(home, slug) -> list[dict]`, `all_queues(home) -> dict[str, list[dict]]`
  - `edit_queue(home, slug)` — 컨텍스트 관리자. `integration.hold_lock` 을 0.1초 간격으로 10초까지 다시 시도해 파일 잠금을 쥐고, 목록을 내준 뒤 나갈 때 저장한다.
  - `add_bundle(home, slug, repo, issues, models, parallel) -> dict`
  - `add_direction(home, slug, repo, direction_id, front: bool = False) -> dict` — 이미 있으면 상태를 «waiting» 으로 바꾸고 `front` 면 맨 앞으로 옮긴다.
  - `take_next(home, slug) -> dict | None` — 첫 «waiting» 을 «running» 으로 바꿔 돌려준다.
  - `pause_direction(home, slug, direction_id)` — «decision» 으로.
  - `finish(home, slug, entry_id)` — 지운다.
  - `put_back(home, slug, entry_id, issues: list[dict] | None = None)` — «waiting» 으로 맨 앞에. `issues` 를 주면 남은 이슈로 바꾼다.
  - `remove_waiting_bundle(home, slug, entry_id) -> dict | None` — «waiting» 인 맡긴 묶음만 지우고 돌려준다. 아니면 `None`.
  - `queued_numbers(home, slug) -> dict[int, str]` — 이슈 번호 → «waiting» · «running».

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_넣은_차례대로_꺼낸다(home): ...  # add_bundle 둘 → take_next 가 첫째를 running 으로
def test_결정을_마친_방향은_맨_앞에_선다(home):
    add_bundle(home, S, R, [i68], M, 1); add_direction(home, S, R, "d1"); pause_direction(home, S, "d1")
    add_direction(home, S, R, "d1", front=True)
    assert [e["kind"] for e in read_queue(home, S)] == ["direction", "bundle"] and read_queue(home, S)[0]["state"] == "waiting"
def test_결정_대기만_남으면_꺼낼_것이_없다(home): ...  # take_next → None
def test_되돌린_항목은_남은_이슈로_맨_앞에(home): ...  # put_back(..., issues=[i69]) → 첫 항목, issues == [i69]
def test_시작한_묶음과_방향은_빼지_못한다(home): ...  # remove_waiting_bundle → None 둘 다
def test_동시에_고쳐도_항목을_잃지_않는다(home):   # 스레드 8개가 add_bundle → 항목 8개
```

- [ ] **Step 2: 실패를 본다** — Run: `uv run pytest -q tests/test_jobs_repo_queue.py` / Expected: `ModuleNotFoundError` 로 FAIL
- [ ] **Step 3: 구현한다** — 저장은 `records.replace_file` 로 임시 파일을 바꿔 끼운다. 항목 id 는 `secrets.token_hex(4)`.
- [ ] **Step 4: 통과를 본다** — 같은 명령 / Expected: 6 passed
- [ ] **Step 5: 커밋** — `feat(jobs): 저장소별 작업 묶음 대기열 파일`

### Task 4: 대기열 실행기 명령

**Files:**
- Modify: `host/agent_host/jobs/__main__.py:553-638`(방향 실행 부분), `main()` 의 하위 명령
- Test: `host/tests/test_jobs_queue_runner.py`

**Interfaces:**
- Consumes: Task 2 의 `_night_locked(..., chosen=, owner=)`, Task 3 의 모든 함수.
- Produces:
  - `run_direction_until_pause(d: Direction, home: Path) -> Literal["wait", "done", "stopped", "failed"]` — 지금 `_direction_loop` 안쪽 반복(한도면 기다렸다 계속)을 잠금 없이 돈다. 돌기 전에 `d.beat()` 를 주기적으로 부르는 스레드를 켜고, 끝나면 `d.data["pid"] = None` 으로 저장한다(호스트의 `launcher.alive` 가 «dead» 로 보고 결정을 받게 한다). 기존 `direction` 명령의 `_direction_loop` 는 이 함수를 `run_lock` 안에서 부르도록 바꾼다.
  - `queue_cmd(repo: Path, github: str) -> int` — 하위 명령 `queue --repo --github`. 저장소 실행기 잠금 `home/"queue"/f"{이름}.runner.lock"` 을 `hold_lock` 으로 쥔다(이미 있으면 바로 0 으로 끝난다). 쥔 동안 `home/"queue"/f"{이름}.runner.json"` 에 `pid` · `pid_started` · `beat_at` · `waiting_for` 를 `HEARTBEAT_SEC` 마다 쓴다.
  - 반복: `take_next` → 없으면 0 으로 끝. `run_lock` 을 얻을 때까지 `LOCK_WAIT_SEC` 마다 다시 시도하고 그동안 `waiting_for="다른 실행"` 을 쓴다.
    - 맡긴 묶음: `SimpleNamespace(repo, github, publish=True, limit=NIGHT_LIMIT, until_hours=10, test_cmd=None, parallel=entry["parallel"])` 와 `entry["models"]` 의 `designer` · `worker` · `judge` 로 `Models` 를 만들어 `_night_locked(..., chosen=[{"number","title","body_hash","approved_at"}], owner=f"q-{entry['id']}")`. 코드가 `EXIT_LIMIT` 면 보고의 `done · gave_up · blocked · skipped` 번호를 뺀 이슈로 `put_back` 하고 `limit_reset_at` 까지 잔 뒤 반복한다. 아니면 `finish`.
    - 방향: `run_direction_until_pause` 결과가 «wait» 이면 `pause_direction`, 나머지면 `finish`.
    - 항목을 돌리다 예외가 나면 `put_back` 하고 예외를 기록한 뒤 실행기를 1 로 끝낸다(호스트가 다시 띄운다).

- [ ] **Step 1: 실패하는 시험을 쓴다** (`_night_locked` · `run_direction_until_pause` 는 monkeypatch 로 가짜를 쓴다)

```python
def test_묶음을_차례대로_돌고_비면_끝난다(...): assert ran == ["q-a", "q-b"] and read_queue(home, S) == [] and code == 0
def test_방향이_결정을_기다리면_다음_묶음이_돈다(...):
    # 대기열: 방향 d1, 묶음 b. 가짜 방향 걸음은 "wait"
    assert ran == ["d1", "q-b"] and read_queue(home, S)[0]["state"] == "decision"
def test_한도에_걸리면_끝나지_않은_이슈만_맨_앞으로_되돌린다(...):
    # 가짜 _night_locked: (EXIT_LIMIT, {"done":[{"number":68}], ..., "limit_reset_at": now})
    assert read_queue(home, S)[0]["issues"] == [i69]
def test_실행기는_저장소마다_하나만_돈다(...):   # 잠금을 쥔 채 두 번째 queue_cmd → 바로 0, 아무것도 돌리지 않음
def test_다른_실행이_잠금을_쥐면_기다렸다_돈다(...):   # run_lock 을 다른 스레드가 0.3초 쥠, LOCK_WAIT_SEC=0.05 → 결국 돈다, 항목 남아 있음
def test_방향을_멈춘_뒤에는_pid를_비운다(...):   # run_direction_until_pause 뒤 d.data["pid"] is None
```

- [ ] **Step 2: 실패를 본다** — Run: `uv run pytest -q tests/test_jobs_queue_runner.py` / Expected: `queue_cmd` 없음으로 FAIL
- [ ] **Step 3: 구현한다** (Interfaces 그대로)
- [ ] **Step 4: 통과를 본다** — Run: `uv run pytest -q tests/test_jobs_queue_runner.py tests/test_jobs_direction_cli.py` / Expected: PASS
- [ ] **Step 5: 커밋** — `feat(jobs): 저장소별 대기열 실행기`

### Task 5: 호스트가 대기열 실행기를 띄우고 되살린다

**Files:**
- Create: `host/agent_host/jobs/queue_launcher.py`
- Modify: `host/agent_host/api.py:183-187, 303-305`(새 주입점), `host/agent_host/automation_api.py:70-72`
- Test: `host/tests/test_jobs_queue_launcher.py`

**Interfaces:**
- Consumes: `launcher.runner_snapshot` · `launcher.spawn_detached` · `launcher._same_process`, Task 3 · 4.
- Produces:
  - `runner_alive(home, slug, now=None) -> Literal["running", "silent", "dead"]` — `runner.json` 의 pid 로 `launcher.alive` 와 같은 기준.
  - `ensure_runner(home, slug, repo: str, spawn=None) -> bool` — 대기열에 «waiting» 이 있고 실행기가 «dead» 면 띄우고 참. `spawn` 기본값은 `[python, "-m", "agent_host.jobs", "queue", "--repo", repo, "--github", slug]` 를 `runner_snapshot` 사본에서 `spawn_detached` 로 띄우고 `runner.json` 에 `launched_at` 을 쓴다. 로그는 `home/"queue"/f"{이름}.log"`.
  - `revive_all(home, spawn=None) -> list[str]` — 모든 대기열에서: 실행기가 «dead» 인데 «running» 항목이 있으면 `put_back`, 그 뒤 `ensure_runner`. 되살린 저장소를 돌려준다.
  - `kill_runner(home, slug)` — `launcher.kill` 과 같은 방식.
  - `create_automation_router(..., spawn_queue=None)` · `create_app(..., automation_spawn_queue=None)` 로 시험에서 바꿔 끼운다. 라우터를 만들 때 `revive_all` 을 한 번 부른다.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_대기가_있고_실행기가_없으면_띄운다(home): assert ensure_runner(home, S, R, spawn=fake) and fake.calls == [S]
def test_실행기가_살아_있으면_또_띄우지_않는다(home): ...  # runner.json 에 지금 pid · 방금 beat → False
def test_죽은_실행기의_도는_항목을_되돌리고_다시_띄운다(home):
    add_bundle(...); take_next(...)      # running
    assert revive_all(home, spawn=fake) == [S] and read_queue(home, S)[0]["state"] == "waiting"
def test_결정_대기만_있으면_띄우지_않는다(home): ...
```

- [ ] **Step 2: 실패를 본다** — Run: `uv run pytest -q tests/test_jobs_queue_launcher.py` / Expected: `ModuleNotFoundError`
- [ ] **Step 3: 구현한다**
- [ ] **Step 4: 통과를 본다** — 같은 명령 + `tests/test_automation_api.py` / Expected: PASS
- [ ] **Step 5: 커밋** — `feat(host): 대기열 실행기를 띄우고 되살린다`

### Task 6: 방향 시작 · 결정 · 멈춤을 대기열로 옮긴다

**Files:**
- Modify: `host/agent_host/automation_directions.py:89-231`
- Test: `host/tests/test_automation_api.py`(`Launch` 가짜 옆에 `Spawn` 가짜)

**Interfaces:**
- Consumes: Task 3 의 `add_direction` · `finish`, Task 5 의 `ensure_runner` · `kill_runner`.
- Produces:
  - `attach(...)` 의 기본 `launch(d)` 를 «`add_direction(home, slug, repo, d.id, front=결정이면 참)` 뒤 `ensure_runner`» 로 바꾼다. 시작(`POST /directions`)은 `front=False`, 결정(`approve` · `replan` · `choice`)과 이어 가기(`resume`)는 `front=True`. 응답에 `started: bool`(앞에 다른 항목이 없었으면 참)과 `ahead: [{kind, title, issues}]` 를 더한다.
  - 즉시 멈춤(`stop` `when="now"`)은 그 방향이 «running» 일 때만 `kill_runner` 뒤 `finish` 하고 `ensure_runner` 로 다음 항목을 잇는다. «after_step» 은 지금처럼 멈춤 파일만 쓴다.
  - 옮겨 오기: `revive_all` 전에 `migrate_directions(home)` — 상태가 끝·멈춤·실패가 아닌 방향을 대기열에 넣는다(`wait` 가 있으면 «decision»).

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_방향을_시작하면_대기열에_넣고_실행기를_띄운다(...): assert read_queue(home, "me/repo")[0]["direction"] == did and spawn.calls
def test_바쁜_저장소에서_시작하면_뒤에_선다(...): assert r.json()["started"] is False and r.json()["ahead"][0]["kind"] == "bundle"
def test_다른_묶음이_도는_중에_결정하면_방향이_맨_앞에_선다(...):
    # 대기열: 묶음 a(running), 묶음 b(waiting), 방향 d(decision) → approve
    assert [e["id"] for e in read_queue(home, S)][:2] == [a_id, d_entry] and read_queue(home, S)[1]["state"] == "waiting"
def test_예전_방향을_대기열로_옮긴다(...): ...  # waiting 인 방향 → decision 항목
```

- [ ] **Step 2: 실패를 본다** — Run: `uv run pytest -q tests/test_automation_api.py -k "대기열 or 맨_앞 or 옮긴다"` / Expected: FAIL
- [ ] **Step 3: 구현한다**
- [ ] **Step 4: 통과를 본다** — Run: `uv run pytest -q tests/test_automation_api.py tests/test_automation_review.py` / Expected: PASS(바로 띄움을 기대하던 기존 시험은 «대기열에 넣고 띄움» 으로 고친다)
- [ ] **Step 5: 커밋** — `feat(host): 방향도 작업 묶음 대기열을 탄다`

### Task 7: 이슈 목록 · 만들기 · 맡기기 · 대기열 API

**Files:**
- Create: `host/agent_host/automation_assign.py`
- Modify: `host/agent_host/jobs/queue.py`(`GhCli.create_issue`), `host/agent_host/automation_api.py`
- Test: `host/tests/test_automation_assign.py`

**Interfaces:**
- Consumes: Task 3 · 5, `GhCli.open_issues` · `set_labels`, `directions.recent()` 의 저장소 목록.
- Produces:
  - `GhCli.create_issue(repo: str, title: str, body: str) -> int`
  - `attach_assign(router, home, store, gh=None, spawn=None)` 가 붙이는 경로(스펙 2-5 표):
    - `GET /automation/issues?repo=<경로>` → `[{"number", "title", "updated_at", "tags": [...]}]`. 태그 값: `"approved"`(라벨 `ai:승인`), `"queued"`, `"running"`, `"in_pr:<n>"`(최근 실행 기록 중 병합 기록이 없는 통합 PR 에 합쳐진 이슈).
    - `POST /automation/issues` `{repo, title(1~200자), body(0~8000자)}` → `{number, title}`
    - `POST /automation/assign` `{repo, issues: list[int](1~20개), models: dict, parallel: 1~3}` → `{started, entry, ahead}`. 이슈를 읽어 `body_hash` 를 남기고, `ai:승인` 라벨을 붙이고, `add_bundle` 뒤 `ensure_runner`.
    - `GET /automation/queue` → `{slug: {"entries": [...], "runner": "running"|"silent"|"dead"}}`
    - `DELETE /automation/queue/{slug}/{entry}` → 지운 항목. `remove_waiting_bundle` 이 `None` 이면 409. 지운 묶음의 이슈에서 `ai:승인` 을 뗀다.
  - 저장소 경로가 `options.repos` 에 없거나 원격이 다르면 422.

- [ ] **Step 1: 실패하는 시험을 쓴다** (가짜 `gh` 와 가짜 `spawn`)

```python
def test_이슈에_표시를_붙인다(...): assert by[61]["tags"] == ["approved"] and by[69]["tags"] == ["queued"]
def test_새_이슈를_만든다(...): assert r.json() == {"number": 72, "title": "제목"}
def test_한가하면_맡기자마자_시작한다(...): assert r.json()["started"] is True and spawn.calls and ("add", 68, "ai:승인") in gh.calls
def test_바쁘면_대기열에_넣는다(...): assert r.json()["started"] is False and r.json()["ahead"]
def test_대기열에_있는_이슈를_또_맡기면_409(...): assert c.post(..., json={... "issues": [68]}).status_code == 409
def test_시작한_묶음은_빼지_못한다(...): assert c.delete(f"/automation/queue/me--repo/{eid}").status_code == 409
def test_뺀_묶음의_승인_라벨을_뗀다(...): ...
```

- [ ] **Step 2: 실패를 본다** — Run: `uv run pytest -q tests/test_automation_assign.py` / Expected: 404 로 FAIL
- [ ] **Step 3: 구현한다** — `gh` 부르기와 실패 처리는 `automation_actions.ActionRefused` 방식을 따른다. `{slug}` 경로 값은 `/` 를 `--` 로 바꾼 이름이다.
- [ ] **Step 4: 통과를 본다** — 같은 명령 / Expected: PASS
- [ ] **Step 5: 커밋** — `feat(host): 이슈 맡기기 · 대기열 API`

### Task 8: 홈 API 와 «확인» 기준

**Files:**
- Create: `host/agent_host/automation_home.py`
- Modify: `host/agent_host/automation_view.py:113-129`, `host/agent_host/automation_api.py`
- Test: `host/tests/test_automation_home.py`

**Interfaces:**
- Consumes: `reading.list_runs` · `view.run_view` · `view.review_target` · `view.history`, `Direction` 목록, 판단 대기(`view.judge` 가 쓰는 판단 기록), Task 3 · 5.
- Produces:
  - `home_view(home: Path, pr_state: Callable[[str], str], now: float | None = None) -> dict` → `{"todo": [...], "running": [...], "queue": [...], "recent": [...]}`
    - `todo` 줄: `{"kind": "merge" | "judge" | "direction", "repo", "at", "title", "reason", "run" | "job" | "direction", "main_conflict": bool}`. 병합 승인은 최근 실행 10개만 보고, `pr_state(url)` 결과를 10분 기억한다(«MERGED» · «CLOSED» 면 뺀다).
    - `running` 줄: `{"repo", "kind", "issues", "started_at", "phase", "counts", "run"}`
    - `queue` 줄: 저장소별 대기 항목 순서대로 `{"repo", "entry", "kind", "title", "issues", "ahead"}`, 그 뒤 «decision» 방향 `{"..., "state": "decision"}`.
    - `recent`: 끝난 실행 3개 `{"run", "repo", "at", "counts", "merged": bool}`
  - `GET /automation/home` 은 읽기 전에 `revive_all` 을 부른다.
  - `view.summary(...)["review"]` 는 `bool(home_view(...)["todo"])` 로 바꾼다(막힘 · 건너뜀으로 켜지지 않는다).

- [ ] **Step 1: 실패하는 시험을 쓴다** (고정물로 실행 기록 · 방향 · 판단 기록을 만든다)

```python
def test_할_일은_병합_판단_방향_세_종류다(...): assert {t["kind"] for t in got["todo"]} == {"merge", "judge", "direction"}
def test_막힘과_건너뜀은_할_일이_아니다(...): assert got["todo"] == [] and summary(home)["review"] is False
def test_이미_병합한_PR은_할_일에서_빠진다(...): # pr_state → "MERGED"
def test_PR_상태는_10분_기억한다(...): # 두 번 불러도 pr_state 1번
def test_main과_충돌한_PR은_표시한다(...): assert got["todo"][0]["main_conflict"] is True
def test_대기열은_차례대로_결정_대기는_뒤에(...): assert [q["kind"] for q in got["queue"]] == ["bundle", "direction"] and got["queue"][-1]["state"] == "decision"
```

- [ ] **Step 2: 실패를 본다** — Run: `uv run pytest -q tests/test_automation_home.py` / Expected: FAIL
- [ ] **Step 3: 구현한다**
- [ ] **Step 4: 통과를 본다** — 같은 명령 + `tests/test_automation_api.py` / Expected: PASS
- [ ] **Step 5: 커밋** — `feat(host): 자동화 홈 API`

### Task 9: 앱에서 새 API 부르기

**Files:**
- Modify: `app/lib/api/host_client.dart`, `app/lib/state/automation_controller.dart`
- Test: `app/test/automation_controller_test.dart`

**Interfaces:**
- Consumes: Task 7 · 8 의 경로와 응답.
- Produces:
  - `HostClient`: `automationHome()`, `automationIssues(String repo)`, `createIssue(String repo, String title, String body)`, `assignIssues(String repo, List<int> issues, Map<String, String> models, int parallel)`, `removeQueued(String slug, String entry)` — 모두 `Future<Map<String, dynamic>>`(목록은 `List<Map<String, dynamic>>`).
  - `AutomationController`: 필드 `Map<String, dynamic>? home`, `refresh()` 가 `_watching > 0` 일 때 `home` 도 읽는다. 메서드 `assign(...)` · `createIssue(...)` · `removeQueued(...)` · `issuesOf(repo)`. `assign` 은 끝나면 `refresh()`. getter `todoCount` → `home['todo'].length`.

- [ ] **Step 1: 실패하는 시험을 쓴다** — 가짜 클라이언트로: `open()` 뒤 `ctrl.home` 이 채워진다, `assign` 뒤 `refresh` 가 한 번 더 불린다, 사이드바 «확인» 은 `summary['review']` 를 그대로 쓴다(값만 호스트가 바꿈).
- [ ] **Step 2: 실패를 본다** — Run: `flutter test test/automation_controller_test.dart` / Expected: FAIL
- [ ] **Step 3: 구현한다**
- [ ] **Step 4: 통과를 본다** — 같은 명령 / Expected: PASS
- [ ] **Step 5: 커밋** — `feat(app): 자동화 홈 · 맡기기 API 부르기`

### Task 10: 탭을 «홈 · 진행 · 기록 · 사무실» 로

**Files:**
- Modify: `app/lib/ui/automation/header.dart:57-89`, `app/lib/ui/automation/automation_page.dart:21-320`
- Test: `app/test/automation_page_test.dart`

**Interfaces:**
- Produces: `_tab` 값 `'home' | 'progress' | 'history' | 'office'`, 키 `tab-home` · `tab-progress`. 처음은 `'home'`. `reopened` 가 바뀌면 `'home'`.
  - 진행 탭: 지금 `_Now` 그대로 쓰되 `ctrl.latestFinished` 일 때 끝난 뒤 화면으로 바꾸지 않는다. 실행이 없거나 끝났으면 «지금 도는 실행이 없어요» 와 «마지막 실행 보기»(기록 탭에서 그 실행). «끝난 뒤 화면» · «진행 화면 보기» 단추와 `_board` 상태를 지운다. 머리 오른쪽은 A 목록 · B 칸반 · A+B 만.
  - «새 방향» 단추는 홈 머리로 옮긴다. `startCommand` 와 빈 화면의 터미널 안내를 지운다.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```dart
testWidgets('처음 열면 홈 탭이다', ...) // find.byKey(Key('tab-home')) 선택됨, find.byKey(Key('automation-home'))
testWidgets('끝난 실행이 있어도 진행 탭은 끝난 뒤 화면으로 바뀌지 않는다', ...) // find.text('지금 도는 실행이 없어요')
testWidgets('왼쪽 메뉴를 다시 누르면 홈으로 돌아간다', ...)
testWidgets('터미널 명령 안내가 없다', ...) // find.textContaining('agent_host.jobs') findsNothing
```

- [ ] **Step 2: 실패를 본다** — Run: `flutter test test/automation_page_test.dart` / Expected: FAIL
- [ ] **Step 3: 구현한다** — 홈 탭 몸통은 Task 11 전까지 `SizedBox(key: Key('automation-home'))`.
- [ ] **Step 4: 통과를 본다** — Run: `flutter test test/automation_page_test.dart test/home_page_test.dart test/office_tab_test.dart` / Expected: PASS(옛 «지금» 탭을 찾던 시험은 새 탭 이름으로 고친다)
- [ ] **Step 5: 커밋** — `feat(app): 자동화 탭을 홈 · 진행 · 기록 · 사무실로`

### Task 11: 홈 네 칸

**Files:**
- Create: `app/lib/ui/automation/home_view.dart`
- Modify: `app/lib/ui/automation/automation_page.dart`(홈 탭 연결)
- Test: `app/test/automation_home_view_test.dart`

**Interfaces:**
- Consumes: Task 9 의 `ctrl.home` · `removeQueued`, Task 10 의 탭 전환 콜백.
- Produces: `AutomationHome({required AutomationController ctrl, required HeaderBuilder header, required ValueChanged<String> onOpenRun, required ValueChanged<String> onJudge, required VoidCallback onProgress, required VoidCallback onAssign})`. 칸 순서: 내가 할 일 → 지금 도는 것 → 대기열 → 최근 끝난 것. 칸이 비면 한 줄(«할 일이 없어요» 등). 결정 대기 줄은 흐린 글자로 «결정 대기 — 내가 할 일에서 결정하면 다시 차례가 와요». «main 과 충돌 있음» 은 병합 줄에 작은 표시. 머리 오른쪽: «이슈 맡기기»(`FilledButton`, 키 `assign-open`) · «새 방향»(`OutlinedButton`).

- [ ] **Step 1: 실패하는 시험을 쓴다** — 가짜 `home` 값으로: 네 칸 제목이 순서대로 보인다, 빈 칸 문구, 결정 대기 문구, «빼기» 를 누르면 `removeQueued` 가 불린다, 할 일 «열기» 가 종류별 콜백을 부른다, 390px 폭에서 넘침 오류가 없다.
- [ ] **Step 2: 실패를 본다** — Run: `flutter test test/automation_home_view_test.dart` / Expected: FAIL
- [ ] **Step 3: 구현한다** — 칸은 `glass()` 상자.
- [ ] **Step 4: 통과를 본다** — 같은 명령 + `test/glass_test.dart` / Expected: PASS
- [ ] **Step 5: 커밋** — `feat(app): 자동화 홈 네 칸`

### Task 12: 이슈 맡기기 창

**Files:**
- Create: `app/lib/ui/automation/assign_dialog.dart`
- Test: `app/test/automation_assign_dialog_test.dart`

**Interfaces:**
- Consumes: Task 9 의 `issuesOf` · `createIssue` · `assign` · `loadOptions`, `options['bundles']`.
- Produces: `AssignDialog.open(BuildContext, AutomationController)`. 저장소 고르기(마지막 고른 것 기억: `options.repos` 첫 줄) · «있는 이슈 | 새 이슈 쓰기» 전환 · 찾기 칸 · 체크 목록과 표시(«전에 승인함» · «대기열에 있음» · «도는 중» · «PR #n 에 있음», 대기열 · 도는 중 이슈는 체크하지 못한다) · 모델 묶음 · «동시에»(2개 이상일 때만, 1~3) · 단추. 단추 글은 그 저장소에 도는 묶음이 있으면 «n개 대기열에 넣기» 와 스펙 안내 문구, 없으면 «n개 맡기기». 누르면 창을 닫고 홈 탭으로.

- [ ] **Step 1: 실패하는 시험을 쓴다** — 체크 수에 따라 «1개 맡기기» · «2개 맡기기», 바쁜 저장소면 «1개 대기열에 넣기» 와 안내 문구, «만들기» 뒤 새 이슈가 체크된 채 목록에 들어온다, 대기열에 있는 이슈는 체크되지 않는다, 체크 0개면 단추가 꺼진다.
- [ ] **Step 2: 실패를 본다** — Run: `flutter test test/automation_assign_dialog_test.dart` / Expected: FAIL
- [ ] **Step 3: 구현한다** — 저장소 · 모델 고르기는 `direction_start.dart` 와 같은 위젯 모양을 쓴다(복사 대신 작은 공용 위젯으로 뽑아도 된다).
- [ ] **Step 4: 통과를 본다** — Run: `flutter test` (앱 전체) · `dart analyze lib test` / Expected: 모두 PASS, 분석 문제 0
- [ ] **Step 5: 커밋** — `feat(app): 이슈 맡기기 창`

### Task 13: 실제로 확인하고 기록한다

**Files:**
- Create: `docs/automation.md` + `docs/automation.html` — 자동화 쓰는 법(지금 없음). 홈 네 칸, 이슈 맡기기, 대기열, 결정 대기 방향이 자리를 내주는 것, 터미널 `auto` 명령은 남아 있음을 적는다
- 기록: 화면 캡처는 작업 PC 임시 폴더(저장소에 넣지 않음)

- [ ] **Step 1:** 호스트 전체 시험 — Run: `cd host; uv run pytest -q` / Expected: `test_diarize` 2개 외 PASS
- [ ] **Step 2:** 확인용 앱 빌드(`--no-tree-shake-icons`)와 확인용 호스트(포트 8796, 따로 둔 DB)를 띄운다.
- [ ] **Step 3:** 앱에서 `quiet-space-voyage` #68 을 맡긴다. 홈 «지금 도는 것» 에 보이고, 끝까지 돌아 초안 PR 이 열리는지 본다.
- [ ] **Step 4:** 도는 동안 #69 를 맡긴다. «1개 대기열에 넣기» 가 보이고, 앞 묶음이 끝난 뒤 이어서 도는지 본다.
- [ ] **Step 5:** `confirm` 방식 방향 하나를 시작해 승인 대기로 멈추게 하고, 그동안 대기열의 다음 묶음이 시작하는지 본다. 승인한 뒤 그 방향이 다음 차례에 이어 도는지 본다.
- [ ] **Step 6:** 각 단계 화면을 캡처해 목업과 비교한다. `docs/automation.md` 를 쓰고 html 판을 만든다.
- [ ] **Step 7: 커밋** — `docs(automation): 이슈 맡기기 · 대기열 쓰는 법`
