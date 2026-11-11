# 사무실 상주 직원 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 일곱 역할(총괄 · 설계자 · 인수 시험 · 작업자 · 리뷰 · 품질 확인 · 판정자)마다 직원이 한 명씩 늘 사무실에 있고, 일이 없으면 쉬고 그 역할 단계가 오면 자기 책상에서 일한다.

**Architecture:** `OfficeSnapshot.from` 에서 역할마다 첫 사람(번호가 가장 작은 이슈)의 세션 키를 `staff:<역할>` 로 바꾼다. 일이 없는 역할은 `staff:<역할>` 로 쉬는 사람 명단(`idle`)에 넣는다. 자리 배정(`assignSeats`)과 연출 상태(`OfficeStage`)는 그대로 두면, 같은 키의 직원이 책상과 쉬는 곳을 걸어서 오간다. 같은 역할의 나머지 이슈는 지금 키(`job:단계`)로 남아 «지원 인원» 이 된다.

**Tech Stack:** Flutter · Dart.

**Spec:** `docs/superpowers/specs/2026-11-11-office-staff-design.md`

## Global Constraints

- 작업 위치 · 브랜치 · 시험 명령은 앞 계획(2026-11-11-office-animation.md)과 같다. push 하지 않는다.
- 화면 글: 쉬는 직원 이름표 «쉬는 중 · <역할>»(번호 없음), 카드 «쉬는 중 · <역할>» 과 «마지막 이슈 #n», 일하는 직원 · 지원 인원 이름표는 지금처럼 «<상태> · <역할> #n».
- 숫자 카드 · 상황판 · 칩(counts · blockedIssues · roleActivity · roleLead)은 바꾸지 않는다.
- 직원 세션 키는 `staff:<OfficeRole.name>`. 겉모습은 이 키에서 나오므로 앱을 다시 열어도 같다.
- 문서(md)를 고치면 html 판을 다시 만든다.

## Review Focus

- **단계가 바뀔 때**(설계 → 인수 시험) 설계 직원은 쉬러 가고 인수 시험 직원이 책상으로 간다. 같은 이슈를 두 직원이 동시에 «일하는 중» 으로 들지 않는다 → Task 1 `단계가_바뀌면_앞_역할_직원은_쉬고_다음_직원이_일한다`.
- **같은 역할 이슈 셋이 동시에** 돌면 직원 1 + 지원 인원 2, 지원 인원은 직원 키와 다르다 → Task 1 `같은_역할_이슈가_여럿이면_첫_이슈만_직원이_맡는다`.
- **실행이 없을 때** 일곱 직원이 모두 쉬는 사람으로 있다 → Task 1 `실행이_없으면_일곱_직원이_모두_쉰다`.
- **첫 화면**에서 일곱 직원이 문에서 걸어 들어오지 않는다(일하는 직원은 책상, 쉬는 직원은 쉬는 곳) → Task 2 `처음_열면_직원은_걷지_않는다`.
- **쉬는 직원 이름표에 번호가 붙어** «쉬는 중 · 설계자 #68» 처럼 보이지 않는다 → Task 2 `쉬는_직원_이름표는_역할만`.

---

### Task 1: 직원 명단

**Files:** Modify `app/lib/state/office_model.dart:206-330`(`OfficeSnapshot.from`, `_idleOf`). Test `app/test/office_model_test.dart`(11/11 쉬는 사람 시험을 직원 시험으로 바꿈).

**Interfaces — Produces:**
- `String staffKey(OfficeRole r) => 'staff:${r.name}'`.
- `OfficeSnapshot.seats[role]` 은 번호 오름차순이고, 첫 사람의 `sessionKey` 가 `staffKey(role)` 이다(총괄은 방향 seat 도 같다). 나머지는 지금 키 그대로(지원 인원).
- `OfficeSnapshot.idle` 은 일하는 사람이 없는 역할마다 `IdleSeat(role, Seat(sessionKey: staffKey(role), status: SeatStatus.idle, number: 마지막 이슈 번호?, job: 그 이슈 job?, title: 그 이슈 제목?, observedAt: 그 이슈 ended_at?))`. 역할 순서(OfficeRole.values). 실행이 없거나 끝났어도 일곱 역할 모두 들어갈 수 있다.
- «마지막 이슈» 는 지금 실행 기록(`run.issues`)에서 그 역할 단계(`done_steps` + 지금 단계, `roleOfStep`)를 거친 이슈 중 `ended_at`(없으면 번호)이 가장 늦은 것. 없으면 null.
- `OfficeSnapshot.offDuty` 는 늘 0(지원 인원 넘침은 연출 상태가 센다).
- `maxWanderers` · 끝난 이슈 작업자를 쉬는 사람으로 넣던 규칙은 지운다.

