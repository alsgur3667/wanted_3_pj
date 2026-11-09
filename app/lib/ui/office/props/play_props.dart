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
  isoLine(c, iso(p.x + 0.05, p.y + p.d / 2, z), iso(p.x + p.w - 0.05, p.y + p.d / 2, z), white);
  final nx = p.x + p.w / 2;
  isoQuadX(c, nx, p.y, p.y + p.d, z, z + 0.15, const Color(0x99FFFFFF));
  isoLine(c, iso(nx, p.y, z + 0.15), iso(nx, p.y + p.d, z + 0.15), white, 1.5);
}

/// 축구 게임대 선수 하나. 바닥 직사각형 + 높이.
class FoosPlayer {
  const FoosPlayer(this.rect, this.h, this.color);
  final Rect rect;
  final double h;
  final Color color;
}

/// 축구 게임대 막대 하나.
class FoosRod {
  const FoosRod(this.x, this.color, this.players);
  final double x;
  final Color color;
  final List<FoosPlayer> players;
}

class FoosballShape {
  const FoosballShape({
    required this.board,
    required this.boardZ,
    required this.frame,
    required this.leg,
    required this.rodStep,
    required this.rods,
  });
  final Rect board;
  final double boardZ;
  final Color frame;
  final Color leg;
  final double rodStep;
  final List<FoosRod> rods;
}

FoosballShape foosballShape(OfficeProp p) {
  const red = Color(0xFFD9534F), blue = Color(0xFF2F6FB0);
  final step = (p.w - 0.3) / 7;
  final rods = <FoosRod>[];
  for (var i = 0; i < 7; i++) {
    final x = p.x + 0.15 + step * (i + 0.5);
    final col = i.isEven ? red : blue;
    final ys = i.isEven ? [p.y + p.d / 2] : [p.y + p.d / 3, p.y + p.d * 2 / 3];
    rods.add(FoosRod(x, const Color(0xFFD8DCE0), [
      for (final y in ys)
        FoosPlayer(Rect.fromCenter(center: Offset(x, y), width: 0.04, height: 0.04), 0.11, col),
    ]));
  }
  return FoosballShape(
    board: Rect.fromLTRB(p.x + 0.08, p.y + 0.08, p.x + p.w - 0.08, p.y + p.d - 0.08),
    boardZ: 0.87,
    frame: const Color(0xFF4A3A2E),
    leg: const Color(0xFF4A3A2E),
    rodStep: step,
    rods: rods,
  );
}

void _foosball(Canvas c, OfficeProp p) {
  final s = foosballShape(p);
  for (final lx in [p.x + 0.05, p.x + p.w - 0.13]) {
    for (final ly in [p.y + 0.05, p.y + p.d - 0.13]) {
      isoBox(c, lx, ly, 0, 0.08, 0.08, 0.75,
          top: shade(s.leg, 20), left: s.leg, right: shade(s.leg, -20));
    }
  }
  isoBox(c, p.x, p.y, 0.75, p.w, p.d, 0.12,
      top: shade(s.frame, 15), left: s.frame, right: shade(s.frame, -20));
  final b = s.board, z = s.boardZ;
  isoPoly(c, [
    iso(b.left, b.top, z),
    iso(b.right, b.top, z),
    iso(b.right, b.bottom, z),
    iso(b.left, b.bottom, z),
  ], const Color(0xFF3E9A5C));
  for (final r in s.rods) {
    isoLine(c, iso(r.x, b.top, z + 0.04), iso(r.x, b.bottom, z + 0.04), r.color, 1.2);
    for (final pl in r.players) {
      isoBox(c, pl.rect.left, pl.rect.top, z, pl.rect.width, pl.rect.height, pl.h,
          top: shade(pl.color, 25), left: pl.color, right: shade(pl.color, -20));
    }
  }
}

/// 자판기 앞면의 직사각형(y 범위, z 범위) 하나.
class VendRect {
  const VendRect(this.y0, this.y1, this.z0, this.z1, this.color);
  final double y0, y1, z0, z1;
  final Color color;
  double get height => z1 - z0;
  double get midZ => (z0 + z1) / 2;
  double get midY => (y0 + y1) / 2;
}

