import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/assign_view.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'automation_controller_test.dart' show FakeAutomation;
import 'fake_picker.dart';

/// 이슈 맡기기 화면(11/11 설계 2-3 → 같은 날 사용자 요청으로 대화상자에서 전체 화면 2단으로: 왼쪽 목록 · 오른쪽 본문 미리보기)
List<Map<String, dynamic>> rows() => [
      {'number': 68, 'title': '화면 아래 키 안내에 O 사진 키를 더한다', 'tags': []},
      {'number': 69, 'title': 'scene.js 를 node 에서 불러 시험한다', 'tags': []},
      {'number': 61, 'title': '이름표 종류를 G 키로 고른다', 'tags': ['approved']},
      {'number': 70, 'title': '대기 중인 이슈', 'tags': ['queued']},
      {'number': 71, 'title': '도는 이슈', 'tags': ['running']},
      {'number': 72, 'title': '성운 몸체', 'tags': ['in_pr:86']},
    ];

bool closed = false;

Future<FakeAutomation> openView(WidgetTester tester, {Map<String, dynamic>? home, double width = 1400, List<Map<String, dynamic>>? issues}) async {
  tester.view.physicalSize = Size(width, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  closed = false;
  final f = FakeAutomation()..issueRows = issues ?? rows();
  f.issuePreviews[69] = {
    'number': 69,
    'title': 'scene.js 를 node 에서 불러 시험한다',
    'body': '## 만들 것\n\n- web/scene.js 를 node 에서 require 할 수 있게 한다\n',
    'labels': ['ai:확인대기'],
    'author': 'pjh6954',
    'updated_at': '2026-11-11T03:57:10Z',
    'url': 'https://github.com/me/repo/issues/69',
    'comments': 3,
  };
  if (home != null) f.homeData = home;
  final c = AutomationController(f.client);
  addTearDown(c.dispose);
  await tester.runAsync(c.open);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: Scaffold(body: AssignView(ctrl: c, onClose: () => closed = true)),
  ));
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

Future<void> check(WidgetTester tester, int n) async {
  await tester.ensureVisible(find.byKey(Key('assign-check-$n')));
  await tester.tap(find.byKey(Key('assign-check-$n')));
  await tester.pump();
}

