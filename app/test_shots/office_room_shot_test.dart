import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';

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

  testWidgets('방 껍데기 촬영', (tester) async {
    tester.view.physicalSize = const Size(1200, 760);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MaterialApp(
      theme: ThemeData(fontFamily: 'Malgun Gothic'),
      home: Scaffold(
        backgroundColor: const Color(0xFF1C1C1A),
        body: SizedBox.expand(
          child: CustomPaint(
            key: const Key('room'),
            painter: OfficeRoomPainter(now: DateTime(2026, 1, 1, 10, 10)),
          ),
        ),
      ),
    ));
    await expectLater(find.byKey(const Key('room')), matchesGoldenFile('office_room.png'));
  });
}
