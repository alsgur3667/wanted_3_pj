import 'dart:ui' as ui;
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/name_tag_painter.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'shot_fonts.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';

void main() {
  setUpAll(loadShotFonts);

  // 촬영 전용 고정 배정: 역할마다 첫 자리에 서로 다른 겉모습.
  final scene = OfficeScene.standard();
  final occupants = <int, int>{};
  for (final role in OfficeRole.values) {
    final i = scene.desks.indexWhere((d) => d.role == role);
    if (i >= 0) occupants[i] = 5 + occupants.length * 21;
  }
  final tags = <int, OfficeNameTag>{};
  const statuses = SeatStatus.values;
  for (final e in occupants.keys.toList().asMap().entries) {
    final desk = scene.desks[e.value];
    final isW = desk.role == OfficeRole.worker;
    final st = isW ? SeatStatus.blocked : statuses[e.key % statuses.length];
    tags[e.value] = OfficeNameTag(nameTagText(st, desk.role, desk.role == OfficeRole.chief ? null : isW ? 57 : 50 + e.key), st);
  }

  // 넘치는 작업자 둘을 통로에 세운다(일하는 중, 막힘).
  final standOccupants = <int, int>{0: 40, 2: 77};
  final standTags = <int, OfficeNameTag>{
    0: OfficeNameTag(nameTagText(SeatStatus.working, OfficeRole.worker, 58), SeatStatus.working),
    2: OfficeNameTag(nameTagText(SeatStatus.blocked, OfficeRole.worker, 59), SeatStatus.blocked),
  };

  testWidgets('앉은 캐릭터 촬영', (tester) async {
    tester.view.physicalSize = const Size(1200, 760);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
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
              painter: OfficeRoomPainter(now: DateTime(2026, 1, 1, 10, 10), occupants: occupants, tags: tags, standOccupants: standOccupants, standTags: standTags),
            ),
          ),
        ),
      ),
    ));
    // 기준 그림 없이도 이미지를 직접 만들어 저장한다.
    final out = File('test_shots/out/office_characters.png');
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
      await expectLater(find.byKey(const Key('room')), matchesGoldenFile('office_characters.png'));
    }
  });
}
