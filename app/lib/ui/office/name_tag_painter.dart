import 'dart:ui';

import 'package:flutter/painting.dart' show FontWeight;
import 'package:agent_desktop/state/office_model.dart';

import 'office_palette.dart';
import 'office_text.dart';

/// 이름표에 쓰는 «상태 · 역할 #번호».
String nameTagText(SeatStatus s, OfficeRole r, int? number) =>
    '${s.label} · ${actorName(r, number)}';

/// 이름 부분(카드 제목 · 이름표 공통). 총괄은 번호 없이 «총괄».
String actorName(OfficeRole r, int? number, {String? unknown}) {
  if (r == OfficeRole.chief) return r.label;
  if (number != null) return '${r.label} #$number';
  return unknown != null ? '${r.label} #$unknown' : r.label;
}

/// [name] 앞에 «상태 · » 가 없으면 붙인다(이미 있으면 그대로).
String withStatusLabel(SeatStatus s, String name) =>
    name.startsWith('${s.label} · ') ? name : '${s.label} · $name';

/// 상태 표시: 글자(원이 없으면 빈 글자)와 색.
({String glyph, Color color}) statusBadge(SeatStatus s) => switch (s) {
      SeatStatus.blocked => (glyph: '!', color: const Color(0xFFF0A020)),
      SeatStatus.waiting => (glyph: '?', color: const Color(0xFFE8C238)),
      SeatStatus.working => (glyph: '', color: const Color(0xFF3FB950)),
      SeatStatus.limitWait => (glyph: 'z', color: const Color(0xFF6B7794)),
      SeatStatus.integrating => (glyph: '', color: const Color(0xFF3B8EE0)),
    };

/// 머리 위에 상태 원을 그리는 상태인가(글자가 있는 상태만).
bool hasStatusCircle(SeatStatus s) => statusBadge(s).glyph.isNotEmpty;

const double _tagH = 11, _tagPad = 5, _tagR = 5.5, _circleR = 7;

class NameTagInput {
  final String text;
  final SeatStatus status;
  final double depth;
  final Rect body;
  const NameTagInput(this.text, this.status, this.depth, this.body);
}

class NameTagPlacement {
  final Rect tag;
  final Offset? circle;
  final Offset headTop;
  final bool moved;
  const NameTagPlacement(this.tag, this.circle, this.headTop, this.moved);
}

/// 이름표 자리 잡기. 앞쪽(깊이가 큰)부터 확정하고, 겹치면 위로 비켜 쌓는다.
/// [otherBodies] 는 이름표가 없는 캐릭터의 몸 영역(장애물로만 쓴다).
List<NameTagPlacement> layoutNameTags(List<NameTagInput> inputs,
    {List<Rect> otherBodies = const [], List<Rect> obstacles = const []}) {
  final n = inputs.length;
  final circles = <Offset?>[
    for (final i in inputs)
      hasStatusCircle(i.status) ? Offset(i.body.center.dx, i.body.top - _circleR - 1) : null
  ];
  final order = List<int>.generate(n, (i) => i)
    ..sort((a, b) => inputs[b].depth.compareTo(inputs[a].depth));
  final result = List<NameTagPlacement?>.filled(n, null);
  final placed = <Rect>[];
  for (final i in order) {
    final inp = inputs[i];
    final tp = officeTextPainter(
        withStatusLabel(inp.status, inp.text), 7.5, FontWeight.w700, const Color(0xFFFFFFFF));
    final w = tp.width + _tagPad * 2;
    final bottom0 = circles[i] != null ? inp.body.top - 2 * _circleR - 3 : inp.body.top - 2;
    var rect = Rect.fromLTWH(inp.body.center.dx - w / 2, bottom0 - _tagH, w, _tagH);
    final blockers = <Rect>[
      ...placed,
      ...otherBodies,
      ...obstacles,
      for (var j = 0; j < n; j++)
        if (j != i) ...[
          inputs[j].body,
          if (circles[j] != null) Rect.fromCircle(center: circles[j]!, radius: _circleR),
        ],
    ];
    var moved = false;
    for (var k = 0; k < 100; k++) {
      Rect? hit;
      for (final o in blockers) {
        if (rect.overlaps(o) && (hit == null || o.top < hit.top)) hit = o;
      }
      if (hit == null) break;
      rect = Rect.fromLTWH(rect.left, hit.top - 2 - _tagH, w, _tagH);
      moved = true;
    }
    placed.add(rect);
    result[i] = NameTagPlacement(rect, circles[i], Offset(inp.body.center.dx, inp.body.top), moved);
  }
  return [for (final r in result) r!];
}

/// 알약 상자와 글자(옮겨졌으면 머리에 잇는 선도).
void paintNameTag(Canvas canvas, NameTagPlacement p, String text, SeatStatus status) {
  final tp = officeTextPainter(
      withStatusLabel(status, text), 7.5, FontWeight.w700, const Color(0xFFFFFFFF));
  final rect = p.tag;
  if (p.moved) {
    canvas.drawLine(
        Offset(rect.center.dx, rect.bottom),
        p.headTop,
        Paint()
          ..color = const Color(0x80FFFFFF)
          ..strokeWidth = 1);
  }
  canvas.drawRRect(RRect.fromRectAndRadius(rect, const Radius.circular(_tagR)),
      Paint()..color = const Color(0xCC1A1A1A));
  tp.paint(canvas, Offset(rect.left + _tagPad, rect.top + (rect.height - tp.height) / 2));
}

/// 머리 위에 떠 있는 상태 원. 일하는 중이면 아무것도 그리지 않는다.
void paintStatusCircle(Canvas canvas, Offset? center, SeatStatus status) {
  if (center == null) return;
  final b = statusBadge(status);
  if (b.glyph.isEmpty) return;
  canvas.drawCircle(center, _circleR, Paint()..color = b.color);
  final dark = status == SeatStatus.waiting;
  final g = officeTextPainter(b.glyph, 9.5, FontWeight.w800,
      dark ? const Color(0xFF3A2E00) : const Color(0xFFFFFFFF));
  g.paint(canvas, center - Offset(g.width / 2, g.height / 2));
}

/// [anchor] 는 머리 꼭대기 바로 위 가운데. 한 개를 단독으로 그린다.
void drawNameTag(
    Canvas canvas, Offset anchor, String text, SeatStatus status, OfficePalette pal) {
  final body = Rect.fromLTRB(anchor.dx - 9, anchor.dy + 4, anchor.dx + 9, anchor.dy + 42);
  final p = layoutNameTags([NameTagInput(text, status, 0, body)]).single;
  paintStatusCircle(canvas, p.circle, status);
  paintNameTag(canvas, p, text, status);
}
