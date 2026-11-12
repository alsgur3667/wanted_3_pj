import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter/painting.dart' show FontWeight;
import 'package:agent_desktop/state/office_model.dart';

import 'office_palette.dart';
import 'office_text.dart';

/// 이름표에 쓰는 «상태 · 역할 #번호».
String nameTagText(SeatStatus s, OfficeRole r, int? number) =>
    '${s.label} · ${actorName(r, number)}';

/// 사람 이름 부분. 쉬는 직원([key] 가 staff:역할)은 이슈를 맡고 있지 않으므로 번호 없이 역할만 적는다(11/11 상주 직원).
/// 일을 마치고 문으로 나가는 지원 인원은 번호를 지킨다. 아니면 직원과 이름표가 같아진다(최종 검토 I4).
String seatActorName(SeatStatus s, OfficeRole r, int? number, String key, {String? unknown}) =>
    s == SeatStatus.idle && key.startsWith('staff:') ? r.label : actorName(r, number, unknown: unknown);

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
      SeatStatus.idle => (glyph: '', color: const Color(0xFF8B949E)),
    };

/// 머리 위에 상태 원을 그리는 상태인가(글자가 있는 상태만).
bool hasStatusCircle(SeatStatus s) => statusBadge(s).glyph.isNotEmpty;

/// 화면 px 기준 크기. 장면 배율과 상관없이 이 크기로 그린다.
const double nameTagFontPx = 10;
const double _tagH = 14, _tagPad = 6, _circleR = 7, _circleGap = 1, _gap = 4, _headGap = 2;

/// 일하는 이름표 오른쪽에 붙는 점 셋의 폭(px). 연출이 돌 때만 자리를 잡는다(11/11)
const double workDotsW = 20;

class NameTagInput {
  final String text;
  final SeatStatus status;
  final double depth;
  final Rect body;
  const NameTagInput(this.text, this.status, this.depth, this.body);
}

/// 이름표 한 묶음(이름표 + 아래 붙은 상태 원)의 자리. 좌표는 layout 에 준 좌표계.
class NameTagPlacement {
  final Rect tag;
  final Offset? circle;

  /// 묶음 전체(이름표와 원을 합친 사각형).
  final Rect group;
  const NameTagPlacement(this.tag, this.circle, this.group);

  /// 장면 좌표 자리를 화면 좌표로 옮긴다. 크기는 화면 px 로 고정이라 [scale] 만큼 되키운다.
  NameTagPlacement toScreen(Offset translate, double scale) {
    Rect r(Rect x) => Rect.fromCenter(
        center: translate + x.center * scale, width: x.width * scale, height: x.height * scale);
    return NameTagPlacement(r(tag),
        circle == null ? null : translate + circle! * scale, r(group));
  }
}

/// 이름표 자리 잡기. 크기는 화면 px 기준이고 [scale] 로 장면 좌표로 바꿔 쓴다.
/// 앞쪽(깊이가 큰) 묶음부터 확정하고, 다른 묶음과 4px 안으로 붙으면 후보 자리를 시험한다.
List<NameTagPlacement> layoutNameTags(List<NameTagInput> inputs, {double scale = 1, bool dots = false}) {
  final n = inputs.length;
  final order = List<int>.generate(n, (i) => i)
    ..sort((a, b) => inputs[b].depth.compareTo(inputs[a].depth));
  final result = List<NameTagPlacement?>.filled(n, null);
  final placed = <Rect>[];
  final gap = _gap / scale;
  for (final i in order) {
    final inp = inputs[i];
    final tp = officeTextPainter(withStatusLabel(inp.status, inp.text), nameTagFontPx,
        FontWeight.w700, const Color(0xFFFFFFFF));
    final w = (tp.width + _tagPad * 2 + (dots && hasWorkDots(inp.status) ? workDotsW : 0)) / scale;
    final th = _tagH / scale;
    final hasCircle = hasStatusCircle(inp.status);
    final gh = hasCircle ? th + (_circleGap + 2 * _circleR) / scale : th;
    final cx = inp.body.center.dx;
    final baseBottom = inp.body.top - _headGap / scale;
    final step = gh + gap;
    Rect groupAt(double dx, int up) =>
        Rect.fromLTWH(cx + dx - w / 2, baseBottom - gh - up * step, w, gh);
    final cands = <Rect>[
      groupAt(0, 0),
      for (var k = 1; k <= 3; k++) groupAt(0, k),
      groupAt(-(w / 2 + gap), 0),
      groupAt(w / 2 + gap, 0),
      for (var k = 1; k <= 3; k++) ...[
        groupAt(-(w / 2 + gap), k),
        groupAt(w / 2 + gap, k),
      ],
    ];
    var g = cands.last;
    for (final c in cands) {
      final inflated = c.inflate(gap);
      if (!placed.any((o) => o.overlaps(inflated))) {
        g = c;
        break;
      }
    }
    placed.add(g);
    final tag = Rect.fromLTWH(g.left, g.top, w, th);
    final circle = hasCircle
        ? Offset(tag.center.dx, tag.bottom + (_circleGap + _circleR) / scale)
        : null;
    result[i] = NameTagPlacement(tag, circle, g);
  }
  return [for (final r in result) r!];
}

/// 일하는 중인 이름표에만 점 말풍선이 붙는다.
bool hasWorkDots(SeatStatus status) => status == SeatStatus.working;

/// 알약 상자와 글자. [p] 는 화면 좌표(배율 1 캔버스). [dots] 면 오른쪽 점 자리를 비워 두고 글자를 왼쪽으로 붙인다.
void paintNameTag(Canvas canvas, NameTagPlacement p, String text, SeatStatus status, {bool dots = false}) {
  final tp = officeTextPainter(
      withStatusLabel(status, text), nameTagFontPx, FontWeight.w700, const Color(0xFFFFFFFF));
  final rect = p.tag;
  canvas.drawRRect(RRect.fromRectAndRadius(rect, Radius.circular(rect.height / 2)),
      Paint()..color = const Color(0xCC1A1A1A));
  final room = dots && hasWorkDots(status) ? workDotsW : 0;
  tp.paint(canvas, Offset(rect.center.dx - room / 2 - tp.width / 2, rect.top + (rect.height - tp.height) / 2));
}

/// 일하는 이름표 오른쪽 점 셋. 하나씩 차례로 밝아지며 커진다(원본 office.js:1342-1350 의 생각 중 점, sin(t*5 - i*0.7)).
void paintWorkDots(Canvas canvas, Rect tag, double t, double phase) {
  for (var i = 0; i < 3; i++) {
    final k = math.max(0.0, math.sin(t * 5 + phase - i * 0.7));
    final c = Offset(tag.right - workDotsW + 4 + i * 5.5, tag.center.dy);
    canvas.drawCircle(c, 1.4 + 0.8 * k, Paint()..color = Color.fromRGBO(255, 255, 255, 0.3 + 0.7 * k));
  }
}

/// 머리 위에 떠 있는 상태 원. 일하는 중이면 아무것도 그리지 않는다.
/// [t] 가 0 보다 크면 박자에 맞춰 커졌다 작아진다(원본의 튀는 «!», office.js:1362-1370). 그룹 자리를 넘지 않게 1px 안에서.
void paintStatusCircle(Canvas canvas, Offset? center, SeatStatus status, {double t = 0}) {
  if (center == null) return;
  final b = statusBadge(status);
  if (b.glyph.isEmpty) return;
  final r = t > 0 ? _circleR - 1 + (math.sin(t * 4)).abs() : _circleR;
  canvas.drawCircle(center, r, Paint()..color = b.color);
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
