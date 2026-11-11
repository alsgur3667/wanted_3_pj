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

Future<OfficeController> _pump(WidgetTester tester, Size size, String layout) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final client = HostClient(client: MockClient((req) async {
    final p = req.url.path;
    Object body = {'layout': layout};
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
      body = [
        {'id': 'd1', 'alive': 'alive', 'text': '사무실 화면 옮기기'}
      ];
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
  return ctrl;
}

final _actorLabel = RegExp(r'^.+, (마지막 )?이슈 (#\d+|없음), .+$'); // 쉬는 직원은 «마지막 이슈»(11/11)

void main() {
  testWidgets('800x900 A: 넘침 없고 상황판이 장면 아래', (tester) async {
    await _pump(tester, const Size(800, 900), 'a');
    expect(tester.takeException(), isNull, reason: '좁은 A 배치에 넘침 오류가 없어야 한다');
    final room = tester.getRect(find.byKey(const Key('office-room-paint')));
    final panel = tester.getRect(find.byKey(const Key('office-status-panel')));
    expect(panel.top, greaterThan(room.bottom), reason: '상황판이 장면 아래로 내려가야 한다');
  });

  testWidgets('800x900 B: 넘침 없음', (tester) async {
    await _pump(tester, const Size(800, 900), 'b');
    expect(tester.takeException(), isNull, reason: '좁은 B 배치에 넘침 오류가 없어야 한다');
  });

  testWidgets('1400x900 A: 상황판이 장면 오른쪽', (tester) async {
    await _pump(tester, const Size(1400, 900), 'a');
    final room = tester.getRect(find.byKey(const Key('office-room-paint')));
    final panel = tester.getRect(find.byKey(const Key('office-status-panel')));
    expect(panel.left, greaterThanOrEqualTo(room.right), reason: '넓으면 오른쪽');
    expect(panel.top < room.bottom && panel.bottom > room.top, isTrue,
        reason: '세로 범위가 겹쳐야 한다');
  });

  testWidgets('캐릭터 Semantics 라벨', (tester) async {
    final h = tester.ensureSemantics();
    await _pump(tester, const Size(1400, 900), 'a');
    final finder = find.bySemanticsLabel(_actorLabel);
    expect(finder.evaluate().length, 8, reason: '캐릭터 수만큼 라벨(일하는 5 + 일이 없는 직원 3 — 인수 시험 · 품질 확인 · 판정자, 11/11 상주 직원)');
    final labels = <String>{};
    final rects = <Rect>[];
    for (final e in finder.evaluate()) {
      final n = tester.getSemantics(find.byElementPredicate((x) => x == e));
      labels.add(n.label);
      rects.add(tester.getRect(find.byElementPredicate((x) => x == e)));
    }
    expect(labels.length, 8, reason: '라벨이 서로 달라야 한다');
    for (var i = 0; i < rects.length; i++) {
      for (var j = i + 1; j < rects.length; j++) {
        final o = rects[i].intersect(rects[j]);
        expect(o.width <= 0 || o.height <= 0, isTrue, reason: '영역이 겹치면 안 된다');
      }
    }
    h.dispose();
  });

  testWidgets('캐릭터 Semantics 를 누르면 카드가 열린다', (tester) async {
    final h = tester.ensureSemantics();
    await _pump(tester, const Size(1400, 900), 'a');
    final first = find.bySemanticsLabel(_actorLabel).first;
    final label = tester.getSemantics(first).label;
    await tester.tap(first);
    await tester.pump();
    expect(find.byKey(const Key('office-actor-card')), findsOneWidget, reason: '카드가 하나 열린다');
    final name = label.split(', ').first;
    expect(find.bySemanticsLabel(RegExp('^선택한 작업자 카드, ${RegExp.escape(name)}')),
        findsOneWidget, reason: '카드 라벨에 같은 이름');
    h.dispose();
  });
}
