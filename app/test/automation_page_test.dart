import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/ui/automation/automation_page.dart';
import 'package:agent_desktop/ui/automation/job_detail.dart';
import 'package:agent_desktop/ui/automation/stage_bar.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'automation_controller_test.dart' show FakeAutomation;

Map<String, dynamic> issue(int n, String job, String state, {String? step, String now = '', List<String> done = const [], String title = '일감'}) => {
  'number': n,
  'job': job,
  'title': '$title $n',
  'state': state,
  'status': state == 'waiting' ? 'done' : null,
  'attempts': 1,
  'current': step == null ? null : {'step': step, 'started_at': '2026-11-06T10:00:00'},
  'now': now,
  'done_steps': done,
  'started_at': '2026-11-06T10:00:00',
  'ended_at': null,
};

FakeAutomation world({bool alive = true, List<Map<String, dynamic>>? issues}) => FakeAutomation()
  ..run = {
    'id': 'r1',
    'repo': 'me/repo',
    'status': 'running',
    'alive': alive,
    'has_report': false,
    'issues': issues ??
        [
          issue(7, 'job-7', 'running', step: 'implement', now: 'web/space.js 고치는 중', done: ['design', 'acceptance']),
          issue(8, 'job-8', 'running', step: 'review', now: 'a.py 읽는 중', done: ['design', 'acceptance', 'implement', 'test']),
          issue(9, 'job-9', 'waiting', done: ['design', 'submit']),
        ],
  };

/// 기본은 «진행» 탭까지 들어간다(11/11 처음 화면이 홈으로 바뀌었다). tab: 'home' 이면 홈에 둔다
Future<AutomationController> pump(WidgetTester tester, FakeAutomation f,
    {Brightness brightness = Brightness.light, bool still = false, bool office = false, String tab = 'progress', int reopened = 0}) async {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final c = AutomationController(f.client);
  addTearDown(c.dispose);
  final o = office ? OfficeController(c) : null;
  if (o != null) addTearDown(o.dispose);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(brightness),
    home: MediaQuery(
      data: MediaQueryData(size: const Size(1400, 900), disableAnimations: still),
      child: Scaffold(body: AutomationPage(ctrl: c, office: o, reopened: reopened)),
    ),
  ));
  await tester.runAsync(() async {
    await Future<void>.delayed(const Duration(milliseconds: 20));
  });
  await tester.pump();
  if (tab != 'home') {
    await tester.tap(find.byKey(Key('tab-$tab')));
    await tester.pump();
  }
  return c;
}

