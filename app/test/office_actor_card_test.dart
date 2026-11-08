import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/office_actor_card.dart';
import 'package:agent_desktop/ui/office/name_tag_painter.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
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

  (int, String, String)? opened;

  Future<OfficeController> boot(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    opened = null;
    final ctrl = OfficeController(AutomationController(HostClient(client: MockClient(handle))));
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(
        body: OfficePage(ctrl: ctrl, onOpenIssue: (n, j, t) => opened = (n, j, t)),
      ),
    ));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));
    return ctrl;
  }

  setUp(() {
    // 작업자 책상은 둘뿐이라 셋째는 빈 책상을 빌려 앉는다
    issues = [
      issue(5, 'blocked', session: 'sess-5'),
      issue(6, 'running'),
      issue(7, 'running'),
    ];
  });

  final paintKey = find.byKey(const Key('office-room-paint'));

  OfficeRoomPainter painter(WidgetTester t) =>
      t.widget<CustomPaint>(paintKey).painter as OfficeRoomPainter;

  Offset toScreen(WidgetTester t, Offset scene) {
    final f = painter(t).fit(t.getSize(paintKey));
    return t.getTopLeft(paintKey) + f.translate + scene * f.scale;
  }

  Offset bodyOf(WidgetTester t, {required bool standing, required int number}) {
    final p = painter(t);
    final c = standing
        ? p.scene.standSpots[p.standOccupants.keys.first]
        : p.scene.desks[p.occupants.keys.firstWhere((d) => p.tags[d]!.text.contains('#$number'))].seat;
    final b = iso(c.dx, c.dy, 0.34);
    return toScreen(t, b + const Offset(0, -18));
  }

  testWidgets('앉은 캐릭터를 누르면 카드가 열리고 역할 · 번호 · 상태가 보인다', (tester) async {
    await boot(tester);
    expect(find.byKey(const Key('office-actor-card')), findsNothing);
    await tester.tapAt(bodyOf(tester, standing: false, number: 5));
    await tester.pump();
    final card = find.byKey(const Key('office-actor-card'));
    expect(card, findsOneWidget);
    expect(find.descendant(of: card, matching: find.text('작업자 #5')), findsOneWidget);
    expect(find.descendant(of: card, matching: find.text('현재 상태 막힘')), findsOneWidget);
    expect(find.descendant(of: card, matching: find.text('sess-5')), findsOneWidget);
  });

  testWidgets('이름표를 눌러도 같은 캐릭터가 선택된다', (tester) async {
    await boot(tester);
    final p = painter(tester);
    final d = p.occupants.keys.firstWhere((d) => p.tags[d]!.text.contains('#5'));
    final i = p.tags.keys.where((k) => k >= 0 && k < p.scene.desks.length).toList().indexOf(d);
    await tester.tapAt(toScreen(tester, p.nameTagLayout[i].tag.center));
    await tester.pump();
    expect(find.text('작업자 #5'), findsOneWidget);
  });

  testWidgets('선 캐릭터를 눌러도 카드가 열린다', (tester) async {
    issues = [for (var n = 1; n <= 10; n++) issue(n, 'running')];
    await boot(tester);
    final p = painter(tester);
    final k = p.standOccupants.keys.first;
    final number = int.parse(RegExp(r'#(\d+)').firstMatch(p.standTags[k]!.text)!.group(1)!);
    await tester.tapAt(bodyOf(tester, standing: true, number: number));
    await tester.pump();
    expect(find.byKey(const Key('office-actor-card')), findsOneWidget);
    expect(find.text('작업자 #$number'), findsOneWidget);
  });

  testWidgets('빌린 책상에 앉은 작업자의 카드 구분은 작업자', (tester) async {
    final ctrl = await boot(tester);
    final p = painter(tester);
    final d = p.occupants.keys.firstWhere((d) => p.scene.desks[d].role != OfficeRole.worker);
    expect(ctrl.seats.roleByDesk[d], OfficeRole.worker);
    final number =
        int.parse(RegExp(r'#(\d+)').firstMatch(p.tags[d]!.text)!.group(1)!);
    expect(p.tags[d]!.text, contains('작업자'));
    await tester.tapAt(bodyOf(tester, standing: false, number: number));
    await tester.pump();
    final card = find.byKey(const Key('office-actor-card'));
    expect(find.descendant(of: card, matching: find.text('작업자 #$number')), findsOneWidget);
    expect(find.descendant(of: card, matching: find.text('작업자')), findsWidgets);
    ctrl.close();
  });

  testWidgets('빈 바닥을 누르면 카드가 사라진다', (tester) async {
    await boot(tester);
    final card = find.byKey(const Key('office-actor-card'));
    await tester.tapAt(bodyOf(tester, standing: false, number: 5));
    await tester.pump();
    expect(card, findsOneWidget);
    await tester.tapAt(tester.getTopLeft(paintKey) + const Offset(20, 300));
    await tester.pump();
    expect(card, findsNothing);
    await tester.tapAt(bodyOf(tester, standing: false, number: 5));
    await tester.pump();
    expect(find.descendant(of: card, matching: find.byType(Icon)), findsNothing);
    expect(find.byKey(const Key('office-actor-card-close')), findsNothing);
  });

  testWidgets('머리글 모양이 같다', (tester) async {
    await boot(tester);
    await tester.tapAt(bodyOf(tester, standing: false, number: 5));
    await tester.pump();
    final a = tester.widget<Text>(find.byKey(const Key('office-scene-kicker')));
    final b = tester.widget<Text>(find.byKey(const Key('office-actor-card-kicker')));
    expect(a.data, '프로젝트 관측');
    expect(b.data, '선택한 작업자');
    expect(b.style!.fontSize, a.style!.fontSize);
    expect(b.style!.fontWeight, a.style!.fontWeight);
    expect(b.style!.letterSpacing, a.style!.letterSpacing);
  });

  testWidgets('안내 문구 아래에 단추', (tester) async {
    await boot(tester);
    await tester.tapAt(bodyOf(tester, standing: false, number: 5));
    await tester.pump();
    final note = find.byKey(const Key('office-actor-card-note'));
    final history = find.byKey(const Key('office-actor-card-history'));
    expect(note, findsOneWidget);
    expect(tester.getRect(note).bottom <= tester.getRect(history).top, isTrue);
    expect(
      tester.getTopLeft(find.byKey(const Key('office-actor-card-kicker'))).dy <
          tester.getTopLeft(find.text('작업자 #5')).dy,
      isTrue,
    );
    expect(tester.getTopLeft(find.text('작업자 #5')).dy < tester.getTopLeft(note).dy, isTrue);
    expect(
      (tester.getCenter(find.text('이슈')).dy - tester.getCenter(find.text('제목 5')).dy).abs(),
      lessThan(8),
    );
  });

  testWidgets('카드 제목과 이름표 이름 부분이 같다', (tester) async {
    for (final c in [
      (OfficeRole.chief, null),
      (OfficeRole.worker, 5),
      (OfficeRole.reviewer, 7),
    ]) {
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: OfficeActorCard(
            seat: Seat(title: '가', number: c.$2, status: SeatStatus.working),
            role: c.$1,
          ),
        ),
      ));
      final tag = nameTagText(SeatStatus.working, c.$1, c.$2);
      final name = tag.substring('${SeatStatus.working.label} · '.length);
      expect(name, actorName(c.$1, c.$2));
      expect(
        find.byWidgetPredicate((w) => w is Text && w.data == name && w.style?.fontSize == 20),
        findsOneWidget,
      );
    }
  });

  testWidgets('총괄 카드 이름', (tester) async {
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: OfficeActorCard(
          seat: Seat(title: '가', status: SeatStatus.working),
          role: OfficeRole.chief,
        ),
      ),
    ));
    // 이름(20pt)과 «구분» 값, 두 곳에 «총괄» 이 나온다
    expect(
      find.byWidgetPredicate((w) => w is Text && w.data == '총괄' && w.style?.fontSize == 20),
      findsOneWidget,
    );
    expect(find.text('총괄 방향'), findsNothing);
  });

  testWidgets('작업 이력 · 상세는 그 이슈 번호로 콜백을 부른다', (tester) async {
    await boot(tester);
    await tester.tapAt(bodyOf(tester, standing: false, number: 5));
    await tester.pump();
    await tester.tap(find.text('작업 이력 · 상세'));
    await tester.pump();
    expect(opened, (5, 'job-5', '제목 5'));
  });

  testWidgets('카드는 방 그림 안에 있고 상황판과 겹치지 않는다', (tester) async {
    await boot(tester);
    await tester.tapAt(bodyOf(tester, standing: false, number: 5));
    await tester.pump();
    final card = tester.getRect(find.byKey(const Key('office-actor-card')));
    final room = tester.getRect(paintKey);
    final panel = tester.getRect(find.byKey(const Key('office-status-panel')));
    expect(room.contains(card.topLeft) && room.contains(card.bottomRight), isTrue);
    expect(card.overlaps(panel), isFalse);
    expect(card.center.dy, closeTo(room.center.dy, 40));
  });

  testWidgets('카드 글자에 영어 낱말이 없고 없는 값은 미확인이다', (tester) async {
    await boot(tester);
    await tester.tapAt(bodyOf(tester, standing: false, number: 6));
    await tester.pump();
    final texts = tester.widgetList<Text>(find.descendant(
        of: find.byKey(const Key('office-actor-card')), matching: find.byType(Text)));
    for (final t in texts) {
      expect(RegExp(r'[A-Za-z]{3,}').hasMatch(t.data ?? ''), isFalse, reason: t.data);
    }
    expect(find.text('미확인'), findsWidgets);
  });

  test('hitActor: 몸 가운데는 맞고 바닥은 null', () {
    final p = OfficeRoomPainter(
      occupants: {0: 0},
      tags: const {0: OfficeNameTag('작업자 #1', SeatStatus.working)},
    );
    const size = Size(1200, 800);
    final f = p.fit(size);
    final s = p.scene.desks[0].seat;
    final b = iso(s.dx, s.dy, 0.34);
    final hit = p.hitActor(f.translate + (b + const Offset(0, -18)) * f.scale, size);
    expect(hit, (standing: false, index: 0));
    expect(p.hitActor(const Offset(5, 5), size), isNull);
  });
}
