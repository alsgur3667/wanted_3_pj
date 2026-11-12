
import 'package:flutter/material.dart' show MaterialApp, Scaffold;
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/state/seat_assignment.dart';
import 'package:agent_desktop/ui/office/character_painter.dart';
import 'package:agent_desktop/ui/office/office_actor_card.dart';
import 'package:agent_desktop/ui/office/office_actor_paint.dart';
import 'package:agent_desktop/ui/office/office_clock.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/office_stage.dart';
import 'package:agent_desktop/ui/office/office_text.dart';

/// 그림이 연출 상태를 그린다(11/11 사무실 움직임 2단계 4)
class _Rec implements Canvas {
  final rects = <Rect>[];
  @override
  void drawRect(Rect rect, Paint paint) => rects.add(rect);
  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

final scene = OfficeScene.standard();
Seat working(String key, int n) => Seat(job: 'j$n', number: n, title: '이슈 $n', status: SeatStatus.working, sessionKey: key);
IdleSeat resting(String key, int n, {String? ended}) =>
    IdleSeat(OfficeRole.worker, Seat(job: 'j$n', number: n, title: '이슈 $n', status: SeatStatus.idle, sessionKey: key, observedAt: ended));
OfficeSnapshot snap({List<IdleSeat> idle = const [], int offDuty = 0}) =>
    OfficeSnapshot({for (final r in OfficeRole.values) r: <Seat>[]}, const OfficeCounts(), idle: idle, offDuty: offDuty);
SeatAssignment desks(Map<int, Seat> m) => SeatAssignment(m, {for (final e in m.entries) e.value.sessionKey: e.key}, const []);

List<Rect> paintRects(OfficeRoomPainter p) {
  final c = _Rec();
  p.paint(c, const Size(1400, 900));
  return c.rects;
}

OfficeStage wandering(int n, {double seconds = 30}) {
  final s = OfficeStage(scene, seed: 1);
  s.update(snap(), desks({}), 0);
  s.update(snap(idle: [for (var i = 0; i < n; i++) resting('r$i', i)]), desks({}), 0);
  for (var t = 0.05; t < seconds; t += 0.05) {
    s.step(0.05, t);
  }
  return s;
}

void main() {
  offDutyPlacementTests();
  test('일하는 사람만 있으면 연출 상태로 그려도 사람 그림은 지금과 같다', () {
    final stage = OfficeStage(scene)..update(snap(), desks({0: working('a', 1), 3: working('b', 2)}), 0);
    final old = OfficeRoomPainter(
      occupants: {0: appearanceOf('a'), 3: appearanceOf('b')},
      tags: const {0: OfficeNameTag('일하는 중 · 설계자 #1', SeatStatus.working), 3: OfficeNameTag('일하는 중 · 작업자 #2', SeatStatus.working)},
      sessionKeys: const {0: 'a', 3: 'b'},
    );
    // 사람 몸 영역 안의 그림만 비교한다(고양이는 11/11 부터 연출 상태에서 돌아다니는 동물로 따로 그린다)
    final bodies = [seatedCharacterRect(scene.desks[0].seat).inflate(2), seatedCharacterRect(scene.desks[3].seat).inflate(2)];
    List<Rect> people(List<Rect> all) => [for (final r in all) if (bodies.any((b) => b.contains(r.topLeft) && b.contains(r.bottomRight))) r];
    expect(people(paintRects(OfficeRoomPainter(stage: stage))), people(paintRects(old)));
    expect(people(paintRects(old)), isNotEmpty);
  });

  test('걷는 사람은 다리가 움직인다', () {
    List<Rect> legs(double t) {
      final c = _Rec();
      paintStandingCharacter(c, const Offset(3, 3), 5, OfficePalette.dark, t: t, walk: true);
      return c.rects.where((r) => r.width == 5 && r.height == 14).toList();
    }

    expect(legs(0.1), isNot(legs(0.3)));
  });

  test('쉬는 사람은 놀이 이모지가 9초마다 떠올랐다 사라진다', () {
    const a = (act: 'coffee', phase: 0.0);
    expect(idleBubbleGlyph(act: a.act, phase: a.phase, t: 1.0, doneAt: null, wall: DateTime(2026)), '☕');
    expect(idleBubbleGlyph(act: a.act, phase: a.phase, t: 5.0, doneAt: null, wall: DateTime(2026)), isNull);
    expect(idleBubbleGlyph(act: a.act, phase: a.phase, t: 10.0, doneAt: null, wall: DateTime(2026)), '☕');
  });

  test('끝난 지 3분까지 체크 말풍선, 낮잠은 zzz', () {
    final wall = DateTime.parse('2026-11-11T10:02:00');
    expect(idleBubbleGlyph(act: 'couch', phase: 0, t: 5, doneAt: '2026-11-11T10:00:00', wall: wall), '✓');
    expect(idleBubbleGlyph(act: 'couch', phase: 0, t: 5, doneAt: '2026-11-11T09:50:00', wall: wall), isNot('✓'));
    expect(idleBubbleGlyph(act: 'nap', phase: 0, t: 5, doneAt: null, wall: wall), 'z');
  });

  test('넘친 사람이 있으면 문 옆에 +N 화면 밖 휴식', () {
    expect(offDutyLabel(3), '+3 화면 밖 휴식');
    final layers = <String>[];
    final stage = OfficeStage(scene)..update(snap(offDuty: 3), desks({}), 0);
    OfficeRoomPainter(stage: stage, onLayer: layers.add).paint(_Rec(), const Size(1400, 900));
    expect(layers, contains('offDuty'));
  });

  test('움직이는 사람을 누르면 그 사람 키가 나온다', () {
    final stage = wandering(3);
    final p = OfficeRoomPainter(stage: stage);
    final f = p.fit(const Size(1400, 900));
    for (final a in stage.actors) {
      final body = a.pose == ActorPose.sit ? seatedCharacterRect(a.at) : standingCharacterRect(a.at);
      final hit = p.hitActorKey(f.translate + body.center * f.scale, const Size(1400, 900));
      expect(hit, isNotNull, reason: a.key);
    }
  });

  test('쉬는 직원 이름표는 역할만(11/11 상주 직원)', () {
    final idle = IdleSeat(OfficeRole.designer,
        Seat(job: 'j68', number: 68, title: '이슈 68', status: SeatStatus.idle, sessionKey: staffKey(OfficeRole.designer)));
    final stage = OfficeStage(scene, seed: 1)..update(snap(idle: [idle]), desks({}), 0);
    final tags = <String>[];
    OfficeRoomPainter(stage: stage, onTagText: (t, _) => tags.add(t)).paint(_Rec(), const Size(1400, 900));
    expect(tags, ['쉬는 중 · 설계자']);
  });

  test('나가는 지원 인원 이름표는 번호를 지킨다(최종 검토 I4)', () {
    final stage = OfficeStage(scene, seed: 1)..update(snap(), desks({0: working('j2:implement', 2)}), 0);
    stage.update(snap(), desks({}), 1); // 단계를 마치고 문으로 나간다
    final tags = <String>[];
    OfficeRoomPainter(stage: stage, onTagText: (t, _) => tags.add(t)).paint(_Rec(), const Size(1400, 900));
    expect(tags.single, contains('#2'));
  });

  testWidgets('쉬는 직원 카드는 역할과 마지막 이슈를 보인다', (tester) async {
    final seat = Seat(job: 'j68', number: 68, title: '이슈 68', status: SeatStatus.idle, sessionKey: staffKey(OfficeRole.reviewer));
    var opened = -1;
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: OfficeActorCard(seat: seat, role: OfficeRole.reviewer, onOpenHistory: (n, _, _) => opened = n))));
    expect(find.text('쉬는 중 · 리뷰'), findsOneWidget);
    expect(find.text('마지막 이슈 #68'), findsOneWidget);
    expect(find.textContaining('리뷰 #68'), findsNothing, reason: '쉬는 직원 이름에 번호를 붙이지 않는다');
    await tester.tap(find.byKey(const Key('office-actor-card-history')));
    expect(opened, 68);
  });

  testWidgets('작업자 카드는 상세 자리라 지금 하는 일 · 이슈 제목을 다 보인다(11/11)', (tester) async {
    const now = '파일 세 개를 고치고 시험을 돌리는 중이다. 실패한 시험 두 개의 원인을 찾아 고친 뒤 다시 돌려 통과를 확인한다';
    const title = '이슈 제목이 아주 길어서 카드 한 줄에 다 들어가지 않는 경우에도 상세 카드에서는 끝까지 보여야 한다';
    final seat = Seat(job: 'j1', number: 1, title: title, now: now, status: SeatStatus.working, sessionKey: 'a');
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: OfficeActorCard(seat: seat, role: OfficeRole.worker))));
    expect(tester.widget<Text>(find.text(now)).maxLines, isNull);
    expect(tester.widget<Text>(find.text(title)).maxLines, isNull);
  });

  testWidgets('맡은 이슈가 없는 쉬는 직원 카드는 마지막 이슈 없음', (tester) async {
    final seat = Seat(title: '', status: SeatStatus.idle, sessionKey: staffKey(OfficeRole.arbiter));
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: OfficeActorCard(seat: seat, role: OfficeRole.arbiter))));
    expect(find.text('마지막 이슈 없음'), findsOneWidget);
  });

  test('사람 19명이 움직이는 중에도 한 장면 그리기가 16ms 안이다(최종 검토 3)', () {
    final stage = OfficeStage(scene, seed: 2);
    stage.update(snap(), desks({}), 0);
    final byDesk = {for (var k = 0; k < 8; k++) k: working('w$k', 10 + k)};
    final standing = {for (var k = 0; k < 4; k++) k: StandingSeat(working('s$k', 30 + k), OfficeRole.worker)};
    stage.update(snap(idle: [for (var i = 0; i < 7; i++) resting('r$i', i)]),
        SeatAssignment(byDesk, {for (final e in byDesk.entries) e.value.sessionKey: e.key}, const [], standing), 0);
    var t = 0.0;
    for (var i = 0; i < 20; i++) {
      t += 0.05;
      stage.step(0.05, t);
    }
    final clock = OfficeClock();
    final p = OfficeRoomPainter(stage: stage, clock: clock);
    for (var i = 0; i < 5; i++) {
      p.paint(_Rec(), const Size(1400, 900)); // 처음 몇 번은 글자 배치를 데운다
    }
    final sw = Stopwatch()..start();
    for (var i = 0; i < 30; i++) {
      t += 1 / 60;
      stage.step(1 / 60, t); // 사람이 걷는 중이다
      clock.advance(1 / 60);
      p.paint(_Rec(), const Size(1400, 900));
    }
    expect(sw.elapsedMicroseconds / 30 / 1000, lessThan(16));
  });

  test('사람이 걷는 중에도 장면마다 글자를 새로 배치하지 않는다(최종 검토 3)', () {
    final stage = OfficeStage(scene, seed: 2);
    stage.update(snap(), desks({}), 0);
    final byDesk = {for (var k = 0; k < 8; k++) k: working('w$k', 10 + k)};
    stage.update(snap(idle: [for (var i = 0; i < 7; i++) resting('r$i', i)]),
        SeatAssignment(byDesk, {for (final e in byDesk.entries) e.value.sessionKey: e.key}, const []), 0);
    var t = 0.0;
    final clock = OfficeClock();
    final p = OfficeRoomPainter(stage: stage, clock: clock);
    for (var i = 0; i < 20; i++) {
      t += 0.05;
      stage.step(0.05, t);
      p.paint(_Rec(), const Size(1400, 900));
    }
    final before = debugOfficeTextLayouts;
    for (var i = 0; i < 60; i++) {
      t += 1 / 60;
      stage.step(1 / 60, t);
      clock.advance(1 / 60);
      p.paint(_Rec(), const Size(1400, 900));
    }
    expect((debugOfficeTextLayouts - before) / 60, lessThan(2), reason: '장면당 새 글자 배치 수');
  });
}

void offDutyPlacementTests() {
  test('화면 밖 휴식 글자는 그림 왼쪽 밖으로 잘리지 않는다', () {
    expect(offDutyLabelLeft(doorX: 20, width: 80), greaterThanOrEqualTo(4));
    expect(offDutyLabelLeft(doorX: 300, width: 80), 300 - 10 - 40);
  });
}
