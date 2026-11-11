import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/props/props.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/state/seat_assignment.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_stage.dart';

/// 소품 움직임(11/11 사무실 움직임 1단계 4). 원본 office.js 의 서버 · 커피 · 정수기 · 오락기 · 자판기 · 화분 · 모니터
class _Rec implements Canvas {
  final log = <String>[];

  String _arg(Object? a) => switch (a) {
        Path p => 'path${p.getBounds()}',
        Paint p => 'paint${p.color.toARGB32().toRadixString(16)}',
        _ => '$a',
      };

  @override
  dynamic noSuchMethod(Invocation i) {
    log.add('${i.memberName}(${i.positionalArguments.map(_arg).join(',')})');
    return null;
  }
}

OfficeProp find(String kind) => OfficeScene.standard().props.firstWhere((p) => p.kind == kind);

List<String> draw(OfficeProp p, {double? t, int busy = 0, bool working = false}) {
  final c = _Rec();
  if (t == null) {
    drawProp(c, p, OfficePalette.dark);
  } else {
    drawProp(c, p, OfficePalette.dark, t: t, busy: busy, working: working);
  }
  return c.log;
}

void main() {
  catPaintTests();
  const kinds = ['rack', 'coffee', 'cooler', 'arcade', 'vending', 'plant'];

  test('시각 0 이면 소품 그림이 지금과 같다', () {
    for (final p in OfficeScene.standard().props) {
      expect(draw(p, t: 0, busy: 3, working: true), draw(p), reason: p.kind);
    }
  });

  for (final k in kinds) {
    test('시각이 바뀌면 $k 그림이 바뀐다', () {
      final p = find(k);
      final seen = {for (final t in [0.3, 0.9, 1.7, 2.6, 4.1]) draw(p, t: t, busy: 4).join('|')};
      expect(seen.length, greaterThan(1), reason: k);
    });
  }

  test('서버 불빛은 바쁜 수가 많을수록 많이 켜진다', () {
    final p = find('rack');
    int lit(int busy) => draw(p, t: 1.0, busy: busy).where((l) => l.contains('paintff5cf08a') || l.contains('paintffffb347')).length;
    expect(lit(6), greaterThan(lit(0)));
  });

  test('일하는 책상 모니터만 코드 줄이 흐른다', () {
    final desks = OfficeScene.standard().props.where((p) => p.kind == 'deskPod' && p.extra['side'] == 's').toList();
    final p = desks.first;
    expect(draw(p, t: 0.4), draw(p, t: 1.3), reason: '빈 책상은 그대로');
    expect(draw(p, t: 0.4, working: true), isNot(draw(p, t: 1.3, working: true)));
  });

  test('뒤돌아 앉은 일하는 책상은 모니터 뒤 불이 깜빡인다', () {
    final p = OfficeScene.standard().props.firstWhere((p) => p.kind == 'deskPod' && p.extra['side'] == 'n');
    expect(draw(p, t: 0.2, working: true), isNot(draw(p, t: 1.4, working: true)));
  });
}

void catPaintTests() {
  test('연출 상태로 그리면 고양이가 움직인 자리에 그려진다', () {
    final scene = OfficeScene.standard();
    final stage = OfficeStage(scene, seed: 9);
    stage.update(OfficeSnapshot({for (final r in OfficeRole.values) r: <Seat>[]}, const OfficeCounts()), const SeatAssignment({}, {}, []), 0);
    List<String> paintLog() {
      final c = _Rec();
      OfficeRoomPainter(stage: stage).paint(c, const Size(1400, 900));
      return c.log;
    }

    final before = paintLog();
    final start = stage.cat.at;
    var t = 0.0;
    while ((stage.cat.at - start).distance < 1 && t < 60) {
      t += 0.05;
      stage.step(0.05, t);
    }
    expect((stage.cat.at - start).distance, greaterThanOrEqualTo(1));
    expect(paintLog(), isNot(before));
  });
}
