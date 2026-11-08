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

  test('서버 랙 점등은 바둑판 모양이고 앞면 안에 든다', () {
    final rack = pick('rack');
    const cols = 4, rows = 12;
    final pts = rackLedPoints(rack.x, rack.y);
    expect(pts.length, greaterThanOrEqualTo(30));
    expect(pts.length, cols * rows);
    for (var r = 0; r < rows; r++) {
      for (var k = 1; k < cols; k++) {
        final d = pts[r * cols + k] - pts[r * cols + k - 1];
        final d0 = pts[1] - pts[0];
        expect((d.dx - d0.dx).abs(), lessThan(0.5));
        expect((d.dy - d0.dy).abs(), lessThan(0.5));
      }
    }
    for (var k = 0; k < cols; k++) {
      for (var r = 1; r < rows; r++) {
        final d = pts[r * cols + k] - pts[(r - 1) * cols + k];
        final d0 = pts[cols] - pts[0];
        expect((d.dx - d0.dx).abs(), lessThan(0.5));
        expect((d.dy - d0.dy).abs(), lessThan(0.5));
      }
    }
    final face = Path()..addPolygon(rackFrontFace(rack.x, rack.y), true);
    for (final o in pts) {
      expect(face.contains(o), isTrue, reason: '$o');
    }
  });

  test('서버 랙 점등은 대부분 꺼져 있고 몇 개만 켜지며 매번 같다', () {
    List<int> draw() {
      final c = _RectCanvas();
      drawOfficeExtraProp(c, pick('rack'), pal);
      return c.colors;
    }

    final a = draw();
    expect(a.length, greaterThanOrEqualTo(30));
    final off = a.where((e) => e == officeRackLedOff.toARGB32()).length;
    final lit = a.where((e) =>
        e == officeRackLedAmber.toARGB32() || e == officeRackLedGreen.toARGB32()).length;
    expect(off, greaterThan(a.length / 2));
    expect(lit, greaterThanOrEqualTo(1));
    expect(lit, lessThan(a.length / 3));
    expect(draw(), a);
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
