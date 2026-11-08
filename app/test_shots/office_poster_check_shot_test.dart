import 'dart:io';
import 'dart:ui' as ui;

import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_text.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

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

  testWidgets('포스터 체크 표시 촬영', (tester) async {
    tester.view.physicalSize = const Size(1200, 760);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final texts = <String>[];
    debugOfficeTextHook = texts.add;
    addTearDown(() => debugOfficeTextHook = null);
    final boundaryKey = GlobalKey();
    await tester.pumpWidget(MaterialApp(
      theme: ThemeData(fontFamily: 'Malgun Gothic'),
      home: Scaffold(
        backgroundColor: const Color(0xFF1C1C1A),
        body: RepaintBoundary(
          key: boundaryKey,
          child: SizedBox.expand(
            child: CustomPaint(
              key: const Key('room'),
              painter: OfficeRoomPainter(now: DateTime(2026, 1, 1, 10, 10)),
            ),
          ),
        ),
      ),
    ));
    expect(texts.where((t) => t.contains('✓')), isEmpty);
    final out = File('test_shots/out/office_poster_check.png');
    await tester.runAsync(() async {
      final boundary =
          boundaryKey.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await boundary.toImage(pixelRatio: 2);
      final data = await image.toByteData(format: ui.ImageByteFormat.png);
      out.parent.createSync(recursive: true);
      out.writeAsBytesSync(data!.buffer.asUint8List());
    });
    expect(out.existsSync() && out.lengthSync() > 0, isTrue);
    if (autoUpdateGoldenFiles) {
      await expectLater(
          find.byKey(const Key('room')), matchesGoldenFile('office_poster_check.png'));
    }
  });
}
