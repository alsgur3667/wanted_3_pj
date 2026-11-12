// 걸을 수 있는 바닥 지도와 길찾기.
//
// 주의: 이 칸은 그림의 바닥 타일(1×1)이 아니라 반 타일(0.5×0.5)이다.
// 1타일 칸으로는 뒤쪽 통로와 회의실 문 틈이 막혀 책상 자리까지 길이 끊긴다.
import 'dart:collection';
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui';

import 'package:flutter/widgets.dart' show Matrix4, MatrixUtils;

import 'iso.dart';
import 'office_palette.dart';
import 'office_plan.dart';
import 'props/props.dart';

/// 반 타일 바닥 칸 번호.
class WalkCell {
  final int i, j;
  const WalkCell(this.i, this.j);

  /// 칸 가운데의 바닥 좌표(타일 단위).
  Offset get center => Offset((i + 0.5) / 2, (j + 0.5) / 2);

  @override
  bool operator ==(Object other) => other is WalkCell && other.i == i && other.j == j;
  @override
  int get hashCode => i * 1000 + j;
  @override
  String toString() => 'WalkCell($i,$j)';
}

WalkCell cellOf(Offset p) => WalkCell((p.dx * 2).floor(), (p.dy * 2).floor());

Rect _cellRect(WalkCell c) => Rect.fromLTWH(c.i / 2, c.j / 2, 0.5, 0.5);

/// 가구가 바닥에 차지하는 상자(타일 단위). 막지 않는 것은 null.
Rect? propFootprint(OfficeProp p) {
  Rect corner(double w, double d) => Rect.fromLTWH(p.x, p.y, w, d);
  Rect center(double w, double d) => Rect.fromCenter(center: Offset(p.x, p.y), width: w, height: d);
  switch (p.kind) {
    case 'deskPod':
    case 'panel':
    case 'pingpong':
    case 'foosball':
    case 'meetingTable':
    case 'counter':
    case 'shelf':
    case 'couch':
    case 'coffeeTable':
      return corner(p.w, p.d);
    case 'glassX':
      return Rect.fromLTWH(p.x - 0.05, p.y, 0.1, p.d);
    case 'glassY':
      return Rect.fromLTWH(p.x, p.y - 0.05, p.w, 0.1);
    case 'rack':
      return corner(0.7, 0.6);
    case 'printer':
      return corner(0.75, 0.55);
    case 'vending':
      return corner(0.7, 0.75);
    case 'fridge':
      return corner(0.85, 0.75);
    case 'arcade':
      return corner(0.7, 0.7);
    case 'cooler':
      return Rect.fromLTWH(p.x - 0.05, p.y - 0.05, 0.5, 0.5);
    case 'booth':
      return p.extra['part'] == 'front' ? corner(1.3, 1.3) : null;
    case 'plant':
      return p.extra['onPanel'] == true ? null : center(0.4, 0.4);
    case 'cat':
      return center(0.3, 0.3);
    case 'roundTable':
      return center(0.9, 0.9);
    case 'stool':
    case 'barStool':
      return center(0.4, 0.4);
    case 'beanbag':
      return center(0.8, 0.8);
    case 'lamp':
      return center(0.4, 0.4);
    default:
      return null; // chair · memo · coffee · sink
  }
}

bool _isGlass(OfficeProp p) => p.kind == 'glassX' || p.kind == 'glassY';

/// [propFootprint] 가 막는 칸 목록.
List<WalkCell> footprintCells(OfficeProp p) {
  final box = propFootprint(p);
  if (box == null) return const [];
  final out = <WalkCell>[];
  final i0 = (box.left * 2).floor() - 1, i1 = (box.right * 2).ceil() + 1;
  final j0 = (box.top * 2).floor() - 1, j1 = (box.bottom * 2).ceil() + 1;
  for (var j = j0; j <= j1; j++) {
    for (var i = i0; i <= i1; i++) {
      final c = WalkCell(i, j);
      final r = _cellRect(c);
      final hit = _isGlass(p)
          ? r.overlaps(box)
          : r.deflate(0.125).overlaps(box);
      if (hit) out.add(c);
    }
  }
  if (out.isEmpty && !_isGlass(p)) out.add(cellOf(box.center));
  return out;
}

