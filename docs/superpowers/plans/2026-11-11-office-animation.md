# 사무실 화면 움직임 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 사무실 탭이 원본(Agent Office `office.js`)처럼 움직인다. 1단계는 시계 · 일하는 사람 동작 · 말풍선 · 소품, 2단계는 쉬는 사람 · 걷기 · 고양이 · 탁구공.

**Architecture:** 방 위젯 하나에 `Ticker` 시계를 두고 그림에는 «지금 시각» 만 넘긴다. 2단계에서는 사람 위치 · 하는 일을 화면과 떨어진 «연출 상태»(`OfficeStage`)가 계산하고, 그림은 그 결과(`ActorView` 목록)를 그린다. 누가 일하고 누가 쉬는지는 지금처럼 `OfficeSnapshot` 이 실제 기록에서 정한다.

**Tech Stack:** Flutter · Dart(앱), FastAPI(호스트 설정 하나).

**Spec:** `docs/superpowers/specs/2026-11-11-office-animation-design.md`

**원본:** `C:\JunhoPark\97.Side_Projects\07.Agent_Office\web\src\vendor\office.js`(이하 `office.js`). 값 · 좌표는 이 파일에서 그대로 옮긴다.

## Global Constraints

- 작업 위치: worktree `.worktrees/automation-home`, 브랜치 `feat/automation-home`. push 하지 않는다.
- 앱 시험 `cd app; flutter test`, 분석 `dart analyze lib test`. 호스트 시험은 `host` 에서 automation worktree 의 venv 파이썬(`.superpowers/sdd/2026-11-11-automation-home-assign/env.sh` 의 `$PY`)으로 `-m pytest`.
- 둥근 상자는 `glass()`(규칙 시험 `glass_test`). 말풍선 · 이름표는 지금처럼 그림 위 글자라 해당 없음.
- 시계는 사무실 탭이 보이고, «움직임 줄이기»(`MediaQuery.disableAnimations`)가 꺼져 있고, «연출 재생» 일 때만 돈다. 한 번에 최대 0.05초씩 진행한다(`office.js:1500-1512`).
- 같은 시각 · 같은 데이터면 늘 같은 그림이다. 무작위는 사람 키에서 만든 씨앗을 쓴다.
- 숫자 카드 · 상황판 · 칩 숫자는 지금처럼 «지금 실행 것만» 센다. 쉬는 사람은 세지 않는다.
- 화면 글: «연출 일시정지» · «연출 재생» · «+N 화면 밖 휴식» · 카드의 «쉬는 중 · 끝난 이슈 #n».
- 위젯 시험에서 `pumpAndSettle` 이 시계 때문에 끝나지 않으면 안 된다. 시험의 `MediaQuery` 는 `disableAnimations: true` 를 기본으로 두거나, 시계를 직접 넘긴다.
- 문서(md)를 고치면 같은 이름 html 판을 다시 만든다. 커밋 메시지 끝 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- **사무실 탭을 떠난 뒤** 시계가 계속 돌아 CPU 를 쓴다 → Task 2 `test_다른_탭으로_가면_시계가_멈춘다`.
- **실행이 끝나 일하는 사람이 모두 빠질 때** 모두 문으로 걸어 나가다 같은 칸에 겹쳐 멈춘다 → Task 8 `떠나는_사람은_문에_닿으면_사라진다`.
- **앉은 자리(막힌 칸)에서 출발**해 길을 못 찾아 제자리에 멈춘다 → Task 7 `막힌_칸에서도_나가는_길을_찾는다`.
- **움직이는 사람을 눌렀을 때** 카드가 엉뚱한 사람을 연다 → Task 9 `움직이는_사람을_누르면_그_사람_카드가_열린다`.
- **사람이 15명 넘게(일하는 8+4, 쉬는 7) 있을 때** 이름표 · 말풍선 계산이 매 장면 무거워진다 → Task 9 `사람_19명이어도_한_장면_그리기가_16ms_안이다`(디버그 시험 기준 넉넉히 50ms).

---

## 1단계

### Task 1: «연출 일시정지» 설정

**Files:** Modify `host/agent_host/automation_api.py`(office-layout 옆) · `app/lib/api/host_client.dart` · `app/lib/state/office_controller.dart` · `app/lib/ui/office/office_layout_select.dart`. Test `host/tests/test_automation_api.py` · `app/test/office_tab_test.dart`.

