# 앱 하나로 켜기 구현 계획 (2차)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 앱 실행 파일 하나를 열면 호스트가 창 없이 켜지고, 앱을 끄면 호스트도 끝나며, 실패하면 이유와 다시 시도 단추가 앱에 보인다.

**Architecture:** 앱에 `HostSupervisor`를 두어 `/health` 확인 → `pythonw`로 호스트 실행 → 준비 대기를 맡긴다. 호스트는 부모 프로세스를 감시해 앱이 사라지면 자신과 자식을 끝내고, 기록은 파일로 남긴다.

**Tech Stack:** Flutter(Dart `dart:io`), Python 3.11, FastAPI

**Spec:** [docs/superpowers/specs/2026-11-05-one-click-local-cli-design.md](../specs/2026-11-05-one-click-local-cli-design.md) 의 ③ 단계(7-3)

**이 계획에 넣지 않은 것:** Flutter · Python이 없는 PC용 배포 묶음과 첫 실행 화면(⑤), 서버 켜기 단추(④), 밤샘 작업 중 앱을 꺼도 호스트를 남기는 처리(⑦).

## Global Constraints

- 브랜치 `feat/local-cli-model`에 작업별로 커밋한다. push와 PR은 사용자에게 다시 묻는다.
- 호스트 시험은 `host` 폴더에서 돌리고, 앱 시험은 `app` 폴더에서 `flutter test`로 돌린다.
- `HOST_URL`이 내 PC가 아니면 관리자는 호스트를 띄우지 않는다.
- 다른 프로그램이나 이미 떠 있는 호스트를 끄지 않는다. 앱이 띄운 호스트만 부모 감시로 끝난다.
- `run_host.bat` · `demo-host.bat`은 개발용으로 그대로 동작한다.

## Review Focus

1. **8765 포트를 다른 프로그램이 쓰는 경우.** 끄지 않고 이유를 보여 준다 → Task 2 `다른 프로그램이 포트를 쓰면 띄우지 않고 알린다`.
2. **호스트를 이미 켜 둔 경우(`run_host.bat`).** 하나 더 띄우지 않는다 → Task 2 `이미 떠 있으면 그것을 쓴다`.
3. **호스트가 켜지다 죽는 경우.** 60초를 다 기다리면 이유를 기록 끝부분과 함께 보인다 → Task 2 `제때 켜지지 않으면 기록 끝부분을 보여 준다`.
4. **앱이 강제 종료되는 경우.** 호스트와 CLI 자식이 남지 않는다 → Task 4 실제 확인.
5. **가상환경이 없는 새 PC.** 무엇을 하면 되는지 앱에서 알려 준다 → Task 2 `가상환경이 없으면 할 일을 알려 준다`.

---

### Task 1: 호스트 — 서비스 표시 · 부모 감시 · 기록 파일

**Files:**
- Create: `host/agent_host/parent_watch.py`, `host/tests/test_parent_watch.py`
- Modify: `host/agent_host/api.py`(`/health`), `host/agent_host/__main__.py`, `host/tests/test_api.py`

**Interfaces:**
- Produces:
  - `GET /health` → `{"ok": true, "service": "agent-host"}`
  - `parent_alive(pid: int) -> bool`
  - `watch_parent(pid: int, on_gone: Callable[[], None], alive=parent_alive, every: float = 2.0) -> threading.Thread`
  - `redirect_output(path: Path) -> None` — 표준 출력 · 오류를 파일로 보낸다. 이전 기록은 `.1`로 옮긴다
  - 환경 변수 `AGENT_HOST_PARENT_PID` · `AGENT_HOST_LOG`

- [x] 시험을 쓴다: `/health` 응답, 부모가 사라지면 `on_gone`을 한 번 부름, 살아 있으면 안 부름, 번호가 없거나 잘못되면 감시 안 함, 기록 파일로 출력이 가고 이전 파일을 `.1`로 옮김.
- [x] 실패를 확인한다.
- [x] 구현한다. 끝낼 때는 `taskkill /PID <자기> /T /F`로 자식(CLI · 터널)까지 끝낸다.
- [x] 통과를 확인하고 커밋한다.

