// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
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
  const body = Color(0xFF6B4FA0);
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

void _lamp(Canvas c, OfficeProp p) {
  isoFloorEllipse(c, p.x, p.y, 0.8, 0.8, 0, const Color(0x33FFE9B0));
  const pole = Color(0xFF55555A);
  isoBox(c, p.x - 0.02, p.y - 0.02, 0, 0.04, 0.04, 1.4,
      top: shade(pole, 20), left: pole, right: shade(pole, -12));
  const shadeC = Color(0xFFF3E3C0);
  isoPoly(c, [
    iso(p.x - 0.12, p.y, 1.4),
    iso(p.x + 0.12, p.y, 1.4),
    iso(p.x + 0.2, p.y, 1.7),
    iso(p.x - 0.2, p.y, 1.7),
  ], shadeC, stroke: shade(shadeC, -30));
}
