import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/header.dart';
import 'package:agent_desktop/ui/automation/home_view.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'automation_controller_test.dart' show FakeAutomation;

/// 자동화 홈 네 칸(11/11 설계 2-2)
Map<String, dynamic> full() => {
      'todo': [
        {'kind': 'merge', 'repo': 'me/trial', 'at': '2026-11-09T13:33:00', 'title': 'PR #139', 'reason': 'main 에 병합할지 정해 주세요', 'run': 'r9', 'main_conflict': true},
        {'kind': 'judge', 'repo': 'me/trial', 'at': '2026-11-09T13:33:00', 'title': '#124 고양이 자리', 'reason': '포기한 작업이에요', 'run': 'r9', 'job': 'job-124'},
        {'kind': 'direction', 'repo': 'me/voyage', 'at': '2026-11-10T09:00:00', 'title': '사무실 옮기기', 'reason': '두 번 실패했다', 'direction': 'd1'},
      ],
      'running': [
        {'repo': 'me/voyage', 'kind': 'bundle', 'issues': 3, 'started_at': '2026-11-11T09:00:00', 'phase': null,
         'counts': {'merged': 1, 'gave_up': 0, 'blocked': 0, 'skipped': 0}, 'run': 'r10'},
      ],
      'queue': [
        {'repo': 'me/voyage', 'entry': 'e1', 'kind': 'bundle', 'state': 'waiting', 'issues': [68, 69], 'title': '', 'ahead': 0},
        {'repo': 'me/voyage', 'entry': 'e2', 'kind': 'direction', 'state': 'decision', 'issues': [], 'title': '사무실 옮기기', 'ahead': null},
      ],
      'recent': [
        {'run': 'r9', 'repo': 'me/trial', 'at': '2026-11-09T13:33:00', 'counts': {'merged': 5, 'gave_up': 2, 'blocked': 0, 'skipped': 1}, 'merged': true},
      ],
    };

class Calls {
  final opened = <String>[], judged = <String>[];
  int progress = 0, assign = 0, direction = 0;
}

Future<(AutomationController, Calls, FakeAutomation)> pumpHome(WidgetTester tester, Map<String, dynamic> data, {double width = 1400}) async {
  tester.view.physicalSize = Size(width, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final f = FakeAutomation()..homeData = data;
  final c = AutomationController(f.client);
  addTearDown(c.dispose);
  await tester.runAsync(c.open);
  final calls = Calls();
  Widget header(String? subtitle, List<Widget> trailing) => AutomationHeader(tab: 'home', onTab: (_) {}, subtitle: subtitle, trailing: trailing);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: Scaffold(
      body: AutomationHome(
        ctrl: c,
        header: header,
        onOpenRun: calls.opened.add,
        onJudge: calls.judged.add,
        onProgress: () => calls.progress++,
        onAssign: () => calls.assign++,
        onNewDirection: () => calls.direction++,
      ),
    ),
  ));
  await tester.pump();
  return (c, calls, f);
}

