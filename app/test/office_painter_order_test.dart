import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';

void main() {
  test('drawOrder 는 depth 오름차순', () {
    final order = OfficeRoomPainter().drawOrder;
    expect(order.length, OfficeScene.standard().props.length);
    for (var i = 1; i < order.length; i++) {
      expect(order[i].depth, greaterThanOrEqualTo(order[i - 1].depth));
    }
  });

  test('depth 가 같으면 넣은 순서를 지킨다', () {
    final ps = [
      for (var i = 0; i < 40; i++)
        OfficeProp('k$i', i.toDouble(), 0, depth: (i % 3).toDouble()),
    ];
    final sorted = depthSorted(ps);
    for (var i = 1; i < sorted.length; i++) {
      final a = sorted[i - 1], b = sorted[i];
      if (a.depth == b.depth) expect(a.x, lessThan(b.x));
    }
  });

  test('칸막이 조각은 같은 묶음의 앞 책상보다 먼저 나온다 (QA 실패 재발 방지)', () {
    final order = OfficeRoomPainter().drawOrder;
    for (var pod = 0; pod < 2; pod++) {
      final desks = [
        for (final p in order)
          if (p.kind == 'deskPod' && p.extra['pod'] == pod) p
      ];
      final front = desks.where((p) => p.extra['side'] == 's').toList();
      expect(front.length, 2);
      final lo = desks.first.x - 0.2, hi = lo + 3.4;
      final panels = [
        for (final p in order)
          if (p.kind == 'panel' && p.extra['piece'] != null && p.x >= lo && p.x <= hi) p
      ];
      expect(panels.length, 4);
      // 맨 오른쪽 앞 책상(원본 셈이면 칸막이 끝 조각보다 먼저 나오던 것)
      final lastFront = front.last;
      for (final pc in panels) {
        expect(order.indexOf(pc), lessThan(order.indexOf(lastFront)));
      }
      // 첫 조각은 앞 책상 둘 모두보다 먼저
      for (final f in front) {
        expect(order.indexOf(panels.first), lessThan(order.indexOf(f)));
      }
    }
  });

  test('개수대 · 커피 머신은 겹치는 조리대 조각보다 뒤에 그려진다', () {
    final order = OfficeRoomPainter().drawOrder;
    final counters = order.where((p) => p.kind == 'counter').toList();
    for (final k in ['sink', 'coffee']) {
      final t = order.firstWhere((p) => p.kind == k);
      final over = counters.where((c) => c.x < t.x + t.w && t.x < c.x + c.w).toList();
      expect(over, isNotEmpty, reason: k);
      for (final c in over) {
        expect(order.indexOf(t), greaterThan(order.indexOf(c)), reason: k);
      }
    }
  });
}