void main() {
  testWidgets('체크한 수에 따라 단추 글이 바뀌고, 둘 이상이면 동시에를 고른다', (tester) async {
    await openView(tester);
    expect(goButton(tester).onPressed, isNull, reason: '체크 0개면 단추가 꺼진다');
    expect(find.byKey(const Key('assign-parallel')), findsNothing);
    await check(tester, 68);
    expect(find.text('1개 맡기기'), findsOneWidget);
    await check(tester, 69);
    expect(find.text('2개 맡기기'), findsOneWidget);
    expect(find.byKey(const Key('assign-parallel')), findsOneWidget);
  });

  testWidgets('이슈마다 표시를 붙이고, 대기열 · 도는 이슈는 체크하지 못한다', (tester) async {
    await openView(tester);
    for (final t in ['전에 승인함', '대기열에 있음', '도는 중', 'PR #86 에 있음']) {
      expect(find.text(t), findsOneWidget);
    }
    await check(tester, 70);
    await check(tester, 71);
    expect(goButton(tester).onPressed, isNull);
  });

  testWidgets('동시에 고르는 칸은 뜻이 드러나는 이름과 설명 말풍선을 단다', (tester) async {
    await openView(tester);
    await check(tester, 68);
    await check(tester, 69);
    expect(find.text('동시에 돌릴 이슈 수'), findsOneWidget);
    final tip = tester.widget<Tooltip>(find.ancestor(of: find.text('동시에 돌릴 이슈 수'), matching: find.byType(Tooltip)).first);
    expect(tip.message, contains('하나가 끝나면 다음 이슈'));
    expect(tip.message, contains('1 을 고르'));
  });

  testWidgets('머리의 저장소 칸은 이름만 크게 보이고, 메뉴에서 바꾸면 그 저장소의 이슈를 읽는다(11/12)', (tester) async {
    usePicker();
    final f = FakeAutomation()..issueRows = rows();
    f.options = {
      ...f.options,
      'repos': [
        {'path': 'C:/repo', 'slug': 'me/repo', 'exists': true},
        {'path': r'C:\work\other', 'slug': 'team/other', 'exists': true},
      ],
    };
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final c = AutomationController(f.client);
    addTearDown(c.dispose);
    await tester.runAsync(c.open);
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: Scaffold(body: AssignView(ctrl: c, onClose: () {}))));
    await settle(tester);
    expect(find.descendant(of: find.byKey(const Key('repo-field')), matching: find.text('repo  me', findRichText: true)), findsOneWidget);
    expect(find.textContaining('me/repo'), findsNothing, reason: '닫힌 칸에 «계정/이름 · 경로» 를 이어 붙이지 않는다');
    await tester.tap(find.byKey(const Key('repo-field')));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.tap(find.byKey(const Key(r'repo-item-C:\work\other')));
    await settle(tester);
    expect(f.asked.last, startsWith('/automation/issues?repo=C%3A%5Cwork%5Cother'));
  });

  testWidgets('이슈가 없거나 꺼 둔 저장소는 쉬운 말로 알리고, 다른 저장소로 바꾸면 그 안내를 지운다(11/12)', (tester) async {
    usePicker();
    final f = FakeAutomation()..issueRows = rows();
    f.options = {
      ...f.options,
      'repos': [
        {'path': r'C:\code\Solar', 'slug': 'me/Solar', 'exists': true},
        {'path': 'C:/repo', 'slug': 'me/repo', 'exists': true},
      ],
    };
    f.issuesError[r'C:\code\Solar'] = "gh 실패: the 'me/Solar' repository has disabled issues";
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final c = AutomationController(f.client);
    addTearDown(c.dispose);
    await tester.runAsync(c.open);
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: Scaffold(body: AssignView(ctrl: c, onClose: () {}))));
    await settle(tester);
    expect(find.text('이 저장소는 GitHub에 이슈가 없거나 이슈를 꺼 두었어요'), findsOneWidget);
    expect(find.textContaining('has disabled issues'), findsNothing);
    await tester.tap(find.byKey(const Key('repo-field')));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.tap(find.byKey(const Key('repo-item-C:/repo')));
    await settle(tester);
    expect(find.textContaining('이슈가 없거나'), findsNothing, reason: '저장소를 바꾸면 앞 저장소의 안내를 지운다');
  });

  testWidgets('저장소가 없으면 이 화면에서 바로 폴더를 골라 더한다(11/12)', (tester) async {
    usePicker();
    final f = FakeAutomation()..issueRows = [];
    f.options = {...f.options, 'repos': []};
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final c = AutomationController(f.client);
    addTearDown(c.dispose);
    await tester.runAsync(c.open);
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: Scaffold(body: AssignView(ctrl: c, onClose: () {}))));
    await settle(tester);
    expect(find.textContaining('등록한 저장소가 없어요'), findsOneWidget);
    expect(find.byKey(const Key('repo-pick-folder')), findsOneWidget);
  });

  testWidgets('찾기 칸으로 제목 · 번호를 거른다', (tester) async {
    await openView(tester);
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
    await openView(tester, home: {
      'todo': [],
      'running': [
        {'repo': 'me/repo', 'kind': 'bundle', 'issues': 2, 'started_at': started, 'phase': null, 'counts': null, 'run': 'r1'},
      ],
      'queue': [],
      'recent': [],
    });
    await check(tester, 68);
    expect(find.text('1개 대기열에 넣기'), findsOneWidget);
    expect(
        find.text('이 저장소는 지금 다른 작업이 도는 중이에요(이슈 2개, 37분째). 대기열에 넣으면 앞 작업이 끝나는 대로 시작해요. 창을 닫아도 알림 영역에서 계속 돌아요.'),
        findsOneWidget);
  });

  testWidgets('앱을 끄면서 멈춘 저장소면 맡겨도 돌지 않는다고 알린다', (tester) async {
    await openView(tester, home: {
      'todo': [],
      'running': [],
      'queue': [
        {'repo': 'me/repo', 'entry': 'e1', 'kind': 'bundle', 'state': 'waiting', 'issues': [60], 'title': '', 'ahead': 0},
      ],
      'recent': [],
      'held': [
        {'repo': 'me/repo', 'reason': 'app_exit', 'at': 1000.0, 'issues': [], 'interrupted': 1, 'waiting': 1},
      ],
    });
    await check(tester, 68);
    expect(find.byKey(const Key('assign-held')), findsOneWidget);
    expect(find.textContaining('앱을 끄면서 멈춰 있어요'), findsOneWidget);
    expect(find.textContaining('다른 작업이 도는 중이에요'), findsNothing);
  });

  testWidgets('새 이슈를 만들면 체크된 채로 목록에 들어온다', (tester) async {
    final f = await openView(tester);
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

  testWidgets('맡기면 고른 모델 묶음과 동시에 수를 보내고 화면을 닫는다', (tester) async {
    final f = await openView(tester);
    f.postReply = {'started': true, 'entry': 'e1', 'ahead': []};
    await check(tester, 68);
    await check(tester, 61);
    await tester.tap(find.text('3'));
    await tester.pump();
    await tester.tap(find.byKey(const Key('assign-go')));
    await settle(tester);
    expect(f.posted.last, {
      'path': '/automation/assign',
      'body': {'repo': 'C:/repo', 'issues': [68, 61], 'models': {'designer': 'opus', 'worker': 'sonnet'}, 'parallel': 3},
    });
    expect(closed, isTrue, reason: '맡긴 뒤 자동화 홈으로 돌아간다');
  });

  testWidgets('이슈가 많아도 맡기기 단추가 화면 안에 보인다', (tester) async {
    await openView(tester, issues: [for (var n = 1; n <= 100; n++) {'number': n, 'title': '이슈 $n', 'tags': []}]);
    await check(tester, 1);
    expect(find.byKey(const Key('assign-go')).hitTestable(), findsOneWidget);
    expect(find.text('1개 맡기기'), findsOneWidget);
  });

  testWidgets('좁은 창에서도 넘치지 않는다', (tester) async {
    await openView(tester, width: 390);
    expect(tester.takeException(), isNull);
  });

  // ---------- 본문 미리보기(11/11 사용자 요청: 제목만으로 내용을 알기 어려운 이슈) ----------

  testWidgets('줄을 누르면 오른쪽에 본문 · 라벨 · 작성자 · 댓글 수가 보이고, 체크는 바뀌지 않는다', (tester) async {
    final f = await openView(tester);
    expect(find.byKey(const Key('assign-preview')), findsOneWidget);
    expect(find.text('이슈를 누르면 본문이 여기에 보여요'), findsOneWidget);
    await tester.tap(find.byKey(const Key('assign-issue-69')));
    await settle(tester);
    expect(f.asked.last, '/automation/issues/69?repo=C%3A%2Frepo');
    final preview = find.byKey(const Key('assign-preview'));
    expect(find.descendant(of: preview, matching: find.textContaining('web/scene.js 를 node 에서 require', findRichText: true)), findsOneWidget);
    expect(find.descendant(of: preview, matching: find.textContaining('ai:확인대기')), findsOneWidget);
    expect(find.descendant(of: preview, matching: find.textContaining('pjh6954')), findsOneWidget);
    expect(find.descendant(of: preview, matching: find.textContaining('댓글 3')), findsOneWidget);
    expect(find.descendant(of: preview, matching: find.text('GitHub 에서 열기')), findsOneWidget);
    expect(goButton(tester).onPressed, isNull, reason: '줄을 눌러 본 것은 체크가 아니다');
  });

  testWidgets('본문을 못 읽으면 이유를 보인다', (tester) async {
    await openView(tester);
    await tester.tap(find.byKey(const Key('assign-issue-68')));
    await settle(tester);
    expect(find.descendant(of: find.byKey(const Key('assign-preview')), matching: find.textContaining('본문을 읽지 못했어요')), findsOneWidget);
  });

  testWidgets('뒤로 가기를 누르면 닫힌다', (tester) async {
    await openView(tester);
    await tester.tap(find.text('자동화 홈으로 돌아가기'));
    await tester.pump();
    expect(closed, isTrue);
  });
}
