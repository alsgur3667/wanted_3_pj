// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui';

import 'package:agent_desktop/state/office_model.dart';
import 'iso.dart';
import 'office_walk_map.dart';

export 'iso.dart' show depthSorted;

class OfficePoster {
  final double y;
  final String text;
  final Color color;
  final bool check;
  const OfficePoster(this.y, this.text, this.color, {this.check = false});
}

/// 방 크기와 벽 장식 자리. 일하는 사람이 0–2명일 때의 원본 기본값.
class OfficeRoomPlan {
  final double ow, rw, mr, py, d;
  final List<double> windows;
  final List<OfficePoster> posters;
  final double doorY;

  const OfficeRoomPlan._(this.ow, this.rw, this.mr, this.py, this.d,
      this.windows, this.posters, this.doorY);

  double get w => ow + rw;

  factory OfficeRoomPlan.standard() {
    const podCols = 2, podRows = 1;
    const ow = 1.3 + (podCols - 1) * 4.2 + 3.9;
    const od = podRows * 4.7 + 0.8;
    final d = math.max(od + 3.6, 14.5);
    final windows = <double>[];
    for (double x = 1.0; x < ow - 2.6; x += 2.4) {
      windows.add(x);
    }
    return OfficeRoomPlan._(
      ow, 7.2, 5.2, 9.9, d, windows,
      const [
        OfficePoster(2.2, 'SHIP IT', Color(0xFFC96442)),
        OfficePoster(4.6, 'TESTS', Color(0xFF10A37F), check: true),
      ],
      d - 1.2,
    );
  }
}

/// 막힌 칸 격자. 한 칸 = 1/res 타일.
class OfficeGrid {
  final double w, d;
  final int res, cw, ch;
  final Uint8List _cost;

  OfficeGrid(this.w, this.d, {this.res = 4})
      : cw = (w * res).ceil(),
        ch = (d * res).ceil(),
        _cost = Uint8List((w * res).ceil() * (d * res).ceil());

  void block(double x, double y, double bw, double bd, {double pad = 0.12}) {
    final i0 = ((x - pad) * res).floor().clamp(0, cw - 1);
    final i1 = (((x + bw + pad) * res).ceil() - 1).clamp(0, cw - 1);
    final j0 = ((y - pad) * res).floor().clamp(0, ch - 1);
    final j1 = (((y + bd + pad) * res).ceil() - 1).clamp(0, ch - 1);
    for (var j = j0; j <= j1; j++) {
      for (var i = i0; i <= i1; i++) {
        _cost[j * cw + i] = 1;
      }
    }
  }

  bool blocked(double x, double y) {
    final i = (x * res).floor(), j = (y * res).floor();
    if (i < 0 || j < 0 || i >= cw || j >= ch) return true;
    return _cost[j * cw + i] != 0;
  }
}

class OfficeProp implements Depthed {
  final String kind;
  final double x, y, w, d, h;
  @override
  final double depth;
  final Color? color;
  final Map<String, Object?> extra;
  const OfficeProp(this.kind, this.x, this.y,
      {this.w = 0,
      this.d = 0,
      this.h = 0,
      required this.depth,
      this.color,
      this.extra = const {}});
}

class OfficeDesk {
  final OfficeRole role;
  final double x, y;
  final String side;
  final Offset seat;
  /// 책상 묶음 번호.
  final int pod;
  const OfficeDesk(this.role, this.x, this.y, this.side, this.seat, {this.pod = 0});
}

/// 책상 위 키보드의 바닥 사각형. 앞(s) 책상은 모니터 앞쪽, 뒤(n) 책상은 뒤쪽에 놓인다.
Rect deskKeyboardRect(double x, double y, String side) => side == 's'
    ? Rect.fromLTWH(x + 0.45, y + 0.45, 0.55, 0.2)
    : Rect.fromLTWH(x + 0.45, y + 0.15, 0.55, 0.2);

/// 쉬는 사람이 가서 머무는 곳(11/11). 원본 office.js:269 의 poi(x, y, act, face, {pair, sit}) 를 그대로 옮겼다.
/// [face] 는 'front' · 'back' · 'side', [sit] 은 앉는 높이(0 이면 선다), [pair] 는 둘이 함께 노는 짝(탁구 · 축구).
class OfficePoi {
  final Offset at;
  final String act;
  final String face;
  final String? pair;
  final double sit;
  final bool sleepy;
  const OfficePoi(this.at, this.act, this.face, {this.pair, this.sit = 0, this.sleepy = false});
}

