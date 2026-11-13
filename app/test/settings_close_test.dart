import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/platform/app_settings.dart';
import 'package:agent_desktop/ui/settings_page.dart';
import 'package:agent_desktop/ui/theme.dart';

/// 설정 «X 버튼을 누르면 완전히 종료»(11/13, 기본 끔)
Future<void> open(WidgetTester tester, AppSettings? app) async {
  tester.view.physicalSize = const Size(1100, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final client = HostClient(client: MockClient((r) async => http.Response.bytes(utf8.encode(jsonEncode({'agents': [], 'failures': {}})), 200)));
  await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: SettingsPage(client: client, presetId: 'dev', app: app)));
  await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
  await tester.pump();
}

void main() {
  testWidgets('기본은 꺼져 있고, 켜면 설정에 남는다', (tester) async {
    final app = AppSettings(path: null)..load();
    await open(tester, app);
    expect(find.text('X 버튼을 누르면 완전히 종료'), findsOneWidget);
    expect(tester.widget<SwitchListTile>(find.byKey(const Key('close-quits'))).value, isFalse);
    await tester.tap(find.byKey(const Key('close-quits')));
    await tester.pump();
    expect(app.closeQuits, isTrue);
    expect(tester.widget<SwitchListTile>(find.byKey(const Key('close-quits'))).value, isTrue);
  });

  testWidgets('앱 설정을 넘기지 않으면(웹 · 시험) 스위치를 감춘다', (tester) async {
    await open(tester, null);
    expect(find.byKey(const Key('close-quits')), findsNothing);
  });
}
