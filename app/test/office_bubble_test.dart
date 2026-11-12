import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/name_tag_painter.dart';

/// 일할 때 말풍선(11/11 사무실 움직임 1단계 3). 원본 office.js:1339-1372
class _Rec implements Canvas {
  final circles = <(Offset, double)>[];
  @override
  void drawCircle(Offset c, double radius, Paint paint) => circles.add((c, radius));
  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

NameTagInput input(int i, SeatStatus s) => NameTagInput('작업자 #$i', s, i.toDouble(), Rect.fromLTWH(i * 30.0, 100, 18, 38));

void main() {
  test('움직일 때만 일하는 이름표에 점 자리를 더한다', () {
    final still = layoutNameTags([input(1, SeatStatus.working)]).single.tag.width;
    final moving = layoutNameTags([input(1, SeatStatus.working)], dots: true).single.tag.width;
    expect(moving, greaterThan(still));
    final blocked = layoutNameTags([input(1, SeatStatus.blocked)], dots: true).single.tag.width;
    expect(blocked, layoutNameTags([input(1, SeatStatus.blocked)]).single.tag.width, reason: '막힘은 점이 없다');
  });

  test('일하는 중이면 점 셋이 차례로 떠오른다', () {
    final p = layoutNameTags([input(1, SeatStatus.working)], dots: true).single;
    final a = _Rec(), b = _Rec();
    paintWorkDots(a, p.tag, 0.1, 0);
    paintWorkDots(b, p.tag, 0.5, 0);
    expect(a.circles, hasLength(3));
    expect(a.circles.every((c) => p.tag.contains(c.$1)), isTrue, reason: '점은 이름표 안에 있다');
    expect(a.circles.map((c) => c.$2).toList(), isNot(b.circles.map((c) => c.$2).toList()));
  });

  test('막힘 · 확인 대기 원은 박자에 맞춰 커졌다 작아진다', () {
    for (final s in [SeatStatus.blocked, SeatStatus.waiting]) {
      final a = _Rec(), b = _Rec(), still = _Rec();
      paintStatusCircle(a, const Offset(10, 10), s, t: 0.2);
      paintStatusCircle(b, const Offset(10, 10), s, t: 0.6);
      paintStatusCircle(still, const Offset(10, 10), s);
      expect(a.circles.first.$2, isNot(b.circles.first.$2), reason: '$s');
      expect(still.circles.first.$2, 7, reason: '시각 0 이면 지금 크기');
    }
  });

  test('점 자리를 더해도 이름표끼리 겹치지 않는다', () {
    final inputs = [for (var i = 0; i < 8; i++) input(i, SeatStatus.working)];
    final tags = layoutNameTags(inputs, dots: true).map((p) => p.group).toList();
    for (var i = 0; i < tags.length; i++) {
      for (var j = i + 1; j < tags.length; j++) {
        expect(tags[i].overlaps(tags[j]), isFalse, reason: '$i · $j');
      }
    }
  });
}
