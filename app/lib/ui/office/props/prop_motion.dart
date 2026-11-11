// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter/painting.dart' show HSLColor;

import '../iso.dart';
import '../office_plan.dart';
import 'office_extra_props.dart';
import 'pantry_props.dart';
import 'play_props.dart';

/// 소품의 움직이는 부분(11/11). 시각이 0 보다 클 때만 원래 그림 위에 덧그린다. 그래서 멈춘 그림은 11/09 그대로다.
/// [busy] 는 지금 일하는 사람 수(서버 불빛), [working] 은 이 책상에 일하는 사람이 앉아 있는지(모니터).
void drawPropMotion(Canvas c, OfficeProp p, {double t = 0, int busy = 0, bool working = false}) {
  if (t <= 0) return;
  switch (p.kind) {
    case 'rack':
      _rack(c, p, t, busy);
    case 'coffee':
      _coffeeLight(c, p, t);
    case 'cooler':
      _coolerBubble(c, p, t);
    case 'arcade':
      _arcadeScreen(c, p, t);
    case 'vending':
      _vendingGlow(c, p, t);
    case 'deskPod':
      if (working) _monitor(c, p, t);
  }
}

Paint _fill(Color col) => Paint()..color = col;

/// 서버 불빛: 바쁜 사람이 많을수록 많은 칸이 깜빡인다(office.js:816-821).
void _rack(Canvas c, OfficeProp p, double t, int busy) {
  final pts = rackLedPoints(p.x, p.y);
  const cols = 4;
  final limit = math.max(4, busy * 3);
  for (var i = 0; i < pts.length; i++) {
    final r = i ~/ cols, k = i % cols;
    final on = math.sin(t * 1000 / (180 + r * 37 + k * 53) + r * k) > 0.2 && i < limit;
    final col = on ? (k % 3 == 0 ? const Color(0xFFFFB347) : const Color(0xFF5CF08A)) : const Color(0xFF2F3A33);
    c.drawRect(Rect.fromCenter(center: pts[i], width: 2, height: 1.5), _fill(col));
  }
}

/// 커피 머신 앞 불이 켜졌다 꺼진다(office.js:875).
void _coffeeLight(Canvas c, OfficeProp p, double t) {
  const z = 0.9;
  final yf = p.y + 0.45;
  final on = math.sin(t * 1000 / 400) > 0;
  isoPoly(c, [
    iso(p.x + 0.4, yf, z + 0.36),
    iso(p.x + 0.45, yf, z + 0.36),
    iso(p.x + 0.45, yf, z + 0.4),
    iso(p.x + 0.4, yf, z + 0.4),
  ], on ? const Color(0xFFFF6B4A) : const Color(0xFF7A3A2A));
}

/// 정수기 물통 안에서 거품 하나가 올라간다(office.js:905-907).
void _coolerBubble(Canvas c, OfficeProp p, double t) {
  final b = coolerBottlePath(p).getBounds();
  final k = (t * 1000 / 1800) % 1;
  c.drawCircle(Offset(b.center.dx + 2, b.bottom - 2 - k * (b.height - 4)), 1.2, _fill(const Color(0xD9FFFFFF)));
}

/// 오락기 화면 색이 돌고 작은 점이 오간다(office.js:960-962).
void _arcadeScreen(Canvas c, OfficeProp p, double t) {
  final yf = p.y + 0.7;
  final hue = (t * 1000 / 20) % 360;
  isoQuadY(c, yf, p.x + 0.08, p.x + 0.62, 0.95, 1.3, HSLColor.fromAHSL(1, hue, 0.7, 0.55).toColor());
  final blip = iso(p.x + 0.25 + 0.2 * math.sin(t * 1000 / 300), yf, 1.12);
  c.drawRect(Rect.fromLTWH(blip.dx, blip.dy, 3, 3), _fill(const Color(0xFFFFFFFF)));
}

/// 자판기 옆 불빛(office.js:997-1000).
void _vendingGlow(Canvas c, OfficeProp p, double t) {
  final s = vendingShape(p);
  final g = iso(s.faceX, p.y + 0.65, 1.2);
  final on = math.sin(t * 1000 / 700 + p.y) > 0;
  c.drawRect(Rect.fromLTWH(g.dx - 1, g.dy - 3, 2, 6), _fill(on ? const Color(0xFF99EEFF) : const Color(0xFF44AADD)));
}

/// 일하는 사람의 모니터. 앞을 보는 책상은 코드 줄이 흐르고(office.js:1084-1110), 뒤돌아 앉은 책상은 모니터 뒤 불이 깜빡인다(:1064-1069).
void _monitor(Canvas c, OfficeProp p, double t) {
  final side = (p.extra['side'] as String?) ?? 's';
  final mx = p.x + 0.45;
  final phase = (p.x * 7 + p.y * 3) % (2 * math.pi);
  const top = 0.79;
  if (side == 'n') {
    final g = iso(mx + 0.3, p.y + 0.5, top + 0.24);
    final a = 0.6 + 0.4 * math.sin(t * 2.5 + phase);
    c.drawCircle(g, 1.8, _fill(Color.fromRGBO(92, 240, 138, a)));
    return;
  }
  const z0 = top + 0.08, z1 = top + 0.4, h = z1 - z0, w = 0.52;
  final y = p.y + 0.26;
  final screen = [iso(mx + 0.04, y, z0), iso(mx + 0.56, y, z0), iso(mx + 0.56, y, z1), iso(mx + 0.04, y, z1)];
  final clip = Path()..addPolygon(screen, true);
  c.save();
  c.clipPath(clip);
  c.drawPath(clip, _fill(const Color(0xFF123D2E)));
  final scroll = (t * 1.2 + phase) % 1;
  for (var i = -1; i < 6; i++) {
    final zz = z1 - 0.05 - (i + scroll) * h / 5;
    final len = math.min(0.12 + ((i * 37 + (p.x * 10).round()) % 7).abs() / 20, w - 0.1);
    final paint = Paint()
      ..color = i % 3 == 0 ? const Color(0xFF5CF08A) : const Color(0x8CFFFFFF)
      ..strokeWidth = 1.5;
    c.drawLine(iso(mx + 0.09, y, zz), iso(mx + 0.09 + len, y, zz), paint);
  }
  c.restore();
}
