# 받기 진행률 · 목록에서 뺄 때 폴더 지우기 계획

**목표:** ① 저장소를 받을 때 지금 단계와 %를 막대로 보인다. ② 목록에서 뺄 때 폴더도 지울지 묻고, 남은 변경이 있으면 알려 주고 폴더 지우기를 막는다.

**설계 승인:** 11/12 사용자, 권장안(A) 그대로.

## 지킬 것

- 진행률은 git 이 `--progress` 로 내보내는 줄(«Receiving objects: 45% (123/273), 1.20 MiB»)을 읽는다. 돌아가는 표시(살아 있다는 신호)는 그대로 두고 막대를 더한다.
- 목록에서 뺄 때 호스트가 먼저 git 상태를 본다: 커밋하지 않은 변경(새 파일 포함), 원격에 올리지 않은 커밋(브랜치별), stash.
- 깨끗하면 «목록에서만 빼기 · 폴더도 지우기 · 닫기». 남은 변경이 있으면 목록을 보이고 «목록에서만 빼기 · 닫기» 만 둔다(커밋 · push 한 뒤 다시 하기).
- 폴더는 윈도우 휴지통으로 보낸다(영구 삭제 아님).
- 상태와 상관없이 지우지 않는 폴더: 호스트가 돌고 있는 폴더와 그 상위, 자동화 작업이 돌거나 대기열에 있는 저장소, git 저장소가 아닌 폴더 · 드라이브 맨 위 · 사용자 폴더.
- 호스트가 지우기 직전에 상태를 다시 본다. 앱이 본 뒤에 바뀌었을 수 있다.

## 작업

| # | 내용 | 파일 | 시험 |
|---|---|---|---|
| 1 | 호스트: git 진행 줄 읽기(`parse_progress`), 받기 상태에 `progress` 를 붙인다 | `host/agent_host/automation_clone.py` | `test_automation_clone.py` 에 더함 |
| 2 | 호스트: `GET /automation/repos/state?path=`, `POST /automation/repos/trash` (휴지통 보내기는 바꿔 끼울 수 있게) | `host/agent_host/automation_repo_state.py`(새) · `automation_api.py` | `test_automation_repo_state.py`(새, 실제 git 저장소로) |
| 3 | 앱: 받기 창에 단계 글 + 막대, «목록에서 빼기» 확인 창 | `github_clone.dart` · `repo_picker.dart` · `host_client.dart` | `github_clone_test.dart` · `repo_picker_test.dart` |
| 4 | 안내 문서 · html 판, 확인용 호스트 재시작 · 앱 빌드, 실제 저장소로 확인 | `docs/automation.md` · `.html` | 전체 앱 · 호스트 시험 |