- [ ] Step 1: 시험 — `실행이_없으면_일곱_직원이_모두_쉰다`(idle 7개, 키 `staff:*`), `일하는_역할의_직원은_쉬지_않는다`(설계 단계 이슈 하나 → seats[designer].first.sessionKey == 'staff:designer', idle 에 designer 없음, 6개), `같은_역할_이슈가_여럿이면_첫_이슈만_직원이_맡는다`(작업자 단계 #5 · #3 · #9 → 첫 키 staff:worker 이고 번호 3, 나머지 둘은 job 키), `단계가_바뀌면_앞_역할_직원은_쉬고_다음_직원이_일한다`(같은 이슈를 design → acceptance 로 바꾼 두 스냅숏), `쉬는_직원은_마지막으로_맡은_이슈를_안다`(끝난 이슈 #68 이 review 를 거쳤으면 reviewer idle 의 number 68), `숫자는_그대로다`.
- [ ] Step 2: 실패 확인. Step 3: 구현. Step 4: `flutter test test/office_model_test.dart` 와 앱 전체 통과(사무실 시험 중 사람 수 · 키를 가정한 것은 직원 기준으로 고친다).
- [ ] Step 5: 커밋 `feat(office): 일곱 역할 상주 직원 명단`.

### Task 2: 그림 · 카드

**Files:** Modify `app/lib/ui/office/office_painter.dart`(연출 상태 이름표 · 화면 읽기 라벨에서 쉬는 직원은 번호 없이), `app/lib/ui/office/office_page.dart`(라벨), `app/lib/ui/office/office_actor_card.dart`(쉬는 직원 카드), `app/lib/ui/office/office_actor_paint.dart`(✓ 뜻 주석). Test `app/test/office_stage_paint_test.dart` · `office_clock_test.dart`.

**Interfaces:** Consumes Task 1. 쉬는 직원(`status == idle`)의 이름표 글은 `nameTagText(idle, role, null)` → «쉬는 중 · 설계자». 카드 머리 «쉬는 중 · 설계자», 마지막 이슈가 있으면 «마지막 이슈 #68» 과 «작업 이력 · 상세». ✓ 는 마지막 이슈가 끝난 지 3분 안일 때(뜻: 그 역할이 방금 일을 마쳤다).

- [ ] Step 1: 시험 — `쉬는_직원_이름표는_역할만`(onTagText 로 «쉬는 중 · 설계자», '#' 없음), `쉬는_직원_카드는_역할과_마지막_이슈를_보인다`, `처음_열면_직원은_걷지_않는다`(실행 없는 명단으로 연 화면: 일곱 직원 모두 걷는 자세가 아니다, 문 근처에 몰려 있지 않다), `처음_열면_일하는_직원은_자기_책상에_있다`(기존 시험을 직원 키로).
- [ ] Step 2~4. 앱 전체 `flutter test` · `dart analyze lib test`.
- [ ] Step 5: 실제 기록으로 사무실을 그려(실행 없음 / 이슈 둘 진행 중) 원본과 나란히 비교한다.
- [ ] Step 6: 커밋 `feat(office): 쉬는 직원 이름표 · 카드`.

### Task 3: 문서 · 확인

**Files:** Modify `docs/office.md` + html(«캐릭터 · 이름표 · 칩 · 카드» · «움직임은 화면 연출» 절을 직원 기준으로).

- [ ] Step 1: 문서를 고치고 html 판을 만든다.
- [ ] Step 2: 확인용 앱을 다시 빌드한다.
- [ ] Step 3: 커밋 `docs(office): 상주 직원 안내`.
