import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/character_painter.dart';
import 'package:agent_desktop/ui/office/office_palette.dart';

/// 일하는 사람 동작(11/11 사무실 움직임 1단계 2). 원본 office.js:1204-1216 · 1274 · 1284-1286
class _Rec implements Canvas {
  final rects = <Rect>[];
  @override
  void drawRect(Rect rect, Paint paint) => rects.add(rect);
  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

List<Rect> seated({SeatStatus status = SeatStatus.working, double t = 0, double phase = 0, String side = 'n', bool timed = true}) {
  final c = _Rec();
  if (timed) {
    drawSeatedCharacter(c, const Offset(3, 3), 5, OfficePalette.dark, side: side, status: status, t: t, phase: phase);
  } else {
    drawSeatedCharacter(c, const Offset(3, 3), 5, OfficePalette.dark, side: side, status: status);
  }
  return c.rects;
}

List<Rect> standing({SeatStatus status = SeatStatus.working, double t = 0, double phase = 0}) {
  final c = _Rec();
  paintStandingCharacter(c, const Offset(3, 3), 5, OfficePalette.dark, status: status, t: t, phase: phase);
  return c.rects;
}

Iterable<Rect> hands(List<Rect> r) => r.where((x) => x.width == 3 && x.height == 2);
Iterable<Rect> eyes(List<Rect> r) => r.where((x) => x.width == 2 && (x.height == 2 || x.height == 1));

void main() {
  test('시각 0 이면 지금 그림과 같다(박자와 상관없이)', () {
    for (final s in SeatStatus.values) {
      expect(seated(status: s, phase: 2.5), seated(status: s, timed: false), reason: '$s');
    }
  });

  test('시각이 바뀌면 타자 손이 움직인다', () {
    expect(hands(seated(t: 0.05)).toList(), isNot(hands(seated(t: 0.2)).toList()));
  });

  test('사람마다 박자가 다르다', () {
    expect(hands(seated(t: 0.05, phase: 0)).toList(), isNot(hands(seated(t: 0.05, phase: math.pi)).toList()));
  });

  test('막힘은 든 손을 흔든다', () {
    final a = hands(seated(status: SeatStatus.blocked, t: math.pi / 16)).toList();
    final b = hands(seated(status: SeatStatus.blocked, t: 3 * math.pi / 16)).toList();
    expect(a, isNot(b));
    final up = hands(standing(status: SeatStatus.blocked, t: math.pi / 16)).toList();
    final down = hands(standing(status: SeatStatus.blocked, t: 3 * math.pi / 16)).toList();
    expect(up, isNot(down));
  });

  test('가끔 눈을 깜빡인다', () {
    final open = eyes(seated(t: 0.3)).toList();
    final shut = eyes(seated(t: (math.pi / 2) / 0.7)).toList();
    expect(open.every((e) => e.height == 2), isTrue);
    expect(shut.every((e) => e.height == 1), isTrue);
  });

  test('박자는 키로 정해지고 0 ~ 2π 다', () {
    final p = phaseOf('job-68');
    expect(p, phaseOf('job-68'));
    expect(p >= 0 && p < 2 * math.pi, isTrue);
    expect(phaseOf('job-68'), isNot(phaseOf('job-69')));
  });
}
