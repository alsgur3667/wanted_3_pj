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
  var directions = <Map<String, dynamic>>[];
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
      body = directions;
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
    expect(OfficeRole.qa.label, '품질 확인', reason: '품질 확인 역할 이름');
  });

  test('코드에 _roleName 이 없다', () {
    final hits = [
      for (final f in Directory('lib').listSync(recursive: true))
        if (f is File && f.path.endsWith('.dart') && f.readAsStringSync().contains('_roleName'))
          f.path
    ];
    expect(hits, isEmpty, reason: '영문 역할 이름이 없다');
  });

  testWidgets('QA 세션 하나를 카드 · 이름표 · 상황판이 같은 이름으로 부른다', (tester) async {
    layout = 'a';
    final ctrl = await boot(tester);
    const name = '품질 확인 #42';
    final p = tester.widget<CustomPaint>(paintKey).painter as OfficeRoomPainter;
    final d = p.occupants.keys.firstWhere((d) => p.tags[d]!.text.contains('#42'));
    expect(p.tags[d]!.text, contains(name), reason: '이름표에 같은 이름');

    final row = find.byKey(const Key('office-role-qa'));
    expect(find.descendant(of: row, matching: find.text(name)), findsOneWidget,
        reason: '상황판에 같은 이름');

    final c = p.scene.desks[d].seat;
    final f = p.fit(tester.getSize(paintKey));
    final pos = tester.getTopLeft(paintKey) +
        f.translate +
        (iso(c.dx, c.dy, 0.34) + const Offset(0, -18)) * f.scale;
    await tester.tapAt(pos);
    await tester.pump();
    final card = find.byKey(const Key('office-actor-card'));
    expect(find.descendant(of: card, matching: find.text(name)), findsOneWidget,
        reason: '카드에 같은 이름');
    ctrl.close();
  });

  Finder chiefValue() => find.descendant(
      of: find.byKey(const Key('office-role-chief')),
      matching: find.byKey(const Key('office-board-value-chief')));

  testWidgets('배치 B 칩 · 이름표 · 카드가 같은 «품질 확인 #42» 로 부른다', (tester) async {
    layout = 'b';
    directions = [];
    final ctrl = await boot(tester);
    const name = '품질 확인 #42';
    final chip = find.descendant(
        of: find.byKey(const Key('office-chip-row')), matching: find.textContaining(name));
    expect(chip, findsOneWidget, reason: '칩 줄에 역할 이름과 번호');
    expect(tester.widget<Text>(chip).data, contains('일하는 중'), reason: '칩에 상태도 보인다');
    final p = tester.widget<CustomPaint>(paintKey).painter as OfficeRoomPainter;
    expect(p.tags.values.any((t) => t.text.contains(name)), isTrue, reason: '이름표에도 같은 이름');
    await tester.ensureVisible(chip);
    await tester.pump();
    await tester.tap(chip);
    await tester.pump();
    final card = find.byKey(const Key('office-actor-card'));
    expect(find.descendant(of: card, matching: find.text(name)), findsOneWidget,
        reason: '카드에도 같은 이름');
    ctrl.close();
  });

  testWidgets('상황판의 긴 방향 제목은 한 줄로 줄이고 마우스를 올리면 전체가 보인다(11/11)', (tester) async {
    layout = 'a';
    const long = '사무실 화면을 이 앱의 새 도구 화면으로 옮기고, 앞선 시도의 평면 상자 칸 대신 참고 그림과 같은 입체 사무실로 다시 그린다';
    directions = [
      {'id': 'd1', 'alive': 'alive', 'text': long}
    ];
    final ctrl = await boot(tester);
    final v = tester.widget<Text>(chiefValue());
    expect(v.maxLines, 1, reason: '요약 자리는 한 줄');
    expect(find.byWidgetPredicate((w) => w is Tooltip && (w.message ?? '').contains('참고 그림과 같은 입체 사무실')), findsOneWidget,
        reason: '잘린 글은 말풍선으로 볼 수 있다');
    ctrl.close();
    directions = [];
  });

  testWidgets('상황판 총괄 줄에 방향 제목이 보이고 «가» 한 글자가 없다', (tester) async {
    layout = 'a';
    directions = [
      {'id': 'd1', 'alive': 'alive', 'text': '사무실 화면 옮기기'}
    ];
    final ctrl = await boot(tester);
    final v = tester.widget<Text>(chiefValue());
    expect(v.data, contains('사무실 화면 옮기기'), reason: '총괄 줄 값이 방향 제목');
    expect(v.maxLines, 1, reason: '한 줄');
    expect(tester.widgetList<Text>(find.byType(Text)).any((w) => w.data == '가'), isFalse,
        reason: '한 글자 «가» Text 없음');
    ctrl.close();
    directions = [];
  });

  testWidgets('여러 줄 방향은 머리표를 떼고 제목 한 줄만 보인다', (tester) async {
    layout = 'a';
    directions = [
      {'id': 'd1', 'alive': 'alive', 'text': '가. 사무실 화면 옮기기\n- 세부'}
    ];
    final ctrl = await boot(tester);
    final v = tester.widget<Text>(chiefValue());
    expect(v.data, '사무실 화면 옮기기', reason: '머리표 «가.» 와 둘째 줄 없음');
    ctrl.close();
    directions = [];
  });

  testWidgets('방향이 없으면 총괄 줄은 쉬는 중', (tester) async {
    layout = 'a';
    directions = [];
    final ctrl = await boot(tester);
    expect(tester.widget<Text>(chiefValue()).data, idleText, reason: '방향 없음');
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
      expect(texts, isNotEmpty, reason: '글자가 있다');
      for (final t in texts) {
        // 배치 기호 «A:» «B:» 는 낱말이 아니라 배치 이름표다
        final s = t.replaceFirst(RegExp(r'^[AB]: '), '');
        expect(RegExp('[A-Za-z]').hasMatch(s), isFalse, reason: t);
      }
      ctrl.close();
    });
  }
}
