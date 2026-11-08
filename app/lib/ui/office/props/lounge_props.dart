// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui';

import '../iso.dart';
import '../office_palette.dart';
import '../office_plan.dart';

const _bookW = 0.12;
const _shelfTiers = 3;

/// 서가 조각 하나에 그리는 책등 수. 그림과 시험이 같은 값을 쓴다.
int shelfBookCount(OfficeProp p) =>
    math.max(3, (p.w / _bookW).floor() - 1) * _shelfTiers;

/// 소파 · 탁자 · 빈백 · 서가 · 오락기 · 램프를 그린다. 그릴 종류가 아니면 false.
bool drawLoungeProp(Canvas canvas, OfficeProp p, OfficePalette pal) {
  switch (p.kind) {
    case 'couch':
      _couch(canvas, p, pal);
      return true;
    case 'coffeeTable':
      _coffeeTable(canvas, p, pal);
      return true;
    case 'beanbag':
      _beanbag(canvas, p);
      return true;
    case 'shelf':
      _shelf(canvas, p, pal);
      return true;
    case 'arcade':
      _arcade(canvas, p);
      return true;
    case 'lamp':
      _lamp(canvas, p);
      return true;
  }
  return false;
}

void _box(Canvas c, double x, double y, double z, double w, double d, double h, Color col) {
  isoBox(c, x, y, z, w, d, h, top: shade(col, 20), left: col, right: shade(col, -20));
}

void _couch(Canvas c, OfficeProp p, OfficePalette pal) {
  final w = p.w > 0 ? p.w : 2.8, d = p.d > 0 ? p.d : 0.8;
  // 등받이(뒤쪽)
  isoBox(c, p.x, p.y, 0, w, 0.2, 0.85,
      top: shade(pal.couch, 20), left: pal.couch, right: pal.couchD);
  // 방석
  isoBox(c, p.x + 0.25, p.y + 0.2, 0, w - 0.5, d - 0.2, 0.4,
      top: shade(pal.couch, 20), left: pal.couch, right: pal.couchD);
  // 팔걸이
  for (final x in [p.x, p.x + w - 0.25]) {
    isoBox(c, x, p.y + 0.2, 0, 0.25, d - 0.2, 0.6,
        top: shade(pal.couchD, 20), left: pal.couchD, right: shade(pal.couchD, -15));
  }
  // 노란 쿠션
  _box(c, p.x + 0.4, p.y + 0.3, 0.4, 0.4, 0.2, 0.3, const Color(0xFFE6B422));
}

void _coffeeTable(Canvas c, OfficeProp p, OfficePalette pal) {
  final w = p.w > 0 ? p.w : 1.6, d = p.d > 0 ? p.d : 0.7;
  isoBox(c, p.x, p.y, 0, w, d, 0.4, top: pal.deskTop, left: pal.deskL, right: pal.deskR);
  _box(c, p.x + 0.25, p.y + 0.2, 0.4, 0.4, 0.3, 0.05, const Color(0xFFD9534F));
  _box(c, p.x + w - 0.5, p.y + 0.25, 0.4, 0.15, 0.15, 0.15, const Color(0xFFF2F2F2));
}

void _beanbag(Canvas c, OfficeProp p) {
  final col = p.color ?? const Color(0xFFC96442);
  isoFloorEllipse(c, p.x, p.y, 0.5, 0.5, 0.08, shade(col, -20));
  isoFloorEllipse(c, p.x, p.y, 0.42, 0.42, 0.3, col);
  isoFloorEllipse(c, p.x, p.y, 0.28, 0.28, 0.45, shade(col, 20));
}

void _shelf(Canvas c, OfficeProp p, OfficePalette pal) {
  isoBox(c, p.x, p.y, 0, p.w, p.d, p.h,
      top: pal.deskTop, left: pal.deskL, right: pal.deskR);
  final yf = p.y + p.d;
  final board = shade(pal.deskL, -30);
  final n = shelfBookCount(p) ~/ _shelfTiers;
  const tiers = [0.05, 0.5, 0.95];
  final gap = (p.h - 0.2) / 3;
  var i = 0;
  for (var t = 0; t < _shelfTiers; t++) {
    final z0 = tiers[t] * p.h / 1.45;
    final bz = z0 + 0.03;
    for (var k = 0; k < n; k++) {
      final x0 = p.x + 0.06 + k * _bookW;
      final x1 = x0 + _bookW * 0.8;
      if (x1 > p.x + p.w) {
        i++;
        continue;
      }
      final bh = math.min(gap, 0.3 + (i % 4) * 0.04);
      isoQuadY(c, yf, x0, x1, bz, bz + bh, pal.book[i % pal.book.length]);
      i++;
    }
    isoLine(c, iso(p.x, yf, z0), iso(p.x + p.w, yf, z0), board, 1.5);
  }
}

