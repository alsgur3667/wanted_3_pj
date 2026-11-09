# 사무실 화면 사용 안내

자동화가 지금 무엇을 하는지 한 방 그림으로 보는 화면입니다. 읽기만 하며, 작업을 멈추거나 시작하게 하지 않습니다.

## 여는 법

자동화 API 가 있는 호스트에 연결되어 있으면 사이드바에 «사무실» 이 나타납니다. 누르면 열립니다. API 가 없는 호스트(서버 호스트)에서는 메뉴가 보이지 않습니다.

## A · B 배치와 저장

- A: 사무실 옆에 «상황판»(막힌 이슈 · 진행 · 역할별 지금 하는 일)을 둡니다.
- B: 위에 숫자 카드(진행 중 · 막힘 · 확인 대기 · 끝남 / 전체), 가운데 사무실, 아래에 상세(칩 · 작업 이력 · 실행 정보)를 둡니다.

위쪽 «배치» 상자에서 고르면 `PUT /automation/office-layout` 으로 호스트에 저장되고, 다음에 열 때 `GET /automation/office-layout` 으로 읽어 같은 배치로 그립니다.

## 캐릭터 · 이름표 · 칩 · 카드

- 지금 실행 중인 세션 하나가 캐릭터 하나입니다. 이름표, 칩, 상황판, 카드에는 같은 이름(역할 + 이슈 번호)이 나옵니다.
- 캐릭터나 이름표, 칩을 누르면 카드가 열려 역할 · 상태 · 관측 시각 · 이슈를 보여 줍니다. 빈 바닥을 누르면 닫힙니다.
- 카드의 «작업 이력 · 상세» 를 누르면 자동화 화면으로 넘어가 그 이슈의 기록이 열립니다.

## 연출은 화면 연출일 뿐

문에서 걸어 들어오기, 걷기, 일시정지 같은 움직임은 보기 좋게 한 연출입니다. 실제 작업의 순서나 시각, 제어를 뜻하지 않습니다. 실제 상태는 카드와 숫자에서 읽으세요.

## 숫자는 지금 실행만 센다

숫자 카드 · 상황판의 진행 중 · 막힘 · 확인 대기 · «끝남/전체» 는 지금 실행 것만 셉니다. 앞선 실행에서 끝난 이슈(막혔다가 끝난 것 포함)와 다른 곳(`elsewhere`)의 이슈는 세지 않습니다. 실행이 끝났으면 진행 중 · 막힘은 0 입니다.

## 읽는 API

모두 호스트의 `/automation/...` 입니다.

- `GET /automation/summary`
- `GET /automation/runs/{id}` · `GET /automation/runs/{id}/report`
- `GET /automation/jobs/{id}` · `.../problems` · `.../tools`
- `GET /automation/view`
- `GET /automation/directions` · `GET /automation/directions/{id}`
- `GET /automation/office-layout` · `PUT /automation/office-layout` (저장하는 것은 배치 한 글자뿐)

## 출처와 제3자 고지

사무실 그림은 원본 `office.js` (MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 그렸습니다.

고지 전문은 `app/assets/licenses/office_js_LICENSE.txt` 에 있습니다. 앱이 시작할 때 Flutter 라이선스 목록(`LicenseRegistry`)에 `office.js` 로 등록되어, Flutter 표준 라이선스 화면에 나옵니다. 다만 지금 앱 메뉴에는 그 화면을 여는 단추가 없습니다. 단추를 넣는 일은 따로 정할 일입니다.
