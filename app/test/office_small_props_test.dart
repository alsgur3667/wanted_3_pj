import 'dart:ui';

import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/props/pantry_props.dart';
import 'package:agent_desktop/ui/office/props/play_props.dart';
import 'package:agent_desktop/ui/office/wall_decor_shapes.dart';
import 'package:flutter_test/flutter_test.dart';

class _Line {
  final Color color;
  final double width;
  _Line(this.color, this.width);
}

class _Poly {
  final Rect bounds;
  final Color color;
  final PaintingStyle style;
  _Poly(this.bounds, this.color, this.style);
}

class _Rec implements Canvas {
  final lines = <_Line>[];
  final paths = <_Poly>[];
  @override
  void drawLine(Offset p1, Offset p2, Paint paint) => lines.add(_Line(paint.color, paint.strokeWidth));
  @override
  void drawPath(Path path, Paint paint) => paths.add(_Poly(path.getBounds(), paint.color, paint.style));
  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

void main() {
  const pal = OfficePalette.dark;
  const white = Color(0xFFFFFFFF);
  final scene = OfficeScene.standard();

  test('탁구대: 흰 가운데 선 1개와 네트만 있고 테두리 선은 없다', () {
    final rec = _Rec();
    drawPlayProp(rec, scene.props.firstWhere((p) => p.kind == 'pingpong'), pal);
    expect(rec.lines.where((l) => l.color == white && l.width == 1).length, 1, reason: '가운데 선 1개');
    expect(rec.lines.where((l) => l.color == white && l.width == 1.5).length, 1, reason: '네트 윗선 1개');
    expect(rec.paths.where((p) => p.color == white && p.style == PaintingStyle.stroke).length, 0,
        reason: '흰 테두리 선 없음');
  });

  test('시계: 두 바늘 끝이 모두 가운데보다 왼쪽이다', () {
    final hands = clockHands();
    expect(hands.length, 2, reason: '바늘 2개');
    for (final h in hands) {
      expect(h.tip.dx, lessThan(0), reason: '칸 좌표에서 왼쪽');
    }
    final m = OfficeRoomPainter.clockMatrix();
    for (final h in hands) {
      final sx = m[0] * h.tip.dx + m[4] * h.tip.dy;
      expect(sx, lessThan(0), reason: '화면에서도 가운데보다 왼쪽');
    }
    expect(hands[0].tip.dy, greaterThan(0), reason: '시침은 왼쪽 아래');
    expect(hands[1].tip.dy, lessThan(0), reason: '분침은 왼쪽 위(«>» 모양)');
  });

  test('냉장고: 자석 3개, 주황·파랑은 윗문, 초록은 아랫문', () {
    final fridge = scene.props.firstWhere((p) => p.kind == 'fridge');
    final ms = fridgeMagnets(fridge);
    expect(ms.length, 3, reason: '자석 3개');
    expect(ms.map((m) => m.color).toSet(),
        {const Color(0xFFF08A3C), const Color(0xFF4A7FD1), const Color(0xFF4CAF50)},
        reason: '주황 · 파랑 · 초록');
    final yf = fridge.y + 0.75;
    
    for (final m in ms) {
      final isGreen = m.color == const Color(0xFF4CAF50);
      final cy = iso(m.x + 0.035, yf, m.z + 0.035).dy;
      final splitY = iso(m.x + 0.035, yf, fridgeDoorSplitZ).dy;
      if (isGreen) {
        expect(m.z, lessThan(fridgeDoorSplitZ), reason: '초록은 아랫문');
        expect(cy, greaterThan(splitY), reason: '초록 화면 y 는 나눔선 아래');
      } else {
        expect(m.z, greaterThan(fridgeDoorSplitZ), reason: '주황 · 파랑은 윗문');
        expect(cy, lessThan(splitY), reason: '윗문 자석 화면 y 는 나눔선 위');
      }
    }
    final rec = _Rec();
    drawPantryProp(rec, fridge, pal);
    for (final m in ms) {
      final n = rec.paths.where((p) =>
          p.color.toARGB32() == m.color.toARGB32() && p.bounds.width < 20 && p.bounds.height < 20 && p.style == PaintingStyle.fill);
      expect(n.length, 1, reason: '그린 자석 사각형 ${m.color}');
    }
  });

  test('주방 하부장: 문짝 테두리 · 손잡이 선이 없다', () {
    final rec = _Rec();
    drawPantryProp(rec, scene.props.firstWhere((p) => p.kind == 'counter'), pal);
    expect(rec.lines.length, 0, reason: '손잡이 · 문짝 테두리 선 없음');
    expect(rec.paths.length, 3, reason: '블록 면 3개(왼 · 오른 · 윗)만');
  });
}