void main() {
  _integrationCases();

  group('사무실 탭(11/10)', () {
    Future<void> openOffice(WidgetTester tester) async {
      await tester.tap(find.byKey(const Key('tab-office')));
      for (var i = 0; i < 4; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
    }

    testWidgets('사무실을 넘기면 머리에 «사무실» 탭이 생기고, 안 넘기면 없다', (tester) async {
      await pump(tester, world(), office: true);
      expect(find.byKey(const Key('tab-office')), findsOneWidget);
      await pump(tester, world());
      expect(find.byKey(const Key('tab-office')), findsNothing);
    });

    testWidgets('사무실 탭을 누르면 사무실이 보이고, 배치 선택만 머리 오른쪽에 있다', (tester) async {
      await pump(tester, world(), office: true);
      await openOffice(tester);
      expect(find.byType(OfficePage), findsOneWidget);
      expect(find.byKey(const Key('office-layout-select')), findsOneWidget);
      expect(find.descendant(of: find.byType(OfficePage), matching: find.byKey(const Key('office-layout-select'))), findsNothing);
      expect(find.byKey(const Key('office-header')), findsNothing);
      expect(find.byKey(const Key('new-direction')), findsNothing);
      expect(find.text('B 칸반'), findsNothing);
    });

    testWidgets('사무실에서 이슈 기록을 열고 돌아가면 다시 사무실이다', (tester) async {
      await pump(tester, world()..jobs['job-7'] = job(), office: true, still: true);
      await openOffice(tester);
      tester.widget<OfficePage>(find.byType(OfficePage)).onOpenIssue!(7, 'job-7', '일감 7');
      await tester.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 20));
      });
      await tester.pump();
      expect(find.byType(JobDetail), findsOneWidget);
      await tester.tap(find.text('사무실로 돌아가기'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.byType(OfficePage), findsOneWidget);
    });
  });

  testWidgets('도는 이슈마다 단계와 지금 도구가 보인다', (tester) async {
    await pump(tester, world());
    expect(find.text('일감 7'), findsWidgets);
    expect(find.textContaining('web/space.js 고치는 중'), findsWidgets);
    expect(find.textContaining('a.py 읽는 중'), findsWidgets);
    expect(find.text('구현'), findsWidgets);
  });

  testWidgets('두 이슈가 돌면 막대 둘이 함께 움직인다', (tester) async {
    await pump(tester, world());
    final bars = tester.widgetList<StageBar>(find.byType(StageBar)).where((b) => b.moving).toList();
    expect(bars.length, 2);
    expect(identical(bars[0].animation, bars[1].animation), isTrue);
    final before = bars[0].animation.value;
    await tester.pump(const Duration(milliseconds: 300));
    expect(bars[0].animation.value, isNot(before));
  });

  testWidgets('죽은 실행은 움직이지 않고 멈춤을 알린다', (tester) async {
    await pump(tester, world(alive: false));
    expect(tester.widgetList<StageBar>(find.byType(StageBar)).where((b) => b.moving), isEmpty);
    expect(find.textContaining('실행이 멈췄어요'), findsOneWidget);
  });

  testWidgets('움직임 줄이기 설정이면 움직이지 않는다', (tester) async {
    await pump(tester, world(), still: true);
    final bar = tester.widgetList<StageBar>(find.byType(StageBar)).first;
    final before = bar.animation.value;
    await tester.pump(const Duration(milliseconds: 300));
    expect(bar.animation.value, before);
  });

  testWidgets('보기를 바꾸면 칸반과 둘 다로 바뀌고 저장한다', (tester) async {
    final f = world();
    await pump(tester, f);
    expect(find.byKey(const Key('automation-list')), findsOneWidget);
    expect(find.byKey(const Key('automation-board')), findsNothing);
    await tester.tap(find.text('B 칸반'));
    await tester.pump();
    expect(find.byKey(const Key('automation-board')), findsOneWidget);
    expect(find.byKey(const Key('automation-list')), findsNothing);
    await tester.tap(find.text('A+B'));
    await tester.pump();
    expect(find.byKey(const Key('automation-board')), findsOneWidget);
    expect(find.byKey(const Key('automation-list')), findsOneWidget);
    await tester.runAsync(() async {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    });
    expect(f.view, 'ab');
  });

  testWidgets('칸반은 대기 진행 내가 볼 것 끝남 열로 나뉜다', (tester) async {
    await pump(tester, world()..view = 'b');
    for (final title in ['대기', '진행 중', '내가 볼 것', '끝남']) {
      expect(find.text(title), findsOneWidget);
    }
  });

  testWidgets('실행이 없으면 진행 탭에 도는 실행이 없다고 보이고 터미널 명령 안내가 없다', (tester) async {
    final f = FakeAutomation()..summary = {'running': 0, 'waiting': 0, 'latest': null};
    await pump(tester, f);
    expect(find.text('지금 도는 실행이 없어요'), findsOneWidget);
    expect(find.text('마지막 실행 보기'), findsNothing);
    expect(find.textContaining('agent_host.jobs'), findsNothing);
  });

  group('탭 넷(11/11)', () {
    testWidgets('처음 열면 홈 탭이다', (tester) async {
      await pump(tester, world(), tab: 'home');
      expect(find.byKey(const Key('automation-home')), findsOneWidget);
      expect(find.byKey(const Key('automation-list')), findsNothing);
      for (final t in ['홈', '진행', '기록']) {
        expect(find.descendant(of: find.byKey(Key('tab-${{'홈': 'home', '진행': 'progress', '기록': 'history'}[t]}')), matching: find.text(t)), findsOneWidget);
      }
      expect(find.byKey(const Key('new-direction')), findsOneWidget);
    });

    testWidgets('끝난 실행이 있어도 진행 탭은 끝난 뒤 화면으로 바뀌지 않는다', (tester) async {
      final f = world(alive: false)..run = {...world(alive: false).run, 'status': 'done'};
      await pump(tester, f);
      expect(find.text('지금 도는 실행이 없어요'), findsOneWidget);
      expect(find.byKey(const Key('review-view')), findsNothing);
      expect(find.text('진행 화면 보기'), findsNothing);
      expect(find.text('끝난 뒤 화면'), findsNothing);
      await tester.tap(find.text('마지막 실행 보기'));
      await tester.pump();
      expect(find.byKey(const Key('review-view')), findsOneWidget);
    });

    testWidgets('홈의 이슈 맡기기를 누르면 맡기기 화면이 열리고, 뒤로 가면 홈이다', (tester) async {
      await pump(tester, world(), tab: 'home');
      await tester.tap(find.byKey(const Key('assign-open')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(find.byKey(const Key('assign-view')), findsOneWidget, reason: '11/11: 대화상자 대신 전체 화면');
      expect(find.byType(Dialog), findsNothing);
      await tester.tap(find.text('자동화 홈으로 돌아가기'));
      await tester.pump();
      expect(find.byKey(const Key('assign-view')), findsNothing);
      expect(find.byKey(const Key('assign-open')), findsOneWidget);
    });

    testWidgets('왼쪽 메뉴를 다시 누르면 홈으로 돌아간다', (tester) async {
      final f = world();
      final c = AutomationController(f.client);
      addTearDown(c.dispose);
      Widget page(int n) => MaterialApp(theme: buildTheme(Brightness.light), home: Scaffold(body: AutomationPage(ctrl: c, reopened: n)));
      tester.view.physicalSize = const Size(1400, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(page(0));
      await tester.pump();
      await tester.tap(find.byKey(const Key('tab-progress')));
      await tester.pump();
      expect(find.byKey(const Key('automation-home')), findsNothing);
      await tester.pumpWidget(page(1));
      await tester.pump();
      expect(find.byKey(const Key('automation-home')), findsOneWidget);
    });
  });

  testWidgets('끊기면 띠를 보이고 값을 둔다', (tester) async {
    final f = world();
    final c = await pump(tester, f);
    f.down = true;
    await tester.runAsync(c.refresh);
    await tester.pump();
    expect(find.textContaining('호스트에 연결되지 않았어요'), findsOneWidget);
    expect(find.text('일감 7'), findsWidgets);
  });

  testWidgets('다크에서도 그린다', (tester) async {
    await pump(tester, world()..view = 'ab', brightness: Brightness.dark);
    expect(tester.takeException(), isNull);
    expect(find.byType(StageBar), findsWidgets);
  });

  testWidgets('넓은 창의 A+B 에서 칸반 네 열이 잘리지 않는다', (tester) async {
    await pump(tester, world()..view = 'ab');
    final last = tester.getTopRight(find.text('끝남').first);
    expect(last.dx, lessThan(1400));
    expect(tester.getRect(find.byKey(const Key('automation-board'))).right, lessThanOrEqualTo(1400));
    final columns = tester.getTopLeft(find.text('끝남').first).dx - tester.getTopLeft(find.text('대기').first).dx;
    expect(columns, greaterThan(0));
    expect(tester.getBottomRight(find.byKey(const Key('board-column-3'))).dx, lessThanOrEqualTo(1400));
  });

  testWidgets('설계 중에는 시도 0 을 보이지 않는다', (tester) async {
    await pump(tester, world(issues: [issue(7, 'job-7', 'running', step: 'design')..['attempts'] = 0]));
    expect(find.text('시도 0'), findsNothing);
  });

  testWidgets('도는 호출에는 도는 중이 보인다', (tester) async {
    final f = world()
      ..jobs['job-7'] = {
        ...job(),
        'calls': [
          {'call': 1, 'step': 'implement', 'requested': 'sonnet', 'running': true},
        ],
      };
    await pump(tester, f);
    await tester.tap(find.text('일감 7').first);
    await tester.runAsync(() async {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    });
    await tester.pump();
    await tester.tap(find.text('원문'));     // 11/08 시안대로 «호출» 탭을 «원문»으로 바꿨다
    await tester.pumpAndSettleBounded();
    expect(find.textContaining('도는 중'), findsOneWidget);
  });

  testWidgets('끝난 카드에도 시도 0 을 보이지 않는다', (tester) async {
    await pump(tester, world(issues: [issue(9, 'job-9', 'queued')..['attempts'] = 0]));
    expect(find.textContaining('시도 0'), findsNothing);
  });

  test('아주 긴 줄을 나눠도 글자를 잃지 않는다', () {
    final long = 'ab' * 2500;
    final parts = splitLongLines('짧은 줄\n$long\n\n끝', 2000);
    expect(parts.every((e) => e.length <= 2000), isTrue);
    expect(parts.first, '짧은 줄');
    expect(parts.last, '끝');
    expect(parts.join(), '짧은 줄$long끝');
    expect(parts.length, 6);
  });

  test('준비 단계도 한국어로 보이고 막대 칸은 늘지 않는다', () {
    expect(stageLabel('prepare'), '준비');
    expect(stageLabels.length, 8);     // 11/08 화면 대조(look) 칸이 리뷰와 QA 사이에 생겼다
  });

  testWidgets('시작 중단 병합 단추가 없다', (tester) async {
    await pump(tester, world());
    for (final word in ['중단', '자동화 시작', '병합', '다시 시도']) {
      expect(find.widgetWithText(FilledButton, word), findsNothing);
      expect(find.widgetWithText(OutlinedButton, word), findsNothing);
    }
  });

  testWidgets('좁은 창에서도 넘치지 않는다', (tester) async {
    tester.view.physicalSize = const Size(760, 700);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final c = AutomationController(world().client);
    addTearDown(c.dispose);
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: Scaffold(body: AutomationPage(ctrl: c))));
    await tester.runAsync(() async {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    });
    await tester.pump();
    expect(tester.takeException(), isNull);
  });

  testWidgets('이슈를 누르면 자세히가 열리고 뒤로 가면 지금 탭이다', (tester) async {
    final f = world()..jobs['job-7'] = job();
    await pump(tester, f);
    await tester.tap(find.text('일감 7').first);
    await tester.runAsync(() async {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    });
    await tester.pump();
    expect(find.byType(JobDetail), findsOneWidget);
    await tester.tap(find.text('자동화 작업으로 돌아가기'));
    await tester.pump();
    expect(find.byType(JobDetail), findsNothing);
    expect(find.byKey(const Key('automation-list')), findsOneWidget);
  });

  group('이슈 자세히', () {
    Future<void> openDetail(WidgetTester tester, FakeAutomation f) async {
      await pump(tester, f);
      await tester.tap(find.text('일감 7').first);
      await tester.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 20));
      });
      await tester.pump();
    }

    testWidgets('요약 숫자는 성능 탭에 보인다', (tester) async {
      await openDetail(tester, world()..jobs['job-7'] = job());
      // 11/08 시안 «이슈 로그»는 탭 위에 숫자를 두지 않는다. 숫자와 PR 주소는 성능 탭으로 옮겼다
      await tester.tap(find.text('성능'));
      await tester.pumpAndSettleBounded();
      expect(find.text('호출'), findsWidgets);
      expect(find.textContaining('입력 5'), findsOneWidget);
      expect(find.textContaining('https://example.invalid/pr/1'), findsOneWidget);
    });

    testWidgets('토큰이 없으면 기록 없음이다', (tester) async {
      await openDetail(tester, world()..jobs['job-7'] = job(tokens: false));
      await tester.tap(find.text('성능'));
      await tester.pumpAndSettleBounded();
      expect(find.text('기록 없음'), findsOneWidget);
    });

    testWidgets('탭이 진행 도구 문제 원문 성능이다', (tester) async {
      final f = world()
        ..jobs['job-7'] = job()
        ..tools = [
          {'tool': 'Read', 'target': 'a.py', 'event': 'start', 'at': '2026-11-06T10:00:00', 'id': 't1', 'step': 'implement'},
          {'tool': 'Read', 'event': 'end', 'ok': true, 'sec': 0.5, 'id': 't1'},
        ];
      await openDetail(tester, f);
      for (final tab in ['진행 기록', '도구 1', '문제 0', '원문', '성능']) {
        expect(find.text(tab), findsOneWidget);
      }
      await tester.tap(find.text('도구 1'));
      await tester.pumpAndSettleBounded();
      expect(find.text('a.py'), findsOneWidget);
      expect(find.textContaining('0.5초'), findsOneWidget);
      await tester.tap(find.text('성능'));
      await tester.pumpAndSettleBounded();
      expect(find.text('design'), findsWidgets);
    });

    testWidgets('호출 탭에서 프롬프트와 원문을 고른다', (tester) async {
      final f = world()..jobs['job-7'] = job();
      f.calls['job-7/1/prompt'] = {'hidden': false, 'text': '설계해라', 'truncated': false};
      f.calls['job-7/1/transcript'] = {'hidden': false, 'text': '{"type":"system"}', 'truncated': false};
      await openDetail(tester, f);
      await tester.tap(find.text('원문'));
      await tester.pumpAndSettleBounded();
      await tester.tap(find.textContaining('#1 · 설계'));
      await tester.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 20));
      });
      await tester.pumpAndSettleBounded();
      expect(find.text('설계해라'), findsOneWidget);
      await tester.tap(find.text('CLI 원문'));
      await tester.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 20));
      });
      await tester.pumpAndSettleBounded();
      expect(find.text('{"type":"system"}'), findsOneWidget);
    });

    testWidgets('비공개 호출은 끝난 뒤 공개를 보인다', (tester) async {
      final f = world()..jobs['job-7'] = job();
      f.calls['job-7/2/prompt'] = {'hidden': true, 'text': '', 'truncated': false};
      await openDetail(tester, f);
      await tester.tap(find.text('원문'));
      await tester.pumpAndSettleBounded();
      await tester.tap(find.textContaining('#2 · 인수 시험'));
      await tester.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 20));
      });
      await tester.pumpAndSettleBounded();
      expect(find.textContaining('끝난 뒤 공개'), findsOneWidget);
    });

    testWidgets('잘린 원문은 잘렸다고 밝힌다', (tester) async {
      final f = world()..jobs['job-7'] = job();
      f.calls['job-7/1/prompt'] = {'hidden': false, 'text': '앞', 'truncated': true};
      await openDetail(tester, f);
      await tester.tap(find.text('원문'));
      await tester.pumpAndSettleBounded();
      await tester.tap(find.textContaining('#1 · 설계'));
      await tester.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 20));
      });
      await tester.pumpAndSettleBounded();
      expect(find.textContaining('뒤를 잘랐어요'), findsOneWidget);
    });

    testWidgets('지적은 줄이지 않는다', (tester) async {
      final text = '가' * 2000;
      final f = world()
        ..jobs['job-7'] = job()
        ..problemRows = [
          {'kind': 'review_fix', 'step': 'review', 'attempt': 1, 'summary': text},
        ];
      await openDetail(tester, f);
      await tester.tap(find.text('문제 1'));
      await tester.pumpAndSettleBounded();
      expect(find.text(text), findsOneWidget);
    });

    testWidgets('도구 1만 줄도 지연 목록으로 그린다', (tester) async {
      final f = world()
        ..jobs['job-7'] = job()
        ..tools = [
          for (var i = 0; i < 400; i++) {'tool': 'Read', 'target': 'f$i.py', 'event': 'start', 'at': '2026-11-06T10:00:00', 'id': 't$i', 'step': 'implement'},
        ];
      await openDetail(tester, f);
      await tester.tap(find.text('도구 400'));
      await tester.pumpAndSettleBounded();
      expect(find.byType(ListView), findsWidgets);
      expect(find.text('f399.py'), findsNothing);
    });
  });
}

