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

/// 바닥에 앉은 주황 고양이: 몸 · 머리 · 귀 · 꼬리.
void _cat(Canvas c, OfficeProp p) {
  const k = 1.7;
  final x = p.x, y = p.y;
  // 앉은 몸: 뒤쪽이 높은 둥근 덩어리처럼 두 상자를 쌓는다.
  isoBox(c, x, y, 0, 0.26 * k, 0.22 * k, 0.12 * k,
      top: shade(officeCat, 15), left: officeCat, right: shade(officeCat, -20));
  isoBox(c, x + 0.03 * k, y + 0.03 * k, 0.12 * k, 0.2 * k, 0.16 * k, 0.12 * k,
      top: shade(officeCat, 15), left: officeCat, right: shade(officeCat, -20));
  // 머리: 앞(화면 아래쪽)으로 내민다.
  isoBox(c, x + 0.02 * k, y + 0.2 * k, 0.2 * k, 0.2 * k, 0.16 * k, 0.14 * k,
      top: shade(officeCat, 20), left: officeCat, right: shade(officeCat, -20));
  for (final ex in [x + 0.03 * k, x + 0.13 * k]) {
    isoPoly(c, [
      iso(ex, y + 0.2 * k, 0.34 * k),
      iso(ex + 0.06 * k, y + 0.2 * k, 0.34 * k),
      iso(ex + 0.03 * k, y + 0.2 * k, 0.46 * k),
    ], officeCatDark);
  }
  // 위로 말린 꼬리.
  isoPoly(c, [
    iso(x + 0.26 * k, y + 0.04 * k, 0.0),
    iso(x + 0.42 * k, y + 0.04 * k, 0.0),
    iso(x + 0.42 * k, y + 0.04 * k, 0.3 * k),
    iso(x + 0.36 * k, y + 0.04 * k, 0.3 * k),
    iso(x + 0.36 * k, y + 0.04 * k, 0.08 * k),
    iso(x + 0.26 * k, y + 0.04 * k, 0.08 * k),
  ], officeCatDark);
}

void _leaf(Canvas c, Offset center, double angle, double w, double h, Color color) {
  c.save();
  c.translate(center.dx, center.dy);
  c.rotate(angle);
  c.drawOval(Rect.fromCenter(center: Offset.zero, width: w, height: h), Paint()..color = color);
  c.restore();
}