### Task 2: 앱 — HostSupervisor

**Files:**
- Create: `app/lib/host/host_supervisor.dart`, `app/test/host_supervisor_test.dart`

**Interfaces:**
- Produces:
  - `enum HostState { checking, starting, ready, failed }`
  - `class HostSupervisor(baseUrl, {probe, start, findHost, readLog, delay, attempts = 60})`
  - `Future<void> ensureRunning()`, 속성 `state` · `message` · `logTail`
  - `String? findHostDir(String exePath, Map<String, String> env)` — `AGENCY_HOST_DIR` → 실행 파일의 상위 폴더에서 `host/agent_host/__main__.py` 찾기

- [x] 시험을 쓴다: `이미 떠 있으면 그것을 쓴다`, `응답이 없으면 띄우고 준비될 때까지 기다린다`, `다른 프로그램이 포트를 쓰면 띄우지 않고 알린다`, `제때 켜지지 않으면 기록 끝부분을 보여 준다`, `가상환경이 없으면 할 일을 알려 준다`, `호스트 폴더를 못 찾으면 알린다`, `내 PC 주소가 아니면 띄우지 않는다`, `실행이 실패하면 이유를 알린다`, `findHostDir는 환경 변수를 먼저 보고 상위 폴더를 찾는다`.
- [x] 실패를 확인한다.
- [x] 구현한다. 실행 파일은 `host/.venv/Scripts/pythonw.exe`, `Process.start(mode: ProcessStartMode.detached)`, 작업 폴더는 `host`, 환경은 `AGENT_HOST_PARENT_PID=<앱 pid>` · `AGENT_HOST_LOG=%LOCALAPPDATA%\AgentHost\host.log`.
- [x] 통과를 확인하고 커밋한다.

### Task 3: 앱에 연결하고 화면 문구 바꾸기

**Files:**
- Modify: `app/lib/state/chat_controller.dart`(`checkHost`), `app/lib/main.dart`, `app/lib/ui/home_page.dart`(연결 안 됨 띠), `app/test/chat_controller_test.dart`, `app/test/home_page_test.dart`

**Interfaces:**
- Consumes: `HostSupervisor`
- Produces: `ChatController(..., supervisor: HostSupervisor?)`, 게터 `hostMessage` · `hostLogTail`

- [x] 시험을 쓴다: `checkHost는 연결 확인 전에 ensureRunning을 부른다`, `실패 이유가 띠에 보이고 자세히에서 기록 끝부분을 본다`, `켜는 중에는 켜는 중 문구가 보인다`.
- [x] 실패를 확인한다.
- [x] 구현한다. 내 PC 호스트 주소(`local` 클라이언트)만 관리한다. 앱 시험의 가짜 호스트는 `supervisor` 없이 지금처럼 돈다.
- [x] 앱 전체 시험을 돌리고 커밋한다.

### Task 4: 실행 파일 만들기와 실제 확인

**Files:**
- Modify: `run_app.bat`(`subst`로 #179 해결, 호스트를 앱이 켠다), `README.md`
- Create: `start_app.bat`(만들어진 앱을 바로 연다. 없을 때만 빌드)

- [x] `run_app.bat`은 개발용으로 늘 빌드하게 두고, 평소 여는 파일 `start_app.bat`을 따로 만든다.
- [x] 빌드한다. Expected: `app\build\windows\x64\runner\Release\agent_desktop.exe`.
- [x] 호스트가 꺼진 상태에서 실행 파일을 연다. Expected: 터미널 창 없음, `/health`가 `agent-host`로 응답.
- [x] 앱을 강제 종료한다. Expected: 약 5초 안에 8765 포트가 비고 호스트 프로세스가 없다.
- [x] `run_host.bat`으로 켠 호스트가 있을 때 앱을 열고 닫는다. Expected: 그 호스트는 살아 있다.
- [x] README를 고치고 커밋한다.
