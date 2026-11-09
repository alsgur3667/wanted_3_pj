import 'dart:math' as math;
import 'package:flutter/widgets.dart';

import 'iso.dart';
import 'office_plan.dart';
import 'office_text.dart';

/// 벽 포스터 글자 크기와 체크 표시 치수(그리기와 장애물이 같이 쓴다).
const double posterFontSize = 8;
const double posterCheckWidth = 7.0;
const double posterCheckGap = 2.5;
const double posterCheckStroke = 1.6;

/// 포스터 도형. 화면 좌표(픽셀)이며 Canvas 와 무관하다.
class PosterShape {
  /// 판 네 점.
  final List<Offset> plate;

  /// 글자 폭.
  final double textWidth;

  /// 글자(와 체크)가 차지하는 onWall 로컬 사각형.
  final Rect localContent;

  /// 글자(와 체크) 로컬 사각형의 네 귀를 화면으로 옮긴 점.
  final List<Offset> contentCorners;

  /// 판과 글자(체크 포함)를 모두 감싸는 화면 사각형.
  final Rect bounds;
  const PosterShape(
      this.plate, this.textWidth, this.localContent, this.contentCorners, this.bounds);
}

PosterShape posterShape(OfficePoster ps) {
  final plate = [
    iso(0, ps.y, 0.95),
    iso(0, ps.y + 0.9, 0.95),
    iso(0, ps.y + 0.9, 1.95),
    iso(0, ps.y, 1.95),
  ];
  final anchor = iso(0, ps.y + 0.45, 1.4);
  final tp = officeTextPainter(ps.text, posterFontSize, FontWeight.w800, const Color(0xFFFFFFFF));
  final base = tp.computeDistanceToActualBaseline(TextBaseline.alphabetic);
  final total = ps.check ? tp.width + posterCheckGap + posterCheckWidth : tp.width;
  var local = Rect.fromLTRB(-total / 2, -base, total / 2, tp.height - base);
  if (ps.check) {
    const h = posterCheckStroke / 2;
    local = local.expandToInclude(Rect.fromLTRB(
        total / 2 - posterCheckWidth - h, -6.2 - h, total / 2 + h, -0.6 + h));
  }
  // x0 벽: 로컬 (x, y) -> 화면 anchor + (x, y - 0.5x)
  Offset toScreen(Offset q) => anchor + Offset(q.dx, q.dy - 0.5 * q.dx);
  final corners = [
    toScreen(local.topLeft),
    toScreen(local.topRight),
    toScreen(local.bottomRight),
    toScreen(local.bottomLeft),
  ];
  final bounds = _boundsOf([...plate, ...corners]);
  return PosterShape(plate, tp.width, local, corners, bounds);
}

/// 벽시계 반지름(칸).
const double clockRadius = 0.34;

/// 벽시계 바늘 하나: 끝점(시계 가운데 기준 칸 좌표)과 굵기(칸).
class ClockHand {
  final Offset tip;
  final double width;
  const ClockHand(this.tip, this.width);
}

/// 고정된 두 바늘(시침 · 분침). 둘 다 왼쪽을 가리켜 «>» 모양이다.
/// 벽 기울기(x0 벽)를 감안해, 화면에서 왼쪽 위 · 왼쪽 아래로 고르게 벌어지도록
/// 화면 좌표 (sx, sy) 를 칸 좌표로 바꾼다: x = sx/32, y = sy/32 + sx/64.
List<ClockHand> clockHands() {
  ClockHand hand(double sx, double sy, double w) =>
      ClockHand(Offset(sx / 32, sy / 32 + sx / 64), w);

  return [hand(-5, 3, 2 / 32), hand(-6, -3.5, 1.4 / 32)];
}

class ClockShape {
  final Offset center;
  final Rect bounds;
  const ClockShape(this.center, this.bounds);
}

ClockShape clockShape() {
  final center = iso(0, 1.0, 1.85);
  final u = iso(0, 0) - iso(0, 1);
  final r = clockRadius + 1 / 32;
  final hw = r * u.dx.abs();
  final hh = r * math.sqrt(u.dy * u.dy + tileH * tileH);
  return ClockShape(center, Rect.fromCenter(center: center, width: hw * 2, height: hh * 2));
}

Rect _boundsOf(List<Offset> pts) {
  var l = pts.first.dx, t = pts.first.dy, r = l, b = t;
  for (final p in pts) {
    l = math.min(l, p.dx);
    r = math.max(r, p.dx);
    t = math.min(t, p.dy);
    b = math.max(b, p.dy);
  }
  return Rect.fromLTRB(l, t, r, b);
}
