// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter/painting.dart' show FontWeight;

import '../../state/office_model.dart';
import 'character_painter.dart';
import 'iso.dart';
import 'name_tag_painter.dart' show seatActorName;
import 'office_palette.dart';
import 'office_stage.dart';
import 'office_text.dart';

/// 연출 상태의 사람을 그린다(11/11). 앉은 사람 · 선 사람 그림을 그대로 쓰고, 걷기 · 웃음 · 낮잠만 더한다.

/// 놀이마다 떠오르는 이모지(원본 office.js:46-50 ACT_EMOJI).
const actEmoji = {
  'coffee': '☕', 'water': '💧', 'fridge': '🍎', 'sink': '🫧', 'stool': '💬', 'couch': '💬', 'beanbag': '🎧',
  'window': '☁️', 'read': '📖', 'whiteboard': '✏️', 'meeting': '💬', 'arcade': '🎮', 'pingpong': '🏓', 'plant': '🌱',
  'vending': '🥤', 'foosball': '⚽', 'phone': '📞',
};

/// 문 옆에 적는 화면 밖 휴식 인원(원본 office.js:1578-1586).
String offDutyLabel(int n) => '+$n 화면 밖 휴식';

/// 글자 왼쪽 끝(화면 좌표). 원본처럼 문 아래 가운데에 두되, 그림 왼쪽 밖으로 잘리지 않게 4px 안쪽에서 멈춘다.
double offDutyLabelLeft({required double doorX, required double width}) => math.max(4, doorX - 10 - width / 2);

/// 깊이 정렬에 들어가는 연출 상태의 사람.
class MovingCharacter implements Depthed {
  final ActorView actor;
  const MovingCharacter(this.actor);

  @override
  double get depth => actor.at.dx + actor.at.dy + 0.01;
}

/// 사람 하나. 앉은 사람은 그 자리, 선 사람 · 걷는 사람은 발끝이 [ActorView.at].
void drawActor(Canvas canvas, ActorView a, OfficePalette pal, double t) {
  final side = a.face == 'front' ? 'n' : 's';
  final idle = a.status == SeatStatus.idle;
  if (a.pose == ActorPose.sit) {
    drawSeatedCharacter(canvas, a.at, a.appearance, pal,
        side: side, status: a.status, t: t, phase: a.phase, nap: a.act == 'nap', smile: idle);
  } else {
    paintStandingCharacter(canvas, a.at, a.appearance, pal,
        side: side, status: a.status, t: t, phase: a.phase, walk: a.pose == ActorPose.walk, smile: idle);
  }
}

/// 연출 상태 사람의 이름표 글. 쉬는 직원은 «쉬는 중 · 설계자» 처럼 번호 없이(11/11 상주 직원).
String actorTagText(ActorView a) => '${a.status.label} · ${seatActorName(a.status, a.role, a.seat.number, a.key)}';

/// 사람의 머리 · 몸 사각형(장면 좌표).
Rect actorRect(ActorView a) => a.pose == ActorPose.sit ? seatedCharacterRect(a.at) : standingCharacterRect(a.at);

/// 쉬는 사람 머리 위에 띄울 글자. 그 역할의 마지막 이슈가 끝난 지 3분까지 ✓(방금 일을 마쳤다는 뜻, 11/11 상주 직원), 낮잠은 z, 놀이는 9초마다 2.2초 동안 이모지(원본 office.js:1374-1401). 없으면 null.
String? idleBubbleGlyph({required String? act, required double phase, required double t, required String? doneAt, required DateTime wall}) {
  final done = doneAt == null || doneAt.isEmpty ? null : DateTime.tryParse(doneAt);
  if (done != null && !wall.isBefore(done) && wall.difference(done).inSeconds < 180) return '✓';
  if (act == 'nap') return 'z';
  final e = actEmoji[act];
  if (e == null) return null;
  final cycle = (t + phase * 3) % 9;
  return cycle < 2.2 ? e : null;
}

