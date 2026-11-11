import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/state/seat_assignment.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/office_stage.dart';
import 'package:agent_desktop/ui/office/office_walk_map.dart';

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
  firstPlacementTests();
  catAndBallTests();
  test('첫 명단은 걷지 않고 제자리에 둔다', () {
    final s = OfficeStage(scene);
    s.update(snap(), desks({0: working('a', 1)}), 0);
    expect(actor(s, 'a').at, scene.desks[0].seat);
    expect(actor(s, 'a').pose, ActorPose.sit);
  });

  test('첫 명단의 쉬는 직원은 첫 걸음 전에도 쉬는 곳에 있다(문 앞에 겹치지 않는다, 11/11 상주 직원)', () {
    final s = OfficeStage(scene, seed: 3);
    s.update(snap(idle: [for (final r in OfficeRole.values) IdleSeat(r, Seat(title: '', status: SeatStatus.idle, sessionKey: staffKey(r)))]), desks({}), 0);
    expect(s.actors, hasLength(7));
    for (final a in s.actors) {
      expect(a.pose, isNot(ActorPose.walk), reason: a.key);
      expect((a.at - scene.door).distance, greaterThan(1.5), reason: '${a.key} 이 문 앞에 있다');
    }
  });

  test('씨앗이 달라도 첫 명단의 쉬는 직원은 서로 겹치지 않는다(11/11 첫 자리 무작위)', () {
    final idle = [for (final r in OfficeRole.values) IdleSeat(r, Seat(title: '', status: SeatStatus.idle, sessionKey: staffKey(r)))];
    final layouts = <String>{};
    for (var seed = 0; seed < 50; seed++) {
      final s = OfficeStage(scene, seed: seed)..update(snap(idle: idle), desks({}), 0);
      final at = [for (final a in s.actors) a.at];
      for (var i = 0; i < at.length; i++) {
        for (var j = i + 1; j < at.length; j++) {
          expect((at[i] - at[j]).distance, greaterThan(0.5), reason: 'seed $seed 에서 둘이 겹친다');
        }
      }
      layouts.add(at.map((o) => '${o.dx.toStringAsFixed(1)},${o.dy.toStringAsFixed(1)}').join('|'));
    }
    expect(layouts.length, greaterThan(40), reason: '씨앗마다 첫 자리가 달라야 한다');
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

void catAndBallTests() {
  test('고양이는 씨앗마다 다른 곳, 걸을 수 있는 칸에서 시작한다(11/11)', () {
    final map = OfficeWalkMap.fromScene(scene);
    final starts = <String>{};
    for (var seed = 0; seed < 30; seed++) {
      final at = OfficeStage(scene, seed: seed).cat.at;
      expect(map.walkable(cellOf(at)), isTrue, reason: 'seed $seed 시작 자리 $at');
      starts.add('${at.dx.toStringAsFixed(1)},${at.dy.toStringAsFixed(1)}');
    }
    expect(starts.length, greaterThan(20), reason: '늘 같은 자리에서 시작하지 않는다');
  });

  test('고양이는 쉴 때 늘 걸을 수 있는 곳에 있고, 멈췄다 다시 간다', () {
    final s = OfficeStage(scene, seed: 9);
    s.update(snap(), desks({}), 0);
    final map = OfficeWalkMap.fromScene(scene);
    final seen = <bool>{};
    final spots = <Offset>{};
    for (var t = 0.05; t < 90; t += 0.05) {
      s.step(0.05, t);
      final c = s.cat;
      seen.add(c.moving);
      if (!c.moving) {
        expect(map.walkable(cellOf(c.at)) || spots.isEmpty, isTrue, reason: '쉬는 자리 ${c.at}');
        spots.add(c.at);
      }
    }
    expect(seen, {true, false});
    expect(spots.length, greaterThan(1), reason: '다른 곳으로 옮겨 쉰다');
  });

  test('탁구 짝이 둘 다 있으면 공이 오가고, 한 명뿐이면 없다', () {
    final pp = [for (var i = 0; i < scene.pois.length; i++) if (scene.pois[i].pair == 'pp') i];
    final s = OfficeStage(scene, seed: 1);
    s.update(snap(), desks({}), 0);
    s.update(snap(idle: [resting('p1', 1), resting('p2', 2)]), desks({}), 0);
    s.debugPlaceAtPoi('p1', pp[0], 0);
    expect(s.pingPongBall(1.0), isNull);
    s.debugPlaceAtPoi('p2', pp[1], 0);
    final a = s.pingPongBall(0.3)!, b = s.pingPongBall(0.7)!;
    expect(a.x, isNot(b.x));
    expect(a.y, b.y);
  });
}

void firstPlacementTests() {
  test('처음부터 쉬는 사람이 있으면 바로 쉬는 곳에 앉아 놀고, 시간이 지나면 다른 곳으로 간다(최종 검토 1)', () {
    final s = OfficeStage(scene, seed: 6);
    s.update(snap(idle: [resting('r', 3)]), desks({}), 0);
    s.step(0.05, 0.05);
    final first = actor(s, 'r');
    expect(first.act, isNotNull, reason: '도착한 것으로 친다');
    final spots = <Offset>{first.at};
    for (var t = 0.1; t < 120; t += 0.05) {
      s.step(0.05, t);
      if (actor(s, 'r').pose != ActorPose.walk) spots.add(actor(s, 'r').at);
    }
    expect(spots.length, greaterThan(1), reason: '머문 뒤 다른 쉬는 곳으로 간다');
  });

  test('멈춘 그림에서도 처음 놓인 쉬는 사람은 놀이를 한다', () {
    final s = OfficeStage(scene, seed: 6);
    s.update(snap(idle: [resting('r', 3)]), desks({}), 0);
    s.settle(0);
    expect(actor(s, 'r').act, isNotNull);
  });
}
