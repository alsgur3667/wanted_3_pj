// 알림 영역 상주 · 완전히 종료(11/13)에서 새로 생긴 화면을 PNG 로 찍는다. 찍을 때만 돌린다.
//
//   cd app
//   set AUTO_SHOT_DIR=<그림을 둘 폴더>
//   flutter test test_shots/tray_exit_shot_test.dart
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/platform/app_settings.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/header.dart';
import 'package:agent_desktop/ui/automation/home_view.dart';
import 'package:agent_desktop/ui/exit_dialog.dart';
import 'package:agent_desktop/ui/settings_page.dart';
import 'package:agent_desktop/ui/theme.dart';

import '../test/automation_controller_test.dart' show FakeAutomation;
import '../test/automation_home_view_test.dart' show full;
import 'automation_screens_shot_test.dart' show loadFonts, settle;

const size = Size(1048, 900);
final outDir = Platform.environment['AUTO_SHOT_DIR'] ?? Directory.systemTemp.path;
final boundary = GlobalKey();

Future<void> shoot(WidgetTester tester, String name) async {
  await settle(tester);
  await tester.runAsync(() async {
    final render = boundary.currentContext!.findRenderObject()! as RenderRepaintBoundary;
    final image = await render.toImage(pixelRatio: 1);
    final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
    await File('$outDir/$name.png').writeAsBytes(bytes!.buffer.asUint8List());
  });
}

Future<void> pump(WidgetTester tester, Widget body) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: buildTheme(Brightness.light),
    builder: (context, child) => RepaintBoundary(key: boundary, child: child), // 대화상자(오버레이)까지 찍는다
    home: Scaffold(body: body),
  ));
  await settle(tester);
}

void main() {
  setUpAll(loadFonts);

  testWidgets('홈 · 앱을 끄면서 멈춘 작업', (tester) async {
    final f = FakeAutomation()
      ..homeData = {
        ...full(),
        'held': [
          {
            'repo': 'pjh6954/quiet-space-voyage',
            'reason': 'app_exit',
            'at': DateTime(2026, 11, 13, 9, 35).millisecondsSinceEpoch / 1000,
            'issues': [
              {'number': 24, 'title': '우주를 실사에 가깝게 그린다', 'job': 'issue-24-a', 'now': '인수 시험을 쓰는 중'},
            ],
            'interrupted': 1,
            'waiting': 2,
          },
        ],
      };
    final c = AutomationController(f.client);
    addTearDown(c.dispose);
    await tester.runAsync(c.open);
    Widget header(String? subtitle, List<Widget> trailing) => AutomationHeader(tab: 'home', onTab: (_) {}, subtitle: subtitle, trailing: trailing);
    await pump(tester, AutomationHome(ctrl: c, header: header, onOpenRun: (_) {}, onJudge: (_) {}, onProgress: () {}, onAssign: () {}, onNewDirection: () {}));
    await shoot(tester, 'held_home');
  });

  testWidgets('설정 · X 버튼 스위치', (tester) async {
    final client = HostClient(client: MockClient((r) async => http.Response.bytes(utf8.encode(jsonEncode({'agents': [], 'failures': {}})), 200)));
    await pump(tester, SettingsPage(client: client, presetId: 'dev', app: AppSettings(path: null)..load()));
    await shoot(tester, 'settings_close');
  });

  testWidgets('종료 확인 창', (tester) async {
    await pump(tester, Builder(builder: (context) => TextButton(onPressed: () => confirmExit(context, 2), child: const Text('열기'))));
    await tester.tap(find.text('열기'));
    await shoot(tester, 'exit_confirm');
  });
}
