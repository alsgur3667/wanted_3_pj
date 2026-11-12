import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/theme.dart';

Map<String, dynamic> issue(int n, String state, String step) => {
      'number': n,
      'job': 'job-$n',
      'title': 't$n',
      'state': state,
      'current': {'step': step},
    };

void main() {
  List<Map<String, dynamic>> issues = [];
  bool alive = true;
  Future<http.Response> handle(http.Request r) async {
    final p = r.url.path;
    Object body;
    if (p == '/automation/summary') {
      body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
    } else if (p == '/automation/runs/r1') {
      body = {'id': 'r1', 'alive': alive, 'status': 'running', 'issues': issues};
    } else if (p == '/automation/directions') {
      body = [];
    } else if (p == '/automation/office-layout') {
      body = {'layout': 'a'};
    } else {
      return http.Response('{}', 404);
    }
    return http.Response.bytes(utf8.encode(jsonEncode(body)), 200);
  }

  OfficeRoomPainter painter(WidgetTester t) =>
      t.widget<CustomPaint>(find.byKey(const Key('office-room-paint'))).painter as OfficeRoomPainter;

  Future<OfficeController> boot(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final ctrl = OfficeController(AutomationController(HostClient(client: MockClient(handle))));
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.dark), home: Scaffold(body: OfficePage(ctrl: ctrl))));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));
    return ctrl;
  }

  setUp(() {
    alive = true;
    issues = [issue(1, 'running', 'work'), issue(2, 'running', 'work'), issue(3, 'blocked', 'review')];
  });

  testWidgets('worker 둘과 막힌 reviewer 가 앉는다', (tester) async {
    final ctrl = await boot(tester);
    final p = painter(tester);
    expect(p.drawnSessionKeys.length, 3);
    final roles = p.occupants.keys.map((d) => p.scene.desks[d].role).toList()
      ..sort((a, b) => a.index - b.index);
    expect(roles, [OfficeRole.worker, OfficeRole.worker, OfficeRole.reviewer]);
    final rd = p.occupants.keys.firstWhere((d) => p.scene.desks[d].role == OfficeRole.reviewer);
    expect(p.tags[rd]!.status, SeatStatus.blocked);
    expect(p.tags.length, 3);
    await tester.pumpWidget(const SizedBox());
    ctrl.close();
  });

  testWidgets('끝난 세션은 사라지고 남은 둘은 같은 책상', (tester) async {
    final ctrl = await boot(tester);
    final before = Map<String, int>.from(ctrl.seats.keyToDesk);
    expect(before.length, 3);
    issues = [issue(1, 'done', 'work'), issues[1], issues[2]];
    await ctrl.auto.refresh();
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));
    expect(painter(tester).drawnSessionKeys.length, 2);
    expect(ctrl.seats.keyToDesk.length, 2);
    for (final e in ctrl.seats.keyToDesk.entries) {
      expect(before[e.key], e.value);
    }
    await tester.pumpWidget(const SizedBox());
    ctrl.close();
  });

  testWidgets('작업자 책상보다 많은 작업자는 빈 책상에 앉는다', (tester) async {
    issues = [for (var n = 1; n <= 4; n++) issue(n, 'running', 'work')];
    final ctrl = await boot(tester);
    final p = painter(tester);
    // 11/11 상주 직원: 번호가 가장 작은 #1 은 작업자 직원(staff:worker), 나머지는 지원 인원
    expect(p.drawnSessionKeys.toSet().where((k) => k == 'staff:worker' || k.startsWith('job-')).toSet(),
        {'staff:worker', for (var n = 2; n <= 4; n++) 'job-$n:work'});
    expect(p.standTags, isEmpty);
    expect(p.occupants.length, 4);
    await tester.pumpWidget(const SizedBox());
    ctrl.close();
  });

  testWidgets('쉬는 직원을 누르면 그 직원 카드가 열린다(마지막 이슈를 다른 직원이 하고 있어도)', (tester) async {
    final h = tester.ensureSemantics();
    // #5 는 리뷰를 거쳐 다시 작업 단계다 → 작업자 직원이 맡고, 리뷰 직원은 쉬며 마지막 이슈가 #5
    issues = [{...issue(5, 'running', 'work'), 'done_steps': ['design', 'acceptance', 'work', 'review']}];
    final ctrl = await boot(tester);
    final reviewer = find.bySemanticsLabel(RegExp(r'^리뷰, 마지막 이슈 #5, 쉬는 중$'));
    expect(reviewer, findsOneWidget);
    await tester.tap(reviewer);
    await tester.pump();
    expect(find.text('쉬는 중 · 리뷰'), findsOneWidget, reason: '누른 리뷰 직원의 카드');
    await tester.pumpWidget(const SizedBox());
    ctrl.close();
    h.dispose();
  });

  testWidgets('나중에 온 번호 작은 이슈가 직원의 이슈를 빼앗지 않는다(최종 검토 I2)', (tester) async {
    issues = [issue(69, 'running', 'work')];
    final ctrl = await boot(tester);
    expect(ctrl.lastSnapshot.seats[OfficeRole.worker]!.first.number, 69);
    issues = [issue(68, 'running', 'work'), issue(69, 'running', 'work')];
    await ctrl.auto.refresh();
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));
    final w = ctrl.lastSnapshot.seats[OfficeRole.worker]!;
    expect(w.first.sessionKey, staffKey(OfficeRole.worker));
    expect(w.first.number, 69, reason: '작업자 직원은 하던 #69 를 계속하고 #68 은 지원 인원이 맡는다');
    expect(ctrl.snapshot.seats[OfficeRole.worker]!.first.number, 69, reason: '다른 화면이 읽는 명단도 같다');
    await tester.pumpWidget(const SizedBox());
    ctrl.close();
  });

  testWidgets('자료가 없으면 캐릭터가 없다', (tester) async {
    issues = [];
    final ctrl = await boot(tester);
    expect(painter(tester).drawnSessionKeys, isEmpty);
    await tester.pumpWidget(const SizedBox());
    ctrl.close();
  });
}
