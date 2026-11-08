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

void main() {
  testWidgets('배치 B 위쪽: 제목 · 탭 · 숫자 카드', (tester) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = HostClient(client: MockClient((req) async {
      final p = req.url.path;
      Object body = {'layout': 'b'};
      if (p == '/automation/summary') {
        body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
      } else if (p == '/automation/runs/r1') {
        Map<String, dynamic> it(int n, String st, String step, String title) =>
            {'number': n, 'job': 'job-$n', 'title': title, 'state': st, 'current': {'step': step}};
        body = {
          'id': 'r1',
          'alive': true,
          'status': 'running',
          'issues': [
            it(1, 'done', 'work', '로그인 화면 고치기'),
            it(2, 'running', 'work', '목록 정렬 추가'),
            it(3, 'running', 'design', '설정 화면 설계'),
            it(4, 'blocked', 'review', '저장 오류 원인 찾기'),
            it(5, 'waiting', 'work', '알림 문구 정리'),
          ],
        };
      } else if (p == '/automation/directions') {
        body = [];
      }
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200,
          headers: {'content-type': 'application/json'});
    }));
    final ctrl = OfficeController(AutomationController(client));
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(body: OfficePage(ctrl: ctrl)),
    ));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));

    double top(String k) => tester.getTopLeft(find.byKey(Key(k))).dy;
    final order = [
      'office-header',
      'office-select-bar',
      'office-b-title',
      'office-stat-cards',
      'office-room-paint',
    ].map(top).toList();
    for (var i = 1; i < order.length; i++) {
      expect(order[i], greaterThan(order[i - 1]));
    }

    final cards = find.byKey(const Key('office-stat-cards'));
    for (final l in ['진행 중', '막힘', '확인 대기', '끝남 / 전체']) {
      expect(find.descendant(of: cards, matching: find.text(l)), findsOneWidget);
    }
    expect(find.descendant(of: cards, matching: find.text('2')), findsOneWidget);
    expect(find.descendant(of: cards, matching: find.text('1')), findsNWidgets(2));
    expect(find.descendant(of: cards, matching: find.text('1 / 5')), findsOneWidget);

    for (final k in ['all', 'seated', 'linked']) {
      expect(find.byKey(Key('office-b-tab-$k')), findsOneWidget);
    }
    await tester.tap(find.text('실행 세션'));
    await tester.pump();
    expect(ctrl.chipFilter, OfficeChipFilter.seated);

    final texts = find.descendant(
      of: find.byKey(const Key('office-b-body')),
      matching: find.byType(Text),
    );
    for (final w in tester.widgetList<Text>(texts)) {
      final s = w.data ?? w.textSpan?.toPlainText() ?? '';
      expect(RegExp(r'[A-Za-z]+').hasMatch(s), isFalse, reason: s);
    }
  });
}
