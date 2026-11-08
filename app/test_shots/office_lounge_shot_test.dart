import 'dart:ui' as ui;
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/props/lounge_props.dart';

void main() {
  setUpAll(() async {
    final path = Platform.environment['AUTO_SHOT_FONT'];
    if (path == null || path.isEmpty) return;
    for (final f in ['Malgun Gothic', 'Roboto']) {
      await (FontLoader(f)
            ..addFont(Future.value(ByteData.sublistView(File(path).readAsBytesSync()))))
          .load();
    }
  });

  testWidgets('휴게 공간 촬영', (tester) async {
    tester.view.physicalSize = const Size(1200, 760);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final boundaryKey = GlobalKey();
    final painter = OfficeRoomPainter(now: DateTime(2026, 1, 1, 10, 10));
    await tester.pumpWidget(MaterialApp(
      theme: ThemeData(fontFamily: 'Malgun Gothic'),
      home: Scaffold(
        backgroundColor: const Color(0xFF1C1C1A),
        body: RepaintBoundary(
          key: boundaryKey,
          child: SizedBox.expand(
            child: CustomPaint(
              key: const Key('room'),
              painter: painter,
            ),
          ),
        ),
      ),
    ));
    // 기준 그림 없이도 이미지를 직접 만들어 저장한다.
    final out = File('test_shots/out/office_lounge.png');
    await tester.runAsync(() async {
      final boundary =
          boundaryKey.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await boundary.toImage(pixelRatio: 2);
      final data = await image.toByteData(format: ui.ImageByteFormat.png);
      out.parent.createSync(recursive: true);
      out.writeAsBytesSync(data!.buffer.asUint8List());

      final raw = (await image.toByteData(format: ui.ImageByteFormat.rawRgba))!;
      final f = painter.fit(const Size(1200, 760));
      final lamp = painter.scene.props.firstWhere((p) => p.kind == 'lamp');
      final r = lampGlowRect(lamp);
      Offset toPx(Offset o) => (o * f.scale + f.translate) * 2;
      final center = toPx(r.center);
      final rx = r.width / 2 * f.scale * 2;
      final ry = r.height / 2 * f.scale * 2;
      List<double> px(Offset o) {
        final i = (o.dy.round() * image.width + o.dx.round()) * 4;
        return [
          raw.getUint8(i).toDouble(),
          raw.getUint8(i + 1).toDouble(),
          raw.getUint8(i + 2).toDouble(),
        ];
      }

      double lum(List<double> c) => 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2];
      final inner = px(center + Offset(-0.35 * rx, 0.2 * ry));
      final outer = px(Offset(center.dx - rx - 20, center.dy + 0.2 * ry));
      expect(lum(inner) - lum(outer), greaterThanOrEqualTo(12));

      double dist(List<double> c) {
        const t = [0xB0, 0x78, 0x40];
        var s = 0.0;
        for (var i = 0; i < 3; i++) {
          s += (c[i] - t[i]) * (c[i] - t[i]);
        }
        return s;
      }

      final rim = px(Offset(center.dx - rx, center.dy));
      final inside = px(Offset(center.dx - rx + 6, center.dy));
      expect(dist(rim), lessThan(dist(inside)));
    });
    expect(out.existsSync() && out.lengthSync() > 0, isTrue);
    if (autoUpdateGoldenFiles) {
      await expectLater(find.byKey(const Key('room')), matchesGoldenFile('office_lounge.png'));
    }
  });
}
