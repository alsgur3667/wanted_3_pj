import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/theme.dart';

void main() {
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
            'number': 5,
            'job': 'job-5',
            'title': '제목 5',
            'now': '시험을 고치는 중',
            'state': 'blocked',
            'current': {'step': 'work'},
            'session_id': 'sess-5',
          },
        ],
      };
    } else if (p == '/automation/directions') {
      body = [];
    } else {
      body = {'layout': 'a'};
    }
    return http.Response.bytes(utf8.encode(jsonEncode(body)), 200);
  }

  Future<void> boot(WidgetTester tester, Size size) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final ctrl = OfficeController(AutomationController(HostClient(client: MockClient(handle))));
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(body: OfficePage(ctrl: ctrl, onOpenIssue: (n, j, t) {})),
    ));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));
  }

  final paintKey = find.byKey(const Key('office-room-paint'));
  final cardKey = find.byKey(const Key('office-actor-card'));

  OfficeRoomPainter painter(WidgetTester t) =>
      t.widget<CustomPaint>(paintKey).painter as OfficeRoomPainter;

  Offset body5(WidgetTester t) {
    final p = painter(t);
    final d = p.occupants.keys.firstWhere((d) => p.tags[d]!.text.contains('#5'));
    final s = p.scene.desks[d].seat;
    final f = p.fit(t.getSize(paintKey));
    return t.getTopLeft(paintKey) +
        f.translate +
        (iso(s.dx, s.dy, 0.34) + const Offset(0, -18)) * f.scale;
  }

  for (final size in const [Size(1400, 900), Size(1100, 800)]) {
    testWidgets('카드 자리와 방 맞춤 ${size.width.toInt()}x${size.height.toInt()}', (tester) async {
      await boot(tester, size);
      final fit0 = painter(tester).fit(tester.getSize(paintKey));
      final room0 = tester.getRect(paintKey);
      expect(cardKey, findsNothing, reason: '처음에는 카드가 없다');

      await tester.tapAt(body5(tester));
      await tester.pump();
      expect(cardKey, findsOneWidget, reason: '캐릭터를 누르면 카드가 열린다');

      final card = tester.getRect(cardKey);
      final room = tester.getRect(paintKey);
      expect(card.right, closeTo(room.right - 24, 1), reason: '카드 오른쪽 끝은 장면 오른쪽 끝 − 24');
      expect(card.bottom, closeTo(room.bottom - 24, 1), reason: '카드 아래 끝은 장면 아래 끝 − 24');

      final fit1 = painter(tester).fit(tester.getSize(paintKey));
      expect(fit1.scale, fit0.scale, reason: '카드를 열어도 배율이 같다');
      expect(fit1.translate, fit0.translate, reason: '카드를 열어도 이동이 같다');
      expect(room, room0, reason: '카드를 열어도 방 사각형이 같다');
      expect(tester.takeException(), isNull, reason: '넘침 오류가 없다');
    });
  }

  testWidgets('낮은 장면에서는 카드 안을 스크롤하고 넘침 오류가 없다', (tester) async {
    await boot(tester, const Size(1100, 520));
    await tester.tapAt(body5(tester));
    await tester.pump();
    expect(cardKey, findsOneWidget, reason: '낮은 장면에서도 카드가 열린다');
    final card = tester.getRect(cardKey);
    final room = tester.getRect(paintKey);
    expect(card.top, greaterThanOrEqualTo(room.top + 24 - 1), reason: '카드 위 끝이 장면 위 끝 + 24 안쪽');
    expect(card.bottom, closeTo(room.bottom - 24, 1), reason: '카드 아래 끝은 장면 아래 끝 − 24');
    expect(tester.takeException(), isNull, reason: '넘침 오류가 없다');
  });
}
