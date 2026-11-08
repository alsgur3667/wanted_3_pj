import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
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

  Future<OfficeController> pump(WidgetTester tester, {String layout = 'a', bool down = false}) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = HostClient(client: MockClient((req) async {
      final p = req.url.path;
      if (p == '/automation/summary' && down) return http.Response('', 500);
      Object body = {'layout': layout};
      if (p == '/automation/summary') body = {'running': 0, 'waiting': 0, 'latest': null};
      if (p == '/automation/directions') body = [];
      return http.Response(jsonEncode(body), 200, headers: {'content-type': 'application/json'});
    }));
    final ctrl = OfficeController(AutomationController(client));
    await tester.pumpWidget(MaterialApp(
      debugShowCheckedModeBanner: false,
      theme: buildTheme(Brightness.dark),
      home: Scaffold(
        body: ColoredBox(color: AppColors.dark.background, child: OfficePage(ctrl: ctrl)),
      ),
    ));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));
    return ctrl;
  }

  testWidgets('머리줄 A 배치', (tester) async {
    await pump(tester);
    await expectLater(find.byType(OfficePage), matchesGoldenFile('office_header_bar.png'));
  });

  testWidgets('머리줄 B 배치', (tester) async {
    await pump(tester, layout: 'b');
    await expectLater(find.byType(OfficePage), matchesGoldenFile('office_header_bar_b.png'));
  });

  testWidgets('연결 끊김 알약', (tester) async {
    await pump(tester, down: true);
    await expectLater(find.byType(OfficePage), matchesGoldenFile('office_header_bar_down.png'));
  });

  testWidgets('선택 상자 펼침', (tester) async {
    await pump(tester);
    await tester.tap(find.byKey(const Key('office-layout-select')));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('B: 위 숫자 카드 + 사무실 + 아래 상세'), findsOneWidget);
    await expectLater(find.byType(MaterialApp), matchesGoldenFile('office_header_bar_open.png'));
  });
}
