import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/state/seat_assignment.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/office_stage.dart';

/// 연출 상태(11/11 사무실 움직임 2단계). 원본 office.js:476-597 · 1515-1533
final scene = OfficeScene.standard();

Seat working(String key, int n) => Seat(job: 'j$n', number: n, title: '이슈 $n', status: SeatStatus.working, sessionKey: key);
IdleSeat resting(String key, int n) => IdleSeat(OfficeRole.worker, Seat(job: 'j$n', number: n, title: '이슈 $n', status: SeatStatus.idle, sessionKey: key));

SeatAssignment desks(Map<int, Seat> byDesk) => SeatAssignment(byDesk, {for (final e in byDesk.entries) e.value.sessionKey: e.key}, const []);

OfficeSnapshot snap({List<IdleSeat> idle = const [], int offDuty = 0}) =>
    OfficeSnapshot({for (final r in OfficeRole.values) r: <Seat>[]}, const OfficeCounts(), idle: idle, offDuty: offDuty);

ActorView actor(OfficeStage s, String key) => s.actors.firstWhere((a) => a.key == key);

void run(OfficeStage s, double seconds, {double from = 0}) {
  var t = from;
  while (t < from + seconds) {
    t += 0.05;
    s.step(0.05, t);
  }
}

void main() {
  settleTests();
  test('첫 명단은 걷지 않고 제자리에 둔다', () {
    final s = OfficeStage(scene);
    s.update(snap(), desks({0: working('a', 1)}), 0);
    expect(actor(s, 'a').at, scene.desks[0].seat);
    expect(actor(s, 'a').pose, ActorPose.sit);
  });

  test('새로 온 사람은 문에서 걸어 들어와 자리에 앉는다', () {
    final s = OfficeStage(scene);
    s.update(snap(), desks({}), 0);
    s.update(snap(), desks({2: working('b', 2)}), 0);
    expect((actor(s, 'b').at - scene.door).distance, lessThan(0.6));
    s.step(0.05, 0.05);
    expect(actor(s, 'b').pose, ActorPose.walk);
    run(s, 40);
    expect((actor(s, 'b').at - scene.desks[2].seat).distance, lessThan(0.01));
    expect(actor(s, 'b').pose, ActorPose.sit);
  });

  test('떠나는 사람은 문에 닿으면 사라진다', () {
    final s = OfficeStage(scene);
    s.update(snap(), desks({for (var k = 0; k < 6; k++) k: working('w$k', k)}), 0);
    s.update(snap(), desks({}), 0);
    run(s, 60);
    expect(s.actors, isEmpty);
  });

  test('쉬는 사람은 쉬는 곳으로 가서 머문다', () {
    final s = OfficeStage(scene);
    s.update(snap(), desks({}), 0);
    s.update(snap(idle: [resting('r', 3)]), desks({}), 0);
    run(s, 40);
    final a = actor(s, 'r');
    expect(a.pose, isNot(ActorPose.walk));
    expect(a.act, isNotNull, reason: '쉬는 곳의 놀이를 한다');
    expect(a.status, SeatStatus.idle);
  });

  test('일하던 사람이 일을 마치면 같은 사람이 쉬러 간다', () {
    final s = OfficeStage(scene);
    s.update(snap(), desks({0: working('a', 1)}), 0);
    final look = actor(s, 'a').appearance;
    s.update(snap(idle: [resting('a', 1)]), desks({}), 0);
    run(s, 2);
    expect(actor(s, 'a').appearance, look);
    expect(actor(s, 'a').status, SeatStatus.idle);
  });

  test('짝 놀이는 상대가 있으면 더 자주 고른다', () {
    final s = OfficeStage(scene, seed: 7);
    final pp = scene.pois.indexWhere((q) => q.pair == 'pp');
    expect(s.weightOf(pp, partnerThere: true), 7);
    expect(s.weightOf(pp, partnerThere: false), 1.2);
    final couch = scene.pois.indexWhere((q) => q.act == 'couch');
    expect(s.weightOf(couch, partnerThere: false), 1.4);
  });

  test('같은 씨앗이면 같은 움직임', () {
    List<Offset> trace() {
      final s = OfficeStage(scene, seed: 3);
      s.update(snap(), desks({}), 0);
      s.update(snap(idle: [resting('r', 3), resting('q', 4)]), desks({}), 0);
      final out = <Offset>[];
      for (var i = 0; i < 400; i++) {
        s.step(0.05, i * 0.05);
        if (i % 50 == 0) out.addAll(s.actors.map((a) => a.at));
      }
      return out;
    }

    expect(trace(), trace());
  });

  test('넘친 사람 수를 문 옆에 센다', () {
    final s = OfficeStage(scene);
    s.update(snap(offDuty: 2), SeatAssignment(const {}, const {}, [working('x', 9)]), 0);
    expect(s.offDuty, 3);
  });
}

void settleTests() {
  test('멈춘 그림이면 걷지 않고 바로 자리 · 쉬는 곳에 둔다', () {
    final s = OfficeStage(scene, seed: 4);
    s.update(snap(), desks({}), 0);
    s.update(snap(idle: [resting('r', 3)]), desks({1: working('b', 2)}), 0);
    s.settle(0);
    expect(actor(s, 'b').at, scene.desks[1].seat);
    expect(actor(s, 'b').pose, ActorPose.sit);
    expect(actor(s, 'r').pose, isNot(ActorPose.walk));
    expect(actor(s, 'r').act, isNotNull);
    s.update(snap(), desks({}), 0);
    s.settle(0);
    expect(s.actors, isEmpty, reason: '빠진 사람은 바로 사라진다');
  });
}
