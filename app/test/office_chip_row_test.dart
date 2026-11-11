import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/ui/office/office_actor_card.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/theme.dart';

Map<String, dynamic> _issue(int n) => {
  'number': n,
  'job': 'job-$n',
  'title': 't$n',
  'state': 'running',
  'current': {'step': 'work'},
};

/// summary: fail 이면 500, hold 가 있으면 그 Completer 가 풀릴 때까지 붙잡는다.
Future<OfficeController> _boot(
  WidgetTester tester, {
  int sessions = 0,
  bool fail = false,
  Completer<void>? hold,
}) async {
  tester.view.physicalSize = const Size(1600, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final client = HostClient(
    client: MockClient((req) async {
      final p = req.url.path;
      Object body = {'layout': 'b'};
      if (p == '/automation/summary') {
        if (hold != null) await hold.future;
        if (fail) return http.Response('x', 500);
        body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
      } else if (p == '/automation/runs/r1') {
        body = {
          'id': 'r1',
          'alive': true,
          'status': 'running',
          'issues': [for (var n = 1; n <= sessions; n++) _issue(n)],
        };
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
  final ctrl = OfficeController(AutomationController(client));
  await tester.pumpWidget(
    MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(body: OfficePage(ctrl: ctrl)),
    ),
  );
  await tester.pump(const Duration(milliseconds: 200));
  await tester.pump(const Duration(milliseconds: 200));
  return ctrl;
}

int _chips(WidgetTester t) => find
    .descendant(
      of: find.byKey(const Key('office-chip-row')),
      matching: find.byWidgetPredicate(
        // 11/11: 역할의 첫 사람은 상주 직원 키(staff:역할)로 칩이 생긴다
        (w) => w.key is ValueKey<String> &&
            ((w.key as ValueKey<String>).value.startsWith('office-chip-job-') || (w.key as ValueKey<String>).value.startsWith('office-chip-staff:')),
      ),
    )
    .evaluate()
    .length;

void main() {
  testWidgets('탭마다 칩 수가 다르다: 앉은 8 · 선 1', (tester) async {
    final ctrl = await _boot(tester, sessions: 9);
    expect(ctrl.seats.byDesk.length, 8);
    expect(ctrl.seats.standing.length, 1);

    await tester.tap(find.byKey(const Key('office-b-tab-seated')));
    await tester.pump();
    expect(_chips(tester), 8);

    await tester.tap(find.byKey(const Key('office-b-tab-all')));
    await tester.pump();
    expect(_chips(tester), 9);

    await tester.tap(find.byKey(const Key('office-b-tab-linked')));
    await tester.pump();
    expect(_chips(tester), 9);
    expect(ctrl.chipSeats.every((s) => s.job != null), isTrue);

    await tester.pumpWidget(const SizedBox());
    ctrl.close();
  });

  testWidgets('칩을 누르면 그 세션이 선택되고 카드가 열린다', (tester) async {
    final ctrl = await _boot(tester, sessions: 2);
    final key = ctrl.seats.byDesk.values.last.sessionKey;
    await tester.tap(find.byKey(Key('office-chip-$key')));
    await tester.pump();
    expect(ctrl.selectedKey, key);
    expect(find.byType(OfficeActorCard), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    ctrl.close();
  });

  testWidgets('세션 없음 · 끊김: 한 화면에 연결됨이 없다', (tester) async {
    final ctrl = await _boot(tester, fail: true);
    expect(ctrl.hostConnected, OfficeHostState.disconnected);
    expect(find.text('표시할 세션이 없습니다.'), findsOneWidget);
    expect(find.byKey(const Key('office-chip-host-note')), findsOneWidget);
    // 머리줄의 «호스트 연결 끊김» 알약은 11/10 에 뺐다(자동화 작업 화면의 빨간 띠가 대신한다)
    expect(find.textContaining('연결됨'), findsNothing);
    await tester.pumpWidget(const SizedBox());
    ctrl.close();
  });

  testWidgets('첫 읽기 전: 세 곳 모두 연결 확인 중', (tester) async {
    final hold = Completer<void>();
    final ctrl = await _boot(tester, hold: hold);
    ctrl.setLayout('b');
    await tester.pump();
    expect(ctrl.hostConnected, OfficeHostState.checking);
    expect(
      tester.widget<Text>(find.byKey(const Key('office-ops-host'))).data,
      startsWith('연결 확인 중'),
    );
    expect(find.text('표시할 세션이 없습니다.'), findsOneWidget);
    expect(find.byKey(const Key('office-chip-host-note')), findsNothing);
    expect(find.textContaining('연결됨'), findsNothing);
    expect(find.textContaining('끊김'), findsNothing);
    hold.complete();
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pumpWidget(const SizedBox());
    ctrl.close();
  });
}
