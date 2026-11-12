import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/main.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/name_tag_painter.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';

import 'chat_controller_test.dart' show FakeHost;
import 'office_page_test.dart' show goOffice;

Map<String, dynamic> _issue(int n, String state, String step,
        {String? ended, bool elsewhere = false}) =>
    {
      'number': n,
      'job': 'job-$n',
      'title': '제목 $n',
      'now': '일을 하는 중 $n',
      'state': state,
      'elsewhere': elsewhere,
      'ended_at': ended,
      'session_id': '세션-$n',
      'current': {'step': step, 'at': '2026-11-08T10:30:00'},
    };

/// 지금 실행: 일하는 중 2(11 · 12) · 막힘 1(13) · 확인 대기 1(14) · 끝남 1(15).
/// 끝난 이슈: 앞선 실행에서 막혔다가 끝난 것(3), 다른 곳 막힘(4), 앞선 실행에서 끝난 것(1 · 2).
FakeHost _host() {
  const old = '2026-11-07T09:00:00';
  const after = '2026-11-08T11:00:00';
  return FakeHost()
    ..automationSummary = {'running': 2, 'waiting': 1, 'latest': 'r1'}
    ..officeLayout = 'b'
    ..automationDirections = []
    ..automationRuns['r1'] = {
      'id': 'r1',
      'alive': true,
      'status': 'running',
      'started_at': '2026-11-08T10:00:00',
      'issues': [
        _issue(1, 'done', 'work', ended: old),
        _issue(2, 'done', 'work', ended: old),
        _issue(3, 'done', 'work', ended: old), // 앞선 실행에서 막혔다가 끝남
        _issue(4, 'blocked', 'work', elsewhere: true),
        _issue(11, 'running', 'design'),
        _issue(12, 'running', 'work'),
        _issue(13, 'blocked', 'work'),
        _issue(14, 'waiting', 'review', ended: after),
        _issue(15, 'done', 'work', ended: after),
      ],
    }
    ..automationJobs['job-13'] = {'job': 'job-13', 'attempts': 1, 'progress': [], 'calls': []};
}

const _current = [11, 12, 13, 14]; // 지금 실행의 세션(끝난 것은 자리에 앉지 않는다)