/// 자판기 상품 칸 하나(앞면 좌표).
class VendCell extends VendRect {
  const VendCell(this.row, this.col, super.y0, super.y1, super.z0, super.z1, super.color);
  final int row, col;
}

class VendingShape {
  const VendingShape({
    required this.faceX,
    required this.window,
    required this.cells,
    required this.handle,
    required this.slot,
  });
  final double faceX;
  final VendRect window;
  final List<VendCell> cells;
  final VendRect handle;
  final VendRect slot;
}

VendingShape vendingShape(OfficeProp p) {
  const w = 0.7, d = 0.75;
  const pal = [
    Color(0xFFFF9F4A), Color(0xFF6FCF6F), Color(0xFF5CC8F5),
    Color(0xFFFFD84A), Color(0xFFB58CF0), Color(0xFFF57FB0),
  ];
  final wy0 = p.y + 0.08, wy1 = p.y + d - 0.22;
  const wz0 = 0.55, wz1 = 1.8;
  const cols = 3, rows = 5;
  final cw = (wy1 - wy0 - 0.06) / cols, ch = (wz1 - wz0 - 0.06) / rows;
  final cells = <VendCell>[
    for (var r = 0; r < rows; r++)
      for (var k = 0; k < cols; k++)
        VendCell(r, k, wy0 + 0.03 + k * cw + 0.025, wy0 + 0.03 + (k + 1) * cw - 0.025,
            wz0 + 0.03 + r * ch + 0.04, wz0 + 0.03 + (r + 1) * ch - 0.04,
            pal[(2 * r + k) % pal.length]),
  ];
  const mid = (wz0 + wz1) / 2, len = (wz1 - wz0) * 0.2;
  return VendingShape(
    faceX: p.x + w,
    window: VendRect(wy0, wy1, wz0, wz1, const Color(0xFF141B3A)),
    cells: cells,
    handle: VendRect(p.y + d - 0.14, p.y + d - 0.10, mid - len / 2, mid + len / 2,
        const Color(0xFF8FD3F4)),
    slot: VendRect(p.y + 0.2, p.y + d - 0.2, 0.12, 0.38, const Color(0xFF0E0E12)),
  );
}

void _vending(Canvas c, OfficeProp p) {
  final col = p.color ?? const Color(0xFFC0392B);
  const w = 0.7, d = 0.75, h = 1.9;
  isoBox(c, p.x, p.y, 0, w, d, h,
      top: shade(col, 25), left: col, right: shade(col, -20));
  final s = vendingShape(p);
  void q(VendRect r) => isoQuadX(c, s.faceX, r.y0, r.y1, r.z0, r.z1, r.color);
  q(s.window);
  s.cells.forEach(q);
  q(s.handle);
  q(s.slot);
}

void _booth(Canvas c, OfficeProp p, OfficePalette pal) {
  const s = 1.3;
  final glass = Color.alphaBlend(pal.glass, const Color(0x336A8CA8));
  final edge = pal.glassEdge;
  if (p.extra['part'] == 'front') {
    isoQuadY(c, p.y + s, p.x, p.x + s, 0, 2.1, glass);
    isoQuadX(c, p.x + s, p.y, p.y + s, 0, 2.1, glass);
    for (final pt in [
      [p.x + s, p.y],
      [p.x + s, p.y + s],
      [p.x, p.y + s],
    ]) {
      isoLine(c, iso(pt[0], pt[1], 0), iso(pt[0], pt[1], 2.1), edge, 1.5);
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
    isoQuadY(c, p.y, p.x, p.x + s, 0, 2.1, glass);
    isoQuadX(c, p.x, p.y, p.y + s, 0, 2.1, glass);
    isoLine(c, iso(p.x, p.y, 0), iso(p.x, p.y, 2.1), edge, 1.5);
    final sx = p.x + 0.45, sy = p.y + 0.45;
    isoBox(c, sx - 0.05, sy - 0.05, 0.01, 0.45, 0.45, 0.05,
        top: shade(officeCushion, 20), left: officeCushion, right: shade(officeCushion, -20));
  }
}