class OfficeWalkMap {
  final OfficeScene scene;
  final int cw, ch;
  final Uint8List _blocked;
  final Map<WalkCell, int> _seatOwner = {};

  OfficeWalkMap._(this.scene, this.cw, this.ch, this._blocked);

  factory OfficeWalkMap.fromScene(OfficeScene scene) {
    final cw = (scene.room.w * 2).ceil(), ch = (scene.room.d * 2).ceil();
    final b = Uint8List(cw * ch);
    final m = OfficeWalkMap._(scene, cw, ch, b);
    for (var j = 0; j < ch; j++) {
      for (var i = 0; i < cw; i++) {
        final c = WalkCell(i, j).center;
        if (c.dx > scene.room.w || c.dy > scene.room.d) b[j * cw + i] = _outside;
      }
    }
    for (final p in scene.props) {
      if (p.kind == 'cat') continue; // 고양이는 돌아다니는 동물이다. 길을 막지 않는다(11/11)
      for (final c in footprintCells(p)) {
        if (c.i >= 0 && c.j >= 0 && c.i < cw && c.j < ch && b[c.j * cw + c.i] == 0) b[c.j * cw + c.i] = 1;
      }
    }
    for (var k = 0; k < scene.desks.length; k++) {
      final c = cellOf(scene.desks[k].seat);
      m._seatOwner[c] = k;
      if (m._inside(c)) b[c.j * cw + c.i] = 1;
    }
    return m;
  }

  bool _inside(WalkCell c) => c.i >= 0 && c.j >= 0 && c.i < cw && c.j < ch;

  /// 걸을 수 있는 칸(의자 칸 · 막힌 칸 · 방 밖이 아님).
  bool walkable(WalkCell c) => _inside(c) && _blocked[c.j * cw + c.i] == 0;

  bool isSeat(WalkCell c) => _seatOwner.containsKey(c);

  WalkCell get doorTile => cellOf(scene.door);
  WalkCell seatTile(int deskIndex) => cellOf(scene.desks[deskIndex].seat);
  WalkCell standTile(int i) => cellOf(scene.standSpots[i]);

  static const _outside = 2;

  /// 가구 · 의자 칸을 지나는 값. 원본처럼 막힌 칸도 아주 비싸게 지나갈 수 있어 늘 길이 있다(office.js:100-190, 11/11).
  /// 그래서 앉은 자리 · 소파 가운데에서 출발하거나 도착해도 길이 나온다. 방 밖 칸은 지나가지 않는다.
  static const blockedCost = 25;

  /// 4방향 A*. 가구 칸은 [blockedCost] 로 지나간다. 방 밖이면 null.
  List<WalkCell>? findPath(WalkCell from, WalkCell to) {
    bool enter(WalkCell c) => _inside(c) && _blocked[c.j * cw + c.i] != _outside;
    int cost(WalkCell c) => _blocked[c.j * cw + c.i] == 0 ? 1 : blockedCost;
    if (!enter(to) || !_inside(from)) return null;
    int h(WalkCell c) => (c.i - to.i).abs() + (c.j - to.j).abs();
    final g = <WalkCell, int>{from: 0};
    final prev = <WalkCell, WalkCell>{};
    var seq = 0;
    final open = SplayTreeMap<(int, int), WalkCell>((a, b) =>
        a.$1 != b.$1 ? a.$1.compareTo(b.$1) : a.$2.compareTo(b.$2));
    open[(h(from), seq++)] = from;
    final closed = <WalkCell>{};
    const dirs = [(1, 0), (0, 1), (-1, 0), (0, -1)];
    while (open.isNotEmpty) {
      final key = open.firstKey()!;
      final cur = open.remove(key)!;
      if (cur == to) {
        final path = <WalkCell>[cur];
        var n = cur;
        while (prev.containsKey(n)) {
          n = prev[n]!;
          path.add(n);
        }
        return path.reversed.toList();
      }
      if (!closed.add(cur)) continue;
      for (final (di, dj) in dirs) {
        final nb = WalkCell(cur.i + di, cur.j + dj);
        if (!enter(nb) || closed.contains(nb)) continue;
        final ng = g[cur]! + cost(nb);
        if (ng < (g[nb] ?? 1 << 30)) {
          g[nb] = ng;
          prev[nb] = cur;
          open[(ng + h(nb), seq++)] = nb;
        }
      }
    }
    return null;
  }

