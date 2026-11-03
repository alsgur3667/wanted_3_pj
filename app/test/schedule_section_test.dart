import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/ui/home_page.dart';
import 'package:agent_desktop/ui/schedule_section.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost;

const noRepo = '개발자가 GitHub 저장소를 연결하면 일정이 여기에 보입니다.';

List<Map<String, dynamic>> items(int count) => [
      {'number': 14, 'title': '쿠폰 적용 시 결제 금액 오류', 'assignee': 'hyunwoo', 'priority': 1},
      {'number': 17, 'title': '결제 실패 시 재시도 버튼', 'assignee': null, 'priority': 2},
      {'number': 19, 'title': '영수증 메일 문구 수정', 'assignee': 'jisoo', 'priority': null},
      {'number': 21, 'title': '환불 안내 문구', 'assignee': 'someone', 'priority': null},
    ].take(count).toList();

/// 개발자 계정이 받는 일정(호스트가 이미 개발자 말투로 만든 글)
Map<String, dynamic> devSchedule({int itemCount = 3}) => {
      'milestones': [
        {
          'number': 1, 'title': 'v1.2 결제 개선', 'description': '', 'due_on': '2026-11-10T12:00:00Z',
          'due_text': '11/10 마감 · D-7', 'badge': '마감 7일 남음', 'closed': 9, 'total': 12, 'percent': 75,
          'url': 'https://github.com/o/r/milestone/1', 'items': items(itemCount),
        },
      ],
      'plain_pending': false,
    };

/// 같은 일정을 비개발자 계정이 받을 때(버전 번호 · url 없음, 한 줄 상태 있음)
Map<String, dynamic> plainSchedule({bool pending = false}) => {
      'milestones': [
        {
          'number': 1, 'title': '결제 개선', 'description': '', 'due_on': '2026-11-10T12:00:00Z',
          'due_text': '11월 10일(월)까지', 'badge': '마감 7일 남음', 'closed': 9, 'total': 12, 'percent': 75,
          'status': '거의 다 됐어요',
          'items': [
            {'number': 14, 'title': '쿠폰 쓰면 결제 금액이 틀리게 나오는 문제', 'assignee': 'hyunwoo', 'priority': 1},
            {'number': 17, 'title': '결제가 실패했을 때 다시 시도하는 버튼', 'assignee': null, 'priority': 2},
            {'number': 19, 'title': '영수증 메일 문구 고치기', 'assignee': 'jisoo', 'priority': null},
          ],
        },
      ],
      'plain_pending': pending,
    };

Future<ChatController> pump(WidgetTester tester, FakeHost host, String account, {VoidCallback? onSettings}) async {
  tester.view.physicalSize = const Size(1400, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: HomePage(controller: ctrl, openSettings: (_) async => onSettings?.call()),
  ));
  await tester.pumpAndSettle();
  await ctrl.chooseAccount(account);
  await tester.pumpAndSettle();
  return ctrl;
}

Finder inSection(Finder matching) => find.descendant(of: find.byType(ScheduleSection), matching: matching);

int scheduleReads(FakeHost host) => host.calls.where((c) => c == 'GET /projects/p1/schedule').length;

