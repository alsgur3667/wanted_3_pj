import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/ui/home_page.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost;

Future<ChatController> openHome(WidgetTester tester, FakeHost host) async {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.dark),
    // 사무실 연출 시계가 돌면 pumpAndSettle 이 끝나지 않는다. 움직임은 office_clock_test 에서 따로 본다(11/11)
    builder: (context, child) => MediaQuery(data: MediaQuery.of(context).copyWith(disableAnimations: true), child: child!),
    home: HomePage(controller: ctrl, openSettings: (_) async {}),
  ));
  await tester.pumpAndSettle();
  await ctrl.chooseAccount('hyunwoo');
  await tester.pumpAndSettle();
  await ctrl.automation.refresh();
  await tester.pump();
  return ctrl;
}

/// 사무실은 자동화 작업의 탭이다(11/10). 왼쪽 «자동화 작업»을 누른 뒤 «사무실» 탭을 누른다
Future<void> goOffice(WidgetTester tester) async {
  await tester.tap(find.text('자동화 작업').first);
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 100));
  await tester.tap(find.byKey(const Key('tab-office')));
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
    await goOffice(tester);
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
    await goOffice(tester);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('office-stat-cards')), findsOneWidget);
    expect(find.byKey(const Key('office-b-title')), findsOneWidget);
    expect(find.byKey(const Key('office-status-panel')), findsNothing);
  });

  testWidgets('드롭다운에서 A 를 고르면 저장하고 상황판이 보인다', (tester) async {
    final host = FakeHost()
      ..automationSummary = summary
      ..officeLayout = 'b';
    await openHome(tester, host);
    await goOffice(tester);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('office-layout-select')));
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
    await goOffice(tester);
    await tester.pumpAndSettle();
    // 자동화 작업 화면과 그 안의 사무실 탭이 함께 본다(11/10)
    expect(ctrl.automation.watching, greaterThan(0));
    await tester.tap(find.text('홈').first);
    await tester.pumpAndSettle();
    expect(ctrl.automation.watching, 0);
  });

  testWidgets('화면의 글자에 영문 소문자 낱말이 없다', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    await openHome(tester, host);
    await goOffice(tester);
    await tester.pumpAndSettle();
    final texts = find.descendant(of: find.byType(OfficePage), matching: find.byType(Text));
    for (final t in tester.widgetList<Text>(texts)) {
      expect(RegExp(r'\b[a-z]+\b').hasMatch(t.data ?? ''), isFalse, reason: t.data);
    }
  });

  testWidgets('장면 제목과 안내 글이 방 위에 겹친다', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    await openHome(tester, host);
    await goOffice(tester);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('office-scene-kicker')), findsOneWidget);
    final kicker = tester.widget<Text>(find.byKey(const Key('office-scene-kicker')));
    expect(kicker.style!.letterSpacing, greaterThan(0));
    expect(find.text('팀이 움직이는 공간'), findsOneWidget);
    expect(find.text('관측 전용 · 이동은 연출'), findsOneWidget);
    expect(
        find.descendant(of: find.byKey(const Key('office-header')), matching: find.text('사무실')),
        findsNothing);
    final room = tester.getRect(find.byKey(const Key('office-room-paint')));
    final top = Rect.fromLTRB(room.left, room.top, room.center.dx, room.center.dy);
    final bottom = Rect.fromLTRB(room.left, room.center.dy, room.center.dx, room.bottom);
    for (final k in ['office-scene-kicker', 'office-scene-title']) {
      final r = tester.getRect(find.byKey(Key(k)));
      expect(top.contains(r.topLeft) && top.contains(r.bottomRight), isTrue, reason: k);
    }
    final cap = tester.getRect(find.byKey(const Key('office-scene-caption')));
    expect(bottom.contains(cap.topLeft) && bottom.contains(cap.bottomRight), isTrue);
  });

  testWidgets('화면의 글자에 영문 대문자 낱말이 없다', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    await openHome(tester, host);
    await goOffice(tester);
    await tester.pumpAndSettle();
    final texts = find.descendant(of: find.byType(OfficePage), matching: find.byType(Text));
    for (final t in tester.widgetList<Text>(texts)) {
      expect(RegExp(r'[A-Z]{2,}').hasMatch(t.data ?? ''), isFalse, reason: t.data);
    }
  });

  test('위쪽 여백이 바뀌면 다시 그린다', () {
    expect(OfficeRoomPainter(topInset: 72).shouldRepaint(OfficeRoomPainter()), isTrue);
  });
}