  /// 문에서 걸어 닿는 칸 모음.
  Set<WalkCell> reachableFromDoor() {
    final seen = <WalkCell>{};
    final start = doorTile;
    if (!walkable(start)) return seen;
    final q = Queue<WalkCell>()..add(start);
    seen.add(start);
    while (q.isNotEmpty) {
      final c = q.removeFirst();
      for (final (di, dj) in const [(1, 0), (0, 1), (-1, 0), (0, -1)]) {
        final n = WalkCell(c.i + di, c.j + dj);
        if (walkable(n) && seen.add(n)) q.add(n);
      }
    }
    return seen;
  }

  /// 선 자리 4개를 고른다.
  List<Offset> pickStandSpots() {
    final bounds = [for (final p in scene.props) propDrawnBounds(p)].whereType<Rect>().toList();
    final cand = [
      for (final c in reachableFromDoor())
        if (!isSeat(c) && c != doorTile) c
    ]..sort((a, b) => a.j != b.j ? a.j - b.j : a.i - b.i);
    final picked = <Offset>[];
    bool ok(WalkCell c) {
      final spot = c.center;
      final body = standBodyRect(spot);
      for (final r in bounds) {
        if (body.overlaps(r)) return false;
      }
      final f = iso(spot.dx, spot.dy);
      for (final q in picked) {
        if ((f - iso(q.dx, q.dy)).distance < 60) return false;
      }
      return true;
    }

    for (final a in const [Offset(0.9, 4.4), Offset(5.5, 5.7), Offset(8.6, 6.8), Offset(6.6, 8.0)]) {
      final sorted = [...cand]..sort((x, y) =>
          (x.center - a).distanceSquared.compareTo((y.center - a).distanceSquared));
      for (final c in sorted) {
        if (ok(c)) {
          picked.add(c.center);
          break;
        }
      }
    }
    for (final c in cand) {
      if (picked.length >= 4) break;
      if (ok(c)) picked.add(c.center);
    }
    return picked;
  }
}

/// 가구를 실제로 그려 본 경계 상자(화면 좌표). 아무것도 그리지 않으면 null.
Rect? propDrawnBounds(OfficeProp p) {
  final c = _BoundsCanvas();
  drawProp(c, p, OfficePalette.dark);
  return c.bounds;
}

class _BoundsCanvas implements Canvas {
  Rect? bounds;
  Matrix4 _m = Matrix4.identity();
  final _stack = <Matrix4>[];

  void _add(Rect r, [double grow = 0]) {
    final t = MatrixUtils.transformRect(_m, r.inflate(grow));
    bounds = bounds == null ? t : bounds!.expandToInclude(t);
  }

  double _grow(Paint paint) => paint.style == PaintingStyle.stroke ? paint.strokeWidth / 2 : 0;

  @override
  void save() => _stack.add(_m.clone());
  @override
  void saveLayer(Rect? bounds, Paint paint) => save();
  @override
  void restore() {
    if (_stack.isNotEmpty) _m = _stack.removeLast();
  }

  @override
  void translate(double dx, double dy) => _m.translate(dx, dy);
  @override
  void scale(double sx, [double? sy]) => _m.scale(sx, sy ?? sx);
  @override
  void rotate(double radians) => _m.rotateZ(radians);
  @override
  void transform(Float64List matrix4) => _m.multiply(Matrix4.fromFloat64List(matrix4));

  @override
  void drawPath(Path path, Paint paint) => _add(path.getBounds(), _grow(paint));
  @override
  void drawRect(Rect rect, Paint paint) => _add(rect, _grow(paint));
  @override
  void drawRRect(RRect rrect, Paint paint) => _add(rrect.outerRect, _grow(paint));
  @override
  void drawOval(Rect rect, Paint paint) => _add(rect, _grow(paint));
  @override
  void drawCircle(Offset c, double radius, Paint paint) =>
      _add(Rect.fromCircle(center: c, radius: radius), _grow(paint));
  @override
  void drawLine(Offset p1, Offset p2, Paint paint) =>
      _add(Rect.fromPoints(p1, p2), math.max(paint.strokeWidth / 2, 0));

  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}