void main() {
  testWidgets('개발자 화면은 마일스톤 이름과 이슈 번호를 보여 준다', (tester) async {
    final host = FakeHost()..schedule = devSchedule();
    await pump(tester, host, 'hyunwoo');
    expect(find.text('프로젝트 일정'), findsOneWidget);
    expect(find.text('v1.2 결제 개선'), findsOneWidget);
    expect(find.text('11/10 마감 · D-7'), findsOneWidget);
    expect(find.textContaining('#14'), findsOneWidget);
    expect(find.text('#14 쿠폰 적용 시 결제 금액 오류 · 현우'), findsOneWidget); // 로그인을 계정 이름으로
    expect(find.text('#17 결제 실패 시 재시도 버튼 · 담당 없음'), findsOneWidget);
    expect(find.text('GitHub에서 열기'), findsOneWidget);
  });

  testWidgets('비개발자 화면에는 번호와 버전이 없다', (tester) async {
    final host = FakeHost()..schedule = plainSchedule();
    await pump(tester, host, 'jisoo');
    expect(find.text('결제 개선'), findsOneWidget);
    expect(inSection(find.textContaining('#')), findsNothing);
    expect(inSection(find.textContaining('v1.2')), findsNothing);
    expect(find.text('거의 다 됐어요'), findsOneWidget);
    expect(find.text('마감 7일 남음'), findsOneWidget);
    expect(find.text('11월 10일(월)까지'), findsOneWidget);
    expect(find.text('쿠폰 쓰면 결제 금액이 틀리게 나오는 문제 (현우님이 맡음)'), findsOneWidget);
    expect(find.text('결제가 실패했을 때 다시 시도하는 버튼 (아직 맡은 사람 없음)'), findsOneWidget);
    expect(find.text('GitHub에서 열기'), findsNothing);
  });

  testWidgets('두 화면의 숫자가 같다', (tester) async {
    final host = FakeHost()
      ..schedules['hyunwoo'] = devSchedule()
      ..schedules['jisoo'] = plainSchedule();
    final ctrl = await pump(tester, host, 'hyunwoo');
    expect(find.text('닫힘 9 · 열림 3 (75%)'), findsOneWidget);
    await ctrl.chooseAccount('jisoo');
    await tester.pumpAndSettle();
    expect(find.text('할 일 12개 중 9개 끝남 · 3개 남음'), findsOneWidget);
  });

  testWidgets('할 일이 4개 이상이면 3개만 보이고 더 보기', (tester) async {
    final host = FakeHost()..schedule = devSchedule(itemCount: 4);
    await pump(tester, host, 'hyunwoo');
    expect(find.textContaining('#19'), findsOneWidget);
    expect(find.textContaining('#21'), findsNothing);
    await tester.tap(find.text('1개 더 보기'));
    await tester.pumpAndSettle();
    expect(find.text('#21 환불 안내 문구 · someone'), findsOneWidget); // 못 바꾸는 로그인은 그대로
    expect(find.text('1개 더 보기'), findsNothing);
  });

  testWidgets('저장소가 없으면 안내 문구만 보인다', (tester) async {
    final host = FakeHost()..schedule = {'milestones': [], 'plain_pending': false, 'message': noRepo};
    await pump(tester, host, 'hyunwoo');
    expect(find.text(noRepo), findsOneWidget);
    expect(find.text('아직 일정이 없어요'), findsNothing);
    expect(find.text('설정 열기'), findsNothing);
  });

  testWidgets('열린 일정이 없으면 아직 일정이 없다고 보인다', (tester) async {
    await pump(tester, FakeHost(), 'hyunwoo');
    expect(find.text('아직 일정이 없어요'), findsOneWidget);
  });

  testWidgets('토큰 오류면 그 문구와 설정 열기 버튼이 보이고, 누르면 설정이 열린다', (tester) async {
    var opened = 0;
    final host = FakeHost()
      ..schedule = {'milestones': [], 'plain_pending': false, 'message': 'GitHub 토큰이 맞지 않다', 'error': true};
    await pump(tester, host, 'hyunwoo', onSettings: () => opened++);
    expect(find.text('GitHub 토큰이 맞지 않다'), findsOneWidget);
    await tester.tap(find.text('설정 열기'));
    await tester.pumpAndSettle();
    expect(opened, 1);
  });

  testWidgets('쉬운 제목을 만드는 중이면 5초 뒤 한 번만 다시 읽는다', (tester) async {
    final host = FakeHost()..schedule = plainSchedule(pending: true);
    await pump(tester, host, 'jisoo');
    expect(scheduleReads(host), 1);
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(scheduleReads(host), 2);
    await tester.pump(const Duration(seconds: 20));
    await tester.pumpAndSettle();
    expect(scheduleReads(host), 2);
  });

  testWidgets('프로젝트가 없으면 일정 칸이 없다', (tester) async {
    final host = FakeHost()..projects.clear();
    await pump(tester, host, 'hyunwoo');
    expect(find.text('프로젝트 일정'), findsNothing);
    expect(scheduleReads(host), 0);
  });

  test('일정 쓰기 메서드는 경로와 본문을 맞게 보낸다', () async {
    final sent = <String>[];
    final client = HostClient(
      client: MockClient((req) async {
        sent.add('${req.method} ${req.url.path} ${req.body}');
        final body = req.url.path.endsWith('/candidates')
            ? [{'number': 7, 'title': '카드 결제 오류'}]
            : {'ok': true, 'items': []};
        return http.Response.bytes(utf8.encode(jsonEncode(body)), 200,
            headers: {'content-type': 'application/json; charset=utf-8'});
      }),
    );
    await client.createSchedule('p1', title: '새 일정', dueOn: '2026-11-20', description: '설명');
    await client.updateSchedule('p1', 3, title: '고친 이름');
    expect(await client.scheduleCandidates('p1'), [{'number': 7, 'title': '카드 결제 오류'}]);
    await client.addScheduleItems('p1', 3, [7, 8]);
    expect((await client.suggestOrder('p1', 3))['ok'], isTrue);
    await client.saveOrder('p1', 3, [8, 7]);
    expect(sent, [
      'POST /projects/p1/schedule {"title":"새 일정","due_on":"2026-11-20","description":"설명"}',
      'PUT /projects/p1/schedule/3 {"title":"고친 이름","due_on":null,"description":""}',
      'GET /projects/p1/schedule/candidates ',
      'POST /projects/p1/schedule/3/items {"issue_numbers":[7,8]}',
      'POST /projects/p1/schedule/3/order/suggest ',
      'PUT /projects/p1/schedule/3/order {"issue_numbers":[8,7]}',
    ]);
  });

  test('일정 쓰기가 실패하면 호스트가 준 이유로 HostException', () async {
    final client = HostClient(
      client: MockClient((_) async => http.Response.bytes(utf8.encode(jsonEncode({'detail': '권한이 없다'})), 502,
          headers: {'content-type': 'application/json; charset=utf-8'})),
    );
    expect(
      () => client.createSchedule('p1', title: 'x'),
      throwsA(isA<HostException>().having((e) => e.message, 'message', '권한이 없다').having((e) => e.status, 'status', 502)),
    );
  });
}