Map<String, dynamic> job({bool tokens = true}) => {
  'job': 'job-7',
  'state': 'waiting',
  'status': 'done',
  'attempts': 1,
  'url': 'https://example.invalid/pr/1',
  'current': null,
  'now': '',
  'done_steps': ['design', 'acceptance'],
  'progress': [
    {'at': '2026-11-06T10:00:00', 'step': 'design', 'attempt': 0, 'ok': true, 'note': ''},
  ],
  'calls': [
    {'call': 1, 'step': 'design', 'requested': 'opus', 'ok': true, 'turns': 3, 'sec': 10, 'input_tokens': 5, 'output_tokens': 7},
    {'call': 2, 'step': 'acceptance', 'requested': 'opus', 'ok': true, 'turns': 2, 'sec': 20, 'input_tokens': null, 'output_tokens': null},
  ],
  'calls_count': 2,
  'turns': 5,
  'model_sec': 30,
  'tokens': tokens ? {'input': 5, 'output': 7} : null,
};

extension on WidgetTester {
  /// 반복 애니메이션 때문에 pumpAndSettle 을 쓰지 못한다. 탭 전환이 끝날 만큼만 돌린다
  Future<void> pumpAndSettleBounded() async {
    for (var i = 0; i < 6; i++) {
      await this.pump(const Duration(milliseconds: 100));
    }
  }
}