void main() {
  testWidgets('네 칸이 순서대로 보인다', (tester) async {
    await pumpHome(tester, full());
    final titles = ['내가 할 일', '지금 도는 것', '대기열', '최근 끝난 것'];
    final tops = [for (final t in titles) tester.getTopLeft(find.text(t))];
    expect(tops[0].dy, lessThan(tops[2].dy));
    expect(tops[1].dy, lessThan(tops[3].dy));
    expect(tops[0].dx, lessThan(tops[1].dx), reason: '넓은 창에서는 두 줄 두 칸');
    expect(find.text('main 에 병합 승인'), findsOneWidget);
    expect(find.text('포기한 작업 판단'), findsOneWidget);
    expect(find.text('방향 결정'), findsOneWidget);
    expect(find.text('main 과 충돌 있음'), findsOneWidget);
  });

  testWidgets('칸이 비면 한 줄만 남긴다', (tester) async {
    await pumpHome(tester, {'todo': [], 'running': [], 'queue': [], 'recent': []});
    for (final t in ['할 일이 없어요', '지금 도는 것이 없어요', '대기열이 비어 있어요', '끝난 실행이 없어요']) {
      expect(find.text(t), findsOneWidget);
    }
  });

  testWidgets('결정 대기 방향은 대기열 칸에 안내와 함께 보인다', (tester) async {
    await pumpHome(tester, full());
    expect(find.text('결정 대기 — 내가 할 일에서 결정하면 다시 차례가 와요'), findsOneWidget);
    expect(find.text('#68 · #69'), findsOneWidget);
    expect(find.textContaining('앞 작업이 끝나면 시작'), findsOneWidget);
  });

  testWidgets('빼기를 누르면 그 묶음을 대기열에서 뺀다', (tester) async {
    final (_, _, f) = await pumpHome(tester, full());
    expect(find.text('빼기'), findsOneWidget, reason: '결정 대기 방향에는 빼기가 없다');
    await tester.tap(find.text('빼기'));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
    expect(f.posted.last, {'path': '/automation/queue/me--voyage/e1', 'method': 'DELETE'});
  });

  testWidgets('할 일의 열기는 종류마다 맞는 화면을 부른다', (tester) async {
    final (_, calls, f) = await pumpHome(tester, full());
    final opens = find.text('열기');
    expect(opens, findsNWidgets(3));
    await tester.tap(opens.at(0));
    await tester.tap(opens.at(1));
    await tester.tap(opens.at(2));
    expect(calls.opened, ['r9']);
    expect(calls.judged, ['job-124']);
    expect(calls.progress, 1);
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
    expect(f.asked, contains('/automation/directions/d1'), reason: '그 방향의 카드를 진행 탭에 보인다');
    await tester.tap(find.text('진행 보기'));
    expect(calls.progress, 2);
    await tester.tap(find.text('기록에서 보기'));
    expect(calls.opened, ['r9', 'r9']);
  });

  testWidgets('머리의 이슈 맡기기와 새 방향', (tester) async {
    final (_, calls, _) = await pumpHome(tester, full());
    await tester.tap(find.byKey(const Key('assign-open')));
    await tester.tap(find.byKey(const Key('new-direction')));
    expect((calls.assign, calls.direction), (1, 1));
  });

  testWidgets('할 일은 다섯 줄까지 보이고 나머지는 펼쳐 본다', (tester) async {
    final data = full();
    data['todo'] = [
      for (var i = 0; i < 8; i++)
        {'kind': 'judge', 'repo': 'me/trial', 'at': '2026-11-09T13:33:00', 'title': '#${100 + i} 일', 'reason': '포기한 작업이에요', 'run': 'r9', 'job': 'job-$i'},
    ];
    await pumpHome(tester, data);
    expect(find.text('열기'), findsNWidgets(5));
    await tester.tap(find.text('나머지 3개 더 보기'));
    await tester.pump();
    expect(find.text('열기'), findsNWidgets(8));
  });

  testWidgets('할 일이 많아도 네 칸이 한 화면에 들어온다', (tester) async {
    final data = full();
    data['todo'] = [
      for (var i = 0; i < 18; i++)
        {'kind': 'judge', 'repo': 'me/trial', 'at': '2026-11-09T13:33:00', 'title': '#${100 + i} 일', 'reason': '포기한 작업이에요', 'run': 'r9', 'job': 'job-$i'},
    ];
    await pumpHome(tester, data);
    expect(tester.getBottomLeft(find.text('기록에서 보기')).dy, lessThan(1000));
  });

  testWidgets('차례를 기다리는 묶음과 멈춘 묶음을 알아볼 수 있다(최종 검토 2 · 4)', (tester) async {
    final data = full();
    data['running'] = [
      {'repo': 'me/voyage', 'kind': 'bundle', 'issues': 1, 'started_at': null, 'phase': 'waiting_lock', 'counts': null, 'run': null, 'entry': 'e9'},
    ];
    data['queue'] = [
      {'repo': 'me/voyage', 'entry': 'e3', 'kind': 'bundle', 'state': 'failed', 'issues': [70], 'title': '', 'ahead': null, 'error': 'gh 로그인 풀림'},
    ];
    await pumpHome(tester, data);
    expect(find.textContaining('다른 실행이 끝나기를 기다리는 중'), findsOneWidget);
    expect(find.text('세 번 실패해 멈췄어요 — gh 로그인 풀림'), findsOneWidget);
    expect(find.text('빼기'), findsOneWidget);
  });

  testWidgets('좁은 창에서는 한 줄로 쌓이고 넘치지 않는다', (tester) async {
    await pumpHome(tester, full(), width: 390);
    expect(tester.takeException(), isNull);
    expect(tester.getTopLeft(find.text('지금 도는 것')).dy, greaterThan(tester.getTopLeft(find.text('내가 할 일')).dy));
  });

  group('앱을 끄면서 멈춘 작업(11/13)', () {
    Map<String, dynamic> held({List<Map<String, dynamic>>? issues, int interrupted = 1}) => {
          ...full(),
          'held': [
            {
              'repo': 'me/voyage',
              'reason': 'app_exit',
              'at': DateTime(2026, 11, 13, 14, 5).millisecondsSinceEpoch / 1000,
              'issues': issues ?? [
                {'number': 68, 'title': '고양이 자리', 'job': 'issue-68-a', 'now': '구현하는 중'},
              ],
              'interrupted': interrupted,
              'waiting': 2,
            },
          ],
        };

    testWidgets('멈춘 작업이 없으면 카드를 그리지 않는다', (tester) async {
      await pumpHome(tester, full());
      expect(find.byKey(const Key('held-card')), findsNothing);
    });

    testWidgets('맨 위에 저장소 · 멈춘 시각 · 끊긴 이슈와 단계를 보인다', (tester) async {
      await pumpHome(tester, held());
      expect(find.byKey(const Key('held-card')), findsOneWidget);
      expect(find.text('앱을 끄면서 멈춘 작업'), findsOneWidget);
      expect(tester.getTopLeft(find.text('앱을 끄면서 멈춘 작업')).dy, lessThan(tester.getTopLeft(find.text('내가 할 일')).dy));
      expect(find.textContaining('me/voyage'), findsWidgets);
      expect(find.textContaining('11-13 14:05 에 멈춤'), findsOneWidget);
      expect(find.textContaining('#68 고양이 자리 — 구현하는 중'), findsOneWidget);
    });

    testWidgets('세 단추가 호스트에 이어서 · 처음부터 · 빼기를 보낸다', (tester) async {
      final (_, _, f) = await pumpHome(tester, held());
      await tester.tap(find.byKey(const Key('held-resume-me/voyage')));
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
      await tester.tap(find.byKey(const Key('held-fresh-me/voyage')));
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
      await tester.tap(find.byKey(const Key('held-discard-me/voyage')));
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
      expect(f.posted, [
        {'path': '/automation/queues/release', 'body': {'slug': 'me/voyage', 'fresh': false}},
        {'path': '/automation/queues/release', 'body': {'slug': 'me/voyage', 'fresh': true}},
        {'path': '/automation/queues/discard', 'body': {'slug': 'me/voyage'}},
      ]);
    });

    testWidgets('보내는 동안 단추를 막아 두 번 눌러도 한 번만 보낸다(최종 검토 3)', (tester) async {
      final (_, _, f) = await pumpHome(tester, held());
      final wait = Completer<void>();
      f.holds['/automation/queues/release'] = wait;
      await tester.tap(find.byKey(const Key('held-fresh-me/voyage')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('held-fresh-me/voyage')), warnIfMissed: false);
      await tester.tap(find.byKey(const Key('held-resume-me/voyage')), warnIfMissed: false);
      await tester.pump();
      expect(tester.widget<OutlinedButton>(find.byKey(const Key('held-fresh-me/voyage'))).onPressed, isNull);
      wait.complete();
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
      await tester.pump();
      expect(f.posted.where((p) => p['path'] == '/automation/queues/release').length, 1);
    });

    testWidgets('호스트가 거절하면 이유를 카드에 보인다', (tester) async {
      final (_, _, f) = await pumpHome(tester, held());
      f.postStatus = 409;
      f.postDetail = '이 저장소 대기열은 멈춰 있지 않다';
      await tester.tap(find.byKey(const Key('held-resume-me/voyage')));
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
      await tester.pump();
      expect(find.textContaining('이 저장소 대기열은 멈춰 있지 않다'), findsOneWidget);
      expect(tester.widget<FilledButton>(find.byKey(const Key('held-resume-me/voyage'))).onPressed, isNotNull);
    });

    testWidgets('끊긴 이슈가 없으면 «처음부터 다시» · «빼기» 를 감춘다', (tester) async {
      await pumpHome(tester, held(issues: [], interrupted: 0));
      expect(find.byKey(const Key('held-resume-me/voyage')), findsOneWidget);
      expect(find.byKey(const Key('held-fresh-me/voyage')), findsNothing);
      expect(find.byKey(const Key('held-discard-me/voyage')), findsNothing);
    });
  });

  group('GitHub 와 맞추기(11/13)', () {
    Map<String, dynamic> checked({List<Map<String, dynamic>>? hidden, Map<String, String>? repos, num? at}) => {
          ...full(),
          'todo': [
            ...(full()['todo'] as List),
            {'kind': 'pending', 'repo': 'me/voyage', 'at': null, 'title': '#69 scene.js 시험', 'reason': '판단할 작업 기록이 없어요. GitHub 에서 확인해 주세요',
             'url': 'https://github.com/me/voyage/issues/69', 'main_conflict': false},
          ],
          'hidden': hidden ??
              [
                {'kind': 'judge', 'repo': 'me/trial', 'title': '#125 자판기', 'reason': '방향이 거둬들였어요'},
                {'kind': 'merge', 'repo': 'me/trial', 'title': 'PR #130', 'reason': 'PR 이 닫혔거나 병합됐어요'},
              ],
          'checked': {'at': at ?? DateTime(2026, 11, 13, 14, 5).millisecondsSinceEpoch / 1000, 'repos': repos ?? {'me/trial': 'ok', 'me/voyage': 'ok'}},
        };

    testWidgets('기록이 모르는 확인대기 이슈는 «확인 필요» 와 «GitHub 에서 열기» 로 보인다', (tester) async {
      await pumpHome(tester, checked());
      expect(find.text('확인 필요'), findsOneWidget);
      expect(find.textContaining('#69 scene.js 시험'), findsOneWidget);
      expect(find.text('GitHub 에서 열기'), findsOneWidget);
    });

    testWidgets('GitHub 기준 시각과 뺀 개수를 보이고, 누르면 뺀 것과 이유가 펼쳐진다', (tester) async {
      await pumpHome(tester, checked());
      expect(find.textContaining('GitHub 기준 14:05'), findsOneWidget);
      expect(find.text('이미 끝나 뺀 것 2개'), findsOneWidget);
      expect(find.textContaining('방향이 거둬들였어요'), findsNothing);
      await tester.tap(find.byKey(const Key('gh-hidden-toggle')));
      await tester.pump();
      expect(find.textContaining('#125 자판기 · 방향이 거둬들였어요'), findsOneWidget);
      expect(find.textContaining('PR #130 · PR 이 닫혔거나 병합됐어요'), findsOneWidget);
    });

    testWidgets('«GitHub 와 맞춰 보기» 는 기억을 버리고 다시 읽는다', (tester) async {
      final (_, _, f) = await pumpHome(tester, checked());
      f.asked.clear();
      await tester.tap(find.byKey(const Key('gh-check')));
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
      await tester.pump();
      expect(f.asked, contains('/automation/home?refresh=1'));
    });

    testWidgets('GitHub 를 못 읽은 저장소는 이유를 보인다', (tester) async {
      await pumpHome(tester, checked(repos: {'me/trial': 'gh 실패: 로그인이 필요하다', 'me/voyage': 'ok'}));
      expect(find.textContaining('GitHub 를 읽지 못한 저장소: me/trial'), findsOneWidget);
    });

    testWidgets('아직 맞춰 보지 않았으면 그렇게 알린다', (tester) async {
      await pumpHome(tester, {...full(), 'hidden': [], 'checked': {'at': null, 'repos': {}}});
      expect(find.textContaining('GitHub 와 아직 맞춰 보지 않았어요'), findsOneWidget);
    });
  });
}
