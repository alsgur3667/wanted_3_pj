import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/theme.dart';

void main() {
  setUpAll(() async {
    final path = Platform.environment['AUTO_SHOT_FONT'];
    if (path == null || path.isEmpty) return;
    for (final f in ['Malgun Gothic', 'Roboto']) {
      await (FontLoader(f)..addFont(Future.value(ByteData.sublistView(File(path).readAsBytesSync())))).load();
    }
  });

  testWidgets('사무실 화면 촬영', (tester) async {
    tester.view.physicalSize = const Size(1200, 760);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = HostClient(
        client: MockClient((req) async => http.Response('{"layout":"a"}', 200, headers: {'content-type': 'application/json'})));
    final ctrl = OfficeController(AutomationController(client));
    final boundaryKey = GlobalKey();
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(
        body: RepaintBoundary(key: boundaryKey, child: ColoredBox(color: AppColors.dark.background, child: OfficePage(ctrl: ctrl))),
      ),
    ));
    await tester.pump(const Duration(milliseconds: 200));
    final out = File('test_shots/out/office_page.png');
    await tester.runAsync(() async {
      final b = boundaryKey.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await b.toImage(pixelRatio: 1);
      final data = await image.toByteData(format: ui.ImageByteFormat.png);
      out.parent.createSync(recursive: true);
      out.writeAsBytesSync(data!.buffer.asUint8List());
    });
    expect(out.existsSync() && out.lengthSync() > 0, isTrue);
    if (autoUpdateGoldenFiles) {
      await expectLater(find.byType(OfficePage), matchesGoldenFile('office_page.png'));
    }
  });
}
