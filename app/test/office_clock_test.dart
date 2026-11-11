import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/ui/home_page.dart';
import 'package:agent_desktop/ui/office/office_clock.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost;
import 'office_page_test.dart' show goOffice, summary;

/// 사무실 시계(11/11 사무실 움직임 설계 2절 1단계 1)
Future<void> openMoving(WidgetTester tester, FakeHost host, {bool still = false}) async {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.dark),
    builder: (context, child) => MediaQuery(data: MediaQuery.of(context).copyWith(disableAnimations: still), child: child!),
    home: HomePage(controller: ctrl, openSettings: (_) async {}),
  ));
  await tester.pump();
  await tester.runAsync(() => ctrl.chooseAccount('hyunwoo'));
  await tester.pump();
  await tester.runAsync(ctrl.automation.refresh);
  await tester.pump();
  await goOffice(tester);
  await tester.pump();
}

double roomTime(WidgetTester tester) =>
    (tester.widget<CustomPaint>(find.byKey(const Key('office-room-paint'))).painter! as OfficeRoomPainter).now;

void main() {
  test('시계는 한 번에 0.05초까지만 간다', () {
    final c = OfficeClock();
    c.advance(1);
    expect(c.seconds, closeTo(0.05, 1e-9));
    c.advance(0.02);
    expect(c.seconds, closeTo(0.07, 1e-9));
  });

  testWidgets('사무실 탭이 보이면 시계가 돈다', (tester) async {
    await openMoving(tester, FakeHost()..automationSummary = summary);
    final t0 = roomTime(tester);
    for (var i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 30));
    }
    expect(roomTime(tester), greaterThan(t0));
  });

  testWidgets('다른 탭으로 가면 시계가 멈춘다', (tester) async {
    await openMoving(tester, FakeHost()..automationSummary = summary);
    final inOffice = tester.binding.transientCallbackCount;
    await tester.tap(find.byKey(const Key('tab-home')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.byKey(const Key('office-room-paint')), findsNothing);
    expect(tester.binding.transientCallbackCount, lessThan(inOffice), reason: '사무실 시계의 다시 그리기 예약이 빠진다');
  });

  testWidgets('움직임 줄이기면 시계가 돌지 않는다', (tester) async {
    await openMoving(tester, FakeHost()..automationSummary = summary, still: true);
    final t0 = roomTime(tester);
    await tester.pump(const Duration(milliseconds: 300));
    expect(roomTime(tester), t0);
  });

  testWidgets('연출 일시정지면 시계가 돌지 않는다', (tester) async {
    await openMoving(tester, FakeHost()
      ..automationSummary = summary
      ..officeMotion = 'off');
    final t0 = roomTime(tester);
    await tester.pump(const Duration(milliseconds: 300));
    expect(roomTime(tester), t0);
  });
}