**Interfaces — Produces:**
- 호스트 `GET /automation/office-motion` → `{"motion": "on" | "off"}`(기본 "on"), `PUT` 같은 몸통. 설정 키 `MOTION_KEY = "office_motion"`. 다른 값은 422.
- `HostClient.officeMotion() -> Future<String>`, `setOfficeMotion(String) -> Future<void>`.
- `OfficeController.motion: bool`(열 때 읽음, 못 읽으면 true), `setMotion(bool)`(실패하면 되돌림, `setLayout` 과 같은 방식).
- 머리의 배치 선택 줄에 단추 하나(키 `office-motion`): 켜져 있으면 «연출 일시정지», 꺼져 있으면 «연출 재생».

- [ ] Step 1: 시험 — 호스트 `test_연출_설정을_기억한다`(PUT off → GET off, "maybe" 는 422), 앱 `연출 단추를 누르면 바뀌고 호스트에 저장한다`.
- [ ] Step 2: 실패 확인(404 · 키 없음).
- [ ] Step 3: 구현.
- [ ] Step 4: 통과 확인(`test_automation_api.py`, `office_tab_test.dart`).
- [ ] Step 5: 커밋 `feat(office): 연출 일시정지 설정`.

### Task 2: 시계

**Files:** Modify `app/lib/ui/office/office_page.dart:166-230`(`_Room` → StatefulWidget), `app/lib/ui/office/office_painter.dart`(시각 받기), `app/lib/ui/automation/automation_page.dart`(사무실 탭이 보이는지 넘기기). Create `app/lib/ui/office/office_clock.dart`. Test `app/test/office_clock_test.dart`.

**Interfaces — Produces:**
- `class OfficeClock extends ChangeNotifier { double get seconds; void advance(double dt); }` — `advance` 는 `dt` 를 0.05 로 자르고 알린다.
- `OfficePage({..., bool active = true})`, `_Room` 은 `active && !disableAnimations && office.motion` 일 때만 `Ticker` 를 켜고, 끄면 시계를 멈춘다(시각은 유지).
- `OfficeRoomPainter({..., double time = 0, Listenable? repaint})` — `super(repaint: repaint)`. `shouldRepaint` 는 시각이 달라도 참.
- `AutomationPage` 는 `OfficePage(active: _tab == 'office')` 를 넘긴다.

- [ ] Step 1: 시험 — `시계는_한_번에_0.05초까지만_간다`(advance(1) → 0.05), `사무실 탭이 보이면 시계가 돈다`(disableAnimations false, 1초 pump 뒤 seconds > 0), `test_다른_탭으로_가면_시계가_멈춘다`(탭 바꾼 뒤 pump 해도 seconds 그대로), `움직임 줄이기면 시계가 돌지 않는다`, `연출 일시정지면 시계가 돌지 않는다`.
- [ ] Step 2: 실패 확인.
- [ ] Step 3: 구현. `Ticker` 의 경과 시간 차이를 `advance` 에 넣는다.
- [ ] Step 4: 통과 확인 + 앱 전체 `flutter test`(시험이 `pumpAndSettle` 에서 멈추지 않는지).
- [ ] Step 5: 커밋 `feat(office): 사무실 시계`.

### Task 3: 일하는 사람 동작

**Files:** Modify `app/lib/ui/office/character_painter.dart:27-120`, `office_painter.dart:263-273`. Test `app/test/office_motion_pose_test.dart`.

**Interfaces — Produces:**
- `drawSeatedCharacter(..., {double t = 0, double phase = 0})`, `paintStandingCharacter(..., {double t = 0, double phase = 0})`.
- `double phaseOf(String key)` — `(hash(key) % 1000) / 1000 * 2π`(`office.js:532` 의 `phase` 와 같은 식, 해시는 Dart 쪽 안정 해시).
- 동작(원본 값): 타자 손 `sin(t*18+phase)`(`office.js:1204-1210`), 생각 고개 끄덕임(`:1274`), 눈 깜빡임(`:1284-1286`), 확인 대기 · 막힘 손 흔들기 `sin(t*8)`(`:1212-1216`, 지금의 든 팔을 흔든다). `t=0` 이면 지금 그림과 같다.

- [ ] Step 1: 시험 — `시각_0이면_지금_그림과_같다`(그림 바이트 비교), `시각이_바뀌면_타자_손이_움직인다`(두 시각의 그림이 다르다), `사람마다_박자가_다르다`(같은 시각, 다른 키 → 손 위치 다름), `막힘은_손을_흔든다`.
- [ ] Step 2~4: 실패 확인 → 구현 → 통과.
- [ ] Step 5: 커밋 `feat(office): 일하는 사람 동작`.

