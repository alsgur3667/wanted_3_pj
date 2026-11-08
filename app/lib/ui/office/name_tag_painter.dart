import 'dart:ui';

import 'package:flutter/painting.dart' show FontWeight;
import 'package:agent_desktop/state/office_model.dart';

import 'office_palette.dart';
import 'office_text.dart';

/// 이름표에 쓰는 «상태 · 역할 #번호».
String nameTagText(SeatStatus s, OfficeRole r, int? number) => r == OfficeRole.chief
    ? '${s.label} · ${r.label} 방향'
    : '${s.label} · ${r.label}${number != null ? ' #$number' : ''}';

/// [name] 앞에 «상태 · » 가 없으면 붙인다(이미 있으면 그대로).
String withStatusLabel(SeatStatus s, String name) =>
    name.startsWith('${s.label} · ') ? name : '${s.label} · $name';

/// 상태 표시: 글자(점이면 빈 글자)와 색.
({String glyph, Color color}) statusBadge(SeatStatus s) => switch (s) {
      SeatStatus.blocked => (glyph: '!', color: const Color(0xFFF0A020)),
      SeatStatus.waiting => (glyph: '?', color: const Color(0xFF8E6BD8)),
      SeatStatus.working => (glyph: '', color: const Color(0xFF3FB950)),
      SeatStatus.limitWait => (glyph: 'z', color: const Color(0xFF6B7794)),
      SeatStatus.integrating => (glyph: '', color: const Color(0xFF3B8EE0)),
    };

/// [anchor] 는 머리 꼭대기 바로 위 가운데.
void drawNameTag(
    Canvas canvas, Offset anchor, String text, SeatStatus status, OfficePalette pal) {
  final tp = officeTextPainter(withStatusLabel(status, text), 8.5, FontWeight.w700, const Color(0xFFFFFFFF));
  const h = 14.0;
  final w = tp.width + 12;
  final rect = Rect.fromLTWH(anchor.dx - w / 2, anchor.dy - h, w, h);
  canvas.drawRRect(RRect.fromRectAndRadius(rect, const Radius.circular(7)),
      Paint()..color = const Color(0xE61A1A1A));
  tp.paint(canvas, Offset(rect.left + 6, rect.top + (h - tp.height) / 2));

  final b = statusBadge(status);
  final c = Offset(rect.right + 1, rect.top - 1);
  if (b.glyph.isEmpty) {
    canvas.drawCircle(c, 3.5, Paint()..color = b.color);
  } else {
    canvas.drawCircle(c, 6, Paint()..color = b.color);
    final g = officeTextPainter(b.glyph, 9, FontWeight.w800, const Color(0xFFFFFFFF));
    g.paint(canvas, c - Offset(g.width / 2, g.height / 2));
  }
}
