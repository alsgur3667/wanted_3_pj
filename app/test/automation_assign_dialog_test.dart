import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/assign_dialog.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'automation_controller_test.dart' show FakeAutomation;

/// 이슈 맡기기 창(11/11 설계 2-3)
List<Map<String, dynamic>> rows() => [
      {'number': 68, 'title': '화면 아래 키 안내에 O 사진 키를 더한다', 'tags': []},
      {'number': 69, 'title': 'scene.js 를 node 에서 불러 시험한다', 'tags': []},
      {'number': 61, 'title': '이름표 종류를 G 키로 고른다', 'tags': ['approved']},
      {'number': 70, 'title': '대기 중인 이슈', 'tags': ['queued']},
      {'number': 71, 'title': '도는 이슈', 'tags': ['running']},
      {'number': 72, 'title': '성운 몸체', 'tags': ['in_pr:86']},
    ];

Future<FakeAutomation> openDialog(WidgetTester tester, {Map<String, dynamic>? home, double width = 1200}) async {
  tester.view.physicalSize = Size(width, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final f = FakeAutomation()..issueRows = rows();
  if (home != null) f.homeData = home;
  final c = AutomationController(f.client);
  addTearDown(c.dispose);
  await tester.runAsync(c.open);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: Scaffold(body: Builder(builder: (context) => TextButton(onPressed: () => AssignDialog.open(context, c), child: const Text('열기')))),
  ));
  await tester.tap(find.text('열기'));
  await settle(tester);
  return f;
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 3; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
    await tester.pump();
  }
}

FilledButton goButton(WidgetTester tester) => tester.widget<FilledButton>(find.byKey(const Key('assign-go')));

void main() {
  testWidgets('체크한 수에 따라 단추 글이 바뀌고, 둘 이상이면 동시에를 고른다', (tester) async {
    await openDialog(tester);
    expect(goButton(tester).onPressed, isNull, reason: '체크 0개면 단추가 꺼진다');
    expect(find.byKey(const Key('assign-parallel')), findsNothing);
    await tester.tap(find.byKey(const Key('assign-issue-68')));
    await tester.pump();
    expect(find.text('1개 맡기기'), findsOneWidget);
    await tester.tap(find.byKey(const Key('assign-issue-69')));
    await tester.pump();
    expect(find.text('2개 맡기기'), findsOneWidget);
    expect(find.byKey(const Key('assign-parallel')), findsOneWidget);
  });

  testWidgets('이슈마다 표시를 붙이고, 대기열 · 도는 이슈는 체크하지 못한다', (tester) async {
    await openDialog(tester);
    for (final t in ['전에 승인함', '대기열에 있음', '도는 중', 'PR #86 에 있음']) {
      expect(find.text(t), findsOneWidget);
    }
    await tester.tap(find.byKey(const Key('assign-issue-70')));
    await tester.tap(find.byKey(const Key('assign-issue-71')));
    await tester.pump();
    expect(goButton(tester).onPressed, isNull);
  });

  testWidgets('찾기 칸으로 제목 · 번호를 거른다', (tester) async {
    await openDialog(tester);
    await tester.enterText(find.byKey(const Key('assign-search')), '성운');
    await tester.pump();
    expect(find.byKey(const Key('assign-issue-72')), findsOneWidget);
    expect(find.byKey(const Key('assign-issue-68')), findsNothing);
    await tester.enterText(find.byKey(const Key('assign-search')), '69');
    await tester.pump();
    expect(find.byKey(const Key('assign-issue-69')), findsOneWidget);
  });

  testWidgets('바쁜 저장소면 대기열에 넣기와 안내를 보인다', (tester) async {
    final started = DateTime.now().subtract(const Duration(minutes: 37)).toIso8601String();
    await openDialog(tester, home: {
      'todo': [],
      'running': [
        {'repo': 'me/repo', 'kind': 'bundle', 'issues': 2, 'started_at': started, 'phase': null, 'counts': null, 'run': 'r1'},
      ],
      'queue': [],
      'recent': [],
    });
    await tester.tap(find.byKey(const Key('assign-issue-68')));
    await tester.pump();
    expect(find.text('1개 대기열에 넣기'), findsOneWidget);
    expect(
        find.text('이 저장소는 지금 다른 작업이 도는 중이에요(이슈 2개, 37분째). 대기열에 넣으면 앞 작업이 끝나는 대로 시작해요. 앱을 꺼 둬도 이어서 돌아요.'),
        findsOneWidget);
  });

  testWidgets('새 이슈를 만들면 체크된 채로 목록에 들어온다', (tester) async {
    final f = await openDialog(tester);
    f.postReply = {'number': 73, 'title': '새 일'};
    await tester.tap(find.text('새 이슈 쓰기'));
    await tester.pump();
    await tester.enterText(find.byKey(const Key('assign-title')), '새 일');
    await tester.enterText(find.byKey(const Key('assign-body')), '이렇게 바꾼다');
    await tester.tap(find.byKey(const Key('assign-create')));
    await settle(tester);
    expect(f.posted.last, {'path': '/automation/issues', 'body': {'repo': 'C:/repo', 'title': '새 일', 'body': '이렇게 바꾼다'}});
    expect(find.byKey(const Key('assign-issue-73')), findsOneWidget);
    expect(find.text('1개 맡기기'), findsOneWidget);
  });

  testWidgets('맡기면 고른 모델 묶음과 동시에 수를 보내고 창을 닫는다', (tester) async {
    final f = await openDialog(tester);
    f.postReply = {'started': true, 'entry': 'e1', 'ahead': []};
    await tester.tap(find.byKey(const Key('assign-issue-68')));
    await tester.tap(find.byKey(const Key('assign-issue-61')));
    await tester.pump();
    await tester.tap(find.text('3'));
    await tester.pump();
    await tester.tap(find.byKey(const Key('assign-go')));
    await settle(tester);
    expect(f.posted.last, {
      'path': '/automation/assign',
      'body': {'repo': 'C:/repo', 'issues': [68, 61], 'models': {'designer': 'opus', 'worker': 'sonnet'}, 'parallel': 3},
    });
    expect(find.byKey(const Key('assign-dialog')), findsNothing);
  });

  testWidgets('이슈가 많아도 단추와 안내가 창 안에 보인다', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final f = FakeAutomation()..issueRows = [for (var n = 1; n <= 100; n++) {'number': n, 'title': '이슈 $n', 'tags': []}];
    final c = AutomationController(f.client);
    addTearDown(c.dispose);
    await tester.runAsync(c.open);
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.light),
      home: Scaffold(body: Builder(builder: (context) => TextButton(onPressed: () => AssignDialog.open(context, c), child: const Text('열기')))),
    ));
    await tester.tap(find.text('열기'));
    await settle(tester);
    await tester.tap(find.byKey(const Key('assign-issue-1')));
    await tester.pump();
    expect(find.byKey(const Key('assign-go')).hitTestable(), findsOneWidget);
    expect(find.text('1개 맡기기'), findsOneWidget);
  });

  testWidgets('좁은 창에서도 넘치지 않는다', (tester) async {
    await openDialog(tester, width: 390);
    expect(tester.takeException(), isNull);
  });
}
