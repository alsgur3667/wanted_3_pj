// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:ui';

import '../iso.dart';
import '../office_palette.dart';
import '../office_plan.dart';

/// 유리벽 · 회의 탁자 · 회의실 의자를 그린다. 그릴 종류가 아니면 false.
bool drawMeetingProp(Canvas canvas, OfficeProp p, OfficePalette pal) {
  switch (p.kind) {
    case 'glassX':
      final x = p.x, y = p.y, d = p.d;
      isoPoly(canvas, [iso(x, y, 0), iso(x, y + d, 0), iso(x, y + d, 0.22), iso(x, y, 0.22)], pal.trim);
      isoPoly(canvas, [iso(x, y, 0.22), iso(x, y + d, 0.22), iso(x, y + d, 2.1), iso(x, y, 2.1)], pal.glass,
          stroke: pal.glassEdge);
      return true;
    case 'glassY':
      final x = p.x, y = p.y, w = p.w;
      isoPoly(canvas, [iso(x, y, 0), iso(x + w, y, 0), iso(x + w, y, 0.22), iso(x, y, 0.22)], pal.trim);
      isoPoly(canvas, [iso(x, y, 0.22), iso(x + w, y, 0.22), iso(x + w, y, 2.1), iso(x, y, 2.1)], pal.glass,
          stroke: pal.glassEdge);
      return true;
    case 'meetingTable':
      final x = p.x, y = p.y;
      for (final lx in [x + 0.3, x + 2.6]) {
        isoBox(canvas, lx, y + 0.5, 0, 0.12, 0.4, 0.7, top: pal.deskL, left: pal.deskL, right: pal.deskR);
      }
      isoBox(canvas, x, y, 0.7, 3.0, 1.4, 0.08,
          top: shade(pal.deskTop, 12), left: pal.deskL, right: pal.deskR);
      isoBox(canvas, x + 1.2, y + 0.45, 0.78, 0.5, 0.35, 0.03,
          top: const Color(0xFF2A2A2E), left: const Color(0xFF222222), right: const Color(0xFF1A1A1A));
      isoBox(canvas, x + 0.4, y + 0.3, 0.78, 0.2, 0.28, 0.02,
          top: const Color(0xFFFFFFFF), left: const Color(0xFFEEEEEE), right: const Color(0xFFDDDDDD));
      isoBox(canvas, x + 2.2, y + 0.8, 0.78, 0.12, 0.12, 0.12,
          top: const Color(0xFFF2F2F2), left: const Color(0xFFD0D0D0), right: const Color(0xFFBBBBBB));
      return true;
    case 'stool':
      final x = p.x, y = p.y;
      final h = p.h == 0 ? 0.4 : p.h;
      final c = p.color ?? const Color(0xFF555C66);
      isoBox(canvas, x - 0.04, y - 0.04, 0, 0.08, 0.08, h,
          top: const Color(0xFF555555), left: const Color(0xFF444444), right: const Color(0xFF333333));
      isoBox(canvas, x - 0.2, y - 0.2, h, 0.4, 0.4, 0.07,
          top: shade(c, 18), left: c, right: shade(c, -18));
      return true;
  }
  return false;
}
