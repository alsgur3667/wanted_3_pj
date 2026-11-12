# GitHub 에서 가져오기 계획

**목표:** 저장소 메뉴에서 내 GitHub 저장소를 골라 받고(clone), 받은 저장소를 목록에 넣어 바로 고른다.

**방식:** 호스트가 `gh` 로 저장소 목록을 읽고, `gh repo clone` 을 뒤에서 돌린다. 앱은 받는 상태를 1초마다 묻는다. 받을 위치는 «기본 위치 + 저장소 이름» 을 칸에 채워 두고, 받을 때마다 사용자가 바꿀 수 있다.

## 지킬 것 (11/12 사용자 지시)

- 앱에 기본 위치를 미리 넣지 않는다. 정한 적이 없으면 처음 열 때 «받을 기본 위치를 먼저 정해 주세요» 와 «폴더 고르기» 만 보인다.
- 고른 기본 위치는 그 PC 호스트 설정에 저장하고, 창의 «바꾸기» 로 다시 고른다.
- 받을 때마다 «위치 바꾸기» 로 이번 위치를 고른다. 이번 위치를 다음 기본 위치로 쓸지는 «다음에도 이 위치에 받기» 체크로 사용자가 정한다(처음에는 꺼짐).
- 그 자리에 같은 이름의 폴더가 이미 있으면 받지 않고 «이 폴더를 목록에 넣기» 를 권한다.
- 이번에 넣지 않는 것: 받는 중 취소, 서브모듈까지 받기, 브랜치 고르기.

## 작업

| # | 내용 | 파일 | 시험 |
|---|---|---|---|
| 1 | 호스트: `GET /automation/github/repos`, `GET · PUT /automation/clone-root`, `POST /automation/clones`, `GET /automation/clones/{id}`. 받기가 끝나면 저장소 목록에 넣는다 | `host/agent_host/automation_clone.py`(새) · `automation_directions.py`(목록 저장 함수를 밖으로) · `automation_api.py` · `api.py` | `host/tests/test_automation_clone.py`(새) |
| 2 | 앱: 클라이언트 함수 5개, «GitHub 에서 가져오기» 창 | `host_client.dart` · `lib/ui/automation/github_clone.dart`(새) | `app/test/github_clone_test.dart`(새) |
| 3 | 저장소 메뉴 · 목록 관리 창에 «GitHub 에서 가져오기…» 를 더한다 | `repo_picker.dart` | `repo_picker_test.dart` 에 더함 |
| 4 | 안내 문서 · html 판, 확인용 호스트를 다시 켜고 앱을 빌드해 실제로 받아 본다 | `docs/automation.md` · `.html` | 전체 앱 시험 · 호스트 시험 |

각 작업은 시험을 먼저 쓰고 실패를 본 뒤 구현한다.

## 확인 방법

- 앱 시험 전체 · `dart analyze`(42건 기준) · 호스트 `test_automation_clone.py` · `test_automation_api.py`.
- 호스트 코드를 바꿨으므로 확인용 호스트(8796)를 다시 켠다. 앱은 한글 없는 경로의 사본에서 빌드한다.
- 작은 저장소 하나를 실제로 받아 목록에 들어가고 바로 골라지는지 본다. 받은 시험 폴더는 확인 뒤 사용자에게 지울지 묻는다.
