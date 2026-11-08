// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:ui';

import '../iso.dart';
import '../office_palette.dart';
import '../office_plan.dart';

const _rackTop = Color(0xFF3A3D44), _rackL = Color(0xFF24262B), _rackR = Color(0xFF1B1D21);
const _ledGreen = Color(0xFF5CF08A), _ledBlue = Color(0xFF4A90E2), _ledOff = Color(0xFF2F3A33);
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
  }
  return false;
}

void _rack(Canvas c, OfficeProp p) {
  isoBox(c, p.x, p.y, 0, 0.7, 0.6, 1.9, top: _rackTop, left: _rackL, right: _rackR);
  final yf = p.y + 0.6;
  for (var r = 0; r < 7; r++) {
    for (var k = 0; k < 4; k++) {
      final n = r * 4 + k;
      final color = n % 5 == 0 ? _ledOff : (n % 3 == 0 ? _ledBlue : _ledGreen);
      final o = iso(p.x + 0.12 + k * 0.13, yf, 1.7 - r * 0.22);
      c.drawRect(Rect.fromLTWH(o.dx, o.dy, 2.5, 2), Paint()..color = color);
    }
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
  isoBox(c, p.x - 0.18, p.y - 0.18, 0, 0.36, 0.36, 0.3,
      top: shade(pal.pot, 10), left: pal.pot, right: shade(pal.pot, -15));
  final b = iso(p.x, p.y, 0.3);
  for (var i = 0; i < 6; i++) {
    final a = i / 6 * math.pi * 2;
    _leaf(c, Offset(b.dx + math.cos(a) * 6, b.dy - 13 + math.sin(a) * 3), a / 3, 11, 26, pal.plant);
  }
  _leaf(c, Offset(b.dx, b.dy - 20), 0, 10, 20, shade(pal.plant, 22));
}

void _leaf(Canvas c, Offset center, double angle, double w, double h, Color color) {
  c.save();
  c.translate(center.dx, center.dy);
  c.rotate(angle);
  c.drawOval(Rect.fromCenter(center: Offset.zero, width: w, height: h), Paint()..color = color);
  c.restore();
}