### Task 4: 일할 때 말풍선

**Files:** Create `app/lib/ui/office/bubble_painter.dart`. Modify `office_painter.dart`(이름표 그린 뒤). Test `app/test/office_bubble_test.dart`.

**Interfaces — Produces:** `void paintWorkBubble(Canvas, Rect tagRect, SeatStatus status, double t, double phase)` — 이름표 위 가운데. 진행 중: 점 셋이 차례로 떠오름(`office.js:1339-1360`). 확인 대기 · 막힘: 튀는 «!»(`:1362-1372`). 위치는 이름표 자리 계산(`nameTagLayoutAt`)의 결과 위.

- [ ] Step 1: 시험 — `진행_중이면_점_말풍선`, `막힘이면_느낌표`, `말풍선은_이름표와_겹치지_않는다`(사람 8명 장면에서 말풍선 사각형과 모든 이름표 사각형이 겹치지 않음).
- [ ] Step 2~4.
- [ ] Step 5: 커밋 `feat(office): 일할 때 말풍선`.

### Task 5: 소품 움직임

**Files:** Modify `app/lib/ui/office/props/*.dart`(종류별 그리기에 `t` 를 더함), `props/props.dart`(`drawProp(..., {double t = 0, int busy = 0, Set<int> workingDesks = const {}})`), `office_painter.dart`. Test `app/test/office_props_motion_test.dart`.

**Interfaces — Produces:** 원본의 소품 움직임을 옮긴다. 서버 불빛(바쁜 수만큼, `office.js:816-819`), 커피 머신 불(`:875`), 정수기 거품(`:905`), 오락기 색 · 깜빡임(`:960-962`), 자판기 불(`:999`), 화분 흔들림(`:801`), 일하는 책상 모니터의 흐르는 코드 줄(`:1084-1125`), 빈 책상 모니터 뒷면 깜빡이는 불(`:1067`). `t=0` 이면 지금 그림과 같다.

- [ ] Step 1: 시험 — `시각_0이면_소품_그림이_같다`, 종류마다 `시각이_바뀌면_<종류>_그림이_바뀐다`(서버 · 커피 · 정수기 · 오락기 · 자판기 · 화분 · 모니터), `빈_책상_모니터는_코드가_흐르지_않는다`.
- [ ] Step 2~4.
- [ ] Step 5: 실제 글꼴로 사무실을 그려 원본(`07.Agent_Office` 를 브라우저로 연 그림)과 나란히 비교한다. 다른 점은 진행 기록에 남긴다.
- [ ] Step 6: 커밋 `feat(office): 소품 움직임`.

## 2단계

### Task 6: 쉬는 사람 명단

**Files:** Modify `app/lib/state/office_model.dart:175-301`(`OfficeSnapshot`), `app/lib/state/office_controller.dart`. Test `app/test/office_model_test.dart`.

**Interfaces — Produces:**
- `OfficeSnapshot.idle: List<Seat>` — 지금 실행(끝났으면 마지막 실행)의 `state == 'done'` · `'skipped'` 이슈, 끝난 시각(없으면 번호) 최신순 최대 7(`MAX_WANDERERS`, `office.js:14`). `Seat.status` 는 새 값 `SeatStatus.idle`.
- `OfficeSnapshot.offDuty: int` — 7을 넘은 쉬는 사람 수 + 책상 · 선 자리를 넘은 일하는 사람 수.
- 포기한 작업(`state == 'waiting'`)은 지금처럼 «확인 대기» 로 책상에 남는다(원본도 대기를 일하는 상태로 본다, `office.js:13`). 설계 문서의 «합침 · 포기 · 건너뜀» 중 포기는 여기에 해당하지 않음을 ledger 에 Ruling 으로 남긴다.
- `counts` 는 바꾸지 않는다.

- [ ] Step 1: 시험 — `끝난_이슈는_쉬는_사람이_된다`, `쉬는_사람은_최신_7명까지`(9명 → 7, offDuty 2), `실행이_끝나도_쉬는_사람은_남는다`, `쉬는_사람은_숫자에_세지_않는다`.
- [ ] Step 2~4.
- [ ] Step 5: 커밋 `feat(office): 쉬는 사람 명단`.

### Task 7: 쉬는 곳과 길찾기

