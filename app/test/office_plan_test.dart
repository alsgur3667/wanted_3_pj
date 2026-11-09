import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';

void main() {
  final s = OfficeScene.standard();
  final ow = s.room.ow, w = s.room.w, py = s.room.py;

  test('자리 8개 · 역할 · 작업자 2자리 · 앉는 곳은 비어 있다', () {
    expect(s.desks.length, 8);
    for (final r in OfficeRole.values) {
      expect(s.deskOf(r), isNotEmpty, reason: '$r');
    }
    expect(s.deskOf(OfficeRole.worker).length, 2);
    for (final d in s.desks) {
      expect(s.grid.blocked(d.seat.dx, d.seat.dy), isFalse, reason: '${d.seat}');
    }
    expect(s.deskOf(OfficeRole.chief).single.side, 's');
  });

  test('막힌 칸', () {
    for (final pt in [
      (3.7, 7.2),
      (ow + 3.1, 2.4),
      (w - 0.725, 5.875),
      (ow + 2.0, 11.3),
      (w - 0.85, 11.65),
    ]) {
      expect(s.grid.blocked(pt.$1, pt.$2), isTrue, reason: '$pt');
    }
    expect(s.grid.blocked(s.door.dx, s.door.dy), isFalse);
    expect(s.grid.blocked(4.7, 6.0), isFalse);
    expect(s.grid.blocked(-1, -1), isTrue);
  });

  test('kind 29가지와 조각 수', () {
    const kinds = {
      'deskPod', 'panel', 'rack', 'printer', 'plant', 'pingpong', 'vending',
      'foosball', 'booth', 'glassX', 'glassY', 'meetingTable', 'stool',
      'counter', 'coffee', 'sink', 'fridge', 'cooler', 'roundTable',
      'barStool', 'shelf', 'couch', 'coffeeTable', 'beanbag', 'arcade', 'lamp', 'chair', 'cat', 'memo',
    };
    expect(kinds.length, 29);
    expect(s.props.map((p) => p.kind).toSet(), kinds);
    int n(String k) => s.props.where((p) => p.kind == k).length;
    expect(n('panel'), 10);
    expect(n('counter'), 6);
    expect(n('deskPod'), 8);
  });

  test('원본 값 표본', () {
    OfficeProp one(String k) => s.props.firstWhere((p) => p.kind == k);
    expect(one('pingpong').x, closeTo(2.4, 1e-9));
    expect(one('pingpong').y, closeTo(6.5, 1e-9));
    final mt = one('meetingTable');
    expect([mt.x, mt.y, mt.w, mt.d], [closeTo(ow + 1.6, 1e-9), closeTo(1.7, 1e-9), 3.0, 1.4]);
    final ar = one('arcade');
    expect(ar.x, closeTo(w - 1.2, 1e-9));
    expect(ar.y, closeTo(py + 1.4, 1e-9));
    expect(s.door, const Offset(0.4, 13.3).translate(0, 0));
  });

  test('개수대 · 커피 머신은 겹치는 조리대 조각보다 depth 가 크다', () {
    final props = OfficeScene.standard().props;
    final counters = props.where((p) => p.kind == 'counter').toList();
    for (final k in ['sink', 'coffee']) {
      for (final t in props.where((p) => p.kind == k)) {
        final over = counters.where((c) => c.x < t.x + t.w && t.x < c.x + c.w).toList();
        expect(over, isNotEmpty, reason: k);
        for (final c in over) {
          expect(t.depth, greaterThan(c.depth), reason: '$k vs counter ${c.extra['piece']}');
        }
      }
    }
  });

  test('노란 메모는 주황 칸막이 앞쪽 책상 위, 키보드 옆에 있다', () {
    final memos = s.props.where((p) => p.kind == 'memo').toList();
    expect(memos.length, 1);
    final m = memos.single;
    final mr = Rect.fromLTWH(m.x, m.y, m.w, m.d);
    final desks = s.props.where((p) =>
        p.kind == 'deskPod' && p.extra['pod'] == 1 && p.extra['side'] == 's');
    final desk = desks.firstWhere(
        (p) => Rect.fromLTWH(p.x, p.y, 1.4, 0.8).contains(mr.topLeft) &&
            Rect.fromLTWH(p.x, p.y, 1.4, 0.8).contains(mr.bottomRight));
    final kb = deskKeyboardRect(desk.x, desk.y, 's');
    expect(mr.overlaps(kb), isFalse);
    final gx = math.max(kb.left - mr.right, mr.left - kb.right);
    final gy = math.max(kb.top - mr.bottom, mr.top - kb.bottom);
    expect(math.max(gx, gy), lessThanOrEqualTo(0.3));
    expect(m.depth, greaterThan(desk.depth));
  });

  test('고양이 1개, 칸막이 위 화분 1개, 회의실 구석에는 화분이 없다', () {
    expect(s.props.where((p) => p.kind == 'cat').length, 1);
    final onPanel = s.props.where((p) => p.kind == 'plant' && p.extra['onPanel'] == true).toList();
    expect(onPanel.length, 1);
    final orange = s.props.where((p) => p.kind == 'panel' && p.color == const Color(0xFFD98B6A));
    expect(
        orange.any((q) =>
            onPanel.first.x >= q.x - 0.01 &&
            onPanel.first.x <= q.x + q.w + 0.01 &&
            onPanel.first.y >= q.y - 0.01 &&
            onPanel.first.y <= q.y + q.d + 0.01),
        isTrue);
    expect(s.props.where((p) => p.kind == 'plant' && p.x > w - 1.5 && p.y < 1.5), isEmpty);
  });

  test('고양이와 축구 게임대 사이에 한 칸 이상 빈다', () {
    final cat = s.props.firstWhere((p) => p.kind == 'cat');
    final foos = s.props.firstWhere((p) => p.kind == 'foosball');
    expect(cat.x, lessThan(foos.x));
    expect(cat.y, lessThan(foos.y));
    final gapX = foos.x - (cat.x + cat.w / 2);
    final gapY = foos.y - (cat.y + cat.d / 2);
    expect(gapX > gapY ? gapX : gapY, greaterThanOrEqualTo(1.0));
  });
}
