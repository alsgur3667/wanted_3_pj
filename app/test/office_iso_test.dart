import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';

void main() {
  test('칸 (1,0) 과 (0,1) 의 화면 x 차이 64, y 같음', () {
    final a = iso(1, 0), b = iso(0, 1);
    expect(a.dx - b.dx, 64);
    expect(a.dy, b.dy);
  });

  test('z 가 1 오르면 화면 y 가 32 줄어든다', () {
    expect(iso(3, 2, 1).dy, iso(3, 2, 0).dy - 32);
  });

  test('깊이 정렬에서 (2,2) 상자가 (1,1) 상자 뒤에 그려진다', () {
    final order = <String>[];
    final sorted = depthSorted([
      IsoDrawable.box(2, 2, 1, 1, (_) => order.add('2,2')),
      IsoDrawable.box(1, 1, 1, 1, (_) => order.add('1,1')),
    ]);
    final canvas = Canvas(PictureRecorder());
    for (final d in sorted) {
      d.draw(canvas);
    }
    expect(order, ['1,1', '2,2']);
  });

  test('같은 깊이는 넣은 순서를 지킨다', () {
    final order = <int>[];
    final s = depthSorted([
      IsoDrawable(1, (_) => order.add(0)),
      IsoDrawable(1, (_) => order.add(1)),
    ]);
    final c = Canvas(PictureRecorder());
    for (final d in s) {
      d.draw(c);
    }
    expect(order, [0, 1]);
  });

  test('shade 는 0–255 로 자른다', () {
    expect(shade(const Color(0xFFFFFFFF), 10), const Color(0xFFFFFFFF));
    expect(shade(const Color(0xFF000000), -10), const Color(0xFF000000));
    expect(shade(const Color(0xFF102030), 5), const Color(0xFF152535));
  });

  test('방 껍데기를 그려도 예외가 없다', () {
    final rec = PictureRecorder();
    OfficeRoomPainter(now: DateTime(2026, 1, 1, 3, 20))
        .paint(Canvas(rec), const Size(800, 500));
    rec.endRecording().dispose();
  });
}
