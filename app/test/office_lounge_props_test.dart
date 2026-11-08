import 'dart:ui';

import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/props/lounge_props.dart';
import 'package:flutter_test/flutter_test.dart';

class _PathColorCanvas implements Canvas {
  final colors = <int>[];
  @override
  void drawPath(Path path, Paint paint) => colors.add(paint.color.toARGB32());
  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

void main() {
  const pal = OfficePalette.dark;
  const kinds = ['couch', 'coffeeTable', 'beanbag', 'shelf', 'arcade', 'lamp'];

  test('휴게 여섯 종류는 true, 다른 종류는 false', () {
    final scene = OfficeScene.standard();
    final c = Canvas(PictureRecorder());
    for (final k in kinds) {
      final p = scene.props.firstWhere((p) => p.kind == k);
      expect(drawLoungeProp(c, p, pal), isTrue, reason: k);
    }
    for (final k in ['counter', 'deskPod', 'vending']) {
      expect(drawLoungeProp(c, OfficeProp(k, 1, 1, depth: 2), pal), isFalse, reason: k);
    }
  });

  test('휴게 가구를 모두 그려도 예외가 없다', () {
    final rec = PictureRecorder();
    final c = Canvas(rec);
    for (final p in OfficeScene.standard().props.where((p) => kinds.contains(p.kind))) {
      drawLoungeProp(c, p, pal);
    }
    rec.endRecording();
  });

  test('서가 조각마다 책등이 3권 이상', () {
    final shelves = OfficeScene.standard().props.where((p) => p.kind == 'shelf').toList();
    expect(shelves.length, greaterThanOrEqualTo(2));
    for (final p in shelves) {
      expect(p.extra['piece'], isNotNull);
      expect(shelfBookCount(p), greaterThanOrEqualTo(3));
    }
  });

  test('스탠드 갓은 수평 변을 가진 대칭 사다리꼴', () {
    final pts = lampShadePath(const Offset(100, 50), 20);
    expect(pts.length, 4);
    expect(pts[0].dy, closeTo(pts[1].dy, 0.01));
    expect(pts[2].dy, closeTo(pts[3].dy, 0.01));
    expect((pts[0].dx + pts[1].dx) / 2, closeTo(100, 0.5));
    expect((pts[2].dx + pts[3].dx) / 2, closeTo(100, 0.5));
    expect(pts[2].dx - pts[3].dx, greaterThan(pts[1].dx - pts[0].dx));
    expect(pts[0].dy, lessThan(pts[2].dy));
  });

  test('바닥 불빛은 가운데 알파가 끝 알파의 4배 이상', () {
    expect(lampGlowColors.first.a, greaterThanOrEqualTo(4 * lampGlowColors.last.a));
    expect(lampGlowPaint(const Rect.fromLTWH(0, 0, 100, 50)).shader, isNotNull);
  });

  test('스탠드 갓은 크림색으로 칠한다', () {
    final p = OfficeScene.standard().props.firstWhere((p) => p.kind == 'lamp');
    final c = _PathColorCanvas();
    drawLoungeProp(c, p, pal);
    expect(c.colors, contains(0xFFF3E3B5));
  });

  test('오락기 몸체는 짙은 남보라', () {
    final p = OfficeScene.standard().props.firstWhere((p) => p.kind == 'arcade');
    final c = _PathColorCanvas();
    drawLoungeProp(c, p, pal);
    expect(c.colors, contains(officeArcadeBody.toARGB32()));
    expect(c.colors, isNot(contains(0xFF6B4FA0)));
  });
}
