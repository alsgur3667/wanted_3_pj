// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:ui';

import '../iso.dart';
import '../office_palette.dart';
import '../office_plan.dart';

/// 탁구대 · 자판기 · 축구 게임대 · 전화 부스를 그린다. 그릴 종류가 아니면 false.
bool drawPlayProp(Canvas canvas, OfficeProp p, OfficePalette pal) {
  switch (p.kind) {
    case 'pingpong':
      _pingpong(canvas, p, pal);
      return true;
    case 'vending':
      _vending(canvas, p);
      return true;
    case 'foosball':
      _foosball(canvas, p);
      return true;
    case 'booth':
      _booth(canvas, p, pal);
      return true;
  }
  return false;
}

void _line(Canvas c, Offset a, Offset b, Color col, [double w = 1]) {
  c.drawLine(a, b, Paint()..color = col..strokeWidth = w);
}

void _quadX(Canvas c, double x, double y0, double y1, double z0, double z1, Color col) {
  isoPoly(c, [iso(x, y0, z0), iso(x, y1, z0), iso(x, y1, z1), iso(x, y0, z1)], col);
}

void _quadY(Canvas c, double y, double x0, double x1, double z0, double z1, Color col) {
  isoPoly(c, [iso(x0, y, z0), iso(x1, y, z0), iso(x1, y, z1), iso(x0, y, z1)], col);
}

void _pingpong(Canvas c, OfficeProp p, OfficePalette pal) {
  const m = 0.6;
  isoPoly(c, [
    iso(p.x - m, p.y - m, 0.002),
    iso(p.x + p.w + m, p.y - m, 0.002),
    iso(p.x + p.w + m, p.y + p.d + m, 0.002),
    iso(p.x - m, p.y + p.d + m, 0.002),
  ], pal.mat);
  const leg = Color(0xFF3A3F47);
  for (final lx in [p.x + 0.1, p.x + p.w - 0.18]) {
    for (final ly in [p.y + 0.1, p.y + p.d - 0.18]) {
      isoBox(c, lx, ly, 0, 0.08, 0.08, 0.7,
          top: shade(leg, 20), left: leg, right: shade(leg, -12));
    }
  }
  const green = Color(0xFF2E7D4F);
  isoBox(c, p.x, p.y, 0.7, p.w, p.d, 0.06,
      top: green, left: shade(green, -30), right: shade(green, -45));
  const z = 0.77;
  const white = Color(0xFFFFFFFF);
  isoPoly(c, [
    iso(p.x + 0.05, p.y + 0.05, z),
    iso(p.x + p.w - 0.05, p.y + 0.05, z),
    iso(p.x + p.w - 0.05, p.y + p.d - 0.05, z),
    iso(p.x + 0.05, p.y + p.d - 0.05, z),
  ], null, stroke: white);
  _line(c, iso(p.x + 0.05, p.y + p.d / 2, z), iso(p.x + p.w - 0.05, p.y + p.d / 2, z), white);
  final nx = p.x + p.w / 2;
  _quadX(c, nx, p.y, p.y + p.d, z, z + 0.15, const Color(0x99FFFFFF));
  _line(c, iso(nx, p.y, z + 0.15), iso(nx, p.y + p.d, z + 0.15), white, 1.5);
}

void _vending(Canvas c, OfficeProp p) {
  final col = p.color ?? const Color(0xFFC0392B);
  const w = 0.7, d = 0.75, h = 1.9;
  isoBox(c, p.x, p.y, 0, w, d, h,
      top: shade(col, 25), left: col, right: shade(col, -20));
  final xf = p.x + w;
  _quadX(c, xf, p.y + 0.08, p.y + d - 0.08, 0.55, h - 0.1, const Color(0xFF1B2230));
  const drinks = [
    Color(0xFFE6B422), Color(0xFF4CAF50), Color(0xFFD9534F), Color(0xFF4A7FD1), Color(0xFFF08A3C),
  ];
  var i = 0;
  for (var r = 0; r < 5; r++) {
    for (var k = 0; k < 4; k++) {
      final y0 = p.y + 0.12 + k * 0.145;
      final z0 = 0.62 + r * 0.22;
      _quadX(c, xf, y0, y0 + 0.1, z0, z0 + 0.15, drinks[(i++ + r) % drinks.length]);
    }
  }
  _quadX(c, xf, p.y + 0.2, p.y + d - 0.2, 0.12, 0.38, const Color(0xFF0E0E12));
}

