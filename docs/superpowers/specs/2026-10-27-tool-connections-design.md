# 팀원별 작업 도구 연결 — 컨플루언스 · 팀 연결 목록 · 앱에서 토큰 넣기 (설계)

2026-10-27 · 고민혁 · 기획 합의는 이 날 대화

## 왜

AI Agency는 팀원마다 자기가 쓰는 도구(GitHub · Jira · Notion · Confluence · Slack)를 하나씩 연결하고, 매니저가 각자의 도구에 각자의 직군 말로 남긴다. 지금은 세 가지가 모자라다.

1. 컨플루언스를 쓰는 팀원은 연결할 수 없다.
2. 설정 화면은 "내 작업 도구"만 보여 준다. 팀원 각자가 어디에 연결했는지 한눈에 보이지 않는다.
3. 토큰을 `host/.env`에 손으로 넣어야 한다. 비개발자는 할 수 없다.

## 하는 것

| 무엇 | 정한 것 |
|---|---|
| 컨플루언스 연결 | 연결 대상은 스페이스 키. 기록 = 그 스페이스의 페이지, 댓글 = 페이지 댓글, 조회 = 최근 페이지. Jira와 같은 아틀라시안 사이트 주소 · 이메일 · API 토큰을 같이 쓴다(`.env` 이름은 기존 `JIRA_BASE_URL` · `JIRA_EMAIL` · `JIRA_API_TOKEN`) |
| 팀 연결 목록 | 설정의 작업 도구 칸에 프로젝트마다 구성원 · 직군 · 도구 · 연결 대상 · 상태. 내 줄만 고친다 |
| 연결 확인 | 내 연결로 실제 한 번 읽어 "연결됨" 또는 실패 이유를 보여 준다 |
| 앱에서 토큰 넣기 | 도구별 입력칸. 저장은 윈도우 자격 증명 관리자(keyring). 저장한 비밀값은 다시 보여 주지 않고 "저장됨"만. 지우기 가능. `.env` 값도 계속 쓰고, 앱에 저장한 값이 먼저다 |

## 하지 않는 것

- 한 사람이 도구 여러 개를 연결하기(사람마다 하나 그대로)
- 서버 호스트(팀 채팅 공유)에서 개인 토큰 받기: 공용이라 거절한다(403). 서버는 지금처럼 서버 설정을 쓴다
- 토큰을 DB · 파일 · 로그 · 화면에 평문으로 남기기
- 컨플루언스 찾기(비슷한 항목) — 지금 GitHub만 된다는 기존 규칙 그대로

## 구조

- `host/agent_host/credentials.py`(새 파일): `Credentials` — `.env` 값 위에 keyring 값을 얹은 읽기용 Mapping. `save(key, value)` · `delete(key)`. keyring을 못 쓰는 곳(서버 리눅스)은 저장을 거절하고 `.env`만 읽는다.
- `trackers.py`: `ConfluenceTracker`, `KINDS` · `TARGET_HINTS` · `ENV_KEYS`에 confluence, `CREDENTIAL_FIELDS`(도구별 입력칸: 키 · 이름 · 비밀 여부).
- `api.py`: `GET /credentials`(값 대신 저장 여부 · 비밀이 아닌 값만), `PUT /credentials/{kind}`(로컬 호스트만), `POST /projects/{id}/connection/check`. 호스트가 쓰는 `env`를 `Credentials`로 바꾼다.
- 앱: `tools_section.dart`를 팀 연결 목록 + 내 연결 + 토큰 입력으로, `tool_dialog.dart`에 Confluence, `host_client.dart` · `chat_controller.dart`에 새 호출. 토큰 · 연결 확인은 내 PC 호스트(`local`)로 보낸다.

## 확인

- 호스트: 가짜 HTTP로 컨플루언스 요청 모양, 가짜 keyring으로 저장 · 읽기 · 지우기 · 값 숨김, 서버 호스트 거절, 연결 확인 성공 · 실패
- 앱: `flutter test` 위젯 시험(목록 · 내 줄만 편집 · 토큰 칸 "저장됨")
- 실제: 민혁이 아틀라시안 · Notion 계정과 토큰을 직접 만들어 앱에 넣은 뒤, 도구마다 연결 확인과 기록 만들기 한 번
