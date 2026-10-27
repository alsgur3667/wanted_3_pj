# 팀원별 작업 도구 연결 — 작업 계획

설계: `docs/superpowers/specs/2026-10-27-tool-connections-design.md`

| 순서 | 작업 | 파일 | 시험 |
|---|---|---|---|
| 1 | `Credentials`: `.env` 위에 keyring을 얹은 Mapping, 저장 · 지우기 · 쓸 수 있는지 | `host/agent_host/credentials.py`, `host/requirements.txt`(keyring) | `host/tests/test_credentials.py` — 가짜 keyring으로 저장 값이 `.env`보다 먼저, 지우면 `.env`로, keyring 없으면 저장 거절 |
| 2 | `ConfluenceTracker` · confluence 종류 · 도구별 입력칸 표 | `host/agent_host/trackers.py` | `host/tests/test_trackers.py` — 페이지 만들기 · 댓글 · 최근 페이지 요청 모양, 스페이스 키 대문자, 토큰 없으면 이유 |
| 3 | API: 토큰 조회 · 저장(로컬만) · 연결 확인, 호스트 `env`를 `Credentials`로 | `host/agent_host/api.py`, `host/agent_host/__main__.py`(필요하면) | `host/tests/test_api_credentials.py` — 비밀값이 응답에 없음, 모르는 키 거절, 서버 호스트 403, 연결 확인 성공 · 실패 메시지 |
| 4 | 앱: 팀 연결 목록 · 내 줄 편집 · 연결 확인 · 토큰 입력, 도구 고르기 창에 Confluence | `app/lib/ui/tools_section.dart`, `tool_dialog.dart`, `api/host_client.dart`, `state/chat_controller.dart` | `app/test/tools_section_test.dart` — 구성원 줄, 다른 사람 줄은 편집 없음, 토큰 칸은 값 대신 "저장됨" |
| 5 | 전체 시험 · 앱 빌드 · 화면 확인 | — | `pytest` · `flutter test` · 앱 실행 화면 |
| 6 | 실제 계정 확인(민혁이 토큰을 앱에 넣은 뒤) | — | 도구마다 연결 확인 · 기록 만들기 한 번 |

지킬 것: 토큰 값은 응답 · 로그 · 시험 출력에 남기지 않는다. 커밋은 민혁이 말할 때만 한다.