void _arcade(Canvas c, OfficeProp p) {
  const body = officeArcadeBody;
  isoBox(c, p.x, p.y, 0, 0.7, 0.7, 1.6,
      top: shade(body, 20), left: body, right: shade(body, -20));
  final yf = p.y + 0.7;
  isoQuadY(c, yf, p.x, p.x + 0.7, 1.4, 1.55, const Color(0xFFE6B422));
  isoQuadY(c, yf, p.x + 0.08, p.x + 0.62, 0.95, 1.3, const Color(0xFF4FE0D0));
  // 조작판
  const panel = Color(0xFF3F2E66);
  isoBox(c, p.x + 0.05, yf, 0.75, 0.6, 0.15, 0.1,
      top: shade(panel, 20), left: panel, right: shade(panel, -15));
  for (final (dx, col) in [(0.2, const Color(0xFFD9534F)), (0.4, const Color(0xFFE6B422))]) {
    _box(c, p.x + dx, yf + 0.03, 0.85, 0.06, 0.06, 0.04, col);
  }
}

/// 갓 꼭짓점 4개. [poleTop] 은 갓 아랫변의 가운데. 화면에서 수평인 사다리꼴.
/// 순서: 윗변 왼쪽, 윗변 오른쪽, 아랫변 오른쪽, 아랫변 왼쪽.
List<Offset> lampShadePath(Offset poleTop, double s) {
  final x = poleTop.dx;
  final yb = poleTop.dy;
  final yt = yb - 0.55 * s;
  return [
    Offset(x - 0.225 * s, yt),
    Offset(x + 0.225 * s, yt),
    Offset(x + 0.45 * s, yb),
    Offset(x - 0.45 * s, yb),
  ];
}

const lampGlowColors = <Color>[
  Color(0x73E0A860),
  Color(0x40E0A860),
  Color(0x1FE0A860),
  Color(0x14E0A860),
];
const lampGlowStops = <double>[0, 0.55, 0.9, 1];

/// 2:1 타원 안에서 가운데가 밝은 방사 그라데이션.
Paint lampGlowPaint(Rect ellipse) {
  final cx = ellipse.center.dx;
  final cy = ellipse.center.dy;
  final k = ellipse.height / ellipse.width;
  final m = Float64List.fromList([
    1, 0, 0, 0, //
    0, k, 0, 0,
    0, 0, 1, 0,
    0, cy * (1 - k), 0, 1,
  ]);
  return Paint()
    ..shader = Gradient.radial(ellipse.center, ellipse.width / 2,
        lampGlowColors, lampGlowStops, TileMode.clamp, m);
}

Rect lampGlowRect(OfficeProp p) {
  final o = iso(p.x, p.y);
  final rx = isoFloorRx(1.15);
  final ry = isoFloorRy(1.15);
  return Rect.fromCenter(center: o, width: rx * 2, height: ry * 2);
}

void drawLampGlow(Canvas c, OfficeProp p) {
  final r = lampGlowRect(p);
  c.drawOval(r, lampGlowPaint(r));
  c.drawOval(
      r,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.5
        ..color = const Color(0x55B07840));
}

void _lamp(Canvas c, OfficeProp p) {
  const baseC = Color(0xFF3A3A40);
  const d = 0.14;
  isoPoly(c, [
    iso(p.x - d, p.y, 0.03),
    iso(p.x, p.y - d, 0.03),
    iso(p.x + d, p.y, 0.03),
    iso(p.x, p.y + d, 0.03),
  ], baseC);
  final poleTop = iso(p.x, p.y, 1.6);
  isoLine(c, iso(p.x, p.y, 0.03), poleTop, const Color(0xFF55555A), 2.5);
  const shadeC = Color(0xFFF3E3B5);
  final pts = lampShadePath(poleTop, 20);
  isoPoly(c, pts, shadeC);
  isoLine(c, pts[2], pts[3], shade(shadeC, -45), 1.5);
}
