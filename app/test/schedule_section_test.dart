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

/// 일정 쓰기 요청을 [메서드 경로, 본문] 목록으로(레코드 == 는 Map 내용을 비교하지 않는다)
List<List<Object?>> writes(FakeHost host) => [for (final w in host.scheduleWrites) [w.$1, w.$2]];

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

  // ── 만들기 · 고치기 · 할 일 넣기 · 순서 정하기 ──

  testWidgets('새 일정을 만들면 POST 후 다시 읽는다', (tester) async {
    final host = FakeHost();
    await pump(tester, host, 'hyunwoo');
    expect(scheduleReads(host), 1);
    await tester.tap(inSection(find.text('새 일정')));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, '이름'), '결제 개선');
    await tester.enterText(find.widgetWithText(TextField, '설명'), '쿠폰 오류 고치기');
    await tester.tap(find.text('저장'));
    await tester.pumpAndSettle();
    expect(writes(host), [
      ['POST /projects/p1/schedule', {'title': '결제 개선', 'due_on': null, 'description': '쿠폰 오류 고치기'}],
    ]);
    expect(find.byType(AlertDialog), findsNothing);
    expect(scheduleReads(host), 2);
    expect(host.calls.last, 'GET /projects/p1/schedule');
  });

  testWidgets('이름이 비어 있으면 저장할 수 없다', (tester) async {
    final host = FakeHost();
    await pump(tester, host, 'hyunwoo');
    await tester.tap(inSection(find.text('새 일정')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('저장'));
    await tester.pumpAndSettle();
    expect(host.scheduleWrites, isEmpty);
    expect(find.byType(AlertDialog), findsOneWidget);
  });

  testWidgets('저장이 실패하면 창이 남고 이유가 보인다', (tester) async {
    final host = FakeHost()
      ..schedule = devSchedule()
      ..scheduleWriteFailure = (502, '권한이 없다');
    await pump(tester, host, 'hyunwoo');
    await tester.tap(find.text('새 일정'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, '이름'), 'v1.3 배송');
    await tester.pump(); // 이름을 적어야 저장 버튼이 켜진다
    await tester.tap(find.text('저장'));
    await tester.pumpAndSettle();
    expect(find.text('권한이 없다'), findsOneWidget);
    expect(find.byType(AlertDialog), findsOneWidget);
    expect(scheduleReads(host), 1); // 화면을 먼저 고치지 않는다
    expect(find.text('v1.2 결제 개선'), findsOneWidget);
  });

  testWidgets('비개발자 고치기는 쉬운 이름과 마감일을 채워 열고, 지운 마감일은 null로 보낸다', (tester) async {
    final host = FakeHost()..schedule = plainSchedule();
    await pump(tester, host, 'jisoo');
    await tester.tap(find.text('고치기'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(TextField, '결제 개선'), findsOneWidget);
    expect(find.text('2026-11-10'), findsOneWidget);
    await tester.tap(find.byTooltip('마감일 지우기'));
    await tester.pumpAndSettle();
    expect(find.text('마감일 없음'), findsOneWidget);
    await tester.tap(find.text('저장'));
    await tester.pumpAndSettle();
    expect(writes(host), [
      ['PUT /projects/p1/schedule/1', {'title': '결제 개선', 'due_on': null, 'description': ''}],
    ]);
    expect(scheduleReads(host), 2);
  });

  testWidgets('고치기에서 마감일을 그대로 두면 그 날짜를 보낸다', (tester) async {
    final host = FakeHost()..schedule = devSchedule();
    await pump(tester, host, 'hyunwoo');
    await tester.tap(find.text('고치기'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(TextField, 'v1.2 결제 개선'), findsOneWidget);
    await tester.tap(find.text('저장'));
    await tester.pumpAndSettle();
    expect(host.scheduleWrites.single.$2, {'title': 'v1.2 결제 개선', 'due_on': '2026-11-10', 'description': ''});
  });

  testWidgets('할 일 넣기는 고른 할 일만 넣고 다시 읽는다', (tester) async {
    final host = FakeHost()
      ..schedule = devSchedule()
      ..scheduleCandidates = [
        {'number': 7, 'title': '카드 결제 오류'},
        {'number': 8, 'title': '주문 내역 정렬'},
      ];
    await pump(tester, host, 'hyunwoo');
    await tester.tap(find.text('할 일 넣기'));
    await tester.pumpAndSettle();
    expect(find.text('#7 카드 결제 오류'), findsOneWidget);
    await tester.tap(find.text('#8 주문 내역 정렬'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('넣기'));
    await tester.pumpAndSettle();
    expect(writes(host), [
      ['POST /projects/p1/schedule/1/items', {'issue_numbers': [8]}],
    ]);
    expect(find.byType(AlertDialog), findsNothing);
    expect(scheduleReads(host), 2);
  });

  testWidgets('비개발자에게 숨긴 설명은 비워 두고 저장하면 보내지 않는다', (tester) async {
    final schedule = plainSchedule();
    (schedule['milestones'] as List).first['description_hidden'] = true;
    final host = FakeHost()..schedule = schedule;
    await pump(tester, host, 'jisoo');
    await tester.tap(find.text('고치기'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('저장'));
    await tester.pumpAndSettle();
    expect(writes(host), [
      ['PUT /projects/p1/schedule/1', {'title': '결제 개선', 'due_on': '2026-11-10'}],
    ]);
  });

  testWidgets('숨긴 설명이어도 새로 적으면 그 설명을 보낸다', (tester) async {
    final schedule = plainSchedule();
    (schedule['milestones'] as List).first['description_hidden'] = true;
    final host = FakeHost()..schedule = schedule;
    await pump(tester, host, 'jisoo');
    await tester.tap(find.text('고치기'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, '설명'), '새 설명');
    await tester.tap(find.text('저장'));
    await tester.pumpAndSettle();
    expect(host.scheduleWrites.single.$2, {'title': '결제 개선', 'due_on': '2026-11-10', 'description': '새 설명'});
  });

  testWidgets('할 일 후보를 못 읽으면 창 안에 이유가 보이고 넣을 수 없다', (tester) async {
    final host = FakeHost()
      ..schedule = devSchedule()
      ..scheduleCandidatesFailure = (502, 'GitHub 토큰이 맞지 않다');
    await pump(tester, host, 'hyunwoo');
    await tester.tap(find.text('할 일 넣기'));
    await tester.pumpAndSettle();
    expect(find.text('GitHub 토큰이 맞지 않다'), findsOneWidget);
    expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, '넣기')).onPressed, isNull);
  });

  testWidgets('할 일 넣기가 실패하면 창이 남고 이유가 보인다', (tester) async {
    final host = FakeHost()
      ..schedule = devSchedule()
      ..scheduleCandidates = [{'number': 7, 'title': '카드 결제 오류'}]
      ..scheduleWriteFailure = (502, '권한이 없다');
    await pump(tester, host, 'hyunwoo');
    await tester.tap(find.text('할 일 넣기'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('#7 카드 결제 오류'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('넣기'));
    await tester.pumpAndSettle();
    expect(find.text('권한이 없다'), findsOneWidget);
    expect(find.byType(AlertDialog), findsOneWidget);
    expect(scheduleReads(host), 1);
  });

  testWidgets('비개발자 할 일 넣기 목록에는 번호가 없다', (tester) async {
    final host = FakeHost()
      ..schedule = plainSchedule()
      ..scheduleCandidates = [{'number': 7, 'title': '카드로 결제할 때 생기는 문제'}];
    await pump(tester, host, 'jisoo');
    await tester.tap(find.text('할 일 넣기'));
    await tester.pumpAndSettle();
    expect(find.text('카드로 결제할 때 생기는 문제'), findsOneWidget);
    expect(find.descendant(of: find.byType(AlertDialog), matching: find.textContaining('#')), findsNothing);
  });

  testWidgets('순서 창은 제안을 보여 주고 정하기 전에는 저장하지 않는다', (tester) async {
    final host = FakeHost()
      ..schedule = devSchedule()
      ..orderSuggestion = {
        'ok': true,
        'items': [
          {'number': 17, 'title': '결제 실패 시 재시도 버튼', 'reason': '결제가 막히면 매출이 바로 준다'},
          {'number': 14, 'title': '쿠폰 적용 시 결제 금액 오류', 'reason': '17을 고친 뒤 확인하기 쉽다'},
          {'number': 19, 'title': '영수증 메일 문구 수정', 'reason': ''},
        ],
      };
    await pump(tester, host, 'hyunwoo');
    await tester.tap(find.text('순서 정하기'));
    await tester.pumpAndSettle();
    expect(host.scheduleWrites.map((w) => w.$1), ['POST /projects/p1/schedule/1/order/suggest']);
    expect(find.text('#17 결제 실패 시 재시도 버튼'), findsOneWidget);
    expect(find.text('결제가 막히면 매출이 바로 준다'), findsOneWidget);
    await tester.tap(find.text('이 순서로 정하기'));
    await tester.pumpAndSettle();
    expect(writes(host).last, ['PUT /projects/p1/schedule/1/order', {'issue_numbers': [17, 14, 19]}]);
    expect(find.byType(AlertDialog), findsNothing);
    expect(scheduleReads(host), 2);
  });

  testWidgets('비개발자 순서 창은 이유를 보여 주고 번호는 보이지 않는다', (tester) async {
    final host = FakeHost()
      ..schedule = plainSchedule()
      ..orderSuggestion = {
        'ok': true,
        'items': [
          {'number': 17, 'title': '결제가 실패했을 때 다시 시도하는 버튼', 'reason': '결제가 막히면 손님이 떠난다'},
          {'number': 14, 'title': '쿠폰 쓰면 결제 금액이 틀리게 나오는 문제', 'reason': ''},
        ],
      };
    await pump(tester, host, 'jisoo');
    await tester.tap(find.text('순서 정하기'));
    await tester.pumpAndSettle();
    expect(find.text('결제가 실패했을 때 다시 시도하는 버튼'), findsOneWidget);
    expect(find.text('결제가 막히면 손님이 떠난다'), findsOneWidget);
    expect(find.descendant(of: find.byType(AlertDialog), matching: find.textContaining('#')), findsNothing);
  });

  testWidgets('제안이 실패해도 직접 순서를 정할 수 있다', (tester) async {
    final host = FakeHost()..schedule = devSchedule();
    await pump(tester, host, 'hyunwoo');
    await tester.tap(find.text('순서 정하기'));
    await tester.pumpAndSettle();
    expect(find.text('제안을 만들지 못했어요. 직접 순서를 정할 수 있어요.'), findsOneWidget);
    // 지금 순서(14 · 17 · 19)가 보이고, 첫 줄을 끌어 둘째 뒤로 옮긴다
    expect(find.text('#14 쿠폰 적용 시 결제 금액 오류'), findsOneWidget);
    final handle = find.byIcon(Icons.drag_handle).first;
    final gesture = await tester.startGesture(tester.getCenter(handle));
    await tester.pump();
    for (var i = 0; i < 5; i++) {
      await gesture.moveBy(const Offset(0, 10));
      await tester.pump();
    }
    await gesture.up();
    await tester.pumpAndSettle();
    expect(host.scheduleWrites.where((w) => w.$1.endsWith('/order')), isEmpty);
    await tester.tap(find.text('이 순서로 정하기'));
    await tester.pumpAndSettle();
    expect(writes(host).last, ['PUT /projects/p1/schedule/1/order', {'issue_numbers': [17, 14, 19]}]);
  });

  testWidgets('순서 저장이 실패하면 창이 남고 이유가 보인다', (tester) async {
    final host = FakeHost()
      ..schedule = devSchedule()
      ..scheduleWriteFailure = (502, '라벨을 달지 못했다');
    await pump(tester, host, 'hyunwoo');
    await tester.tap(find.text('순서 정하기'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('이 순서로 정하기'));
    await tester.pumpAndSettle();
    expect(find.text('라벨을 달지 못했다'), findsOneWidget);
    expect(find.byType(AlertDialog), findsOneWidget);
    expect(scheduleReads(host), 1);
  });

  test('GitHub에서 열기는 https github.com 주소만 연다', () {
    expect(githubPageUri('https://github.com/o/r/milestone/1').toString(), 'https://github.com/o/r/milestone/1');
    expect(githubPageUri('http://github.com/o/r/milestone/1'), isNull);
    expect(githubPageUri('https://github.com.evil.example/o/r'), isNull);
    expect(githubPageUri('https://evil.example/github.com'), isNull);
    expect(githubPageUri('https://github.com:x/'), isNull); // 해석되지 않는 주소
    expect(githubPageUri('github.com/o/r'), isNull);
  });
}
