# 저장소 · 파일 고르기 개선 계획

**목표:** 경로를 붙여 넣던 네 자리(새 방향 저장소 · 참고 자료, 이슈 맡기기 저장소, 설정 폴더)에 윈도우 선택 창을 붙이고, 저장소 이름을 짧게 보이게 하며, 저장소 목록을 관리할 수 있게 한다.

**방식:** `win32` 패키지(Dart 에서 윈도우 기능을 바로 부르는 패키지, 플러그인이 아니라 개발자 모드 없이 빌드됨)로 윈도우의 선택 창(IFileOpenDialog)을 띄운다. 선택 창은 따로 도는 isolate(Dart 의 작업 스레드)에서 띄워 앱 화면이 멈추지 않게 한다. 저장소 고르기는 화면 세 곳이 같이 쓰는 위젯 하나로 만든다.

**목업:** https://claude.ai/artifact/GpbXksPzEbJf3jey3jWfWG (11/12 사용자 승인, 권장안)

## 지킬 것

- 붙여 넣기는 지우지 않고 작은 링크로 남긴다(경로를 이미 복사해 둔 경우).
- «목록에서 빼기»는 앱 기록만 지운다. 폴더와 GitHub 저장소는 건드리지 않는다.
- 요약 자리(닫힌 저장소 칸 · 메뉴 줄 · 칩)는 줄이고 마우스를 올리면 전체 경로를 보인다. 상세 자리(설정의 폴더 줄 · 목록 관리 창)는 전체 경로를 보인다.
- GitHub 에서 가져오기(clone)는 이번 범위가 아니다. 저장소 메뉴에 항목 하나만 더하면 붙도록 메뉴 항목을 목록으로 만든다.
- 윈도우가 아니면 고르기 단추를 숨기고 붙여 넣기 칸을 바로 보인다.

## 작업

| # | 내용 | 파일 | 시험 |
|---|---|---|---|
| 1 | 호스트: 저장소 목록에 `exists`(폴더가 있는지)를 붙이고, `DELETE /automation/repos` 로 목록에서 뺀다 | `host/agent_host/automation_directions.py` | `host/tests/test_automation_api.py` 2개 |
| 2 | 선택 창: `PathPicker`(폴더 하나 · 파일 여럿) 와 윈도우 구현, 시험용 바꿔 끼우기 | `app/lib/platform/path_picker.dart`(새) · `pubspec.yaml` | 실제 창은 앱에서 띄워 캡처로 확인 |
| 3 | 공용 위젯: 저장소 칸 + 메뉴(`RepoPicker`), 목록 관리 창(`RepoListDialog`), 클라이언트 · 컨트롤러 `removeRepo` | `app/lib/ui/automation/repo_picker.dart`(새) · `host_client.dart` · `automation_controller.dart` | `app/test/repo_picker_test.dart`(새) |
| 4 | 새 방향 창: 저장소 칸을 `RepoPicker` 로, 참고 자료를 칩 + 고르기 단추로 | `direction_start.dart` | `automation_direction_test.dart` 에 더함 |
| 5 | 이슈 맡기기: 머리의 저장소 칸을 `RepoPicker` 로, 저장소가 없을 때 «폴더 고르기» | `assign_view.dart` | `automation_assign_view_test.dart` 에 더함 |
| 6 | 설정 · 파일 정리기: «폴더 고르기» + 붙여 넣기 링크 | `settings_page.dart` | `settings_folders_test.dart`(새) |
| 7 | 안내 문서 · html 판, 앱 빌드 후 실제 선택 창 캡처 확인 | `docs/automation.md` · `.html` | 전체 앱 시험 · 호스트 시험 |

각 작업은 시험을 먼저 쓰고 실패를 본 뒤 구현한다.

## 확인 방법

- 앱 시험 전체 · `dart analyze`(42건 기준) · 호스트 `test_automation_api.py`.
- 확인용 앱을 `--dart-define=HOST_URL=http://127.0.0.1:8796 --dart-define=LOCAL_HOST_URL=http://127.0.0.1:8796 --no-tree-shake-icons` 로 빌드한다.
- 확인용 앱에서 «폴더 고르기»를 눌러 윈도우 선택 창이 뜨는지 캡처하고, Esc 로 닫았을 때 아무것도 바뀌지 않는지 본다.