void _foosball(Canvas c, OfficeProp p) {
  const wood = Color(0xFF8A5A33);
  for (final lx in [p.x + 0.05, p.x + p.w - 0.13]) {
    for (final ly in [p.y + 0.05, p.y + p.d - 0.13]) {
      isoBox(c, lx, ly, 0, 0.08, 0.08, 0.75,
          top: shade(wood, 20), left: wood, right: shade(wood, -20));
    }
  }
  isoBox(c, p.x, p.y, 0.75, p.w, p.d, 0.12,
      top: shade(wood, 15), left: wood, right: shade(wood, -20));
  const z = 0.87;
  isoPoly(c, [
    iso(p.x + 0.08, p.y + 0.08, z),
    iso(p.x + p.w - 0.08, p.y + 0.08, z),
    iso(p.x + p.w - 0.08, p.y + p.d - 0.08, z),
    iso(p.x + 0.08, p.y + p.d - 0.08, z),
  ], const Color(0xFF3E9A5C));
  const red = Color(0xFFD9534F), blue = Color(0xFF2F6FB0);
  const rod = Color(0xFFB8BCC2);
  final step = (p.w - 0.3) / 8;
  for (var i = 0; i < 8; i++) {
    final x = p.x + 0.15 + step * (i + 0.5);
    _line(c, iso(x, p.y, z + 0.1), iso(x, p.y + p.d, z + 0.1), rod, 1.5);
    final col = i.isEven ? red : blue;
    for (final fy in [p.y + 0.2, p.y + p.d / 2 - 0.03, p.y + p.d - 0.26]) {
      isoBox(c, x - 0.03, fy, z, 0.06, 0.06, 0.16,
          top: shade(col, 25), left: col, right: shade(col, -20));
    }
  }
}

void _booth(Canvas c, OfficeProp p, OfficePalette pal) {
  const s = 1.3;
  final glass = Color.alphaBlend(pal.glass, const Color(0x336A8CA8));
  final edge = pal.glassEdge;
  if (p.extra['part'] == 'front') {
    _quadY(c, p.y + s, p.x, p.x + s, 0, 2.1, glass);
    _quadX(c, p.x + s, p.y, p.y + s, 0, 2.1, glass);
    for (final pt in [
      [p.x + s, p.y],
      [p.x + s, p.y + s],
      [p.x, p.y + s],
    ]) {
      _line(c, iso(pt[0], pt[1], 0), iso(pt[0], pt[1], 2.1), edge, 1.5);
    }
    const roof = Color(0xFF4A5566);
    isoBox(c, p.x - 0.05, p.y - 0.05, 2.1, s + 0.1, s + 0.1, 0.08,
        top: shade(roof, 20), left: roof, right: shade(roof, -15));
  } else {
    isoPoly(c, [
      iso(p.x, p.y, 0.003),
      iso(p.x + s, p.y, 0.003),
      iso(p.x + s, p.y + s, 0.003),
      iso(p.x, p.y + s, 0.003),
    ], const Color(0xFF59606C));
    _quadY(c, p.y, p.x, p.x + s, 0, 2.1, glass);
    _quadX(c, p.x, p.y, p.y + s, 0, 2.1, glass);
    _line(c, iso(p.x, p.y, 0), iso(p.x, p.y, 2.1), edge, 1.5);
    const seat = Color(0xFFE07B4F);
    final sx = p.x + 0.45, sy = p.y + 0.45;
    for (final lx in [sx, sx + 0.3]) {
      for (final ly in [sy, sy + 0.3]) {
        isoBox(c, lx, ly, 0, 0.05, 0.05, 0.4,
            top: seat, left: shade(seat, -25), right: shade(seat, -40));
      }
    }
    isoBox(c, sx - 0.05, sy - 0.05, 0.4, 0.45, 0.45, 0.07,
        top: shade(seat, 20), left: seat, right: shade(seat, -20));
  }
}