class OfficeScene {
  final OfficeRoomPlan room;
  final OfficeGrid grid;
  final List<OfficeProp> props;
  final List<OfficeDesk> desks;
  final Offset door;

  /// 책상보다 세션이 많을 때 남는 세션이 서 있는 자리(업무석 통로의 고정 좌표).
  final List<Offset> standSpots;

  /// 쉬는 곳(11/11).
  final List<OfficePoi> pois;
  const OfficeScene(this.room, this.grid, this.props, this.desks, this.door,
      {this.standSpots = const [], this.pois = const []});

  List<OfficeDesk> deskOf(OfficeRole role) =>
      [for (final d in desks) if (d.role == role) d];

  static const _panels = [
    Color(0xFF7D93C4),
    Color(0xFFD98B6A),
    Color(0xFF7FB08A),
    Color(0xFFC9A24C),
  ];
  static const _roleOrder = [
    OfficeRole.chief,
    OfficeRole.designer,
    OfficeRole.acceptance,
    OfficeRole.worker,
    OfficeRole.worker,
    OfficeRole.reviewer,
    OfficeRole.qa,
    OfficeRole.arbiter,
  ];

  factory OfficeScene.standard() {
    const pods = 2;
    final room = OfficeRoomPlan.standard();
    final ow = room.ow, rw = room.rw, mr = room.mr, py = room.py, dd = room.d;
    final w = room.w;
    const od = 4.7 + 0.8;
    final grid = OfficeGrid(w, dd);
    final props = <OfficeProp>[];
    void add(String kind, double x, double y, double depth,
            {double w = 0,
            double d = 0,
            double h = 0,
            Color? color,
            Map<String, Object?> extra = const {}}) =>
        props.add(OfficeProp(kind, x, y,
            w: w, d: d, h: h, depth: depth, color: color, extra: extra));
    void solid(double x, double y, double bw, double bd, [double pad = 0.12]) =>
        grid.block(x, y, bw, bd, pad: pad);

    void longBox(String kind, double x, double y, double bw, double bd, double h,
        {double bias = 0, Color? color}) {
      final n = math.max(1, (math.max(bw, bd) / 0.9).ceil());
      for (var k = 0; k < n; k++) {
        final horiz = bw >= bd;
        final sx = horiz ? x + (bw / n) * k : x;
        final sy = horiz ? y : y + (bd / n) * k;
        final sw = horiz ? bw / n : bw;
        final sd = horiz ? bd : bd / n;
        add(kind, sx, sy, sx + sw / 2 + sy + sd / 2 + bias,
            w: sw, d: sd, h: h, color: color, extra: {'piece': k, 'pieces': n});
      }
    }

    final rawDesks = <(double, double, String, Offset, int)>[];
    for (var p = 0; p < pods; p++) {
      final c = p % 2, r = p ~/ 2;
      final px = 1.3 + c * 4.2, pyy = 2.0 + r * 4.7;
      final panel = _panels[p % _panels.length];
      for (var k = 0; k < 2; k++) {
        final x = px + k * 1.5;
        for (final side in ['n', 's']) {
          final y = side == 'n' ? pyy : pyy + 0.92;
          final seat = side == 'n'
              ? Offset(x + 0.7, pyy - 0.45)
              : Offset(x + 0.7, pyy + 0.92 + 1.25);
          rawDesks.add((x, y, side, seat, p));
          // 앞(s) 책상은 칸막이 마지막 조각보다 늦게 그려지도록 +0.1.
          add('deskPod', x, y, x + 0.7 + y + 0.4 + (side == 's' ? 0.1 : 0),
              w: 1.4, d: 0.8, extra: {'pod': p, 'side': side, 'k': k});
          if (p == 1 && k == 0 && side == 's') {
            add('memo', x + 0.12, y + 0.45, x + 0.7 + y + 0.4 + 0.1 + 0.01,
                w: 0.25, d: 0.18, h: 0.03, color: const Color(0xFFE8C547));
          }
          // 의자는 책상과 따로 그려, 캐릭터가 책상과 의자 사이에 끼어 그려질 수 있게 한다.
          add('chair', seat.dx, seat.dy, seat.dx + seat.dy - 0.06, extra: {'side': side});
          solid(x, y, 1.4, 0.8, 0.08);
        }
      }
      longBox('panel', px - 0.1, pyy + 0.82, 3.15, 0.08, 1.15, bias: 0.05, color: panel);
      add('panel', px - 0.18, pyy - 0.05, px - 0.1 + pyy + 0.86,
          w: 0.08, d: 1.82, h: 1.15, color: panel, extra: {'side': true});
      solid(px - 0.18, pyy + 0.8, 3.25, 0.12, 0.05);
      if (p == 1) {
        var d = px + 0.5 + pyy + 0.86;
        for (final q in props) {
          if (q.kind == 'panel' &&
              q.extra['piece'] == 0 &&
              q.y > pyy + 0.5 &&
              q.x < px + 0.5 &&
              px + 0.5 < q.x + q.w) {
            d = q.depth + 0.01;
          }
        }
        add('plant', px + 0.5, pyy + 0.86, d, extra: {'onPanel': true, 'z': 1.15});
      }
    }

    final rx = ow - 1.15;
    add('rack', rx, 0.2, rx + 0.35 + 0.5);
    solid(rx, 0.2, 0.7, 0.6);
    add('printer', ow - 2.3, 0.25, ow - 2.3 + 0.3 + 0.5);
    solid(ow - 2.3, 0.25, 0.75, 0.55);
    for (final (x, y) in [(0.45, 0.45), (0.45, od - 0.2)]) {
      add('plant', x, y, x + y);
      solid(x - 0.2, y - 0.2, 0.4, 0.4);
    }

    final tx = 2.4, ty = od + 1.0;
    add('pingpong', tx, ty, tx + 1.3 + ty + 0.7, w: 2.6, d: 1.4);
    solid(tx, ty, 2.6, 1.4, 0.05);

    final fy = od + 3.7;
    if (dd - fy >= 3.4) {
      add('vending', 0.12, fy, 0.5 + fy + 0.4, color: const Color(0xFFC0392B));
      add('vending', 0.12, fy + 0.8, 0.5 + fy + 1.2, color: const Color(0xFF2F6FB0));
      solid(0.1, fy, 0.75, 1.55);
    }
    if (dd - fy >= 2.2) {
      const fx = 3.0;
      final fby = fy + 0.4;
      add('foosball', fx, fby, fx + 0.8 + fby + 0.4, w: 1.6, d: 0.8);
      solid(fx, fby, 1.6, 0.8, 0.05);
      final cx = fx - 1.4, cy = fby - 1.2;
      add('cat', cx, cy, cx + cy, w: 0.3, d: 0.3);
      solid(cx - 0.15, cy - 0.15, 0.3, 0.3, 0.0);
      final bx = ow - 2.0, by = fy;
      add('booth', bx, by, bx + 0.65 + by + 0.05, extra: {'part': 'back'});
      add('booth', bx, by, bx + 1.3 + by + 0.65 + 0.3, extra: {'part': 'front'});
      solid(bx - 0.05, by - 0.05, 1.4, 0.1, 0.03);
      solid(bx - 0.05, by - 0.05, 0.1, 1.4, 0.03);
      solid(bx + 1.25, by - 0.05, 0.1, 1.4, 0.03);
      solid(bx + 0.85, by + 1.25, 0.5, 0.1, 0.03);
      add('plant', ow - 0.45, dd - 0.6, ow - 0.45 + dd - 0.6);
    }

    // 회의실
    final mx = ow;
    for (final (y, d) in [(0.0, 1.0), (1.0, 1.0), (2.0, 1.0), (3.0, 0.6), (4.6, mr - 4.6)]) {
      add('glassX', mx, y, mx + y + d / 2 + 0.02, d: d);
    }
    for (var x = mx; x < w - 0.01; x += 1) {
      final gw = math.min(1.0, w - x);
      add('glassY', x, mr, x + gw / 2 + mr + 0.02, w: gw);
    }
    solid(mx - 0.05, 0, 0.1, 3.6, 0.05);
    solid(mx - 0.05, 4.6, 0.1, mr - 4.6, 0.05);
    solid(mx, mr - 0.05, rw, 0.1, 0.05);
    final mtx = mx + 1.6, mty = 1.7;
    add('meetingTable', mtx, mty, mtx + 1.5 + mty + 0.7, w: 3.0, d: 1.4);
    solid(mtx, mty, 3.0, 1.4);
    for (var k = 0; k < 3; k++) {
      final cx = mtx + 0.5 + k * 1.0;
      add('stool', cx, mty - 0.4, cx + mty - 0.45, h: 0.4, color: const Color(0xFF555C66));
      add('stool', cx, mty + 1.8, cx + mty + 1.78, h: 0.4, color: const Color(0xFF555C66));
    }

    // 탕비실
    final cy = mr + 0.3;
    longBox('counter', mx + 1.0, cy, rw - 2.3, 0.7, 0.9, bias: -0.5);
    solid(mx + 1.0, cy, rw - 2.3, 0.7);
    // 조리대 위 물건은 걸친 조리대 조각보다 늦게 그린다.
    double onCounter(double x, double bw, double base) {
      var best = base;
      for (final p in props) {
        if (p.kind == 'counter' && p.x < x + bw && x < p.x + p.w && p.depth > best) {
          best = p.depth;
        }
      }
      return best == base ? base : best + 0.01;
    }

    add('coffee', mx + 2.4, cy + 0.12, onCounter(mx + 2.4, 0.5, mx + 2.65 + cy + 0.35),
        w: 0.5, d: 0.45);
    add('sink', mx + 3.9, cy + 0.12, onCounter(mx + 3.9, 0.6, mx + 4.15 + cy + 0.35),
        w: 0.6, d: 0.45);
    add('fridge', w - 1.15, cy, w - 0.75 + cy + 0.4);
    solid(w - 1.15, cy, 0.85, 0.75);
    add('cooler', mx + 0.35, cy + 0.05, onCounter(mx + 0.35, 0.4, mx + 0.55 + cy + 0.25),
        w: 0.4, d: 0.4);
    solid(mx + 0.3, cy, 0.5, 0.5);
    final rtx = mx + 3.6, rty = mr + 2.9;
    add('roundTable', rtx, rty, rtx + rty);
    solid(rtx - 0.45, rty - 0.45, 0.9, 0.9);
    for (final (sx, sy) in [(rtx - 1.0, rty), (rtx + 1.0, rty), (rtx, rty + 1.0), (rtx, rty - 0.95)]) {
      add('barStool', sx, sy, sx + sy - 0.02, h: 0.45, color: const Color(0xFFC9A24C));
    }

    // 휴게
    final lx = mx + 0.6, ly = py + 0.4;
    final shelfX = mx + 3.4, shelfW = rw - 3.6;
    longBox('shelf', shelfX, py - 0.25, shelfW, 0.45, 1.45);
    solid(shelfX, py - 0.25, shelfW, 0.45);
    add('couch', lx, ly + 0.6, lx + ly + 0.6, w: 2.8, d: 0.8);
    solid(lx, ly + 0.6, 2.8, 0.8);
    add('coffeeTable', lx + 0.6, ly + 2.0, lx + 1.4 + ly + 2.35, w: 1.6, d: 0.7);
    solid(lx + 0.6, ly + 2.0, 1.6, 0.7);
    add('beanbag', lx + 0.4, ly + 3.6, lx + 0.4 + ly + 3.6, color: const Color(0xFFC96442));
    add('beanbag', lx + 2.6, ly + 3.6, lx + 2.6 + ly + 3.6, color: const Color(0xFF7D93C4));
    final ax = w - 1.2, ay = ly + 1.0;
    add('arcade', ax, ay, ax + 0.35 + ay + 0.35);
    solid(ax, ay, 0.7, 0.7);
    add('plant', w - 0.5, dd - 0.5, w - 0.5 + dd - 0.5);
    add('lamp', lx - 0.2, dd - 0.6, lx - 0.2 + dd - 0.6);

    // 자리: 앞(s)부터 역할을 준다.
    final order = [for (var i = 0; i < rawDesks.length; i++) i]..sort((a, b) {
        final sa = rawDesks[a].$3 == 's' ? 0 : 1, sb = rawDesks[b].$3 == 's' ? 0 : 1;
        return sa != sb ? sa - sb : a - b;
      });
    final roleAt = <int, OfficeRole>{
      for (var n = 0; n < order.length; n++) order[n]: _roleOrder[n],
    };
    final desks = <OfficeDesk>[
      for (var i = 0; i < rawDesks.length; i++)
        OfficeDesk(roleAt[i]!, rawDesks[i].$1, rawDesks[i].$2, rawDesks[i].$3, rawDesks[i].$4,
            pod: rawDesks[i].$5),
    ];

    // 쉬는 곳: 원본 office.js:317-447 의 poi(...) 를 같은 좌표로 옮겼다(11/11).
    OfficePoi poi(double x, double y, String act, String face, {String? pair, double sit = 0}) =>
        OfficePoi(Offset(x, y), act, face, pair: pair, sit: sit);
    final pcy = mr + 0.3, prtx = mx + 3.6, prty = mr + 2.9, plx = mx + 0.6, ply = py + 0.4;
    final pois = <OfficePoi>[
      for (var x = 1.0; x < ow - 2.6; x += 2.4) poi(x + 0.75, 0.75, 'window', 'back'),
      poi(0.95, od - 0.2, 'plant', 'back'),
      poi(tx - 0.55, ty + 0.7, 'pingpong', 'side', pair: 'pp'),
      poi(tx + 3.15, ty + 0.7, 'pingpong', 'side', pair: 'pp'),
      if (dd - fy >= 3.4) ...[poi(1.3, fy + 0.4, 'vending', 'back'), poi(1.3, fy + 1.2, 'vending', 'back')],
      if (dd - fy >= 2.2) ...[
        poi(3.0 - 0.45, fy + 0.8, 'foosball', 'side', pair: 'fb'),
        poi(3.0 + 2.05, fy + 0.8, 'foosball', 'side', pair: 'fb'),
        poi(ow - 2.0 + 0.65, fy + 0.6, 'phone', 'front', sit: 0.45),
      ],
      for (var k = 0; k < 3; k++) ...[
        poi(mtx + 0.5 + k, mty - 0.4, 'meeting', 'front', sit: 0.42),
        poi(mtx + 0.5 + k, mty + 1.8, 'meeting', 'back', sit: 0.42),
      ],
      poi(mx + 3.6, 0.65, 'whiteboard', 'back'),
      poi(mx + 2.65, pcy + 1.2, 'coffee', 'back'),
      poi(mx + 4.15, pcy + 1.2, 'sink', 'back'),
      poi(w - 0.75, pcy + 1.3, 'fridge', 'back'),
      poi(mx + 0.6, pcy + 0.95, 'water', 'back'),
      for (final (sx, sy, face) in [(prtx - 1.0, prty, 'front'), (prtx + 1.0, prty, 'front'), (prtx, prty + 1.0, 'back'), (prtx, prty - 0.95, 'front')])
        poi(sx, sy, 'stool', face, sit: 0.47),
      poi(mx + 4.6, py + 0.75, 'read', 'back'),
      poi(mx + 5.8, py + 0.75, 'read', 'back'),
      for (var k = 0; k < 3; k++) poi(plx + 0.5 + k * 0.9, ply + 1.2, 'couch', 'front', sit: 0.36),
      poi(plx + 0.4, ply + 3.6, 'beanbag', 'front', sit: 0.18),
      poi(plx + 2.6, ply + 3.6, 'beanbag', 'front', sit: 0.18),
      poi(w - 1.2 + 0.35, ply + 1.0 + 1.15, 'arcade', 'back'),
    ];

    final door = Offset(0.4, dd - 1.2);
    final base = OfficeScene(room, grid, props, desks, door);
    return OfficeScene(room, grid, props, desks, door,
        standSpots: OfficeWalkMap.fromScene(base).pickStandSpots(), pois: pois);
  }
}

