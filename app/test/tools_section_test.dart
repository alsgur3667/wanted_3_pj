import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/ui/theme.dart';
import 'package:agent_desktop/ui/tools_section.dart';

import 'chat_controller_test.dart' show FakeHost;

Future<ChatController> pump(WidgetTester tester, FakeHost host, {String me = 'jisoo'}) async {
  tester.view.physicalSize = const Size(1400, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
  await ctrl.checkHost();
  await ctrl.chooseAccount(me);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: Scaffold(body: SingleChildScrollView(child: ToolsSection(ctrl: ctrl))),
  ));
  await tester.pumpAndSettle();
  return ctrl;
}

void main() {
  testWidgets('프로젝트마다 팀원 연결 목록이 보이고 내 줄만 바꿀 수 있다', (tester) async {
    await pump(tester, FakeHost());
    expect(find.text('쇼핑앱'), findsOneWidget);
    expect(find.text('지수 (나)'), findsOneWidget);
    expect(find.text('현우'), findsOneWidget);
    expect(find.text('Notion'), findsWidgets);
    expect(find.text('GitHub'), findsWidgets);
    expect(find.text('o/r'), findsOneWidget);
    expect(find.text('연결 대상 없음'), findsOneWidget); // 지수의 Notion 은 대상이 비어 있다
    expect(find.widgetWithText(OutlinedButton, '바꾸기'), findsOneWidget); // 내 줄에만
    expect(find.widgetWithText(OutlinedButton, '연결 확인'), findsOneWidget);
  });

  testWidgets('연결 확인을 누르면 결과 문장이 보인다', (tester) async {
    final host = FakeHost()..checkResult = {'ok': false, 'message': 'Notion 토큰이 없다: NOTION_TOKEN'};
    await pump(tester, host);
    await tester.tap(find.widgetWithText(OutlinedButton, '연결 확인'));
    await tester.pumpAndSettle();
    expect(find.text('Notion 토큰이 없다: NOTION_TOKEN'), findsOneWidget);
  });

  testWidgets('토큰을 넣으면 값 대신 저장됨만 보인다', (tester) async {
    final host = FakeHost();
    await pump(tester, host);
    expect(find.text('내 PC의 토큰'), findsOneWidget);
    await tester.tap(find.widgetWithText(TextButton, '넣기').first); // GitHub
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, 'ghp_secret');
    await tester.tap(find.widgetWithText(FilledButton, '저장'));
    await tester.pumpAndSettle();
    expect(host.secrets['GITHUB_TOKEN'], 'ghp_secret');
    expect(find.text('ghp_secret'), findsNothing);
    expect(find.text('저장됨'), findsWidgets);
  });

  testWidgets('저장할 수 없는 호스트면 안내만 보인다', (tester) async {
    await pump(tester, FakeHost()..credentialsWritable = false);
    expect(find.textContaining('host/.env'), findsWidgets);
    expect(find.widgetWithText(TextButton, '넣기'), findsNothing);
  });
}
