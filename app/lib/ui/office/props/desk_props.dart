// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:typed_data';
import 'dart:ui';

import 'package:agent_desktop/state/office_model.dart';
import 'package:flutter/painting.dart' show TextPainter, TextSpan, TextStyle, TextDirection, TextAlign;

import '../iso.dart';
import '../office_palette.dart';
import '../office_plan.dart';

/// 책상 · 의자 · 칸막이를 그린다. 그릴 종류가 아니면 false.
bool drawDeskProp(Canvas canvas, OfficeProp p, OfficePalette pal) {
  switch (p.kind) {
    case 'deskPod':
      final side = (p.extra['side'] as String?) ?? 's';
      if (side == 'n') {
        _chair(canvas, p.x + 0.7, p.y - 0.45, 'n', pal);
        _desk(canvas, p.x, p.y, 'n', pal);
      } else {
        _desk(canvas, p.x, p.y, 's', pal);
        _chair(canvas, p.x + 0.7, p.y + 1.25, 's', pal);
      }
      return true;
    case 'chair':
      final side = (p.extra['side'] as String?) ?? 's';
      _chair(canvas, p.x, p.y, side, pal);
      return true;
    case 'panel':
      final c = p.color ?? const Color(0xFF7D93C4);
      isoBox(canvas, p.x, p.y, 0, p.w, p.d, p.h,
          top: shade(c, 25), left: c, right: shade(c, -15));
      return true;
  }
  return false;
}

void _desk(Canvas c, double x, double y, String side, OfficePalette pal) {
  const w = 1.4, d = 0.8, lt = 0.07;
  for (final (lx, ly) in [
    (x + 0.05, y + 0.05),
    (x + w - 0.05 - lt, y + 0.05),
    (x + 0.05, y + d - 0.05 - lt),
    (x + w - 0.05 - lt, y + d - 0.05 - lt),
  ]) {
    isoBox(c, lx, ly, 0, lt, lt, 0.72, top: pal.deskL, left: pal.deskL, right: pal.deskR);
  }
  isoBox(c, x, y, 0.72, w, d, 0.07, top: pal.deskTop, left: pal.deskL, right: pal.deskR);
  const top = 0.79;
  final mx = x + 0.45;
  if (side == 's') {
    isoBox(c, mx + 0.2, y + 0.3, top, 0.2, 0.15, 0.04,
        top: shade(pal.monitor, 15), left: pal.monitor, right: shade(pal.monitor, -5));
    isoBox(c, mx, y + 0.2, top + 0.04, 0.6, 0.06, 0.4,
        top: shade(pal.monitor, 15), left: pal.monitor, right: shade(pal.monitor, -5));
    final sz = top + 0.04;
    isoPoly(c, [
      iso(mx + 0.04, y + 0.26, sz + 0.04),
      iso(mx + 0.56, y + 0.26, sz + 0.04),
      iso(mx + 0.56, y + 0.26, sz + 0.36),
      iso(mx + 0.04, y + 0.26, sz + 0.36),
    ], pal.screenOff);
    isoBox(c, mx, y + 0.45, top, 0.55, 0.2, 0.025,
        top: const Color(0xFFD8D8D8), left: const Color(0xFFAAAAAA), right: const Color(0xFF999999));
  } else {
    isoBox(c, mx, y + 0.15, top, 0.55, 0.2, 0.025,
        top: const Color(0xFFD8D8D8), left: const Color(0xFFAAAAAA), right: const Color(0xFF999999));
    isoBox(c, mx + 0.2, y + 0.35, top, 0.2, 0.15, 0.04,
        top: shade(pal.monitor, 15), left: shade(pal.monitor, 8), right: shade(pal.monitor, 12));
    isoBox(c, mx, y + 0.5, top + 0.04, 0.6, 0.06, 0.4,
        top: shade(pal.monitor, 15), left: shade(pal.monitor, 8), right: shade(pal.monitor, 12));
  }
  isoBox(c, x + 1.12, y + 0.3, 0.79, 0.12, 0.12, 0.13,
      top: const Color(0xFFF2F2F2), left: const Color(0xFFD0D0D0), right: const Color(0xFFBBBBBB));
}

/// (sx, sy) 는 앉는 자리 가운데.
void _chair(Canvas c, double sx, double sy, String side, OfficePalette pal) {
  final x = sx - 0.25, y = sy - 0.25;
  isoBox(c, sx - 0.05, sy - 0.05, 0, 0.1, 0.1, 0.3,
      top: const Color(0xFF222222), left: const Color(0xFF222222), right: const Color(0xFF111111));
  isoBox(c, x, y, 0.3, 0.5, 0.5, 0.09,
      top: shade(pal.chair, 15), left: pal.chair, right: shade(pal.chair, -10));
  final by = side == 'n' ? y - 0.05 : y + 0.45;
  isoBox(c, x + 0.03, by, 0.39, 0.44, 0.06, 0.5,
      top: shade(pal.chair, 15), left: pal.chair, right: shade(pal.chair, -10));
}

/// 각 자리의 역할 이름을 바닥에 옅게 쓰고, 쓴 글 목록을 돌려준다.
List<String> drawDeskRoleLabels(Canvas canvas, OfficeScene scene, OfficePalette pal) {
  final out = <String>[];
  for (final d in scene.desks) {
    final text = d.role.label;
    final o = d.side == 's' ? iso(d.seat.dx, d.seat.dy + 0.55) : iso(d.seat.dx, d.seat.dy - 0.5);
    final tp = TextPainter(
      text: TextSpan(
          text: text,
          style: TextStyle(
              fontFamily: 'Malgun Gothic',
              fontSize: 7.5,
              fontWeight: FontWeight.w600,
              color: pal.text.withValues(alpha: 0.4))),
      textAlign: TextAlign.center,
      textDirection: TextDirection.ltr,
    )..layout();
    canvas.save();
    canvas.translate(o.dx, o.dy);
    canvas.transform(Float64List.fromList([
      1, 0.5, 0, 0, //
      -1, 0.5, 0, 0,
      0, 0, 1, 0,
      0, 0, 0, 1,
    ]));
    tp.paint(canvas, Offset(-tp.width / 2, -tp.height / 2));
    canvas.restore();
    out.add(text);
  }
  return out;
}
