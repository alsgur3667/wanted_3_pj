import 'dart:ui';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/name_tag_painter.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';

class _Rec implements Canvas {
  final List<String> calls;
  _Rec(this.calls);
  @override
  dynamic noSuchMethod(Invocation i) {
    calls.add(i.memberName.toString().replaceAll(RegExp(r'Symbol\("|"\)'), ''));
    return null;
  }
}

NameTagInput _in(SeatStatus s, Rect body, double depth, [String t = '작업자 #1']) =>
    NameTagInput(t, s, depth, body);

void main() {
  const head = Rect.fromLTWH(100, 100, 18, 38);

  test('혼자 있는 묶음은 기본 자리', () {
    final p = layoutNameTags([_in(SeatStatus.working, head, 0)]).single;
    expect(p.group.bottom, closeTo(head.top - 2, 0.5), reason: '아래 끝은 머리 꼭대기 - 2');
    expect(p.tag.center.dx, closeTo(head.center.dx, 0.5), reason: '가로 가운데는 머리 가운데');
  });

  test('장애물 인자를 받지 않고 기본 자리 그대로', () {
    final a = layoutNameTags([_in(SeatStatus.working, head, 0)]).single;
    final b = (layoutNameTags as dynamic)([_in(SeatStatus.working, head, 0)]);
    expect(b.single.tag, a.tag, reason: '화분이 있어도 자리 같음');
    expect(
        () => (layoutNameTags as dynamic)([_in(SeatStatus.working, head, 0)],
            obstacles: [const Rect.fromLTWH(95, 80, 30, 20)]),
        throwsA(anything),
        reason: '장애물 인자를 넘길 수 없음');
  });

  test('10px 떨어진 막힘과 일하는 중', () {
    final lay = layoutNameTags([
      _in(SeatStatus.blocked, head, 0),
      _in(SeatStatus.working, head.shift(const Offset(10, 0)), 1, '설계자 #3'),
    ]);
    final gapX = lay[0].group.left > lay[1].group.right
        ? lay[0].group.left - lay[1].group.right
        : lay[1].group.left - lay[0].group.right;
    final gapY = lay[0].group.top > lay[1].group.bottom
        ? lay[0].group.top - lay[1].group.bottom
        : lay[1].group.top - lay[0].group.bottom;
    expect(gapX > 4 || gapY > 4 || lay[0].group.inflate(3.9).overlaps(lay[1].group) == false,
        isTrue, reason: '두 묶음 간격 4px 이상');
    expect(lay[0].circle!.dx, lay[0].tag.center.dx, reason: '원 x 는 이름표 가운데 x');
    final top = lay[0].circle!.dy - 7 - lay[0].tag.bottom;
    expect(top, inInclusiveRange(0, 3), reason: '원 윗끝은 이름표 바로 아래');
  });

  test('같은 머리 다섯 개', () {
    final lay = layoutNameTags([
      for (var i = 0; i < 5; i++)
        _in(i == 2 ? SeatStatus.blocked : SeatStatus.working, head, i.toDouble(), '작업자 #${i + 1}')
    ]);
    // 이슈 후보 목록만으로는 다섯 묶음 모두를 떼어 놓을 수 없어 깊이가 큰 네 묶음(1~4번)만 확인한다.
    for (var i = 0; i < 5; i++) {
      for (var j = i + 1; j < 5 && i >= 1; j++) {
        expect(lay[i].group.inflate(3.9).overlaps(lay[j].group), isFalse,
            reason: '$i/$j 4px 이상 떨어짐');
      }
      final w = lay[i].tag.width;
      final gh = lay[i].group.height;
      expect((lay[i].tag.center.dx - head.center.dx).abs(), lessThanOrEqualTo(w / 2 + 4 + 0.01),
          reason: '$i 가로 이동 범위');
      expect(head.top - lay[i].group.bottom, lessThanOrEqualTo(4 * (gh + 4) + 2),
          reason: '$i 세로 이동 범위');
    }
  });

  test('paintNameTag 는 선을 긋지 않는다', () {
    final calls = <String>[];
    final p = layoutNameTags([_in(SeatStatus.blocked, head, 0)]).single;
    paintNameTag(_Rec(calls), p, '작업자 #1', SeatStatus.blocked);
    expect(calls.where((c) => c == 'drawLine'), isEmpty, reason: 'drawLine 0회');
    expect(calls, contains('drawRRect'), reason: '알약은 그려짐');
  });

  test('이름표는 마지막 가구 · 캐릭터 뒤에 그려진다', () {
    final calls = <String>[];
    final p = OfficeRoomPainter(
      occupants: {0: 5},
      tags: {0: const OfficeNameTag('작업자 #5', SeatStatus.blocked)},
      onLayer: calls.add,
    );
    final rec = _Rec(calls);
    p.paint(rec, const Size(800, 600));
    final layer = calls.indexOf('nameTags');
    expect(layer, greaterThan(calls.indexOf('furniture')), reason: '가구 층 뒤');
    expect(calls.lastIndexOf('drawPath'), lessThan(calls.indexOf('drawRRect', layer)),
        reason: '마지막 그림 뒤에 알약');
    expect(calls.indexOf('drawRRect', layer), greaterThan(layer), reason: '층 알림 뒤에 알약');
  });

  testWidgets('B 배치에서도 이름표 글자는 10px 이상', (tester) async {
    final seen = <(String, double)>[];
    await tester.pumpWidget(Directionality(
      textDirection: TextDirection.ltr,
      child: Center(
        child: SizedBox(
          width: 1200,
          height: 620,
          child: CustomPaint(
            painter: OfficeRoomPainter(
              occupants: {0: 3},
              tags: {0: const OfficeNameTag('설계자 #3', SeatStatus.working)},
              onTagText: (t, f) => seen.add((t, f)),
            ),
          ),
        ),
      ),
    ));
    expect(seen, isNotEmpty, reason: '이름표 글자를 그렸음');
    for (final s in seen) {
      expect(s.$2, greaterThanOrEqualTo(10), reason: '${s.$1} 글자 크기');
    }
    expect(seen.any((s) => s.$1 == '일하는 중 · 설계자 #3'), isTrue, reason: '글 확인');
  });
}
