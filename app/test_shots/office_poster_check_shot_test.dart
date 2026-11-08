import 'dart:convert';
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
import 'package:agent_desktop/ui/office/office_text.dart';
import 'package:agent_desktop/ui/theme.dart';

void main() {
  setUpAll(() async {
    final path = Platform.environment['AUTO_SHOT_FONT'];
    if (path == null || path.isEmpty) return;
    for (final f in ['Malgun Gothic', 'Roboto']) {
      await (FontLoader(f)..addFont(Future.value(ByteData.sublistView(File(path).readAsBytesSync())))).load();
    }
  });

  testWidgets('포스터 체크 표시 촬영', (tester) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = HostClient(client: MockClient((req) async {
      final p = req.url.path;
      Object body = {'layout': 'a'};
      if (p == '/automation/summary') {
        body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
      } else if (p == '/automation/runs/r1') {
        Map<String, dynamic> it(int n, String st, String step) =>
            {'number': n, 'job': 'job-$n', 'title': 't$n', 'state': st, 'current': {'step': step}};
        body = {
          'id': 'r1',
          'alive': true,
          'status': 'running',
          'issues': [it(1, 'running', 'work'), it(2, 'running', 'work'), it(3, 'blocked', 'review')],
        };
      } else if (p == '/automation/directions') {
        body = [];
      }
      return http.Response(jsonEncode(body), 200, headers: {'content-type': 'application/json'});
    }));
    final ctrl = OfficeController(AutomationController(client));
    final texts = <String>[];
    debugOfficeTextHook = texts.add;
    addTearDown(() => debugOfficeTextHook = null);
    final boundaryKey = GlobalKey();
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(
        body: RepaintBoundary(key: boundaryKey, child: ColoredBox(color: AppColors.dark.background, child: OfficePage(ctrl: ctrl))),
      ),
    ));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));
    final out = File('test_shots/out/office_poster_check.png');
    await tester.runAsync(() async {
      final b = boundaryKey.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await b.toImage(pixelRatio: 1);
      final data = await image.toByteData(format: ui.ImageByteFormat.png);
      out.parent.createSync(recursive: true);
      out.writeAsBytesSync(data!.buffer.asUint8List());
    });
    expect(texts.where((t) => t.contains('✓')), isEmpty);
    expect(find.byKey(const Key('office-scene-kicker')), findsOneWidget);
    expect(out.existsSync() && out.lengthSync() > 0, isTrue);
    if (autoUpdateGoldenFiles) {
      await expectLater(find.byType(OfficePage), matchesGoldenFile('office_poster_check.png'));
    }
  });
}
