import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/ui/home_page.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost;

Future<ChatController> openHome(WidgetTester tester, FakeHost host) async {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.dark),
    home: HomePage(controller: ctrl, openSettings: (_) async {}),
  ));
  await tester.pumpAndSettle();
  await ctrl.chooseAccount('hyunwoo');
  await tester.pumpAndSettle();
  await ctrl.automation.refresh();
  await tester.pump();
  return ctrl;
}

const summary = {'running': 0, 'waiting': 0, 'latest': null};

void main() {
  testWidgets('자동화 API 가 없으면 «사무실» 메뉴가 없다', (tester) async {
    await openHome(tester, FakeHost());
    expect(find.text('사무실'), findsNothing);
  });

  testWidgets('메뉴를 누르면 사무실 화면이 열리고 배치를 읽는다', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    await openHome(tester, host);
    await tester.tap(find.text('사무실'));
    await tester.pumpAndSettle();
    expect(find.byType(OfficePage), findsOneWidget);
    expect(host.calls, contains('GET /automation/office-layout'));
    expect(find.byKey(const Key('office-status-panel')), findsOneWidget);
  });

  testWidgets('호스트가 b 를 주면 B 배치가 보인다', (tester) async {
    final host = FakeHost()
      ..automationSummary = summary
      ..officeLayout = 'b';
    await openHome(tester, host);
    await tester.tap(find.text('사무실'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('office-stat-cards')), findsOneWidget);
    expect(find.byKey(const Key('office-detail-panel')), findsOneWidget);
    expect(find.byKey(const Key('office-status-panel')), findsNothing);
  });

  testWidgets('드롭다운에서 A 를 고르면 저장하고 상황판이 보인다', (tester) async {
    final host = FakeHost()
      ..automationSummary = summary
      ..officeLayout = 'b';
    await openHome(tester, host);
    await tester.tap(find.text('사무실'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('office-layout-dropdown')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('A: 사무실 + 오른쪽 상황판').last);
    await tester.pumpAndSettle();
    expect(host.officeLayoutPuts, [
      {'layout': 'a'}
    ]);
    expect(find.byKey(const Key('office-status-panel')), findsOneWidget);
  });

  testWidgets('다른 메뉴로 옮기면 보는 화면 수가 0 으로 돌아간다', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    final ctrl = await openHome(tester, host);
    await tester.tap(find.text('사무실'));
    await tester.pumpAndSettle();
    expect(ctrl.automation.watching, 1);
    await tester.tap(find.text('홈').first);
    await tester.pumpAndSettle();
    expect(ctrl.automation.watching, 0);
  });

  testWidgets('화면의 글자에 영문 소문자 낱말이 없다', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    await openHome(tester, host);
    await tester.tap(find.text('사무실'));
    await tester.pumpAndSettle();
    final texts = find.descendant(of: find.byType(OfficePage), matching: find.byType(Text));
    for (final t in tester.widgetList<Text>(texts)) {
      expect(RegExp(r'\b[a-z]+\b').hasMatch(t.data ?? ''), isFalse, reason: t.data);
    }
  });
}
