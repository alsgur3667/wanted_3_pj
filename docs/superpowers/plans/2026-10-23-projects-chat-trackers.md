# 구현 계획 — 계정 · 프로젝트 · 팀 채팅 · 보관소 연결 · 진행 보고

설계: [specs/2026-10-23-projects-chat-trackers-design.md](../specs/2026-10-23-projects-chat-trackers-design.md). 사용자 지시로 단계마다 보고하지 않고 끝까지 진행한 뒤 한 번에 보고한다. 각 작업은 시험을 먼저 쓴다.

| # | 작업 | 파일 | 확인 |
|---|---|---|---|
| 1 | 계정 · 프로젝트 · 구성원 표, 데모 시드, 프로젝트별 채널 · 팀 채팅, 메시지 작성자 | `store.py` | `test_store.py` |
| 2 | 프로젝트 맥락 지시문, LLM용 메시지 변환(작성자 → «[이름] 말»), `ToolContext.project` · `services` | `orchestrator.py` · `spec.py` · 새 `project.py` | `test_orchestrator.py` · `test_project.py` |
| 3 | API: `/accounts` · `/projects` · 채널 · `/trackers`, 메시지 작성자, 팀 채팅 `@매니저` | `api.py` | `test_api.py` |
| 4 | 보관소 어댑터 GitHub · Notion · Jira | 새 `trackers.py` | `test_trackers.py`(가짜 HTTP) |
| 5 | «작업 보관소» 에이전트: `list_tasks` · `create_task` · `send_progress_report` | 새 `agents/tracker/agent.py`, 프리셋 | `test_tracker_agent.py` |
| 6 | 앱: 계정 고르기, 프로젝트 → 채널 사이드바, 프로젝트 창, 팀 채팅, 작성자 표시, 3초 새로고침, 팀 설정 칸 제거 | `host_client.dart` · `chat_controller.dart` · `timeline.dart` · `home_page.dart` · 새 `account_page.dart` · `project_dialog.dart` | `flutter test` · `flutter analyze` |
| 7 | 전체 확인: `pytest`, `flutter test`, 웹 빌드로 창 두 개 확인, `.env.example` 빈칸 확인 | | |
