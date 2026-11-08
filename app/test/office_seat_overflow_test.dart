import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/state/seat_assignment.dart';
import 'package:agent_desktop/ui/office/name_tag_painter.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';

Map<String, dynamic> issue(int n) => {
      'number': n,
      'job': 'j$n',
      'title': 't$n',
      'state': 'running',
      'current': {'step': 'work'},
    };

void main() {
  test('standard 의 서 있는 자리는 막힌 칸이 아니다', () {
    final s = OfficeScene.standard();
    expect(s.standSpots, isNotEmpty);
    for (final p in s.standSpots) {
      expect(s.grid.blocked(p.dx, p.dy), isFalse, reason: '$p');
    }
  });

  test('작업자 다섯 · 작업자 책상 셋이어도 모두 빈 책상에 앉는다', () {
    final std = OfficeScene.standard();
    final desks = [...std.desks];
    final i = desks.indexWhere((d) => d.role != OfficeRole.worker);
    final o = desks[i];
    desks[i] = OfficeDesk(OfficeRole.worker, o.x, o.y, o.side, o.seat, pod: o.pod);
    final scene = OfficeScene(std.room, std.grid, std.props, desks, std.door,
        standSpots: std.standSpots);
    final snap = OfficeSnapshot.from(
        {'alive': true, 'issues': [for (var n = 1; n <= 5; n++) issue(n)]}, []);
    final r = assignSeats(snap, scene);
    expect(r.byDesk.length, 5);
    expect(r.standing.length, 0);
    expect(r.overflow, isEmpty);
    for (final k in r.standing.keys) {
      final p = scene.standSpots[k];
      expect(scene.grid.blocked(p.dx, p.dy), isFalse);
    }
  });

  test('방향 세션은 총괄 책상에 «일하는 중 · 총괄 방향»', () {
    final scene = OfficeScene.standard();
    final snap = OfficeSnapshot.from({
      'alive': true,
      'issues': [issue(1)]
    }, [
      {'id': 'd1', 'alive': 'alive', 'text': '가'}
    ]);
    final r = assignSeats(snap, scene);
    final chiefDesks =
        r.byDesk.keys.where((d) => scene.desks[d].role == OfficeRole.chief).toList();
    expect(chiefDesks.length, 1);
    final s = r.byDesk[chiefDesks.single]!;
    expect(nameTagText(s.status, OfficeRole.chief, s.number), '일하는 중 · 총괄 방향');
  });
}
