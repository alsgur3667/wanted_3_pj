import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/ui/home_page.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/office_clock.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/office/office_stage.dart';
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
  firstOpenTests();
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

/// 최종 검토 2: 처음 열 때(시계가 도는 중) 일하는 사람은 걷지 않고 자리에 놓인다(설계 2단계 2)
void firstOpenTests() {
  testWidgets('누르기 영역은 사람 키로 이름 붙고, 아무도 움직이지 않으면 다시 만들지 않는다(최종 검토 4)', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final ctrl = OfficeController(AutomationController(_twoWorkers()));
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.dark), home: Scaffold(body: OfficePage(ctrl: ctrl, active: true))));
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
    final painter = tester.widget<CustomPaint>(find.byKey(const Key('office-room-paint'))).painter! as OfficeRoomPainter;
    for (final a in painter.stage!.actors) {
      expect(find.byKey(ValueKey('office-target-${a.key}')), findsOneWidget);
    }
    final before = debugActorTargetBuilds;
    for (var i = 0; i < 30; i++) {
      await tester.pump(const Duration(milliseconds: 16));
    }
    expect(debugActorTargetBuilds - before, 0, reason: '타자만 치는 동안은 영역이 그대로다');
  });

  testWidgets('처음 열면 일하는 사람은 문에서 걷지 않고 바로 자리에 있다', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = HostClient(client: MockClient((req) async {
      final p = req.url.path;
      Object body = {'layout': 'a'};
      if (p == '/automation/summary') {
        body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
      } else if (p == '/automation/runs/r1') {
        body = {
          'id': 'r1',
          'alive': true,
          'status': 'running',
          'issues': [
            {'number': 2, 'job': 'job-2', 'title': '가', 'state': 'running', 'current': {'step': 'work'}},
            {'number': 3, 'job': 'job-3', 'title': '나', 'state': 'running', 'current': {'step': 'design'}},
          ],
        };
      } else if (p == '/automation/directions') {
        body = [];
      }
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200, headers: {'content-type': 'application/json'});
    }));
    final ctrl = OfficeController(AutomationController(client));
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.dark), home: Scaffold(body: OfficePage(ctrl: ctrl, active: true))));
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
    final painter = tester.widget<CustomPaint>(find.byKey(const Key('office-room-paint'))).painter! as OfficeRoomPainter;
    final working = painter.stage!.actors.where((a) => a.desk != null).toList();
    expect(working.map((a) => a.key).toSet(), {'staff:worker', 'staff:designer'}, reason: '일하는 직원(11/11 상주 직원)');
    for (final a in working) {
      expect(a.at, painter.scene.desks[a.desk!].seat, reason: '${a.key} 은 걷지 않고 자리에 있다');
      expect(a.pose, ActorPose.sit);
    }
  });

  testWidgets('사무실을 열 때마다 쉬는 직원의 첫 자리가 달라진다(11/11)', (tester) async {
    final first = await _openIdle(tester);
    final second = await _openIdle(tester);
    expect(first, hasLength(7));
    expect(second, isNot(equals(first)), reason: '같은 자리에서만 시작하지 않는다');
  });

  testWidgets('처음 열면 직원은 걷지 않는다(실행 없음, 11/11 상주 직원)', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = HostClient(client: MockClient((req) async {
      final p = req.url.path;
      Object body = {'layout': 'a'};
      if (p == '/automation/summary') {
        body = {'running': 0, 'waiting': 0, 'latest': null};
      } else if (p == '/automation/directions') {
        body = [];
      }
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200, headers: {'content-type': 'application/json'});
    }));
    final ctrl = OfficeController(AutomationController(client));
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.dark), home: Scaffold(body: OfficePage(ctrl: ctrl, active: true))));
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
    final painter = tester.widget<CustomPaint>(find.byKey(const Key('office-room-paint'))).painter! as OfficeRoomPainter;
    final actors = painter.stage!.actors;
    expect(actors.map((a) => a.key).toSet(), {for (final r in OfficeRole.values) staffKey(r)});
    for (final a in actors) {
      expect(a.pose, isNot(ActorPose.walk), reason: '${a.key} 은 문에서 걸어 들어오지 않는다');
      expect((a.at - painter.scene.door).distance, greaterThan(1.5), reason: '${a.key} 이 문 앞에 몰려 있지 않다');
    }
    await tester.pumpWidget(const SizedBox());
  });
}


Future<List<Offset>> _openIdle(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final client = HostClient(client: MockClient((req) async {
    final p = req.url.path;
    Object body = {'layout': 'a'};
    if (p == '/automation/summary') {
      body = {'running': 0, 'waiting': 0, 'latest': null};
    } else if (p == '/automation/directions') {
      body = [];
    }
    return http.Response.bytes(utf8.encode(jsonEncode(body)), 200, headers: {'content-type': 'application/json'});
  }));
  final ctrl = OfficeController(AutomationController(client));
  await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.dark), home: Scaffold(body: OfficePage(key: UniqueKey(), ctrl: ctrl))));
  await tester.pump(const Duration(milliseconds: 200));
  await tester.pump(const Duration(milliseconds: 200));
  final painter = tester.widget<CustomPaint>(find.byKey(const Key('office-room-paint'))).painter! as OfficeRoomPainter;
  final at = [for (final a in painter.stage!.actors) a.at];
  await tester.pumpWidget(const SizedBox());
  ctrl.close();
  return at;
}

HostClient _twoWorkers() => HostClient(client: MockClient((req) async {
      final p = req.url.path;
      Object body = {'layout': 'a'};
      if (p == '/automation/summary') {
        body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
      } else if (p == '/automation/runs/r1') {
        body = {
          'id': 'r1',
          'alive': true,
          'status': 'running',
          'issues': [
            {'number': 2, 'job': 'job-2', 'title': '가', 'state': 'running', 'current': {'step': 'work'}},
            {'number': 3, 'job': 'job-3', 'title': '나', 'state': 'running', 'current': {'step': 'design'}},
          ],
        };
      } else if (p == '/automation/directions') {
        body = [];
      }
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200, headers: {'content-type': 'application/json'});
    }));
