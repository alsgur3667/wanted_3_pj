import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/state/seat_assignment.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';

Map<String, dynamic> issue(int n, String state,
        {String? step, Map<String, dynamic> extra = const {}}) =>
    {
      'number': n,
      'job': 'j$n',
      'title': '이슈 $n',
      'state': state,
      'now': '',
      'current': step == null ? null : {'step': step},
      'done_steps': [],
      'elsewhere': false,
      ...extra,
    };

OfficeScene makeScene() => OfficeScene(
      OfficeRoomPlan.standard(),
      OfficeGrid(1, 1),
      const [],
      [
        for (final r in OfficeRole.values)
          if (r == OfficeRole.worker)
            for (var i = 0; i < 3; i++)
              OfficeDesk(r, i.toDouble(), 0, 's', Offset.zero)
          else
            OfficeDesk(r, 0, 0, 's', Offset.zero),
      ],
      Offset.zero,
    );

void main() {
  final scene = makeScene();
  OfficeSnapshot snap(List<Map<String, dynamic>> issues) =>
      OfficeSnapshot.from({'alive': true, 'issues': issues}, []);

  test('역할 책상에만 앉는다', () {
    final r = assignSeats(
        snap([
          issue(1, 'running', step: 'work'),
          issue(2, 'running', step: 'work'),
          issue(3, 'blocked'),
          issue(4, 'running', step: 'review'),
        ]),
        scene);
    expect(r.byDesk.length, 4);
    expect(r.overflow, isEmpty);
    final roles = r.byDesk.keys.map((i) => scene.desks[i].role).toList();
    expect(roles.where((x) => x == OfficeRole.worker).length, 3);
    expect(roles.where((x) => x == OfficeRole.reviewer).length, 1);
  });

  test('남은 세션은 자리를 지키고 새 세션은 빈 자리에 앉는다', () {
    final a = assignSeats(
        snap([
          issue(1, 'running', step: 'work'),
          issue(2, 'running', step: 'work'),
          issue(3, 'running', step: 'work'),
        ]),
        scene);
    final b = assignSeats(
        snap([
          issue(1, 'running', step: 'work'),
          issue(2, 'done'),
          issue(3, 'running', step: 'work'),
          issue(9, 'running', step: 'work'),
        ]),
        scene,
        previous: a.keyToDesk);
    expect(b.keyToDesk['j1:work'], a.keyToDesk['j1:work']);
    expect(b.keyToDesk['j3:work'], a.keyToDesk['j3:work']);
    expect(b.keyToDesk['j9:work'], a.keyToDesk['j2:work']);
  });

  test('자리와 서는 자리보다 세션이 많으면 overflow', () {
    final r = assignSeats(
        snap([for (var i = 1; i <= 9; i++) issue(i, 'running', step: 'work')]),
        scene);
    expect(r.byDesk.length, scene.desks.length);
    expect(r.standing, isEmpty);
    expect(r.overflow.length, 9 - scene.desks.length);
  });

  test('작업자 다섯 · 리뷰 하나는 모두 앉고 서는 사람이 없다', () {
    final std = OfficeScene.standard();
    final r = assignSeats(
        snap([
          for (var i = 1; i <= 5; i++) issue(i, 'running', step: 'work'),
          issue(6, 'running', step: 'review'),
        ]),
        std);
    expect(r.byDesk.length, 6);
    expect(r.standing, isEmpty);
    expect(r.overflow, isEmpty);
    final own = r.byDesk.keys.where((d) => std.desks[d].role == r.roleByDesk[d]);
    expect(own.length, 3);
    final borrowed = r.byDesk.keys.where((d) => std.desks[d].role != r.roleByDesk[d]);
    expect(borrowed.length, 3);
    for (final d in borrowed) {
      expect(r.roleByDesk[d], OfficeRole.worker);
    }
    final workersOwn =
        own.where((d) => std.desks[d].role == OfficeRole.worker).length;
    expect(workersOwn, 2);
  });

  test('세션 열이면 여덟은 책상, 둘은 선다', () {
    final std = OfficeScene.standard();
    final r = assignSeats(
        snap([for (var i = 1; i <= 10; i++) issue(i, 'running', step: 'work')]), std);
    expect(r.byDesk.length, 8);
    expect(r.standing.length, 2);
    expect(r.overflow, isEmpty);
  });

  test('이전 배정이 있으면 빌린 책상도 지킨다', () {
    final std = OfficeScene.standard();
    final s = snap([
      for (var i = 1; i <= 5; i++) issue(i, 'running', step: 'work'),
      issue(6, 'running', step: 'review'),
    ]);
    final a = assignSeats(s, std);
    final b = assignSeats(s, std, previous: a.keyToDesk);
    expect(b.keyToDesk, a.keyToDesk);
    final c = assignSeats(
        snap([
          for (var i = 5; i >= 1; i--) issue(i, 'running', step: 'work'),
          issue(6, 'running', step: 'review'),
        ]),
        std,
        previous: a.keyToDesk);
    expect(c.keyToDesk, a.keyToDesk);
  });

  test('자료가 없거나 run 이 살아 있지 않으면 비어 있다', () {
    expect(assignSeats(OfficeSnapshot.from(null, []), scene).byDesk, isEmpty);
    final dead = OfficeSnapshot.from({
      'alive': false,
      'issues': [issue(1, 'running', step: 'work')]
    }, []);
    expect(assignSeats(dead, scene).byDesk, isEmpty);
  });

  test('appearanceOf 는 안정되고 퍼진다', () {
    expect(appearanceOf('j1:work'), appearanceOf('j1:work'));
    final vals = {for (var i = 0; i < 20; i++) appearanceOf('j$i:work')};
    expect(vals.length, greaterThanOrEqualTo(3));
    for (final v in vals) {
      expect(v,
          inInclusiveRange(0, kBodyVariants * kHairVariants * kOutfitVariants - 1));
    }
  });

  test('세션 키: id 우선, 없으면 job:step(역할의 첫 사람은 상주 직원 키, 11/11)', () {
    // 같은 역할에 번호가 더 작은 이슈를 하나 두면 시험하는 이슈는 지원 인원이라 자기 세션 키를 그대로 쓴다
    String keyOf(Map<String, dynamic> i) {
      final step = (i['current'] as Map)['step'] as String;
      final list = snap([issue(0, 'running', step: step), i]).seats.values.expand((l) => l).toList();
      expect(list.first.sessionKey, startsWith('staff:'));
      return list[1].sessionKey;
    }
    expect(
        keyOf(issue(1, 'running', step: 'work', extra: {'session_id': 'abc'})),
        'abc');
    expect(keyOf(issue(1, 'running', step: 'work')), 'j1:work');
    expect(keyOf(issue(1, 'running', step: 'review')), 'j1:review');
  });
}
