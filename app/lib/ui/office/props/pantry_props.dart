// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:ui';

import 'package:flutter/foundation.dart' show visibleForTesting;

import '../iso.dart';
import '../office_palette.dart';
import '../office_plan.dart';

const _white = Color(0xFFF2F2F2), _whiteL = Color(0xFFD0D0D0), _whiteR = Color(0xFFBBBBBB);
const _black = Color(0xFF2A2A2E);

/// 조리대 · 커피 머신 · 싱크 · 냉장고 · 정수기 · 둥근 탁자 · 바 의자를 그린다. 그릴 종류가 아니면 false.
bool drawPantryProp(Canvas canvas, OfficeProp p, OfficePalette pal) {
  switch (p.kind) {
    case 'counter':
      _counter(canvas, p, pal);
      return true;
    case 'coffee':
      _coffee(canvas, p);
      return true;
    case 'sink':
      _sink(canvas, p, pal);
      return true;
    case 'fridge':
      _fridge(canvas, p);
      return true;
    case 'cooler':
      _cooler(canvas, p);
      return true;
    case 'roundTable':
      _roundTable(canvas, p, pal);
      return true;
    case 'barStool':
      _barStool(canvas, p);
      return true;
  }
  return false;
}

void _counter(Canvas c, OfficeProp p, OfficePalette pal) {
  isoBox(c, p.x, p.y, 0, p.w, p.d, p.h,
      top: pal.counter, left: pal.counterL, right: pal.counterR);
  final ln = shade(pal.counterL, -25);
  final yf = p.y + p.d;
  final x0 = p.x + 0.06, x1 = p.x + p.w - 0.06;
  for (final x in [x0, x1]) {
    isoLine(c, iso(x, yf, 0.05), iso(x, yf, p.h - 0.12), ln);
  }
  isoLine(c, iso(x0, yf, p.h - 0.12), iso(x1, yf, p.h - 0.12), ln);
  isoLine(c, iso(x0, yf, 0.05), iso(x1, yf, 0.05), ln);
  final mx = p.x + p.w / 2;
  isoLine(c, iso(mx - 0.1, yf, p.h - 0.22), iso(mx + 0.1, yf, p.h - 0.22), ln);
}

void _coffee(Canvas c, OfficeProp p) {
  const z = 0.9;
  isoBox(c, p.x, p.y, z, 0.5, 0.45, 0.45,
      top: shade(_black, 20), left: _black, right: shade(_black, -12));
  final yf = p.y + 0.45;
  isoPoly(c, [
    iso(p.x + 0.12, yf, z + 0.1),
    iso(p.x + 0.38, yf, z + 0.1),
    iso(p.x + 0.38, yf, z + 0.28),
    iso(p.x + 0.12, yf, z + 0.28),
  ], const Color(0xFF111114));
  isoBox(c, p.x + 0.2, p.y + 0.3, z, 0.1, 0.1, 0.1,
      top: const Color(0xFFFFFFFF), left: _white, right: _whiteL);
  isoPoly(c, [
    iso(p.x + 0.4, yf, z + 0.36),
    iso(p.x + 0.45, yf, z + 0.36),
    iso(p.x + 0.45, yf, z + 0.4),
    iso(p.x + 0.4, yf, z + 0.4),
  ], const Color(0xFFD9534F));
}

void _sink(Canvas c, OfficeProp p, OfficePalette pal) {
  const z = 0.9;
  isoPoly(c, [
    iso(p.x, p.y, z + 0.005),
    iso(p.x + 0.6, p.y, z + 0.005),
    iso(p.x + 0.6, p.y + 0.45, z + 0.005),
    iso(p.x, p.y + 0.45, z + 0.005),
  ], const Color(0xFF8A9096), stroke: const Color(0xFF6C7278));
  isoPoly(c, [
    iso(p.x + 0.06, p.y + 0.08, z + 0.01),
    iso(p.x + 0.54, p.y + 0.08, z + 0.01),
    iso(p.x + 0.54, p.y + 0.38, z + 0.01),
    iso(p.x + 0.06, p.y + 0.38, z + 0.01),
  ], const Color(0xFF666C72));
  isoBox(c, p.x + 0.27, p.y + 0.04, z, 0.06, 0.06, 0.3,
      top: shade(pal.metal, 25), left: pal.metal, right: shade(pal.metal, -15));
  isoBox(c, p.x + 0.27, p.y + 0.04, z + 0.3, 0.06, 0.2, 0.05,
      top: shade(pal.metal, 25), left: pal.metal, right: shade(pal.metal, -15));
}

