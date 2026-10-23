import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/ui/home_page.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost;

Future<ChatController> pump(WidgetTester tester, FakeHost host) async {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: HomePage(controller: ctrl, openSettings: (_) async {}),
  ));
  await tester.pumpAndSettle();
  return ctrl;
}

void main() {
  testWidgets('처음에는 데모 계정 고르기 화면이 나온다', (tester) async {
    await pump(tester, FakeHost());
    expect(find.text('누구로 들어갈까요?'), findsOneWidget);
    for (final name in ['지수', '현우', '서연']) {
      expect(find.text(name), findsOneWidget);
    }
  });

  testWidgets('계정을 고르면 프로젝트 · 채널 · 팀 채팅 · 구성원이 보인다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await tester.tap(find.text('현우'));
    await tester.pumpAndSettle();
    expect(ctrl.meId, 'hyunwoo');
    expect(find.text('쇼핑앱'), findsWidgets);
    expect(find.text('사내 예약 시스템'), findsOneWidget);
    expect(find.text('# 개발'), findsOneWidget);
    expect(find.text('💬 팀 채팅'), findsNWidgets(2));
    expect(find.text('+ 채널 추가'), findsNWidgets(2));
    expect(find.text('(나)'), findsOneWidget);
    expect(find.text('지수'), findsWidgets); // 구성원 · 다른 사람이 쓴 글의 이름
  });

  testWidgets('다른 사람이 쓴 글에는 이름이 붙는다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    expect(find.text('버튼이 안 눌려요'), findsOneWidget);
    expect(find.text('지수'), findsNWidgets(2)); // 구성원 목록 + 글쓴이
  });

  testWidgets('팀 채팅을 누르면 위쪽에 팀 채팅이 보이고 입력칸이 @매니저를 안내한다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await ctrl.chooseAccount('jisoo');
    await tester.pumpAndSettle();
    await tester.tap(find.text('💬 팀 채팅'));
    await tester.pumpAndSettle();
    expect(ctrl.inTeamChat, isTrue);
    expect(find.text('팀 채팅'), findsOneWidget);
    expect(find.text('팀원에게 메시지 보내기 · @매니저로 매니저 부르기'), findsOneWidget);
  });
}