void _integrationCases() {
  testWidgets('사무실을 열었다 닫아도 작업 상세가 비지 않는다', (tester) async {
    final f = world()..jobs['job-7'] = job();
    final c = await pump(tester, f, still: true);
    await tester.tap(find.text('일감 7').first);
    await tester.runAsync(() async {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    });
    await tester.pump();
    expect(find.byType(JobDetail), findsOneWidget);
    final office = OfficeController(c);
    await tester.runAsync(() async {
      await office.open();
      office.close();
    });
    await tester.pump();
    expect(find.byType(JobDetail), findsOneWidget);
    expect(find.textContaining('#7 일감 7'), findsWidgets);
    // 통합 브랜치에서 PR 주소는 «성능» 탭으로 옮겼다(11/08 시안). 그 탭에서 내용이 남았는지 본다
    await tester.tap(find.text('성능'));
    await tester.pumpAndSettleBounded();
    expect(find.textContaining('https://example.invalid/pr/1'), findsOneWidget);
    office.dispose();
  });

  testWidgets('시작 전 이슈를 눌러도 터지지 않고 자세히로 가지 않는다', (tester) async {
    final f = world(issues: [
      {...issue(8, 'job-8', 'queued'), 'job': null, 'after': [7], 'attempts': 0, 'started_at': null},
    ]);
    final c = await pump(tester, f, still: true);
    await c.open();
    await tester.pump();
    await tester.tap(find.textContaining('#7 합친 뒤 시작').first);
    await tester.pump();
    expect(tester.takeException(), isNull);
    expect(find.text('자동화 작업'), findsOneWidget);
  });

  testWidgets('대기 이슈가 대기 열에 앞 이슈와 함께 보인다', (tester) async {
    final f = world(issues: [
      {...issue(8, 'job-8', 'queued'), 'job': null, 'after': [7], 'attempts': 0, 'started_at': null},
    ]);
    final c = await pump(tester, f, still: true);
    await c.open();
    await tester.pump();
    expect(find.textContaining('#7 합친 뒤 시작'), findsWidgets);
  });

  testWidgets('합치기 단계가 막대에 보인다', (tester) async {
    final f = world(issues: [
      {...issue(7, 'job-7', 'running', step: 'integrate', now: '통합 브랜치에 합쳐 시험하는 중', done: ['design', 'acceptance', 'implement', 'test', 'review', 'qa']), 'integrating': true},
    ]);
    final c = await pump(tester, f, still: true);
    await c.open();
    await tester.pump();
    expect(find.text('합치기'), findsWidgets);
    expect(find.textContaining('통합 브랜치에 합쳐 시험하는 중'), findsWidgets);
  });

  testWidgets('옛 실행은 합치기 칸과 통합 줄을 보이지 않는다', (tester) async {
    final c = await pump(tester, world(), still: true);
    await c.open();
    await tester.pump();
    expect(find.text('합치기'), findsNothing);
    expect(find.byKey(const Key('integration-line')), findsNothing);
  });

  testWidgets('통합 줄이 합친 수와 맡은 수와 지금 합치는 이슈를 보인다', (tester) async {
    final f = world();
    f.run!['integration'] = {'branch': 'auto/r1', 'merged': [5, 6], 'merging': 7, 'total': 4, 'pr': null};
    final c = await pump(tester, f, still: true);
    await c.open();
    await tester.pump();
    final line = find.byKey(const Key('integration-line'));
    expect(line, findsOneWidget);
    expect(find.descendant(of: line, matching: find.textContaining('auto/r1')), findsOneWidget);
    expect(find.descendant(of: line, matching: find.textContaining('2 / 4')), findsOneWidget);
    expect(find.descendant(of: line, matching: find.textContaining('#7')), findsOneWidget);
  });

  testWidgets('통합 줄이 PR 과 먼저 볼 문제를 보인다', (tester) async {
    final f = world();
    f.run!['integration'] = {'branch': 'auto/r1', 'merged': [5], 'merging': null, 'total': 1, 'pr': 'https://example.invalid/pull/3', 'final_failed': ['이슈 #5 실패'], 'review': '표에 키가 없다', 'main_conflict': false};
    final c = await pump(tester, f, still: true);
    await c.open();
    await tester.pump();
    final line = find.byKey(const Key('integration-line'));
    expect(find.descendant(of: line, matching: find.textContaining('pull/3')), findsOneWidget);
    expect(find.descendant(of: line, matching: find.textContaining('확인할 문제 2')), findsOneWidget);
  });

  testWidgets('건너뛴 이슈가 내가 볼 것에 이유와 보인다', (tester) async {
    final f = world(issues: [
      {...issue(8, 'job-8', 'skipped'), 'job': null, 'status': 'skipped', 'reason': '앞 이슈 #7 이 완료되지 않았다', 'attempts': 0, 'started_at': null},
    ]);
    final c = await pump(tester, f, still: true);
    await c.open();
    await tester.pump();
    expect(find.textContaining('건너뜀'), findsWidgets);
    expect(find.textContaining('앞 이슈 #7'), findsWidgets);
    await tester.runAsync(() => c.setView('b'));
    await tester.pump();
    expect(find.descendant(of: find.byKey(const Key('board-column-2')), matching: find.textContaining('일감 8')), findsOneWidget);
  });

  testWidgets('좁은 창에서도 통합 줄이 넘치지 않는다', (tester) async {
    final f = world();
    f.run!['integration'] = {'branch': 'auto/20261107-032637-b30f', 'merged': [5, 6], 'merging': 7, 'total': 8, 'pr': 'https://github.com/o/r/pull/123', 'final_failed': ['x'], 'review': '', 'main_conflict': true};
    final c = await pump(tester, f, still: true);
    tester.view.physicalSize = const Size(700, 800);
    await c.open();
    await tester.pump();
    expect(tester.takeException(), isNull);
  });
}