void main() {
  late FakeHost host;
  late ChatController ctrl;

  Future<void> openOffice(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    host = _host();
    ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
    await tester.pumpWidget(AgentDesktopApp(controller: ctrl));
    await tester.pumpAndSettle();
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    await ctrl.automation.refresh();
    await tester.pump();
    await goOffice(tester);
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 200));
    }
  }

  final paintKey = find.byKey(const Key('office-room-paint'));
  OfficeRoomPainter painter(WidgetTester t) =>
      t.widget<CustomPaint>(paintKey).painter as OfficeRoomPainter;

  Future<void> pickLayout(WidgetTester tester, String prefix) async {
    await tester.tap(find.byKey(const Key('office-layout-select')));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 600));
    await tester.tap(find.byWidgetPredicate((w) => w is Text && (w.data ?? '').startsWith(prefix)).last);
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 200));
    }
  }

  Offset bodyOf(WidgetTester t, int number) {
    final p = painter(t);
    final f = p.fit(t.getSize(paintKey));
    Offset c;
    final desk = p.occupants.keys.where((d) => p.tags[d]!.text.contains('#$number'));
    if (desk.isNotEmpty) {
      c = p.scene.desks[desk.first].seat;
    } else {
      final k = p.standOccupants.keys.firstWhere((k) => p.standTags[k]!.text.contains('#$number'));
      c = p.scene.standSpots[k];
    }
    final b = iso(c.dx, c.dy, 0.34) + const Offset(0, -18);
    return t.getTopLeft(paintKey) + f.translate + b * f.scale;
  }

  String blockedValue(WidgetTester tester) {
    final cells = find.descendant(of: find.byKey(const Key('office-stat-cards')), matching: find.byType(Text));
    final texts = tester.widgetList<Text>(cells).map((e) => e.data!).toList();
    return texts[texts.indexOf('막힘') + 1];
  }

  Iterable<String> allTexts(WidgetTester tester) => tester
      .widgetList<Text>(find.descendant(of: find.byType(OfficePage), matching: find.byType(Text)))
      .map((t) => t.data ?? t.textSpan?.toPlainText() ?? '');

  testWidgets('사무실을 열면 배치를 읽어 B 로 그리고, A 로 바꾸면 저장한다', (tester) async {
    await openOffice(tester);
    expect(host.calls, contains('GET /automation/office-layout'), reason: '열 때 호스트에서 배치를 읽는다');
    expect(find.byKey(const Key('office-b-title')), findsOneWidget, reason: '돌려준 배치 b 로 그린다');
    expect(find.byKey(const Key('office-stat-cards')), findsOneWidget, reason: 'B 에는 숫자 카드가 있다');
    expect(find.byKey(const Key('office-status-panel')), findsNothing, reason: 'B 에는 상황판이 없다');
    await pickLayout(tester, 'A:');
    expect(host.officeLayoutPuts, [
      {'layout': 'a'}
    ], reason: 'A 를 고르면 PUT 에 a 가 실린다');
    expect(host.calls, contains('PUT /automation/office-layout'), reason: 'PUT 요청이 갔다');
    expect(find.byKey(const Key('office-status-panel')), findsOneWidget, reason: 'A 에는 상황판이 있다');
  });

  testWidgets('숫자는 지금 실행 것만 센다(카드 · 상황판 · 진행)', (tester) async {
    await openOffice(tester);
    expect(blockedValue(tester), '1', reason: '카드의 막힘은 지금 실행의 막힘 1개(끝난 이슈 · 다른 곳 제외)');
    expect(find.text('1 / 5'), findsOneWidget, reason: '끝남 / 전체 는 지금 실행 5개 중 1개');
    await pickLayout(tester, 'A:');
    expect(find.byKey(const Key('office-blocked-13')), findsOneWidget, reason: '상황판에 지금 막힌 #13');
    expect(find.byKey(const Key('office-blocked-3')), findsNothing, reason: '끝난 이슈 #3 은 막힘이 아니다');
    expect(find.byKey(const Key('office-blocked-4')), findsNothing, reason: '다른 곳 이슈 #4 는 세지 않는다');
    expect(find.byWidgetPredicate((w) => w is InkWell && (w.key as ValueKey?)?.value.toString().startsWith('office-blocked-') == true),
        findsNWidgets(1), reason: '상황판 막힘은 카드와 같은 1개');
    expect(find.text('1/5'), findsOneWidget, reason: '상황판 진행도 지금 실행 것만 센다');
  });

  testWidgets('캐릭터 수와 이름이 칩 · 이름표 · 상황판에서 같다', (tester) async {
    await openOffice(tester);
    final p = painter(tester);
    expect(p.occupants.length + p.standOccupants.length, _current.length,
        reason: '캐릭터 수는 지금 실행 세션 수(4)');
    final roles = {11: OfficeRole.designer, 12: OfficeRole.worker, 13: OfficeRole.worker, 14: OfficeRole.reviewer};
    final tagTexts = [...p.tags.values, ...p.standTags.values].map((t) => t.text).toList();
    // 11/11 상주 직원: 역할의 첫 이슈(번호가 가장 작은 것)는 그 역할 직원 칩(staff:역할), 나머지는 세션 칩
    const chipOf = {11: 'staff:designer', 12: 'staff:worker', 13: '세션-13', 14: 'staff:reviewer'};
    for (final n in _current) {
      final name = actorName(roles[n]!, n);
      expect(tagTexts.any((t) => t.contains(name)), isTrue, reason: '이름표에 $name');
      expect(find.byKey(Key('office-chip-${chipOf[n]}')), findsOneWidget, reason: '칩 $n');
      expect(
        find.descendant(of: find.byKey(Key('office-chip-${chipOf[n]}')), matching: find.textContaining(name)),
        findsOneWidget,
        reason: '칩에 같은 이름 $name',
      );
    }
    expect(find.byKey(const Key('office-chip-세션-15')), findsNothing, reason: '끝난 #15 는 칩이 없다');
    await pickLayout(tester, 'A:');
    final board = tester.widget<Text>(find.byKey(const Key('office-board-value-designer'))).data!;
    expect(board, contains('#11'), reason: '상황판 설계자 줄에 #11');
    expect(find.text(actorName(OfficeRole.designer, 11)), findsWidgets, reason: '상황판 역할 이름');
  });

  // onOpenIssue 는 그 이슈 번호(13)로 불린다: 누른 뒤 job-13 요청과 자동화 화면의 «#13 ...» 으로 확인한다
  testWidgets('캐릭터를 누르면 카드가 열리고 «작업 이력 · 상세» 로 onOpenIssue 가 그 이슈를 연다', (tester) async {
    await openOffice(tester);
    await tester.tapAt(bodyOf(tester, 13));
    await tester.pump();
    final card = find.byKey(const Key('office-actor-card'));
    expect(card, findsOneWidget, reason: '캐릭터를 누르면 카드가 열린다');
    expect(find.descendant(of: card, matching: find.text(actorName(OfficeRole.worker, 13))), findsOneWidget,
        reason: '카드 제목이 같은 이름');
    await tester.tap(find.byKey(const Key('office-actor-card-history')));
    for (var i = 0; i < 4; i++) {
      await tester.pump(const Duration(milliseconds: 200));
    }
    expect(host.calls, contains('GET /automation/jobs/job-13'), reason: '누른 이슈 번호 13 의 작업을 연다');
    expect(find.byType(OfficePage), findsNothing, reason: '자동화 화면으로 넘어갔다');
    expect(find.textContaining('#13 제목 13'), findsOneWidget, reason: '열린 이슈 번호와 제목');
  });

  testWidgets('화면의 글에 영어 머리말이 없다(A · B)', (tester) async {
    await openOffice(tester);
    String stripped(String s) => s
        .replaceAll(RegExp(r'job-\d+'), '')
        .replaceAll(RegExp(r'#\d+'), '')
        .replaceAll(RegExp(r'\b(codex|claude|gemini)\b', caseSensitive: false), '');
    void check(String layout) {
      for (final t in allTexts(tester)) {
        expect(RegExp(r'[A-Za-z]{2,}').hasMatch(stripped(t)), isFalse, reason: '$layout 배치에 영어 글: «$t»');
      }
    }

    check('B');
    await tester.tapAt(bodyOf(tester, 13));
    await tester.pump();
    check('B+카드');
    await pickLayout(tester, 'A:');
    check('A');
  });

  test('사용 문서와 고지', () {
    final f = File('../docs/office.md');
    expect(f.existsSync(), isTrue, reason: 'docs/office.md 가 있다');
    final body = f.readAsStringSync();
    expect(body, contains('cheoyu'), reason: '원본 저작권자 표시');
    expect(body, contains('MIT'), reason: '라이선스 표시');
    expect(File('assets/licenses/office_js_LICENSE.txt').existsSync(), isTrue, reason: '고지 전문 파일');
  });
}
