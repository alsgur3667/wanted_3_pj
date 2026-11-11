// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter/painting.dart' show FontWeight;

import '../../state/office_model.dart';
import 'character_painter.dart';
import 'iso.dart';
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

/// 사람의 머리 · 몸 사각형(장면 좌표).
Rect actorRect(ActorView a) => a.pose == ActorPose.sit ? seatedCharacterRect(a.at) : standingCharacterRect(a.at);

/// 쉬는 사람 머리 위에 띄울 글자. 끝난 지 3분까지 ✓, 낮잠은 z, 놀이는 9초마다 2.2초 동안 이모지(원본 office.js:1374-1401). 없으면 null.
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
      final tp = officeTextPainter('z', 10, FontWeight.w700, Color.fromRGBO(139, 148, 158, 1 - k));
      tp.paint(canvas, top + Offset(6 + k * 10, -4 - k * 18));
    }
    return;
  }
  final cycle = (t + a.phase * 3) % 9;
  final alpha = math.max(0.0, math.min(1.0, math.min(cycle * 3, (2.2 - cycle) * 3)));
  final tp = officeTextPainter(g, 13, FontWeight.w400, Color.fromRGBO(255, 255, 255, alpha));
  tp.paint(canvas, top - Offset(tp.width / 2, 10 + tp.height / 2));
}