**Files:** Modify `app/lib/ui/office/office_plan.dart`(`OfficeScene` 에 `pois`, 고양이 칸 비우기), `app/lib/ui/office/office_walk_map.dart:154-191`. Test `app/test/office_plan_test.dart` · `office_walk_map_test.dart`.

**Interfaces — Produces:**
- `class OfficePoi { final Offset at; final String act; final String face; final String? pair; final double sit; final bool sleepy; }` 와 `OfficeScene.pois: List<OfficePoi>`. `office.js:300-450` 의 `poi(x, y, act, face, extra)` 호출을 `office_plan.dart` 의 같은 가구 `add(...)` 옆에 하나씩 옮긴다(창가 · 화분 · 탁구 짝 · 자판기 · 축구 짝 · 전화 부스 · 회의 의자 · 화이트보드 · 커피 · 싱크 · 냉장고 · 정수기 · 바 의자 · 책장 · 소파 셋 · 빈백 둘 · 오락기).
- `findPath(WalkCell from, WalkCell to)` 는 출발 · 도착 칸이 막혀 있어도 그 칸에서 나가거나 들어갈 수 있다. 막힌 칸을 지나가지는 않는다.
- 고양이 소품은 길을 막지 않는다(`OfficeWalkMap.fromScene` 이 'cat' 을 건너뜀). 고양이 그림은 Task 10 에서 움직이는 동물로 옮긴다.

- [ ] Step 1: 시험 — `쉬는_곳은_원본과_같은_수다`(office.js 의 `poi(` 개수와 같음), `모든_쉬는_곳은_문에서_갈_수_있다`, `막힌_칸에서도_나가는_길을_찾는다`(모든 책상 자리 → 문 길이 있음), `고양이_칸은_막히지_않는다`.
- [ ] Step 2~4.
- [ ] Step 5: 커밋 `feat(office): 쉬는 곳과 길찾기`.

### Task 8: 연출 상태(OfficeStage)

**Files:** Create `app/lib/ui/office/office_stage.dart`. Test `app/test/office_stage_test.dart`.

**Interfaces:**
- Consumes: Task 6 의 `OfficeSnapshot.idle`, 기존 `SeatAssignment`, Task 7 의 `pois` · `findPath`.
- Produces:
  - `enum ActorMode { work, wander, leave }`, `enum ActorPose { sit, stand, walk, activity }`.
  - `class ActorView { final String key; final Offset at; final ActorPose pose; final String? act; final String face; final int appearance; final SeatStatus status; final double phase; final double? doneAt; }`.
  - `class OfficeStage { OfficeStage(OfficeScene scene); void update(OfficeSnapshot snap, SeatAssignment seats, double now); void step(double dt, double now); List<ActorView> get actors; int get offDuty; }`.
  - 규칙은 `office.js:476-597`(update · newPerson · goTo · wander)와 `:1515-1533`(step)을 옮긴다. 속도 2.1칸/초, 첫 `update` 는 걷지 않고 제자리, 새 사람은 `scene.door` 에서 출발, 빠진 사람은 문으로 걸어가 닿으면 지운다, 쉬는 곳 무게(짝 7 · 1.2, 소파 · 빈백 1.4, 빈 책상 낮잠 0.25), 머무는 시간(낮잠 25~60, 탁구 15~30, 나머지 8~20초, 도착해서부터).
  - 무작위는 `Random(hash(key) ^ 순번)` — 같은 순서로 부르면 같은 결과.

- [ ] Step 1: 시험 — `첫_명단은_제자리에_둔다`, `새로_온_사람은_문에서_걸어_들어온다`(step 뒤 위치가 문에서 책상으로 가까워짐), `떠나는_사람은_문에_닿으면_사라진다`(일하는 6명이 모두 빠지면 충분히 step 한 뒤 actors 비어 있음, 같은 칸에서 멈춘 사람 없음), `쉬는_사람은_쉬는_곳으로_가서_머문다`, `짝_놀이는_상대가_있으면_더_자주_고른다`(씨앗 고정, 1,000번 표본에서 비율), `같은_씨앗이면_같은_움직임`.
- [ ] Step 2~4.
- [ ] Step 5: 커밋 `feat(office): 연출 상태`.

### Task 9: 그림이 연출 상태를 그린다

**Files:** Modify `office_painter.dart`(앉은 · 선 사람 맵 대신 `List<ActorView>`), `character_painter.dart`(걷기 · 놀이 동작), `bubble_painter.dart`(쉴 때 말풍선), `office_page.dart`(누르기 · 카드), `office_actor_card.dart`(쉬는 사람 카드). Test `office_painter_test.dart` · `office_page_test.dart` · `office_end_to_end_test.dart`.