void _fridge(Canvas c, OfficeProp p) {
  isoBox(c, p.x, p.y, 0, 0.8, 0.75, 1.9, top: _white, left: _whiteL, right: _whiteR);
  final yf = p.y + 0.75;
  const ln = Color(0xFF9A9A9A);
  isoLine(c, iso(p.x, yf, 1.25), iso(p.x + 0.8, yf, 1.25), ln);
  isoLine(c, iso(p.x + 0.65, yf, 1.35), iso(p.x + 0.65, yf, 1.7), ln);
  isoLine(c, iso(p.x + 0.65, yf, 0.7), iso(p.x + 0.65, yf, 1.15), ln);
  var i = 0;
  for (final col in const [Color(0xFFD9534F), Color(0xFF4A7FD1), Color(0xFF4CAF50), Color(0xFFE6B422)]) {
    final mx = p.x + 0.1 + (i % 2) * 0.12, mz = 1.5 + (i ~/ 2) * 0.14;
    isoPoly(c, [
      iso(mx, yf, mz),
      iso(mx + 0.07, yf, mz),
      iso(mx + 0.07, yf, mz + 0.07),
      iso(mx, yf, mz + 0.07),
    ], col);
    i++;
  }
}

const double _coolerR = 0.15, _coolerCylH = 0.28;

Offset _coolerCenter(OfficeProp p) => iso(p.x + 0.2, p.y + 0.2, 0.95);

/// 정수기 돔 물통: 아래는 원기둥, 위는 반구.
@visibleForTesting
Path coolerBottlePath(OfficeProp p) {
  final o = _coolerCenter(p);
  final rx = isoFloorRx(_coolerR), ry = isoFloorRy(_coolerR);
  final top = o.dy - _coolerCylH * tileH;
  const pi = 3.14159265358979;
  return Path()
    ..moveTo(o.dx - rx, top)
    ..lineTo(o.dx - rx, o.dy)
    ..arcTo(Rect.fromCenter(center: o, width: 2 * rx, height: 2 * ry), pi, -pi, false)
    ..lineTo(o.dx + rx, top)
    // 반구: 위끝에서 왼쪽으로 반원(반지름 rx 가로, 세로는 1.3배)
    ..arcTo(Rect.fromCenter(center: Offset(o.dx, top), width: 2 * rx, height: 2 * rx * 1.3),
        0, -pi, false)
    ..close();
}

void _cooler(Canvas c, OfficeProp p) {
  isoBox(c, p.x, p.y, 0, 0.4, 0.4, 0.95, top: _white, left: _whiteL, right: _whiteR);
  c.drawPath(coolerBottlePath(p), Paint()..color = const Color(0xCC7FB8E6));
  final o = _coolerCenter(p);
  final rx = isoFloorRx(_coolerR), ry = isoFloorRy(_coolerR);
  c.drawPath(
      Path()
        ..moveTo(o.dx - rx * 0.55, o.dy - 0.1 * tileH)
        ..lineTo(o.dx - rx * 0.55, o.dy - _coolerCylH * tileH + 2),
      Paint()
        ..color = const Color(0xCCA9D2F2)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..strokeCap = StrokeCap.round);
  c.drawPath(
      Path()..addArc(Rect.fromCenter(center: o, width: 2 * rx, height: 2 * ry), 0, 3.14159265),
      Paint()
        ..color = const Color(0xCC6AA3D1)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1);
  final yf = p.y + 0.4;
  isoPoly(c, [
    iso(p.x + 0.17, yf, 0.62),
    iso(p.x + 0.23, yf, 0.62),
    iso(p.x + 0.23, yf, 0.68),
    iso(p.x + 0.17, yf, 0.68),
  ], const Color(0xFF2F7FD1));
}

void _roundTable(Canvas c, OfficeProp p, OfficePalette pal) {
  const r = 0.45;
  isoBox(c, p.x - 0.05, p.y - 0.05, 0, 0.1, 0.1, 0.72,
      top: pal.deskL, left: pal.deskL, right: pal.deskR);
  isoFloorEllipse(c, p.x, p.y, r, r, 0.72, pal.deskR);
  final lo = iso(p.x, p.y, 0.72), hi = iso(p.x, p.y, 0.78);
  final rx = isoFloorRx(r);
  final side = Path()
    ..moveTo(lo.dx - rx, lo.dy)
    ..lineTo(hi.dx - rx, hi.dy)
    ..lineTo(hi.dx + rx, hi.dy)
    ..lineTo(lo.dx + rx, lo.dy)
    ..close();
  c.drawPath(side, Paint()..color = pal.deskR);
  isoFloorEllipse(c, p.x, p.y, r, r, 0.78, pal.deskTop);
  isoFloorEllipse(c, p.x, p.y, roundTablePlateR, roundTablePlateR, 0.785, const Color(0xFFF2F2F2));
  isoFloorEllipse(c, p.x, p.y, roundTableFoodR, roundTableFoodR, 0.79, const Color(0xFFE0A050));
}

const roundTablePlateR = 0.14;
const roundTableFoodR = 0.063;

void _barStool(Canvas c, OfficeProp p) {
  final h = p.h > 0 ? p.h : 0.45;
  const leg = Color(0xFF3A3A3E);
  isoBox(c, p.x - 0.03, p.y - 0.03, 0, 0.06, 0.06, h,
      top: leg, left: leg, right: shade(leg, -12));
  final col = p.color ?? const Color(0xFFC9A24C);
  isoBox(c, p.x - 0.18, p.y - 0.18, h, 0.36, 0.36, 0.06,
      top: shade(col, 20), left: col, right: shade(col, -20));
}
