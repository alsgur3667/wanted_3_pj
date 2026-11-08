import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/props/office_extra_props.dart';

class _RectCanvas implements Canvas {
  final colors = <int>[];
  @override
  void drawRect(Rect rect, Paint paint) => colors.add(paint.color.toARGB32());
  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

class _CountCanvas implements Canvas {
  int paths = 0;
  @override
  void drawPath(Path path, Paint paint) => paths++;
  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

class _BoundsCanvas implements Canvas {
  Rect? bounds;
  int rounds = 0;
  void _add(Rect r) => bounds = bounds == null ? r : bounds!.expandToInclude(r);
  @override
  void drawPath(Path path, Paint paint) {
    var r = path.getBounds();
    if (paint.style == PaintingStyle.stroke) r = r.inflate(paint.strokeWidth / 2);
    _add(r);
  }

  @override
  void drawOval(Rect rect, Paint paint) {
    rounds++;
    _add(rect);
  }

  @override
  void drawCircle(Offset c, double radius, Paint paint) {
    rounds++;
    _add(Rect.fromCircle(center: c, radius: radius));
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

void main() {
  final props = OfficeScene.standard().props;
  OfficeProp pick(String kind) => props.firstWhere((p) => p.kind == kind);
  const pal = OfficePalette.dark;

  test('rack · printer · plant 은 true, 다른 kind 는 false', () {
    for (final k in ['rack', 'printer', 'plant', 'cat']) {
      expect(drawOfficeExtraProp(_CountCanvas(), pick(k), pal), isTrue, reason: k);
    }
    expect(drawOfficeExtraProp(_CountCanvas(), const OfficeProp('sofa', 1, 1, depth: 2), pal), isFalse);
    expect(drawOfficeExtraProp(_CountCanvas(), const OfficeProp('deskPod', 1, 1, depth: 2), pal), isFalse);
  });

  test('kind 마다 다각형이 3개 이상', () {
    for (final k in ['rack', 'printer', 'plant', 'cat']) {
      final c = _CountCanvas();
      drawOfficeExtraProp(c, pick(k), pal);
      expect(c.paths, greaterThanOrEqualTo(3), reason: k);
    }
  });

  test('실제 Canvas 로 그려도 예외가 없다', () {
    final canvas = Canvas(PictureRecorder());
    for (final k in ['rack', 'printer', 'plant', 'cat']) {
      drawOfficeExtraProp(canvas, pick(k), pal);
    }
  });

  test('서버 랙 점은 흐린 주황 4~6개뿐', () {
    final c = _RectCanvas();
    drawOfficeExtraProp(c, pick('rack'), pal);
    expect(c.colors.length, inInclusiveRange(4, 6));
    expect(c.colors.every((e) => e == officeRackLed.toARGB32()), isTrue);
    expect(c.colors, isNot(contains(0xFF5CF08A)));
    expect(c.colors, isNot(contains(0xFF4A90E2)));
  });

  test('고양이는 타일 폭의 0.6배 이하이고 둥글게 그린다', () {
    final c = _BoundsCanvas();
    drawOfficeExtraProp(c, pick('cat'), pal);
    expect(c.bounds!.width, lessThanOrEqualTo(tileW * 0.6));
    expect(c.rounds, greaterThanOrEqualTo(2));
  });

  for (final sc in [1.0, 1.5]) {
    test('catShape 엎드린 모양 s=$sc', () {
      final k = catShape(const Offset(100, 100), sc);
      expect(k.body.width, greaterThanOrEqualTo(k.body.height * 1.6));
      expect(k.headCenter.dx, lessThan(k.body.center.dx));
      expect(k.tailTip.dx, greaterThan(k.body.right));
      expect(k.tailTip.dy, lessThan(k.tailStart.dy));
      expect(k.ears.length, 2);
      expect(k.bounds.height, lessThan(k.bounds.width));
    });
  }

  test('고양이 화면 사각형은 축구 게임대 · 탁구대와 겹치지 않는다', () {
    final cat = pick('cat');
    final r = catShape(iso(cat.x, cat.y, 0), 1).bounds;
    for (final p in OfficeScene.standard().props) {
      if (p.kind != 'foosball' && p.kind != 'pingpong') continue;
      final pts = [
        for (final x in [p.x, p.x + p.w])
          for (final y in [p.y, p.y + p.d])
            for (final z in [0.0, p.h]) iso(x, y, z),
      ];
      var q = Rect.fromPoints(pts.first, pts.first);
      for (final o in pts) {
        q = q.expandToInclude(Rect.fromPoints(o, o));
      }
      expect(r.overlaps(q), isFalse, reason: p.kind);
    }
  });
}