**Interfaces:**
- Consumes: Task 8 의 `OfficeStage` · `ActorView`.
- Produces:
  - `OfficeRoomPainter({..., List<ActorView> actors = const [], int offDuty = 0, double time = 0})`. 깊이 정렬은 매 장면 다시 한다. 이름표 자리 계산은 사람 위치가 바뀌었을 때만 다시 한다(위치 · 배율을 열쇠로 기억).
  - 걷기 모양(다리 흔들기 · 몸 출렁임, `office.js:1166-1196`), 놀이 동작(커피 · 물 마시기 · 책 · 화이트보드 · 오락기 팔 · 탁구채 · 축구 손잡이 · 전화 · 낮잠, `:1204-1271`), 쉬는 사람 웃는 얼굴(`:1288-1292`).
  - 쉴 때 말풍선: 끝난 지 3분까지 ✓, 낮잠 «zzz», 놀이 이모지가 9초마다 떠올랐다 사라짐(`:1374-1401`, `ACT_EMOJI` `:46-50`).
  - 문 옆에 «+N 화면 밖 휴식»(`offDuty > 0` 일 때, `:1578-1586`).
  - 누르기: 지금 시각의 `ActorView.at` 으로 맞힌다. 쉬는 사람 카드는 «쉬는 중 · 끝난 이슈 #n» 과 «작업 이력 · 상세».
  - 기존 `occupants` · `standOccupants` 인자를 쓰는 시험은 `ActorView` 로 바꾼다.

- [ ] Step 1: 시험 — `앉은_사람은_지금과_같은_자리에_그린다`(시각 0, 일하는 사람만 → 기존 그림과 같음), `걷는_사람은_다리가_움직인다`, `쉬는_사람은_이모지가_떠올랐다_사라진다`, `끝난_지_3분까지_체크_말풍선`, `offDuty면_문_옆에_+N_화면_밖_휴식`, `움직이는_사람을_누르면_그_사람_카드가_열린다`, `쉬는_사람_카드`, `사람_19명이어도_한_장면_그리기가_16ms_안이다`(디버그 시험 기준 50ms).
- [ ] Step 2~4. 앱 전체 `flutter test` 와 `office_end_to_end_test` 가 모두 통과하는지 본다.
- [ ] Step 5: 커밋 `feat(office): 사람이 걷고 쉰다`.

### Task 10: 고양이와 탁구공

**Files:** Modify `office_stage.dart`(고양이), `office_painter.dart` · `props/office_extra_props.dart`(고양이를 소품에서 빼고 동물로 그림), `props/play_props.dart`(탁구공). Test `office_stage_test.dart` · `office_props_motion_test.dart`.

**Interfaces — Produces:** `OfficeStage.cat: ({Offset at, String face, bool moving})`. 원본 `office.js:1432-1448`(1.2칸/초, 4~12초 쉼, 걸을 수 있는 아무 칸) · `:1450-1476`(다리 · 꼬리). 탁구공은 탁구 짝 쉬는 곳 둘 다 사람이 있을 때만 `:1478-1496` 대로 오간다.

- [ ] Step 1: 시험 — `고양이는_걸을_수_있는_곳만_다닌다`, `고양이는_멈췄다_다시_간다`, `탁구_짝이_다_있으면_공이_오간다`, `한_명뿐이면_공이_없다`.
- [ ] Step 2~4.
- [ ] Step 5: 커밋 `feat(office): 고양이와 탁구공`.

### Task 11: 문서와 실제 확인

**Files:** Modify `docs/office.md` + `docs/office.html`(«연출은 화면 연출일 뿐» 절을 실제 동작으로: 걷기 · 쉬는 사람 · 연출 일시정지 · 움직임 줄이기).

- [ ] Step 1: 앱 전체 `flutter test`, `dart analyze lib test`, 호스트 `test_automation_api.py`.
- [ ] Step 2: 확인용 앱을 다시 빌드해 실제 기록으로 사무실을 열고, 같은 장면을 원본과 나란히 찍어 비교한다(일하는 사람 · 쉬는 사람 · 고양이 · 소품).
- [ ] Step 3: 문서를 고치고 html 판을 만든다.
- [ ] Step 4: 커밋 `docs(office): 사무실 움직임 안내`.
