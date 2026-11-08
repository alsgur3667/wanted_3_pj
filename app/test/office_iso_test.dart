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

  Future<Rect> inkBounds(void Function(Canvas) draw) async {
    const n = 400;
    final rec = PictureRecorder();
    final c = Canvas(rec);
    c.translate(n / 2, n / 2);
    draw(c);
    final img = await rec.endRecording().toImage(n, n);
    final data = (await img.toByteData())!;
    var x0 = n, y0 = n, x1 = -1, y1 = -1;
    for (var y = 0; y < n; y++) {
      for (var x = 0; x < n; x++) {
        if (data.getUint8((y * n + x) * 4 + 3) > 0) {
          if (x < x0) x0 = x;
          if (x > x1) x1 = x;
          if (y < y0) y0 = y;
          if (y > y1) y1 = y;
        }
      }
    }
    img.dispose();
    return Rect.fromLTRB(x0.toDouble(), y0.toDouble(), x1 + 1, y1 + 1);
  }

  test('isoFloorEllipse 화면 반지름은 tileW · tileH 에 비례한다', () async {
    const col = Color(0xFF000000);
    final a = await inkBounds((c) => isoFloorEllipse(c, 0, 0, 1, 1, 0, col));
    final b = await inkBounds((c) =>
        isoFloorEllipse(c, 0, 0, 1, 1, 0, col, tw: 128, th: 64));
    expect((b.width / a.width - 2).abs(), lessThan(0.05));
    expect((b.height / a.height - 2).abs(), lessThan(0.05));
    expect(isoFloorRx(1, tw: 128), 2 * isoFloorRx(1));
    expect(isoFloorRy(1, th: 64), 2 * isoFloorRy(1));
  });

  test('벽시계 변환은 왼쪽 벽 iso 축을 따라 기울고 원이 타원이 된다', () async {
    final m = OfficeRoomPainter.clockMatrix();
    final u = iso(0, 0) - iso(0, 1);
    expect(m[0], u.dx);
    expect(m[1], u.dy);
    expect(m[1], isNot(0));
    expect(m[1] / m[0], closeTo(u.dy / u.dx, 1e-9));
    final b = (Path()..addOval(Rect.fromCircle(center: Offset.zero, radius: 0.34)))
        .transform(m)
        .getBounds();
    expect((b.width - b.height).abs(), greaterThan(1));
    final ink = await inkBounds((c) {
      c.transform(m);
      c.drawPath(Path()..addOval(Rect.fromCircle(center: Offset.zero, radius: 0.34)),
          Paint()..color = const Color(0xFF000000));
    });
    expect((ink.width - ink.height).abs(), greaterThan(1));
  });

  test('isoQuadX · isoQuadY · isoLine 을 그려도 예외가 없다', () {
    final rec = PictureRecorder();
    final c = Canvas(rec);
    isoQuadX(c, 1, 0, 1, 0, 1, const Color(0xFFFF0000));
    isoQuadY(c, 1, 0, 1, 0, 1, const Color(0xFFFF0000));
    isoLine(c, iso(0, 0), iso(1, 1), const Color(0xFF000000), 2);
    rec.endRecording().dispose();
  });
}
