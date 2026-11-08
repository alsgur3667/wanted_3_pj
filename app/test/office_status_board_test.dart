import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/theme.dart';

Map<String, dynamic> issue(int n, String state, {String? session}) => {
      'number': n,
      'job': 'job-$n',
      'title': '제목 $n',
      'now': '시험을 고치는 중 $n',
      'state': state,
      'current': {'step': 'work'},
      if (session != null) 'session_id': session,
    };

void main() {
  late List<Map<String, dynamic>> issues;
  Future<http.Response> handle(http.Request r) async {
    final p = r.url.path;
    Object body;
    if (p == '/automation/summary') {
      body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
    } else if (p == '/automation/runs/r1') {
      body = {'id': 'r1', 'alive': true, 'status': 'running', 'issues': issues};
    } else if (p == '/automation/directions') {
      body = [];
    } else {
      body = {'layout': 'a'};
    }
    return http.Response.bytes(utf8.encode(jsonEncode(body)), 200);
  }

  Future<OfficeController> boot(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final ctrl = OfficeController(AutomationController(HostClient(client: MockClient(handle))));
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(body: OfficePage(ctrl: ctrl)),
    ));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));
    return ctrl;
  }

  setUp(() {
    issues = [
      issue(5, 'blocked', session: 'sess-5'),
      issue(6, 'running'),
      issue(7, 'running'),
      issue(8, 'done'),
      issue(9, 'waiting'),
    ];
  });

  final panel = find.byKey(const Key('office-status-panel'));

  testWidgets('막힌 이슈 줄 · 진행 막대 · 역할 줄이 채워진다', (tester) async {
    await boot(tester);
    expect(find.descendant(of: panel, matching: find.text('#5 제목 5')), findsOneWidget);
    expect(find.text('1/5'), findsOneWidget);
    final bar = find.byKey(const Key('office-progress-bar'));
    final fill = tester.widget<FractionallySizedBox>(
        find.descendant(of: bar, matching: find.byType(FractionallySizedBox)));
    expect(fill.widthFactor, closeTo(0.2, 0.001));
    expect(find.text('진행 중 2 · 확인 대기 1'), findsOneWidget);
    expect(find.byWidgetPredicate((w) => w.key.toString().contains('office-role-')), findsNWidgets(7));
    expect(find.descendant(of: panel, matching: find.byType(Text)).evaluate().length,
        greaterThanOrEqualTo(4));
  });

  testWidgets('막힌 이슈 줄을 누르면 그 작업이 선택되고 카드가 열린다', (tester) async {
    final ctrl = await boot(tester);
    await tester.tap(find.byKey(const Key('office-blocked-5')));
    await tester.pump();
    expect(ctrl.selectedJob, 'job-5');
    final card = find.byKey(const Key('office-actor-card'));
    expect(card, findsOneWidget);
    expect(tester.getRect(card).overlaps(tester.getRect(panel)), isFalse);
  });

  testWidgets('막힌 이슈가 없으면 안내 글', (tester) async {
    issues = [issue(6, 'running')];
    await boot(tester);
    expect(find.text('막힌 이슈가 없습니다'), findsOneWidget);
  });

  testWidgets('글자에 영문 낱말이 없다', (tester) async {
    await boot(tester);
    final texts = tester.widgetList<Text>(find.descendant(of: panel, matching: find.byType(Text)));
    for (final t in texts) {
      expect(RegExp(r'[A-Za-z]{2,}').hasMatch(t.data ?? ''), isFalse, reason: t.data);
    }
  });
}
