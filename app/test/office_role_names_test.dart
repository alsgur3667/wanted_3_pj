import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/theme.dart';

void main() {
  var layout = 'a';
  Future<http.Response> handle(http.Request r) async {
    final p = r.url.path;
    Object body;
    if (p == '/automation/summary') {
      body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
    } else if (p == '/automation/runs/r1') {
      body = {
        'id': 'r1',
        'alive': true,
        'status': 'running',
        'issues': [
          {
            'number': 42,
            'job': 'job-42',
            'title': '제목 42',
            'now': '확인하는 중',
            'state': 'running',
            'current': {'step': 'qa'},
          }
        ],
      };
    } else if (p == '/automation/directions') {
      body = [];
    } else {
      body = {'layout': layout};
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

  final paintKey = find.byKey(const Key('office-room-paint'));

  test('모든 역할 label 에 영문 알파벳이 없다', () {
    for (final r in OfficeRole.values) {
      expect(RegExp('[A-Za-z]').hasMatch(r.label), isFalse, reason: r.name);
    }
    expect(OfficeRole.qa.label, '품질 확인');
  });

  test('코드에 _roleName 이 없다', () {
    final hits = [
      for (final f in Directory('lib').listSync(recursive: true))
        if (f is File && f.path.endsWith('.dart') && f.readAsStringSync().contains('_roleName'))
          f.path
    ];
    expect(hits, isEmpty);
  });

  testWidgets('QA 세션 하나를 카드 · 이름표 · 상황판이 같은 이름으로 부른다', (tester) async {
    layout = 'a';
    final ctrl = await boot(tester);
    const name = '품질 확인 #42';
    final p = tester.widget<CustomPaint>(paintKey).painter as OfficeRoomPainter;
    final d = p.occupants.keys.firstWhere((d) => p.tags[d]!.text.contains('#42'));
    expect(p.tags[d]!.text, contains(name));

    final row = find.byKey(const Key('office-role-qa'));
    expect(find.descendant(of: row, matching: find.text(name)), findsOneWidget);

    final c = p.scene.desks[d].seat;
    final f = p.fit(tester.getSize(paintKey));
    final pos = tester.getTopLeft(paintKey) +
        f.translate +
        (iso(c.dx, c.dy, 0.34) + const Offset(0, -18)) * f.scale;
    await tester.tapAt(pos);
    await tester.pump();
    final card = find.byKey(const Key('office-actor-card'));
    expect(find.descendant(of: card, matching: find.text(name)), findsOneWidget);
    ctrl.close();
  });

  for (final l in ['a', 'b']) {
    testWidgets('사무실 화면 $l 의 글자에 영문 낱말이 없다', (tester) async {
      layout = l;
      final ctrl = await boot(tester);
      final texts = <String>[
        for (final w in tester.widgetList<Text>(find.byType(Text)))
          w.data ?? w.textSpan?.toPlainText() ?? '',
        for (final w in tester.widgetList<RichText>(find.byType(RichText))) w.text.toPlainText(),
      ];
      expect(texts, isNotEmpty);
      for (final t in texts) {
        // 배치 기호 «A:» «B:» 는 낱말이 아니라 배치 이름표다
        final s = t.replaceFirst(RegExp(r'^[AB]: '), '');
        expect(RegExp('[A-Za-z]').hasMatch(s), isFalse, reason: t);
      }
      ctrl.close();
    });
  }
}
