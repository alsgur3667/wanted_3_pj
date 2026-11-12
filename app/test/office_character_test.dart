import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/ui/office/character_painter.dart';
import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';

class _Rec implements Canvas {
  final rects = <Rect>[];
  final colors = <Color>{};
  @override
  void drawRect(Rect rect, Paint paint) {
    rects.add(rect);
    colors.add(paint.color);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

_Rec draw(Offset seat, int a, {String side = 's'}) {
  final c = _Rec();
  drawSeatedCharacter(c, seat, a, OfficePalette.dark, side: side);
  return c;
}

void main() {
  final scene = OfficeScene.standard();

  test('그린 사각형 경계 중심이 자리 근처', () {
    for (final d in scene.desks) {
      final c = draw(d.seat, 5, side: d.side);
      expect(c.rects, isNotEmpty);
      final box = c.rects.reduce((a, b) => a.expandToInclude(b));
      final o = iso(d.seat.dx, d.seat.dy);
      expect((box.center.dx - o.dx).abs(), lessThanOrEqualTo(tileW / 2));
      expect((box.center.dy - o.dy).abs(), lessThanOrEqualTo(tileH));
    }
  });

  test('겉모습이 다르면 색 집합이 다르다', () {
    final base = draw(scene.desks[0].seat, 0).colors;
    for (final a in [1, 4, 16]) {
      expect(draw(scene.desks[0].seat, a).colors, isNot(base), reason: 'appearance $a');
    }
  });

  test('의자 prop 은 자리마다 하나', () {
    expect(scene.props.where((p) => p.kind == 'chair').length, scene.desks.length);
  });

  test('캐릭터는 남쪽이면 책상 뒤, 북쪽이면 책상 앞(먼저)에 그려진다', () {
    final order = OfficeRoomPainter(
        occupants: {for (var i = 0; i < scene.desks.length; i++) i: i}).paintOrder;
    for (var i = 0; i < scene.desks.length; i++) {
      final d = scene.desks[i];
      final ch = order.indexWhere((e) => e is SeatedCharacter && e.desk.seat == d.seat);
      final desk = order.indexWhere(
          (e) => e is OfficeProp && e.kind == 'deskPod' && e.x == d.x && e.y == d.y);
      final chair = order.indexWhere((e) =>
          e is OfficeProp && e.kind == 'chair' && e.x == d.seat.dx && e.y == d.seat.dy);
      expect(ch, isNot(-1));
      expect(chair, lessThan(ch));
      if (d.side == 's') {
        expect(ch, greaterThan(desk));
      } else {
        expect(ch, lessThan(desk));
      }
    }
  });
}
