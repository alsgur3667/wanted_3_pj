import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/ui/office/office_chevron.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/theme.dart';

HostClient _fake(List<String> paths, {bool fail = false}) => HostClient(
  client: MockClient((req) async {
    final p = req.url.path;
    paths.add(p);
    Object body = {'layout': 'b'};
    if (p == '/automation/summary') {
      if (fail) return http.Response('x', 500);
      body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
    } else if (p == '/automation/runs/r1') {
      Map<String, dynamic> it(int n, String st, String title) => {
        'number': n,
        'job': 'job-$n',
        'title': title,
        'state': st,
        'current': {'step': 'work'},
      };
      body = {
        'id': 'r1',
        'alive': true,
        'started_at': '2026-11-08T21:00:00',
        'issues': [it(1, 'done', '로그인 화면 고치기'), it(2, 'running', '목록 정렬 추가')],
      };
    } else if (p == '/automation/jobs/job-2') {
      body = {
        'attempts': 2,
        'model_sec': 30,
        'calls': [{}, {}, {}],
      };
    } else if (p == '/automation/runs/r1/report') {
      body = {'text': '오늘 보고 내용'};
    } else if (p == '/automation/directions') {
      body = [];
    }
    return http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      200,
      headers: {'content-type': 'application/json'},
    );
  }),
);

Future<(List<String>, List<(int, String, String)>)> _boot(
  WidgetTester tester, {
  bool fail = false,
}) async {
  tester.view.physicalSize = const Size(1600, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final paths = <String>[];
  final opened = <(int, String, String)>[];
  final ctrl = OfficeController(AutomationController(_fake(paths, fail: fail)));
  await tester.pumpWidget(
    MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(
        body: OfficePage(
          ctrl: ctrl,
          onOpenIssue: (n, j, t) => opened.add((n, j, t)),
        ),
      ),
    ),
  );
  await tester.pump(const Duration(milliseconds: 200));
  await tester.pump(const Duration(milliseconds: 200));
  return (paths, opened);
}

void main() {
  testWidgets('운영 패널 접기 단추가 공용 꺾쇠를 쓴다', (tester) async {
    await _boot(tester);
    expect(
      find.descendant(
        of: find.byKey(const Key('office-ops-fold')),
        matching: find.byType(OfficeChevron),
      ),
      findsOneWidget,
    );
  });

  testWidgets('위치 순서와 실행 → 작업 → 상세', (tester) async {
    final (_, opened) = await _boot(tester);
    double top(String k) => tester.getTopLeft(find.byKey(Key(k))).dy;
    expect(top('office-ops-panel'), greaterThan(top('office-room-paint')));
    expect(top('office-history-panel'), greaterThan(top('office-ops-panel')));
    expect(find.text('작업을 선택해 주세요.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('office-history-run-0')));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(find.byKey(const Key('office-history-issue-2')));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('시도 2회'), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('office-history-open')));
    await tester.tap(find.byKey(const Key('office-history-open')));
    expect(opened.single.$1, 2);
    expect(opened.single.$2, 'job-2');
    expect(find.byType(Icon), findsNothing);
    final texts = find.descendant(
      of: find.byKey(const Key('office-b-body')),
      matching: find.byType(Text),
    );
    for (final w in tester.widgetList<Text>(texts)) {
      final s = w.data ?? w.textSpan?.toPlainText() ?? '';
      expect(RegExp(r'[A-Za-z]+').hasMatch(s), isFalse, reason: s);
    }
  });

  testWidgets('일일 보고 대화상자', (tester) async {
    await _boot(tester);
    await tester.ensureVisible(find.text('일일 보고 목록'));
    await tester.tap(find.text('일일 보고 목록'));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 300));
    expect(
      find.descendant(
        of: find.byType(AlertDialog),
        matching: find.text('오늘 보고 내용'),
      ),
      findsOneWidget,
    );
  });

  testWidgets('읽기 오류면 연결 끊김', (tester) async {
    await _boot(tester, fail: true);
    final t = tester.widget<Text>(find.byKey(const Key('office-ops-host')));
    expect(t.data, contains('연결 끊김'));
  });

  testWidgets('전체 새로고침은 읽기를 다시 보낸다', (tester) async {
    final (paths, _) = await _boot(tester);
    final before = paths.where((p) => p == '/automation/summary').length;
    await tester.ensureVisible(find.byKey(const Key('office-history-refresh')));
    await tester.tap(find.byKey(const Key('office-history-refresh')));
    await tester.pump(const Duration(milliseconds: 200));
    expect(
      paths.where((p) => p == '/automation/summary').length,
      greaterThan(before),
    );
  });
}
