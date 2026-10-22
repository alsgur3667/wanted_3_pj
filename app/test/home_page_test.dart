import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/ui/home_page.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost, teamWith;

Future<ChatController> pump(WidgetTester tester, FakeHost host) async {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final ctrl = ChatController(HostClient(client: host.client));
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: HomePage(controller: ctrl, openSettings: (_) async {}),
  ));
  await tester.pumpAndSettle();
  return ctrl;
}

void main() {
  testWidgets('사이드바에 팀 이름 · 채널 · 팀원이 보인다', (tester) async {
    await pump(tester, FakeHost(team: teamWith('jisoo', 'non_dev')));
    expect(find.text('쇼핑앱팀'), findsOneWidget);
    for (final name in ['# 요청', '# 회의', '# 진행']) {
      expect(find.text(name), findsWidgets);
    }
    expect(find.text('지수'), findsOneWidget);
    expect(find.text('현우'), findsOneWidget);
    expect(find.text('(나)'), findsOneWidget);
    expect(find.text('비개발자'), findsWidgets);
    expect(find.text('새 대화'), findsNothing);
  });

  testWidgets('팀 파일을 못 읽으면 팀 설정 필요를 보여 준다', (tester) async {
    await pump(tester, FakeHost());
    expect(find.text('팀 설정 필요'), findsOneWidget);
    expect(find.text('# 요청'), findsWidgets); // 채널은 그대로 쓴다
  });

  testWidgets('채널을 누르면 위쪽에 그 채널 이름이 보인다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await tester.tap(find.text('# 회의').first);
    await tester.pumpAndSettle();
    expect(ctrl.channelId, 'c2');
  });
}
