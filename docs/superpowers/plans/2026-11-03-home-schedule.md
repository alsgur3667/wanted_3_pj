# 홈 "프로젝트 일정" 칸 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 홈에 현재 프로젝트의 GitHub 마일스톤을 개발자 · 비개발자 화면으로 보여 주고, 앱에서 일정 만들기 · 고치기 · 할 일 넣기 · AI 순서 제안과 정하기를 할 수 있게 한다.

**Architecture:** 호스트에 LLM 없는 순수 함수(`schedule.py`)와 GitHub 호출(`GitHubTracker` 메서드), 둘을 묶는 `ScheduleService`(`schedule_service.py`)를 두고 `api.py`에 `/projects/{id}/schedule` 경로를 더한다. 앱은 `host_client.dart`에 호출을 더하고, 새 위젯 `schedule_section.dart`를 `home_view.dart`에 끼운다.

**Tech Stack:** Python 3 · FastAPI · pytest(가짜 HTTP · `FakeLLM`), Flutter · flutter_test(`FakeHost`)

**Spec:** [docs/superpowers/specs/2026-11-03-home-schedule-design.md](../specs/2026-11-03-home-schedule-design.md)

## Global Constraints

- 작업은 최신 `origin/main`에서 딴 브랜치 `feat/home-schedule`에서 한다. 지금 작업 폴더에는 커밋하지 않은 덱 파일이 있으므로 별도 작업 폴더(git worktree)를 쓴다.
- 커밋은 실행을 시작할 때 사용자가 허락한 경우에만 과제마다 한다. push · PR은 따로 요청받았을 때만 한다(AGENTS.md).
- `flow.py` · `orchestrator.py` · `docs/testing/scenarios.md`는 고치지 않는다.
- 원본은 GitHub 마일스톤 하나다. 다른 도구(Notion · Jira 등)의 일정은 다루지 않는다.
- 비개발자에게 가는 글은 `plainwords.report_jargon`이 빈 목록이어야 하고, `#숫자`와 버전 번호가 없어야 한다.
- 우선순위 라벨 이름은 `우선 1`, `우선 2`, … 이다(띄어쓰기 한 칸).
- 진행 숫자는 `milestone_issues`로 받은 이슈(PR 제외)를 세어 만든다. 마일스톤의 `open_issues` · `closed_issues`는 쓰지 않는다.
- 한 줄 상태: 70% 이상 "거의 다 됐어요", 30% 이상 "절반쯤 왔어요", 그 아래 "이제 시작 단계예요". 할 일이 0개면 "이제 시작 단계예요".
- 마감 배지: 지났으면 "마감이 지났어요", 0~7일 남으면 "마감 N일 남음"(0일이면 "마감 0일 남음" 대신 "오늘 마감"), 그 밖에는 "진행 중". 마감일이 없으면 "진행 중".
- 날짜는 한국 시간 기준으로 센다. GitHub `due_on`은 앞 10자(`YYYY-MM-DD`)만 날짜로 쓰고, 보낼 때는 `YYYY-MM-DDT12:00:00Z`로 보낸다(어느 시간대에서도 날짜가 바뀌지 않게).
- 버전 번호 정규식: `^(?:v\d+(?:\.\d+)*|\d+(?:\.\d+)+)(?=[\s\-:·]|$)\s*[-:·]?\s*` (버전은 앞에 v가 있거나 점이 있어야 한다. "11월 출시"는 버전이 아니다)
- 화면 문구는 설계서의 표 문구를 그대로 쓴다. 겹화살괄호(«»)는 쓰지 않는다.

## Review Focus

