import 'dart:io';
import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/ui/office/character_painter.dart';
import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';

class _Rec implements Canvas {
  final rects = <Rect>[];
  int paths = 0;
  @override
  void drawRect(Rect rect, Paint paint) => rects.add(rect);
  @override
  void drawPath(Path path, Paint paint) => paths++;
  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

_Rec stand(Offset spot, int a) {
  final c = _Rec();
  paintStandingCharacter(c, spot, a, OfficePalette.dark);
  return c;
}

_Rec sit(Offset seat, int a) {
  final c = _Rec();
  drawSeatedCharacter(c, seat, a, OfficePalette.dark, side: 'n');
  return c;
}

Rect _box(Iterable<Rect> rs) => rs.reduce((a, b) => a.expandToInclude(b));

void main() {
  standSpotLayoutTests();
  final scene = OfficeScene.standard();

  test('발끝이 칸 바닥 중심 y 에 닿는다', () {
    for (final s in scene.standSpots) {
      final c = stand(s, 5);
      expect(_box(c.rects).bottom, closeTo(iso(s.dx, s.dy).dy, 1));
    }
  });

  test('머리 크기는 앉은 사람과 같고 키는 더 크다', () {
    final s = scene.standSpots.first;
    final st = stand(s, 0), se = sit(scene.desks.first.seat, 0);
    bool head(Rect r) => r.width == 12 && r.height == 12;
    final hs = st.rects.firstWhere(head), he = se.rects.firstWhere(head);
    expect(hs.size, he.size);
    final seNoShadow = se.rects.where((r) => !(r.width == 16 && r.height == 4));
    expect(_box(st.rects).height, greaterThan(_box(seNoShadow).height));
  });

  test('선 그림은 의자(drawPath)를 그리지 않는다', () {
    for (final s in scene.standSpots) {
      expect(stand(s, 3).paths, 0);
    }
    final src = File('lib/ui/office/character_painter.dart').readAsStringSync();
    for (final w in ['drawDeskProp', '_chair', 'desk_props', 'drawProp']) {
      expect(src.contains(w), isFalse, reason: w);
    }
    final order = OfficeRoomPainter(standOccupants: {0: 0}).paintOrder;
    final spot = scene.standSpots[0];
    expect(
        order.whereType<OfficeProp>().any((p) =>
            p.kind == 'chair' && p.x == spot.dx && p.y == spot.dy),
        isFalse);
  });

  test('깊이는 발 위치 기준', () {
    final spot = scene.standSpots[0];
    expect(StandingCharacter(spot, 0).depth, closeTo(spot.dx + spot.dy, 0.011));
  });
}

Rect _projected(OfficeProp p) {
  final h = p.kind == 'deskPod' ? 1.25 : p.h;
  final pts = <Offset>[
    for (final x in [p.x, p.x + p.w])
      for (final y in [p.y, p.y + p.d])
        for (final z in [0.0, h]) iso(x, y, z),
  ];
  var r = Rect.fromPoints(pts.first, pts.first);
  for (final o in pts) {
    r = r.expandToInclude(Rect.fromPoints(o, o));
  }
  return r;
}

void standSpotLayoutTests() {
  final scene = OfficeScene.standard();
  test('서는 자리는 칸막이 · 책상 · 모니터를 가리지 않는다', () {
    for (final s in scene.standSpots) {
      final body = standingCharacterRect(s);
      for (final p in scene.props) {
        if (p.kind != 'deskPod' && p.kind != 'panel') continue;
        expect(body.overlaps(_projected(p)), isFalse, reason: '$s vs ${p.kind} ${p.x},${p.y}');
      }
    }
  });
  test('서는 자리는 서로 화면에서 60px 이상 떨어진다', () {
    final sp = scene.standSpots;
    for (var i = 0; i < sp.length; i++) {
      for (var j = i + 1; j < sp.length; j++) {
        expect((iso(sp[i].dx, sp[i].dy) - iso(sp[j].dx, sp[j].dy)).distance >= 60, isTrue,
            reason: '$i,$j');
      }
    }
  });
}
