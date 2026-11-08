// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:ui';

import '../iso.dart';
import '../office_palette.dart';
import '../office_plan.dart';

const _rackTop = Color(0xFF3A3D44), _rackL = Color(0xFF24262B), _rackR = Color(0xFF1B1D21);
const _paper = Color(0xFFE8E8E8), _paperL = Color(0xFFC8C8C8), _paperR = Color(0xFFB3B3B3);
const _darkPlate = Color(0xFF3A3A3E);

/// 서버 랙 · 복사기 · 화분을 그린다. 그릴 종류가 아니면 false.
bool drawOfficeExtraProp(Canvas canvas, OfficeProp p, OfficePalette pal) {
  switch (p.kind) {
    case 'rack':
      _rack(canvas, p);
      return true;
    case 'printer':
      _printer(canvas, p, pal);
      return true;
    case 'plant':
      _plant(canvas, p, pal);
      return true;
    case 'cat':
      _cat(canvas, p);
      return true;
  }
  return false;
}

void _rack(Canvas c, OfficeProp p) {
  isoBox(c, p.x, p.y, 0, 0.7, 0.6, 1.9, top: _rackTop, left: _rackL, right: _rackR);
  final yf = p.y + 0.6;
  const dots = [(0, 1), (2, 3), (1, 4), (3, 5), (0, 6)];
  for (final (k, r) in dots) {
    final o = iso(p.x + 0.12 + k * 0.13, yf, 1.7 - r * 0.22);
    c.drawRect(Rect.fromLTWH(o.dx, o.dy, 2.5, 2), Paint()..color = officeRackLed);
  }
}

void _printer(Canvas c, OfficeProp p, OfficePalette pal) {
  isoBox(c, p.x, p.y, 0, 0.75, 0.55, 0.55,
      top: pal.deskTop, left: pal.deskL, right: pal.deskR);
  isoBox(c, p.x + 0.05, p.y + 0.05, 0.55, 0.65, 0.45, 0.28,
      top: _paper, left: _paperL, right: _paperR);
  isoBox(c, p.x + 0.15, p.y + 0.35, 0.83, 0.45, 0.15, 0.02,
      top: _paper, left: _paperL, right: _paperR);
  const z = 0.835;
  isoPoly(c, [
    iso(p.x + 0.1, p.y + 0.1, z),
    iso(p.x + 0.55, p.y + 0.1, z),
    iso(p.x + 0.55, p.y + 0.3, z),
    iso(p.x + 0.1, p.y + 0.3, z),
  ], _darkPlate);
}

void _plant(Canvas c, OfficeProp p, OfficePalette pal) {
  final onPanel = p.extra['onPanel'] == true;
  final z = (p.extra['z'] as num?)?.toDouble() ?? 0.0;
  final k = onPanel ? 0.5 : 1.0;
  final r = 0.18 * k;
  isoBox(c, p.x - r, p.y - r, z, r * 2, r * 2, 0.3 * k,
      top: shade(pal.pot, 10), left: pal.pot, right: shade(pal.pot, -15));
  final b = iso(p.x, p.y, z + 0.3 * k);
  for (var i = 0; i < 6; i++) {
    final a = i / 6 * math.pi * 2;
    _leaf(c, Offset(b.dx + math.cos(a) * 6 * k, b.dy - 13 * k + math.sin(a) * 3 * k), a / 3,
        11 * k, 26 * k, pal.plant);
  }
  _leaf(c, Offset(b.dx, b.dy - 20 * k), 0, 10 * k, 20 * k, shade(pal.plant, 22));
}

/// 바닥에 앉은 작은 주황 고양이: 그림자 · 말린 꼬리 · 둥근 몸 · 머리 · 세모 귀.
void _cat(Canvas c, OfficeProp p) {
  final b = iso(p.x, p.y, 0);
  c.drawOval(Rect.fromCenter(center: b.translate(0, 1), width: 16, height: 5),
      Paint()..color = const Color(0x55000000));
  final tail = Path()
    ..moveTo(b.dx + 4, b.dy - 1)
    ..cubicTo(b.dx + 13, b.dy - 1, b.dx + 13, b.dy - 10, b.dx + 8, b.dy - 9);
  c.drawPath(
      tail,
      Paint()
        ..color = officeCatDark
        ..style = PaintingStyle.stroke
        ..strokeWidth = 3
        ..strokeCap = StrokeCap.round);
  c.drawOval(Rect.fromCenter(center: b.translate(0, -6), width: 13, height: 12),
      Paint()..color = officeCat);
  c.drawOval(Rect.fromCenter(center: b.translate(0, -4), width: 6, height: 6),
      Paint()..color = shade(officeCat, 25));
  final head = b.translate(-1, -14);
  c.drawCircle(head, 4.5, Paint()..color = officeCat);
  for (final s in [-1.0, 1.0]) {
    final ex = head.dx + s * 2.6;
    c.drawPath(
        Path()
          ..moveTo(ex - 2, head.dy - 2)
          ..lineTo(ex + s * 0.5, head.dy - 7.5)
          ..lineTo(ex + 2, head.dy - 2)
          ..close(),
        Paint()..color = officeCatDark);
  }
}

void _leaf(Canvas c, Offset center, double angle, double w, double h, Color color) {
  c.save();
  c.translate(center.dx, center.dy);
  c.rotate(angle);
  c.drawOval(Rect.fromCenter(center: Offset.zero, width: w, height: h), Paint()..color = color);
  c.restore();
}