/// [top] 은 머리 위(화면 좌표). 글자에 맞춰 동그라미 · 떠오르는 z · 흐려지는 이모지를 그린다.
void paintIdleBubble(Canvas canvas, Offset top, ActorView a, double t, DateTime wall) {
  if (a.status != SeatStatus.idle || a.pose == ActorPose.walk) return;
  final g = idleBubbleGlyph(act: a.act, phase: a.phase, t: t, doneAt: a.seat.observedAt, wall: wall);
  if (g == null) return;
  if (g == '✓') {
    canvas.drawCircle(top - const Offset(0, 8), 7, Paint()..color = const Color(0xFF3FB950));
    final tp = officeTextPainter('✓', 9, FontWeight.w800, const Color(0xFFFFFFFF));
    tp.paint(canvas, top - Offset(tp.width / 2, 8 + tp.height / 2));
    return;
  }
  if (g == 'z') {
    for (var i = 0; i < 3; i++) {
      final k = (t * 0.6 + i / 3) % 1;
      final tp = officeTextPainter('z', 10, FontWeight.w700, Color.fromRGBO(139, 148, 158, _step(1 - k)));
      tp.paint(canvas, top + Offset(6 + k * 10, -4 - k * 18));
    }
    return;
  }
  final cycle = (t + a.phase * 3) % 9;
  final alpha = math.max(0.0, math.min(1.0, math.min(cycle * 3, (2.2 - cycle) * 3)));
  final tp = officeTextPainter(g, 13, FontWeight.w400, Color.fromRGBO(255, 255, 255, _step(alpha)));
  tp.paint(canvas, top - Offset(tp.width / 2, 10 + tp.height / 2));
}

/// 투명도를 10단계로 맞춘다. 같은 글자 배치를 다시 쓰게 한다(장면마다 새로 배치하지 않음).
double _step(double a) => (a.clamp(0.0, 1.0) * 10).round() / 10;

/// 깊이 정렬에 들어가는 고양이.
class MovingCat implements Depthed {
  final Offset at;
  final int face;
  final bool moving;
  const MovingCat(this.at, this.face, this.moving);

  @override
  double get depth => at.dx + at.dy;
}

/// 돌아다니는 고양이(원본 office.js:1450-1476). 걸을 때 다리가 번갈아 움직이고 꼬리가 흔들린다.
void drawCatAt(Canvas canvas, MovingCat k, OfficePalette pal, double t) {
  final p = iso(k.at.dx, k.at.dy);
  canvas.save();
  canvas.translate(p.dx, p.dy);
  canvas.scale(k.face.toDouble(), 1);
  canvas.drawOval(Rect.fromCenter(center: Offset.zero, width: 16, height: 6), Paint()..color = pal.shadow);
  const col = Color(0xFFE09A4A);
  final fill = Paint()..color = col;
  final w = k.moving;
  if (w) {
    final s = math.sin(t * 14) * 1.5;
    canvas.drawRect(Rect.fromLTWH(-5, -4, 2, 4 + s), fill);
    canvas.drawRect(Rect.fromLTWH(3, -4, 2, 4 - s), fill);
  }
  canvas.drawOval(Rect.fromCenter(center: Offset(0, w ? -6 : -4), width: 14, height: w ? 8 : 10), fill);
  canvas.drawCircle(Offset(6, w ? -10 : -9), 3.6, fill);
  canvas.drawPath(Path()..addPolygon(const [Offset(4, -12), Offset(5, -16), Offset(7, -12.5)], true), fill);
  canvas.drawPath(Path()..addPolygon(const [Offset(7, -12.5), Offset(9, -15.5), Offset(9.5, -11)], true), fill);
  canvas.drawPath(
      Path()
        ..moveTo(-6, -6)
        ..quadraticBezierTo(-12, -8 + math.sin(t * 3) * 3, -10, -14),
      Paint()
        ..color = col
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..strokeCap = StrokeCap.round);
  canvas.drawRect(Rect.fromLTWH(7, -10.5, 1.2, w ? 1.2 : 0.6), Paint()..color = const Color(0xFF2A2018));
  canvas.restore();
}

/// 탁구공과 그 그림자(원본 office.js:1488-1495). [b] 는 바닥 칸 x · y 와 높이 z.
void drawPingPongBall(Canvas canvas, ({double x, double y, double z}) b) {
  final sh = iso(b.x, b.y, 0.77);
  canvas.drawOval(Rect.fromCenter(center: sh, width: 5, height: 2.4), Paint()..color = const Color(0x40000000));
  canvas.drawCircle(iso(b.x, b.y, b.z), 2.2, Paint()..color = const Color(0xFFFFFFFF));
}
