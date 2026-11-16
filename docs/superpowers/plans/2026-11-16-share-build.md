# 공유용 배포본 계획

**목표:** 지인이 Flutter 없이 zip 을 풀고 `시작.bat` 하나로 앱을 쓰고, 앱 안에서 의견 · 진단 정보를 zip 으로 저장해 보내게 한다.

**설계:** [2026-11-16-share-build-design.md](../specs/2026-11-16-share-build-design.md) (11/16 사용자 승인)

## 지킬 것

- 배포본에 `.env` · `.venv` · `tests` · 토큰을 넣지 않는다. 만들 때 zip 목록을 검사하고, 어긋나면 zip 을 지운다.
- `시작.bat` 은 ASCII 글자만 쓴다(cmd 가 한국어 코드 페이지로 읽어 한글이 깨진 적이 있다, 11/13). 한글 안내는 PowerShell 스크립트(`launch.ps1`, UTF-8 BOM)가 보인다.
- 저장 위치 · 폴더는 사용자가 고른다. 이 PC 경로를 기본값으로 두지 않는다.
- 의견 zip 의 기록은 «최선의 가림 + 저장 전 전체 미리 보기». 사용자 폴더 → `~`, `default_masker`, 접속 줄의 쿼리 문자열 지우기.

## 작업

| # | 내용 | 파일 | 시험 |
|---|---|---|---|
| 1 | 호스트: 의견 묶기. `feedback.mask_log(lines, home) -> list[str]`, `feedback.diagnostics(app_version) -> dict`(Windows · Python · Claude CLI · git · gh), `feedback.bundle_files(text, app_version, include_log, log_path) -> dict[str, str]`, `POST /feedback/preview` · `POST /feedback/bundle {text, app_version, include_log, dest}` → `{path}` | `host/agent_host/feedback.py`(새) · `api.py` | `host/tests/test_feedback.py`: 담는 파일 셋 · 사용자 폴더 · 토큰 · 쿼리 가림 · 기록 빼기 · 300줄 · 없는 폴더 422 · zip 이름 |
| 2 | 앱: 의견 창(`FeedbackDialog`: 글 · 미리 보기 · 기록 빼기 · 폴더 고르기 · 저장 · 폴더 열기), 설정 맨 위 «의견 보내기», 호스트가 안 켜진 화면의 «기록 폴더 열기» | `lib/ui/feedback_dialog.dart`(새) · `settings_page.dart` · `account_page.dart` · `api/host_client.dart` · `platform/folder_opener.dart`(새) | `feedback_dialog_test.dart` · `account_page` 시험 |
| 3 | 배포본: `packaging/share/start.bat`(zip 에서 `시작.bat`) · `launch.ps1`(Python 고르기 → 설치 · `설치기록.txt` → 앱 열기, `-DryRun`) · `안내.txt`, `scripts/make_share_zip.py`(깨끗한 커밋 확인 → 가상 드라이브 빌드 → 모으기 → zip → 목록 검사) | `packaging/share/*` · `scripts/make_share_zip.py` · `.gitignore`(`dist/`) | `scripts/tests/test_make_share_zip.py`: 모으기 · 목록 검사. `launch.ps1 -DryRun` 을 가짜 `uv` · `py` · `python` 으로 고르기 순서 확인 |
| 4 | 실제 확인: zip 을 만들어 한글 경로에 풀고 `시작.bat` → 설치 → 앱 → 로컬로 사용하기 → 의견 zip 저장. 안내 문서 · html, README 링크 | `docs/share-build.md` · `.html` · `README.md` | 앱 · 관련 호스트 · scripts 시험 |

## 놓치기 쉬운 것

1. 호스트 기록 파일은 포트별이다(`host.log` · `host-<포트>.log`). 호스트는 자기 `AGENT_HOST_LOG` 를 읽는다. 없으면 «기록 없음» 으로 묶는다.
2. 의견 저장 폴더가 없거나 쓸 수 없으면 → 422 와 이유. 같은 이름 zip 이 있으면 덮지 않고 이름에 초를 더한다.
3. `gh` · `git` · Claude CLI 가 없어도 진단은 «없음» 으로 끝나야 한다(예외로 터지면 안 된다).
4. 배포본 폴더 경로에 한글 · 빈칸이 있어도 `시작.bat` · `launch.ps1` 이 동작한다.
5. 이미 설치된 배포본을 다시 열면 설치를 건너뛰고 바로 앱을 연다.