1. 마감일이 없는 마일스톤: 목록 맨 뒤에 놓고, 개발자 화면은 "마감일 없음", 비개발자 화면은 "마감일이 아직 없어요"를 보여 준다. 오류가 나면 안 된다(Task 1 · 4 테스트).
2. 이름 전체가 버전 번호인 마일스톤(`v2.0`): 쉬운 이름이 빈 문자열이 되면 안 된다. 그때는 원래 이름을 그대로 쓴다(Task 1 테스트).
3. 순서 제안 응답이 JSON이 아니거나 코드 블록(```json)으로 감싸여 온다: 감싼 것은 벗겨 읽고, 못 읽으면 "제안을 만들지 못했어요"로 끝난다(Task 4 테스트).
4. 순서를 정할 때 이미 다른 일정의 `우선 N` 라벨이 붙은 이슈: 이 일정의 이슈에서만 라벨을 떼고 붙인다. 다른 일정 이슈는 건드리지 않는다(Task 4 테스트).
5. 구성원이 아닌 계정이 일정 경로를 부른다: 403. 다른 프로젝트 일정을 고치지 못한다(Task 5 테스트).

---

### Task 1: 쉬운 말 순수 함수

**Files:**
- Create: `host/agent_host/schedule.py`
- Test: `host/tests/test_schedule.py`

**Interfaces:**
- Produces:
  - `plain_name(title: str) -> str` — 버전 번호를 뗀 이름. 다 떼면 빈 문자열이 되면 원래 이름
  - `version_prefix(title: str) -> str` — 뗀 앞부분(`"v1.2 "`), 없으면 `""`
  - `restore_prefix(old_title: str, new_plain: str) -> str` — `version_prefix(old_title) + new_plain`
  - `days_left(due_on: str | None, today: date) -> int | None`
  - `dev_due(due_on: str | None, today: date) -> str` — `"11/10 마감 · D-8"`, 지나면 `"11/01 마감 · D+2"`, 오늘이면 `"D-day"`, 없으면 `"마감일 없음"`
  - `plain_due(due_on: str | None) -> str` — `"11월 10일(월)까지"`, 없으면 `"마감일이 아직 없어요"`
  - `badge(due_on: str | None, today: date) -> str` — Global Constraints의 마감 배지
  - `status_line(closed: int, total: int) -> str` — Global Constraints의 한 줄 상태
  - `priority_of(labels: list[str]) -> int | None` — `우선 N` 라벨의 N
  - `sort_items(items: list[dict]) -> list[dict]` — 각 dict는 `number`, `labels`를 가진다. 우선순위 오름차순, 없는 것은 뒤에 번호순
  - `sort_milestones(ms: list[dict]) -> list[dict]` — `due_on` 오름차순, 없는 것은 뒤
  - `today_kst() -> date`

- [ ] **Step 1: 실패하는 테스트 쓰기**

```python
from datetime import date
from agent_host.schedule import *

T = date(2026, 11, 2)

def test_쉬운_이름은_버전_번호를_뗀다():
    assert plain_name("v1.2 결제 개선") == "결제 개선"
    assert plain_name("1.3 - 주문 내역 개편") == "주문 내역 개편"
    assert plain_name("v2.0") == "v2.0"
    assert plain_name("결제 개선") == "결제 개선"

def test_고칠_때_버전_번호를_다시_붙인다():
    assert restore_prefix("v1.2 결제 개선", "결제 고치기") == "v1.2 결제 고치기"
    assert restore_prefix("결제 개선", "결제 고치기") == "결제 고치기"

def test_마감_표시():
    due = "2026-11-10T07:00:00Z"
    assert dev_due(due, T) == "11/10 마감 · D-8"
    assert plain_due(due) == "11월 10일(월)까지"
    assert badge(due, T) == "진행 중"          # 8일 남음
    assert badge("2026-11-09T00:00:00Z", T) == "마감 7일 남음"
    assert badge("2026-11-02T00:00:00Z", T) == "오늘 마감"
    assert badge("2026-11-01T00:00:00Z", T) == "마감이 지났어요"
    assert dev_due(None, T) == "마감일 없음" and plain_due(None) == "마감일이 아직 없어요" and badge(None, T) == "진행 중"

def test_한_줄_상태_경계():
    assert status_line(7, 10) == "거의 다 됐어요"
    assert status_line(3, 10) == "절반쯤 왔어요"
    assert status_line(2, 10) == "이제 시작 단계예요"
    assert status_line(0, 0) == "이제 시작 단계예요"

def test_정렬():
    items = [{"number": 5, "labels": []}, {"number": 9, "labels": ["우선 2"]}, {"number": 3, "labels": []},
             {"number": 7, "labels": ["bug", "우선 1"]}]
    assert [i["number"] for i in sort_items(items)] == [7, 9, 3, 5]
    ms = [{"number": 1, "due_on": None}, {"number": 2, "due_on": "2026-11-20T00:00:00Z"},
          {"number": 3, "due_on": "2026-11-10T00:00:00Z"}]
    assert [m["number"] for m in sort_milestones(ms)] == [3, 2, 1]
```

- [ ] **Step 2: 실패 확인** — `cd host && .venv/Scripts/python -m pytest tests/test_schedule.py -q` → ImportError
- [ ] **Step 3: `schedule.py`에 위 함수 구현** — 요일은 `"월화수목금토일"[d.weekday()]`, `today_kst()`는 `datetime.now(ZoneInfo("Asia/Seoul")).date()`
- [ ] **Step 4: 통과 확인** — 같은 명령 → 모두 PASS
- [ ] **Step 5: 커밋** — `feat(schedule): 일정 쉬운 말 · 정렬 순수 함수`

### Task 2: GitHub 마일스톤 호출

**Files:**
- Modify: `host/agent_host/trackers.py` (`GitHubTracker`)
- Test: `host/tests/test_trackers.py`

**Interfaces:**
- Produces (모두 `GitHubTracker` 메서드, 오류는 `_call`대로 `TrackerError`):
  - `list_milestones() -> list[dict]` — `GET /milestones?state=open&per_page=50`. dict 키: `number, title, description, due_on, url`
  - `milestone_issues(number: int) -> list[dict]` — `GET /issues?milestone={n}&state=all&per_page=100`, PR 제외. dict 키: `number, title, body, state("open"|"closed"), labels(list[str]), assignee(str|None), url`
  - `open_issues_without_milestone() -> list[dict]` — `GET /issues?milestone=none&state=open&per_page=100`, PR 제외, 키는 위와 같음
  - `create_milestone(title: str, due_on: str | None, description: str) -> dict`
  - `update_milestone(number: int, title: str, due_on: str | None, description: str) -> dict` — `PATCH`
  - `set_milestone(issue: int, milestone: int) -> None` — `PATCH /issues/{issue}` `{"milestone": n}`
  - `set_priority(issue: int, labels: list[str], rank: int | None) -> None` — 지금 라벨에서 `우선 N`을 모두 빼고, `rank`가 있으면 `우선 {rank}`를 더해 `PUT /issues/{issue}/labels` `{"labels": [...]}`로 한 번에 바꾼다
- `due_on` 입력은 `"YYYY-MM-DD"`이고 보낼 때 `T12:00:00Z`를 붙인다. `None`이면 `null`을 보낸다.

- [ ] **Step 1: 실패하는 테스트 쓰기** — `FakeHttp` 사용
  - `test_GitHub_마일스톤_목록과_이슈는_PR을_뺀다`: `/issues?milestone=1` 응답에 `pull_request` 항목이 있으면 결과에서 빠지고, `labels`가 `["우선 1"]`처럼 이름 목록이며 `assignee`가 `"hyunwoo"`
  - `test_GitHub_마일스톤_만들기와_고치기_요청_모양`: `create_milestone("결제 개선", "2026-11-10", "")` 요청 본문이 `{"title": "결제 개선", "due_on": "2026-11-10T12:00:00Z", "description": ""}`, `update_milestone(3, ..., None, ...)`는 `PATCH .../milestones/3`에 `"due_on": None`
  - `test_GitHub_우선_라벨은_바꿔_단다`: `set_priority(14, ["bug", "우선 3"], 1)` → `PUT .../issues/14/labels` 본문 `{"labels": ["bug", "우선 1"]}`; `rank=None`이면 `{"labels": ["bug"]}`
- [ ] **Step 2: 실패 확인** — `pytest tests/test_trackers.py -q -k 마일스톤 or 우선` → AttributeError
- [ ] **Step 3: 메서드 구현**
- [ ] **Step 4: 통과 확인** — `pytest tests/test_trackers.py -q` 전체 PASS
- [ ] **Step 5: 커밋** — `feat(trackers): GitHub 마일스톤 · 우선 라벨 호출`

### Task 3: 쉬운 제목 저장 자리

**Files:**
- Modify: `host/agent_host/store.py` (스키마에 표 하나, 메서드 둘)
- Test: `host/tests/test_store.py`

**Interfaces:**
- Produces:
  - 표 `plain_titles (repo TEXT, number INTEGER, title TEXT, plain TEXT, PRIMARY KEY (repo, number))`
  - `Store.plain_title(repo: str, number: int, title: str) -> str | None` — 저장된 `title`이 지금 제목과 같을 때만 `plain`을 돌려준다
  - `Store.save_plain_title(repo: str, number: int, title: str, plain: str) -> None` — 덮어쓴다

- [ ] **Step 1: 실패하는 테스트** — `test_쉬운_제목은_원래_제목이_같을_때만_꺼낸다`: 저장 후 같은 제목이면 값, 제목이 바뀌면 `None`, 다시 저장하면 새 값
- [ ] **Step 2: 실패 확인** — `pytest tests/test_store.py -q -k 쉬운_제목`
- [ ] **Step 3: 구현** — 기존 `CREATE TABLE IF NOT EXISTS` 묶음에 더한다
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `feat(store): 비개발자용 쉬운 제목 저장`

### Task 4: ScheduleService — 화면 데이터 · 쉬운 제목 · 순서

**Files:**
- Create: `host/agent_host/schedule_service.py`
- Modify: `host/agent_host/project.py` (`Workspace.schedule_tracker`)
- Test: `host/tests/test_schedule_service.py`

**Interfaces:**
- Consumes: Task 1 함수 전부, Task 2 메서드, Task 3 메서드, `llm.LLM.stream`, `plainwords.report_jargon` · `plain_note`
- Produces:
  - `Workspace.schedule_tracker(project: dict) -> GitHubTracker | None` — `tracker == "github"`이고 `target`이 있는 구성원 저장소 중 이름순 첫 번째. 없으면 `None`, 토큰 오류는 `TrackerError`
  - `class ScheduleService(store: Store, llm: LLM)`
    - `view(tracker, role: str, today: date) -> dict` — 반환 `{"milestones": [...], "plain_pending": bool}`. 마일스톤 하나: `number, title, url, due_on, due_text, badge, closed, total, percent, items`. `role == "non_dev"`이면 `title`은 `plain_name`, `due_text`는 `plain_due`, `status`(한 줄 상태)를 더하고 `url`은 빼며, 항목의 `title`은 쉬운 제목(없으면 `plain_note(title)`)이다. 개발자는 `due_text = dev_due`. `items`는 열린 이슈만 `sort_items` 순서로 담고, 항목 키는 `number, title, assignee, priority`. 비개발자 항목에는 `number`도 담되 앱은 보여 주지 않는다(순서 저장에 쓴다)
    - `async fill_plain_titles(repo: str, issues: list[dict]) -> None` — 저장된 게 없는 제목만 LLM에 한 번에 보내 JSON `{"번호": "쉬운 제목"}`을 받는다. `report_jargon`을 통과한 것만 저장한다. 실패는 기록만 하고 넘어간다
    - `async suggest_order(tracker, number: int, role: str) -> dict` — 반환 `{"ok": True, "items": [{"number", "title", "reason"}]}` 또는 `{"ok": False, "message": "제안을 만들지 못했어요. 직접 순서를 정할 수 있어요."}`. 열린 이슈가 10개를 넘으면 `sort_items` 앞 10개만 보내고 나머지를 뒤에 붙인다(그 항목의 `reason`은 `""`). 응답에서 ```` ```json ```` 감싸기를 벗긴다. 보낸 번호가 모두 정확히 한 번씩 없으면 실패. 비개발자면 `report_jargon`에 걸린 `reason`은 `""`로 비운다
    - `apply_order(tracker, number: int, issue_numbers: list[int]) -> None` — 그 일정의 열린 이슈 번호 집합과 `issue_numbers`가 같지 않으면 `ValueError`. 순서대로 `set_priority(n, labels, i+1)`
  - LLM 호출 meta: `{"task": "schedule_plain"}` · `{"task": "schedule_order"}`

- [ ] **Step 1: 실패하는 테스트** — `FakeHttp` + `FakeLLM` + 임시 `Store`
  - `test_두_화면의_숫자가_같다`: 같은 가짜 응답(이슈 3 닫힘 · 2 열림 · PR 1)으로 `view(..., "dev")`와 `view(..., "non_dev")`의 `closed, total, percent`가 `(3, 5, 60)`으로 같다
  - `test_비개발자_화면에는_번호와_버전과_용어가_없다`: 비개발자 결과를 JSON으로 만든 문자열의 화면용 칸(`title`, `due_text`, `badge`, `status`, 항목 `title`)에 `#\d`, `v1.2`, `report_jargon` 걸림이 없다
  - `test_마감일_없는_일정은_뒤에_오고_문구가_있다` (Review Focus 1)
  - `test_쉬운_제목은_용어가_없을_때만_저장한다`: LLM이 `{"14": "쿠폰 금액 문제", "17": "PR 고치기"}`를 주면 14만 저장, `plain_pending`은 저장 전 `True`, 저장 후 다시 `view`하면 `False`
  - `test_순서_제안_검사`: 번호 빠짐 → 실패, 중복 → 실패, ```` ```json [...] ``` ```` 감싸기 → 성공(Review Focus 3), JSON 아님 → 실패, 12개 일정 → LLM에 보낸 번호가 10개이고 결과는 12개
  - `test_순서_정하기는_이_일정_이슈의_라벨만_바꾼다` (Review Focus 4): 다른 이슈 번호가 섞이면 `ValueError`, 정상이면 `PUT .../labels`가 그 일정 이슈에만 간다
  - `test_schedule_tracker는_GitHub_구성원_저장소_이름순_첫번째`: 구성원 둘(`o/zeta`, `o/alpha`) → `o/alpha`, 없으면 `None`
- [ ] **Step 2: 실패 확인** — `pytest tests/test_schedule_service.py -q`
- [ ] **Step 3: 구현** — 지시문은 짧게: 쉬운 제목은 "개발을 모르는 사람이 읽는 한 줄, 번호 · 코드 이름 · 영어 약어 없이", 순서는 "마감일과 할 일 내용을 보고 먼저 할 순서, 이유는 한 문장"
- [ ] **Step 4: 통과 확인** — 위 명령 + `pytest tests/test_project.py -q`
- [ ] **Step 5: 커밋** — `feat(schedule): 일정 화면 데이터 · 쉬운 제목 · 순서 제안`

### Task 5: 호스트 API 경로

**Files:**
- Modify: `host/agent_host/api.py` (`create_app` 안, `/projects/{project_id}/connection/check` 근처)
- Test: `host/tests/test_api_schedule.py`

**Interfaces:**
- Consumes: Task 4 전부
- Produces (요청 본문은 pydantic 모델):
  - `GET /projects/{id}/schedule` → `ScheduleService.view(...)`. `plain_pending`이면 `asyncio.create_task(fill_plain_titles(...))`. 저장소가 없으면 `{"milestones": [], "plain_pending": false, "message": "개발자가 GitHub 저장소를 연결하면 일정이 여기에 보입니다."}`, `TrackerError`면 `{"milestones": [], "plain_pending": false, "message": str(e), "error": true}`
  - `POST /projects/{id}/schedule` `{title, due_on: str|None, description=""}` → 201, 만든 마일스톤
  - `PUT /projects/{id}/schedule/{number}` 같은 본문. 계정이 비개발자면 `restore_prefix(지금 이름, title)`로 저장
  - `GET /projects/{id}/schedule/candidates` → `open_issues_without_milestone()`(비개발자면 제목을 쉬운 제목 또는 `plain_note`로)
  - `POST /projects/{id}/schedule/{number}/items` `{issue_numbers: list[int]}`
  - `POST /projects/{id}/schedule/{number}/order/suggest`
  - `PUT /projects/{id}/schedule/{number}/order` `{issue_numbers: list[int]}`. `ValueError` → 422
  - 공통: `account_or_401`, 구성원이 아니면 403, 쓰는 경로의 `TrackerError` → 502 `{"detail": 메시지}`, 제목이 비면 422
- `GET .../candidates`는 설계서 표에 없지만 "할 일 넣기"의 목록에 필요해서 더한다.

- [ ] **Step 1: 실패하는 테스트** — `test_api.py`의 `make_client(tmp_path, http=FakeHttp(...), env={"GITHUB_TOKEN": "t"})`와 `as_("hyunwoo")`를 가져다 쓴다. 프로젝트는 API로 만들고 `PUT /connection`으로 `github o/r`을 건다
  - `test_일정_읽기는_역할별로_다르다`: hyunwoo는 `v1.2 결제 개선`, jisoo는 `결제 개선`
  - `test_저장소가_없으면_안내_문구`
  - `test_비개발자가_고치면_버전_번호가_남는다`: jisoo가 `{"title": "결제 고치기"}` → GitHub `PATCH` 본문 title `v1.2 결제 고치기`
  - `test_구성원이_아니면_403` (Review Focus 5)
  - `test_순서_정하기_잘못된_번호는_422`
  - `test_GitHub_오류는_502와_메시지`
- [ ] **Step 2: 실패 확인** — `pytest tests/test_api_schedule.py -q`
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — `pytest -q` 전체(기존 테스트 깨짐 없음)
- [ ] **Step 5: 커밋** — `feat(api): 프로젝트 일정 경로`

### Task 6: 앱 — 일정 칸 보기

**Files:**
- Modify: `app/lib/api/host_client.dart`
- Create: `app/lib/ui/schedule_section.dart`
- Modify: `app/lib/ui/home_view.dart` (바로 시작 카드 `Wrap`과 "최근 대화" 사이)
- Test: `app/test/schedule_section_test.dart`, `app/test/chat_controller_test.dart`의 `FakeHost`에 `/schedule` 응답 추가

**Interfaces:**
- Consumes: Task 5 경로
- Produces:
  - `HostClient.schedule(String projectId) -> Future<Map<String, dynamic>>`
  - `HostClient.createSchedule(String projectId, {required String title, String? dueOn, String description = ''})`
  - `HostClient.updateSchedule(String projectId, int number, {...같은 인자})`
  - `HostClient.scheduleCandidates(String projectId) -> Future<List<dynamic>>`
  - `HostClient.addScheduleItems(String projectId, int number, List<int> issueNumbers)`
  - `HostClient.suggestOrder(String projectId, int number) -> Future<Map<String, dynamic>>`
  - `HostClient.saveOrder(String projectId, int number, List<int> issueNumbers)`
  - `class ScheduleSection extends StatefulWidget { ScheduleSection({required ChatController ctrl}) }` — `ctrl.project`가 없으면 `SizedBox.shrink()`. 역할은 `ctrl.me?['role']`
- 그리는 것: 설계서 "두 화면" 표. 개발자 화면 마감 글씨는 `badge`가 "진행 중"이 아니면 붉은색, 비개발자 배지는 같은 조건에서 붉은 배지. 남은 할 일은 3개까지, 넘으면 "N개 더 보기". 개발자 항목은 `#14 제목 · 담당`, 앞에 우선순위 숫자. 비개발자 항목은 제목 + `(현우님이 맡음)` / `(아직 맡은 사람 없음)`. `plain_pending`이면 5초 뒤 한 번만 다시 읽는다. `message`가 있으면 그 문구, `error`면 "설정 열기" 버튼(`openSettings` 콜백은 `HomeView`가 이미 가진 것을 넘긴다)

- [ ] **Step 1: 실패하는 위젯 테스트**
  - `개발자 화면은 마일스톤 이름과 이슈 번호를 보여 준다`: `find.text('v1.2 결제 개선')`, `find.textContaining('#14')`, `find.text('GitHub에서 열기')`
  - `비개발자 화면에는 번호와 버전이 없다`: `find.text('결제 개선')`, `find.textContaining('#')` 없음, `find.textContaining('v1.2')` 없음, `find.text('거의 다 됐어요')`
  - `두 화면의 숫자가 같다`: 개발자 `닫힘 9 · 열림 3 (75%)`, 비개발자 `할 일 12개 중 9개 끝남 · 3개 남음`
  - `할 일이 4개 이상이면 3개만 보이고 더 보기`
  - `저장소가 없으면 안내 문구만 보인다`
- [ ] **Step 2: 실패 확인** — `cd app && flutter test test/schedule_section_test.dart`
- [ ] **Step 3: 구현** — 색은 `context.colors`(`c.text`, `c.muted`, `c.accent`, `c.card`, `c.border`), 카드 모양은 `_StartCard`와 맞춘다
- [ ] **Step 4: 통과 확인** — `flutter test` 전체 + `flutter analyze` 경고 없음
- [ ] **Step 5: 커밋** — `feat(app): 홈 프로젝트 일정 칸`

### Task 7: 앱 — 만들기 · 고치기 · 할 일 넣기 · 순서 정하기

**Files:**
- Modify: `app/lib/ui/schedule_section.dart` (입력창 · 순서 창은 같은 파일 안 비공개 위젯)
- Test: `app/test/schedule_section_test.dart`

**Interfaces:**
- Consumes: Task 6의 `HostClient` 메서드
- 버튼: 칸 위 "새 일정", 카드마다 "고치기" · "할 일 넣기" · "순서 정하기". 두 화면 모두 같은 버튼을 보인다
- 입력창: 이름(필수) · 마감일(`showDatePicker`, 지우기 가능) · 설명. 비개발자 "고치기"는 쉬운 이름을 채워서 연다. 저장 실패 시 창을 닫지 않고 서버 `detail`을 창 안에 보인다. 성공하면 닫고 다시 읽는다
- 순서 창: 열 때 `suggestOrder`. 성공하면 제안 순서와 이유, 실패하면 `message`와 지금 순서. `ReorderableListView`로 끌어서 바꾼다. "이 순서로 정하기"를 누를 때만 `saveOrder`
- 할 일 넣기 창: `scheduleCandidates` 목록에 체크박스, "넣기"로 `addScheduleItems`

- [ ] **Step 1: 실패하는 위젯 테스트**
  - `새 일정을 만들면 POST 후 다시 읽는다`: `FakeHost`가 받은 요청에 `POST /projects/p1/schedule` 본문 `title`이 있고 그 뒤 `GET .../schedule`이 한 번 더 온다
  - `저장이 실패하면 창이 남고 이유가 보인다`: 502 `{"detail": "권한이 없다"}` → `find.text('권한이 없다')`
  - `순서 창은 제안을 보여 주고 정하기 전에는 저장하지 않는다`: 창을 연 뒤 `PUT .../order` 없음, "이 순서로 정하기" 후 본문 `issue_numbers`가 제안 순서
  - `제안이 실패해도 직접 순서를 정할 수 있다`
- [ ] **Step 2: 실패 확인** — `flutter test test/schedule_section_test.dart`
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — `flutter test` 전체 + `flutter analyze`
- [ ] **Step 5: 커밋** — `feat(app): 일정 만들기 · 고치기 · 순서 정하기`

### Task 8: 실제 확인

- [ ] **Step 1:** 호스트 `pytest -q`, 앱 `flutter test` 전체 통과를 다시 확인한다
- [ ] **Step 2:** 시연 저장소에 테스트용 마일스톤을 앱에서 만들고, 마감일을 고친 뒤 GitHub 화면(`gh api repos/<repo>/milestones`)에서 바뀐 것을 본다. 개발자 · 비개발자 계정으로 각각 홈을 열어 화면을 캡처한다. 시험이 끝나면 만든 마일스톤을 지울지 사용자에게 묻는다
- [ ] **Step 3:** 순서 제안을 실제 모델로 한 번 돌려 보고 결과와 걸린 시간을 기록한다
