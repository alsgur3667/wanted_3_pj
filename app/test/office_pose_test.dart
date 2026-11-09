import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/character_painter.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';

class _Rec implements Canvas {
  final rects = <Rect>[];
  @override
  void drawRect(Rect rect, Paint paint) => rects.add(rect);
  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

/// (손 top, 머리 꼭대기)
(double, double) _hand(_Rec c) {
  final hands = c.rects.where((r) => r.width == 3 && r.height == 2);
  final heads = c.rects.where((r) => r.width == 12 && r.height == 12);
  final hairTop = c.rects.where((r) => r.width == 8 && r.height == 2 && r.top < heads.first.top);
  final headTop = [...heads.map((r) => r.top), ...hairTop.map((r) => r.top)]
      .reduce((a, b) => a < b ? a : b);
  final handTop = hands.map((r) => r.top).reduce((a, b) => a < b ? a : b);
  return (handTop, headTop);
}

void main() {
  const apps = [0, 5, 8, 21, 40];
  test('막힌 캐릭터는 손이 머리 꼭대기보다 위, 일하는 중은 아래', () {
    for (final a in apps) {
      for (final side in ['n', 's']) {
        final b = _Rec();
        drawSeatedCharacter(b, const Offset(3, 3), a, OfficePalette.dark,
            side: side, status: SeatStatus.blocked);
        final (h, t) = _hand(b);
        expect(h < t, isTrue, reason: '작업자 앉은 막힘 $a $side');
        final w = _Rec();
        drawSeatedCharacter(w, const Offset(3, 3), a, OfficePalette.dark,
            side: side, status: SeatStatus.working);
        final (h2, t2) = _hand(w);
        expect(h2 > t2, isTrue, reason: '작업자 앉은 일함 $a $side');
      }
      final b = _Rec();
      paintStandingCharacter(b, const Offset(3, 3), a, OfficePalette.dark,
          status: SeatStatus.blocked);
      final (h, t) = _hand(b);
      expect(h < t, isTrue, reason: '작업자 선 막힘 $a');
      final w = _Rec();
      paintStandingCharacter(w, const Offset(3, 3), a, OfficePalette.dark,
          status: SeatStatus.working);
      final (h2, t2) = _hand(w);
      expect(h2 > t2, isTrue, reason: '작업자 선 일함 $a');
    }
  });

  test('선 캐릭터는 앞에 그려지는 높은 가구 뒤에 숨지 않는다', () {
    final scene = OfficeScene.standard();
    expect(scene.standSpots.length, 4, reason: '서는 자리 수');
    for (var i = 0; i < scene.standSpots.length; i++) {
      final s = scene.standSpots[i];
      final body = standingCharacterRect(s);
      for (final p in scene.props) {
        final r = tallPropScreenRect(p);
        if (r == null || p.depth <= s.dx + s.dy + 0.01) continue;
        expect(body.overlaps(r), isFalse, reason: '작업자 #${i + 1} vs ${p.kind} ${p.x},${p.y}');
      }
    }
  });

  test('막힌 선 캐릭터의 상태가 그리기 차례에 실린다', () {
    final painter = OfficeRoomPainter(
        standOccupants: {0: 0},
        standTags: {0: const OfficeNameTag('작업자 #1', SeatStatus.blocked)});
    final c = painter.paintOrder.whereType<StandingCharacter>().single;
    expect(c.status, SeatStatus.blocked, reason: '작업자 #1');
  });
}