/// 선 사람의 머리 · 몸 사각형(발이 아래 끝).
Rect standBodyRect(Offset spot) {
  final f = iso(spot.dx, spot.dy);
  final cx = f.dx.roundToDouble(), fy = f.dy.roundToDouble();
  return Rect.fromLTRB(cx - 9, fy - 48, cx + 9, fy);
}

/// 높은 가구(유리벽 · 자판기 · 서가 · 오락기 · 서버 랙 · 냉장고 · 복사기)의 화면 사각형. 나머지는 null.
Rect? tallPropScreenRect(OfficeProp p) {
  final (double w, double d, double h) = switch (p.kind) {
    'glassX' => (0.0, p.d, 2.1),
    'glassY' => (p.w, 0.0, 2.1),
    'vending' => (0.7, 0.75, 1.9),
    'shelf' => (p.w, p.d, p.h),
    'arcade' => (0.7, 0.7, 1.6),
    'rack' => (0.7, 0.6, 1.9),
    'fridge' => (0.8, 0.75, 1.9),
    'printer' => (0.75, 0.55, 0.85),
    'booth' when p.extra['part'] == 'front' => (1.3, 1.3, 2.18), // 유리 진열장
    _ => (-1.0, -1.0, -1.0),
  };
  if (w < 0) return null;
  Rect? r;
  for (final x in [p.x, p.x + w]) {
    for (final y in [p.y, p.y + d]) {
      for (final z in [0.0, h]) {
        final o = iso(x, y, z);
        final q = Rect.fromPoints(o, o);
        r = r == null ? q : r.expandToInclude(q);
      }
    }
  }
  return r;
}

