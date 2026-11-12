import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/automation_page.dart';
import 'package:agent_desktop/ui/automation/job_detail.dart';
import 'package:agent_desktop/ui/automation/job_logs.dart';
import 'package:agent_desktop/ui/automation/review_view.dart' show splitSections;
import 'package:agent_desktop/ui/automation/stage_bar.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'automation_controller_test.dart' show FakeAutomation;

/// 시안 «끝난 뒤» · «기록 탭» · «이슈 로그» 와 11/08 숫자 버그.

const pr = 'https://github.com/me/repo/pull/5';

Map<String, dynamic> row(int n, String state, {String? status, String? job, String title = '일감', int attempts = 1}) => {
  'number': n,
  'job': job ?? 'job-$n',
  'title': '$title $n',
  'state': state,
  'status': status,
  'attempts': attempts,
  'current': null,
  'now': '',
  'done_steps': const <String>[],
  'started_at': '2026-11-06T10:00:00',
  'ended_at': null,
};

FakeAutomation finished({String me = 'me', Map<String, dynamic>? merge}) {
  final f = FakeAutomation()
    ..summary = {'running': 0, 'waiting': 2, 'latest': 'r1', 'counts': {'merged': 1, 'gave_up': 1, 'blocked': 0, 'skipped': 1}, 'review': true}
    ..run = {
      'id': 'r1',
      'repo': 'me/repo',
      'status': 'done',
      'alive': false,
      'has_report': true,
      'issues': [row(20, 'done', status: 'done'), row(24, 'waiting', status: 'gave_up', attempts: 3), {...row(21, 'skipped', status: 'skipped', attempts: 0), 'job': null}],
    };
  f.reviews['r1'] = review(merge: merge);
  f.prs['r1'] = {'url': pr, 'state': 'OPEN', 'draft': true, 'head': 'abc1234', 'me': me, 'owner': 'me', 'is_owner': me == 'me'};
  f.reports['r1'] = '# 자동화 실행 보고서\n\n## 결론\n\n합침 1 · 포기 1\n\n| 이슈 | 결과 |\n|---|---|\n| #20 | 완료 |\n';
  f.jobs['job-24'] = {
    'job': 'job-24', 'state': 'waiting', 'status': 'gave_up', 'attempts': 3, 'calls': [], 'calls_count': 0, 'turns': 0, 'model_sec': 0, 'tokens': null,
    'progress': [
      {'at': '2026-11-06T10:00:40', 'step': 'qa', 'attempt': 1, 'ok': false, 'note': 'QA 실패: 5개'},
    ],
  };
  f.jobs['job-20'] = {...f.jobs['job-24']!, 'job': 'job-20', 'status': 'done', 'progress': []};
  return f;
}

Map<String, dynamic> review({Map<String, dynamic>? merge, String owner = 'me'}) => {
  'run': 'r1',
  'repo': 'me/repo',
  'status': 'done',
  'alive': false,
  'branch': 'auto/r1',
  'pr': pr,
  'tip': 'abc1234',
  'issues': [
    {...row(20, 'done', status: 'done', title: '비행 물리', attempts: 3), 'problems': 2, 'merged': true},
    {...row(24, 'waiting', status: 'gave_up', title: '실사 그래픽', attempts: 3), 'problems': 3, 'reason': '인수 시험 실패 1개'},
    {...row(21, 'skipped', status: 'skipped', title: '먼 별계', attempts: 0), 'job': null, 'reason': '앞 이슈 #24 가 합쳐지지 않았다'},
  ],
  'counts': {'merged': 1, 'gave_up': 1, 'blocked': 0, 'skipped': 1},
  'merge': merge,
  'owner': owner,
  'method': 'merge',
  'final_failed': [],
  'main_conflict': false,
  'review_note': '',
  'report': '# 보고서',
  'direction': null,
};

Future<AutomationController> open(WidgetTester tester, FakeAutomation f, {Size size = const Size(1400, 900)}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final c = AutomationController(f.client);
  addTearDown(c.dispose);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: MediaQuery(data: MediaQueryData(size: size, disableAnimations: true), child: Scaffold(body: AutomationPage(ctrl: c))),
  ));
  await settle(tester);
  // 11/11: 처음 화면이 홈이다. 진행 탭으로 가고, 끝난 실행이면 사람이 «마지막 실행 보기» 를 눌러 끝난 뒤 화면을 연다
  await tester.tap(find.byKey(const Key('tab-progress')));
  await settle(tester);
  final last = find.text('마지막 실행 보기');
  if (last.evaluate().isNotEmpty) {
    await tester.tap(last);
    await settle(tester);
  }
  return c;
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 3; i++) {
    await tester.runAsync(() async {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    });
    await tester.pump();
  }
}

Future<void> pick(WidgetTester tester, Key dropdown, String item) async {
  await tester.tap(find.byKey(dropdown));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
  await tester.tap(find.text(item).last);
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
}

void main() {
  group('11/08 숫자 버그', () {
    testWidgets('합친 이슈는 옛 호스트 값이어도 칸반 끝남 열에 들어간다', (tester) async {
      final f = FakeAutomation()
        ..view = 'b'
        ..run = {
          'id': 'r1',
          'repo': 'me/repo',
          'status': 'running',
          'alive': true,
          'issues': [row(7, 'waiting', status: 'done'), row(8, 'waiting', status: 'gave_up'), row(9, 'done', status: 'done')],
        };
      await open(tester, f);
      final done = find.byKey(const Key('board-column-3'));
      final mine = find.byKey(const Key('board-column-2'));
      expect(find.descendant(of: done, matching: find.text('일감 7')), findsOneWidget);
      expect(find.descendant(of: done, matching: find.text('일감 9')), findsOneWidget);
      expect(find.descendant(of: mine, matching: find.text('일감 8')), findsOneWidget);
      expect(find.descendant(of: mine, matching: find.text('일감 7')), findsNothing);
    });

    testWidgets('목록의 내가 볼 것은 포기 막힘 건너뜀만 센다', (tester) async {
      final f = FakeAutomation()
        ..run = {
          'id': 'r1',
          'status': 'running',
          'alive': true,
          'issues': [row(7, 'waiting', status: 'done'), row(8, 'waiting', status: 'gave_up'), row(10, 'running')],
        };
      await open(tester, f);
      expect(find.text('내가 볼 것  1'), findsOneWidget);
      expect(find.text('끝남  1'), findsOneWidget);
    });
  });

  group('끝난 뒤', () {
    testWidgets('끝난 실행이면 지금 탭이 끝난 뒤 화면이다', (tester) async {
      await open(tester, finished());
      expect(find.byKey(const Key('review-view')), findsOneWidget);
      expect(find.textContaining('를 main 으로 보내기'), findsOneWidget);
      expect(find.textContaining('auto/r1 를 main 으로 보내기'), findsOneWidget);
      for (final chip in ['#20 합침', '#24 포기', '#21 건너뜀']) {
        expect(find.text(chip), findsOneWidget);
      }
      expect(find.text('내가 볼 것  2'), findsOneWidget);
      expect(find.text('합친 이슈  1'), findsOneWidget);
      expect(find.textContaining('맡긴 이슈 3개를 모두 시도하고 끝났습니다'), findsOneWidget);
    });

    testWidgets('끝난 뒤 화면에서 진행 탭을 눌러도 끝난 실행을 진행 화면으로 그리지 않는다(11/11)', (tester) async {
      await open(tester, finished());
      await tester.tap(find.byKey(const Key('tab-progress')));
      await settle(tester);
      expect(find.byKey(const Key('review-view')), findsNothing);
      expect(find.byKey(const Key('automation-list')), findsNothing);
      expect(find.text('지금 도는 실행이 없어요'), findsOneWidget);
    });

    testWidgets('승인하고 병합은 고른 방식과 본 커밋을 보낸다', (tester) async {
      final f = finished()..postReply = {'method': 'squash', 'commit': 'abc1234', 'at': '2026-11-08T20:00:00'};
      await open(tester, f);
      await pick(tester, const Key('merge-method'), 'squash');
      await tester.tap(find.byKey(const Key('merge-button')));
      await tester.pump();
      expect(find.textContaining('abc1234'), findsWidgets);     // 확인 창에 승인할 커밋이 보인다
      f.reviews['r1'] = review(merge: {'method': 'squash', 'commit': 'abc1234', 'at': '2026-11-08T20:00:00', 'pr': pr});
      await tester.tap(find.text('병합'));
      await settle(tester);
      expect(f.posted.single['path'], '/automation/runs/r1/merge');
      expect(f.posted.single['body'], {'method': 'squash', 'commit': 'abc1234', 'owner_ok': false});
      expect(find.textContaining('병합함'), findsOneWidget);
      expect(find.byKey(const Key('merge-button')), findsNothing);
    });

    testWidgets('주인이 아니면 소유자 확인을 표시해야 병합 단추가 켜진다', (tester) async {
      await open(tester, finished(me: 'other'));
      expect(find.textContaining('주인(me)'), findsOneWidget);
      FilledButton button() => tester.widget<FilledButton>(find.byKey(const Key('merge-button')));
      expect(button().onPressed, isNull);
      await tester.tap(find.byKey(const Key('owner-ok')));
      await tester.pump();
      expect(button().onPressed, isNotNull);
    });

    testWidgets('병합이 거절되면 이유를 보인다', (tester) async {
      final f = finished()
        ..postStatus = 409
        ..postDetail = '승인한 커밋과 PR 의 마지막 커밋이 다르다';
      await open(tester, f);
      await tester.tap(find.byKey(const Key('merge-button')));
      await tester.pump();
      await tester.tap(find.text('병합'));
      await settle(tester);
      expect(find.textContaining('승인한 커밋과 PR 의 마지막 커밋이 다르다'), findsOneWidget);
    });

    testWidgets('PR 상태를 못 읽으면 병합 단추가 꺼지고 이유가 보인다', (tester) async {
      final f = finished();
      f.prs.remove('r1');
      await open(tester, f);
      expect(tester.widget<FilledButton>(find.byKey(const Key('merge-button'))).onPressed, isNull);
      expect(find.textContaining('PR 상태를 읽지 못했'), findsOneWidget);
    });

    testWidgets('PR 의 마지막 커밋이 기록과 다르면 막는다', (tester) async {
      final f = finished();
      f.prs['r1'] = {...f.prs['r1']!, 'head': 'fff9999'};
      await open(tester, f);
      expect(tester.widget<FilledButton>(find.byKey(const Key('merge-button'))).onPressed, isNull);
      expect(find.textContaining('실행이 남긴 커밋'), findsOneWidget);
    });

    testWidgets('요청을 적어 다시 시도는 요청과 횟수를 보낸다', (tester) async {
      final f = finished()..postReply = {'how': 'recorded'};
      await open(tester, f);
      await tester.tap(find.byKey(const Key('retry-24')));
      await tester.pump();
      await tester.enterText(find.byKey(const Key('retry-note')), '시험을 먼저 고쳐 줘');
      await pick(tester, const Key('retry-attempts'), '5회 더');
      await tester.tap(find.byKey(const Key('retry-send')));
      await settle(tester);
      expect(f.posted.single['path'], '/automation/jobs/job-24/retry');
      expect(f.posted.single['body'], {'note': '시험을 먼저 고쳐 줘', 'attempts': 5});
      expect(find.textContaining('요청을 남겼어요'), findsOneWidget);
    });

    testWidgets('이슈 줄의 로그 단추는 그 이슈의 로그를 연다', (tester) async {
      final f = finished()
        ..problemRows = [
          {'n': 0, 'at': '2026-11-06T10:00:40', 'kind': 'qa_unknown', 'step': 'qa', 'attempt': 1, 'summary': 'QA 실패: 5개', 'call': null, 'handled': ''},
        ];
      await open(tester, f);
      await tester.tap(find.byKey(const Key('log-24')));
      await settle(tester);
      expect(find.byType(JobDetail), findsOneWidget);
      expect(find.text('#24 실사 그래픽 24'), findsOneWidget);
      expect(f.asked, contains('/automation/jobs/job-24'));
      await tester.tap(find.text('끝난 뒤 화면으로 돌아가기'));
      await settle(tester);
      expect(find.byKey(const Key('review-view')), findsOneWidget);
    });

    testWidgets('메뉴를 다시 누르면 이슈 상세를 닫고 맨 위 화면으로 돌아간다', (tester) async {
      // 11/09: 이슈 상세에서 왼쪽 «자동화 작업»을 눌러도 상세가 그대로 남았다
      final f = finished();
      final c = await open(tester, f);
      await tester.tap(find.byKey(const Key('log-24')));
      await settle(tester);
      expect(find.byType(JobDetail), findsOneWidget);
      await tester.pumpWidget(MaterialApp(
        theme: buildTheme(Brightness.light),
        home: MediaQuery(
          data: const MediaQueryData(size: Size(1400, 900), disableAnimations: true),
          child: Scaffold(body: AutomationPage(ctrl: c, reopened: 1)),
        ),
      ));
      await settle(tester);
      expect(find.byType(JobDetail), findsNothing);
      expect(find.byKey(const Key('automation-home')), findsOneWidget);     // 11/11: 맨 위 화면은 홈이다
      expect(tester.takeException(), isNull);
    });

    testWidgets('실행 보고서는 마크다운을 그려서 보인다', (tester) async {
      await open(tester, finished());
      await tester.tap(find.text('실행 보고서'));
      await settle(tester);
      expect(find.byType(MarkdownBody), findsWidgets);     // 시안처럼 «## » 절마다 카드 하나
      expect(find.textContaining('## 결론'), findsNothing);
      expect(find.text('결론'), findsOneWidget);
    });

    testWidgets('좁은 창에서도 끝난 뒤 화면이 넘치지 않는다', (tester) async {
      await open(tester, finished(me: 'other'), size: const Size(760, 800));
      expect(tester.takeException(), isNull);
    });
  });

  group('사람 판단', () {
    // 11/09 실시험 3: 사람 눈엔 허용 범위일 수 있는 작업이 포기됐는데 앱에서 원본과 나란히 보고 정할 곳이 없었다(사용자)
    final png = base64Decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==');

    Map<String, dynamic> judgeData({bool can = true}) => {
          'job': 'job-24', 'number': 24, 'title': '실사 그래픽', 'status': 'gave_up', 'run': 'r1', 'branch': 'job/job-24', 'target': 'auto/r1',
          'compare_url': 'https://github.com/me/repo/compare/auto/r1...job/job-24',
          'refs': ['orig.png'], 'attempt': 3, 'shots': ['office.png'], 'before': <String>[],
          'reasons': [{'step': 'look', 'label': '화면 대조', 'attempt': 3, 'note': '화면 대조 지적: FIX\n고양이 자세가 원본과 다르다'}],
          'files': ['app/lib/cat.dart'], 'decision': null, 'can_decide': can, 'why_not': can ? '' : '방향이 끝난 뒤에 합칠 수 있어요', 'skipped_after': [21],
        };

    FakeAutomation withJudge({bool can = true}) {
      final f = finished();
      f.judges['job-24'] = judgeData(can: can);
      f.imageBytes['job-24/ref/orig.png'] = png;
      f.imageBytes['job-24/shot/office.png'] = png;
      return f;
    }

    testWidgets('포기 줄에서 판단하기를 누르면 원본과 촬영을 나란히 보인다', (tester) async {
      await open(tester, withJudge());
      await tester.tap(find.byKey(const Key('judge-24')));
      await settle(tester);
      expect(find.byKey(const Key('judge-view')), findsOneWidget);
      expect(find.byKey(const Key('judge-ref-orig.png')), findsOneWidget);
      expect(find.byKey(const Key('judge-shot-office.png')), findsOneWidget);
      expect(find.textContaining('화면 대조 · 시도 3'), findsOneWidget);
      expect(find.text('app/lib/cat.dart'), findsOneWidget);
      expect(find.text('GitHub 에서 비교 보기'), findsOneWidget);
      expect(find.textContaining('이 이슈를 기다리다 건너뛴 이슈: #21'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('이대로 합치기는 확인을 받고 보낸다', (tester) async {
      final f = withJudge()..postReply = {'decision': 'merge', 'pr': 'https://github.com/me/repo/pull/99'};
      await open(tester, f);
      await tester.tap(find.byKey(const Key('judge-24')));
      await settle(tester);
      await tester.tap(find.byKey(const Key('judge-merge')));
      await tester.pump();
      expect(find.textContaining('PR 을 열까요?'), findsOneWidget);
      await tester.tap(find.text('PR 열기'));
      await settle(tester);
      expect(f.posted.last, {'path': '/automation/jobs/job-24/judge', 'body': {'decision': 'merge'}});
      await settle(tester);
      await tester.dragUntilVisible(find.textContaining('pull/99'), find.byType(ListView).last, const Offset(0, -300));
      expect(find.textContaining('pull/99'), findsOneWidget);
    });

    testWidgets('버리기도 확인을 받고 보낸다', (tester) async {
      // 최종 검토 4: 작업 폴더가 브랜치를 쓰고 있어 이 PC 의 브랜치는 못 지웠는데 «지웠어요» 만 보였다
      final f = withJudge()..postReply = {'decision': 'discard', 'pr': null, 'local_left': true};
      await open(tester, f);
      await tester.tap(find.byKey(const Key('judge-24')));
      await settle(tester);
      await tester.tap(find.byKey(const Key('judge-discard')));
      await tester.pump();
      expect(find.textContaining('브랜치를 지울까요?'), findsOneWidget);
      await tester.tap(find.text('지우기'));
      await settle(tester);
      expect(f.posted.last['body'], {'decision': 'discard'});
      await settle(tester);
      await tester.dragUntilVisible(find.textContaining('이 PC 의 브랜치는 남아 있어요'), find.byType(ListView).last, const Offset(0, -300));
      expect(find.textContaining('이 PC 의 브랜치는 남아 있어요'), findsOneWidget);
    });

    testWidgets('결정할 수 없으면 단추 대신 이유를 보인다', (tester) async {
      await open(tester, withJudge(can: false));
      await tester.tap(find.byKey(const Key('judge-24')));
      await settle(tester);
      expect(find.text('방향이 끝난 뒤에 합칠 수 있어요'), findsOneWidget);
      expect(find.byKey(const Key('judge-merge')), findsNothing);
      expect(find.byKey(const Key('judge-discard')), findsNothing);
    });

    testWidgets('카드의 이슈 칩에서 판단 화면으로 간다', (tester) async {
      final f = withJudge()
        ..summary = {'running': 0, 'waiting': 1, 'latest': 'r1'}
        ..run = {
          'id': 'r1', 'repo': 'me/repo', 'status': 'running', 'alive': false,
          'issues': [{...row(24, 'waiting', status: 'gave_up', title: '실사 그래픽'), 'job': 'job-24'}],
        }
        ..direction = {
          'id': 'd1', 'text': '사무실', 'status': 'waiting', 'alive': 'dead', 'current': 1, 'chunks': [], 'issues': [], 'notices': [],
          'wait': {'kind': 'switch', 'chunk': 1, 'ask': '정해 주세요', 'issues': [{'number': 24, 'name': '실사 그래픽'}]},
        };
      await open(tester, f);
      await tester.tap(find.byKey(const Key('judge-24')).first);
      await settle(tester);
      expect(find.byKey(const Key('judge-view')), findsOneWidget);
    });

    testWidgets('좁은 창에서도 판단 화면이 넘치지 않는다', (tester) async {
      await open(tester, withJudge(), size: const Size(390, 900));
      await tester.tap(find.byKey(const Key('judge-24')));
      await settle(tester);
      expect(find.byKey(const Key('judge-view')), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  group('기록 탭', () {
    FakeAutomation withHistory() => finished()
      ..history = {
        'repos': ['me/repo', 'me/other'],
        'totals': {'merged': 8, 'tried': 8, 'first_try': 6, 'false_done': 0, 'avg_issue_sec': 840, 'avg_issue_tokens': null, 'human_merged': 2},
        'problems': [
          {'kind': 'qa_test', 'count': 9},
          {'kind': 'denied', 'count': 6},
        ],
        'roles': [
          {'step': 'implement', 'model': 'sonnet', 'calls': 12, 'avg_sec': 174, 'flags': null, 'misjudged': null},
          {'step': 'review', 'model': 'haiku', 'calls': 12, 'avg_sec': 54, 'flags': 4, 'misjudged': 0},
        ],
        'rows': [
          {'kind': 'direction', 'id': 'd1', 'open': 'r2', 'started_at': '2026-11-08T18:25:28', 'text': '배치 저장 API', 'chunks': 1, 'issues': 1, 'merged': 1, 'gave_up': 0,
           'skipped': 0, 'sec': 556, 'tokens': 17653, 'pr': pr, 'result': 'PR 병합 대기', 'bad': false},
          {'kind': 'run', 'id': 'r1', 'open': 'r1', 'started_at': '2026-11-06T08:55:00', 'merged': 0, 'gave_up': 3, 'skipped': 0, 'sec': 1080, 'tokens': null,
           'result': '합친 이슈 없음', 'bad': true},
        ],
      };

    Future<FakeAutomation> openHistory(WidgetTester tester) async {
      final f = withHistory();
      f.reviews['r2'] = {...review(), 'run': 'r2', 'branch': 'auto/dir-d1'};
      await open(tester, f);
      await tester.tap(find.byKey(const Key('tab-history')));
      await settle(tester);
      return f;
    }

    testWidgets('요약 숫자 · 원인 순위 · 역할표 · 지난 실행이 보인다', (tester) async {
      await openHistory(tester);
      expect(find.byKey(const Key('history-view')), findsOneWidget);
      expect(find.text('8 / 8'), findsOneWidget);
      expect(find.text('6개'), findsOneWidget);
      expect(find.text('14분'), findsOneWidget);
      expect(find.text('QA 실패 · 시험 쪽'), findsOneWidget);
      expect(find.text('구현 · sonnet'), findsOneWidget);
      expect(find.text('2.9분'), findsOneWidget);
      expect(find.text('11-08 18:25'), findsOneWidget);
      expect(find.textContaining('배치 저장 API'), findsOneWidget);
      expect(find.text('합친 이슈 없음'), findsOneWidget);
      expect(find.text('사람이 합친 포기'), findsOneWidget);     // 11/09: 판정이 너무 엄했던 건수
      expect(find.text('2건'), findsOneWidget);
    });

    testWidgets('처음에는 최근 30일을 읽고 거르기를 바꾸면 다시 읽는다', (tester) async {
      final f = await openHistory(tester);
      expect(f.asked, contains('/automation/history?days=30'));
      await pick(tester, const Key('history-repo'), 'me/other');
      await settle(tester);
      expect(f.asked.last, '/automation/history?repo=me%2Fother&days=30');
      await pick(tester, const Key('history-days'), '전체');
      await settle(tester);
      expect(f.asked.last, '/automation/history?repo=me%2Fother');
    });

    testWidgets('방향을 열면 덩어리마다 결과가 보이고 다른 덩어리로 옮겨 갈 수 있다', (tester) async {
      // 11/09 실시험 3: 덩어리 6개 · 18개를 합친 방향을 기록에서 열었더니 마지막 덩어리의 2개만 보였다
      final f = withHistory();
      final chunks = [
        {'n': 1, 'title': '뼈대', 'run': 'r1', 'current': false, 'state': 'ran', 'pr': 'https://github.com/me/repo/pull/4',
         'merged': [5, 6], 'gave_up': [], 'blocked': [], 'skipped': [9], 'merged_to_main': true},
        {'n': 2, 'title': '가구', 'run': 'r2', 'current': true, 'state': 'ran', 'pr': pr, 'merged': [7], 'gave_up': [8], 'blocked': [], 'skipped': [],
         'merged_to_main': false},
        {'n': 3, 'title': '마무리', 'run': null, 'current': false, 'state': 'left', 'pr': null, 'merged': [], 'gave_up': [], 'blocked': [],
         'skipped': [], 'merged_to_main': false},
      ];
      const direction = {'id': 'd1', 'text': '배치 저장 API', 'status': 'done', 'report': null, 'merged': 3};
      f.reviews['r2'] = {...review(), 'run': 'r2', 'branch': 'auto/dir-d1', 'chunks': chunks, 'direction': direction};
      f.reviews['r1'] = {...review(), 'chunks': [for (final c in chunks) {...c, 'current': c['n'] == 1}], 'direction': direction};
      await open(tester, f);
      await tester.tap(find.byKey(const Key('tab-history')));
      await settle(tester);
      await tester.tap(find.text('11-08 18:25'));
      await settle(tester);
      expect(find.byKey(const Key('review-chunks')), findsOneWidget);
      expect(find.textContaining('덩어리 3개 중 2개를 했고 합친 이슈는 모두 3개입니다'), findsOneWidget);
      expect(find.text('덩어리 1 · 뼈대'), findsOneWidget);
      expect(find.textContaining('합침 2 · 건너뜀 1 · main 에 병합함'), findsOneWidget);
      expect(find.textContaining('합침 1 · 포기 1 · PR 병합 대기'), findsOneWidget);
      expect(find.textContaining('아직 하지 않음'), findsOneWidget);
      expect(find.textContaining('덩어리 2 · auto/dir-d1 를 main 으로 보내기'), findsOneWidget);
      await tester.tap(find.byKey(const Key('chunk-open-1')));
      await settle(tester);
      expect(f.asked, contains('/automation/runs/r1/review'));
      expect(find.textContaining('덩어리 1 · auto/r1 를 main 으로 보내기'), findsOneWidget);
    });

    // 11/09: 작은 창에서 위쪽 두 상자 때문에 실행 표가 보기 불편할 만큼 작아졌다.
    // 경계 막대의 손잡이로 두 상자를 접고, 표 자리가 모자라면 화면 전체를 스크롤한다(A안).
    double panelsHeight(WidgetTester tester) => tester.getSize(find.byKey(const Key('history-panels'))).height;

    testWidgets('경계 손잡이를 누르면 두 상자가 함께 접히고 다시 누르면 펼쳐진다', (tester) async {
      await openHistory(tester);
      expect(panelsHeight(tester), greaterThan(100));
      expect(find.text('문제 원인 순위 · 역할과 모델'), findsNothing);
      await tester.tap(find.byKey(const Key('history-panels-toggle')));
      await settle(tester);
      expect(panelsHeight(tester), 0);
      expect(find.text('문제 원인 순위 · 역할과 모델'), findsOneWidget);     // 접힌 동안 무엇이 숨었는지 보인다
      expect(find.text('8 / 8'), findsOneWidget);                            // 요약 숫자는 그대로 남는다
      await tester.tap(find.byKey(const Key('history-panels-toggle')));
      await settle(tester);
      expect(panelsHeight(tester), greaterThan(100));
    });

    testWidgets('경계 선은 손잡이 양쪽 두 조각으로 그려 손잡이 뒤로 지나가지 않는다', (tester) async {
      // 11/09 실제 앱: 손잡이가 반투명 유리라 뒤로 지나가는 선이 비쳐 보였다
      await openHistory(tester);
      final grip = tester.getRect(find.byKey(const Key('history-panels-grip')));
      final left = tester.getRect(find.byKey(const Key('history-divider-left')));
      final right = tester.getRect(find.byKey(const Key('history-divider-right')));
      expect(left.right, lessThanOrEqualTo(grip.left));
      expect(right.left, greaterThanOrEqualTo(grip.right));
      expect(left.width, greaterThan(100));
      expect(right.width, greaterThan(100));
    });

    testWidgets('창이 낮아 표 자리가 모자라면 화면 전체를 스크롤하고, 접으면 다시 한 화면에 맞춘다', (tester) async {
      final f = withHistory();
      await open(tester, f, size: const Size(1400, 900));
      await tester.tap(find.byKey(const Key('tab-history')));
      await settle(tester);
      expect(find.byKey(const Key('history-fit')), findsOneWidget);
      expect(find.byKey(const Key('history-scroll')), findsNothing);

      await tester.binding.setSurfaceSize(null);
      tester.view.physicalSize = const Size(1400, 560);
      await settle(tester);
      expect(find.byKey(const Key('history-scroll')), findsOneWidget);
      expect(find.byKey(const Key('history-fit')), findsNothing);

      await tester.tap(find.byKey(const Key('history-panels-toggle')));
      await settle(tester);
      expect(find.byKey(const Key('history-fit')), findsOneWidget);
    });

    testWidgets('화면 전체를 스크롤할 때 표 머리줄은 위에 붙어 남는다', (tester) async {
      final f = withHistory();
      f.history['rows'] = [
        for (var i = 0; i < 20; i++)
          {'kind': 'run', 'id': 'x$i', 'open': null, 'started_at': '2026-11-0${1 + i % 8}T08:00:00', 'merged': 1, 'gave_up': 0, 'skipped': 0, 'sec': 60, 'tokens': null,
           'result': '모두 합침', 'bad': false},
      ];
      await open(tester, f, size: const Size(1400, 560));
      await tester.tap(find.byKey(const Key('tab-history')));
      await settle(tester);
      expect(find.byKey(const Key('history-scroll')), findsOneWidget);
      final view = tester.getRect(find.byKey(const Key('history-body')));
      await tester.drag(find.byKey(const Key('history-body')), const Offset(0, -600));
      await settle(tester);
      final head = tester.getRect(find.byKey(const Key('history-runs-head')));
      expect(head.top, closeTo(view.top, 1));
      expect(find.text('8 / 8').hitTestable(), findsNothing);               // 요약은 위로 지나갔다
    });

    testWidgets('접은 상태는 진행 탭에 다녀와도 남는다', (tester) async {
      await openHistory(tester);
      await tester.tap(find.byKey(const Key('history-panels-toggle')));
      await settle(tester);
      await tester.tap(find.byKey(const Key('tab-progress')));
      await settle(tester);
      await tester.tap(find.byKey(const Key('tab-history')));
      await settle(tester);
      expect(panelsHeight(tester), 0);
    });

    testWidgets('지난 실행을 누르면 그 실행의 끝난 뒤 화면으로 간다', (tester) async {
      final f = await openHistory(tester);
      await tester.tap(find.text('11-08 18:25'));
      await settle(tester);
      expect(find.byKey(const Key('review-view')), findsOneWidget);
      expect(find.textContaining('auto/dir-d1 를 main 으로 보내기'), findsOneWidget);
      expect(f.asked, contains('/automation/runs/r2/review'));
      await tester.tap(find.text('기록으로 돌아가기'));
      await settle(tester);
      expect(find.byKey(const Key('history-view')), findsOneWidget);
    });
  });

  group('이슈 로그', () {
    FakeAutomation withLogs() {
      final f = finished();
      f.problemRows = [
        {'n': 0, 'at': '2026-11-06T10:00:40', 'kind': 'qa_unknown', 'step': 'qa', 'attempt': 1, 'summary': 'QA 실패: 5개', 'call': null, 'handled': ''},
        {'n': 1, 'at': '2026-11-06T10:05:00', 'kind': 'review_fix', 'step': 'review', 'attempt': 2, 'summary': '큰 dt 를 잘라 버린다', 'call': 4, 'handled': ''},
      ];
      f.tools = [
        {'id': 't1', 'event': 'start', 'at': '2026-11-06T10:00:01', 'call': 3, 'step': 'implement', 'tool': 'Write', 'target': 'web/a.js', 'transcript_line': 1},
        {'id': 't1', 'event': 'end', 'ok': true, 'sec': 0.1},
        {'id': 't2', 'event': 'start', 'at': '2026-11-06T10:00:24', 'call': 3, 'step': 'implement', 'tool': 'Bash', 'target': 'git commit'},
        {'id': 't2', 'event': 'end', 'ok': false},
        {'id': 't3', 'event': 'start', 'at': '2026-11-06T10:04:50', 'call': 4, 'step': 'review', 'tool': 'Read', 'target': 'web/b.js', 'transcript_line': 0},
        {'id': 't3', 'event': 'end', 'ok': true, 'sec': 0.2},
      ];
      f.calls['job-24/3/transcript'] = {'hidden': false, 'text': '{"type":"system"}\n{"type":"assistant","text":"web/a.js 를 고친다"}\n', 'truncated': false};
      f.calls['job-24/4/transcript'] = {'hidden': false, 'text': '{"type":"assistant","text":"리뷰 원문"}\n', 'truncated': false};
      return f;
    }

    Future<FakeAutomation> openLogs(WidgetTester tester) async {
      final f = withLogs();
      await open(tester, f);
      await tester.tap(find.byKey(const Key('log-24')));
      await settle(tester);
      return f;
    }

    testWidgets('진행 기록은 긴 지적을 접고 같은 지적을 되풀이하지 않고 포기를 한국어로 쓴다', (tester) async {
      // 11/09 실시험 3 #108: 지적 전문이 줄마다 펼쳐지고 다음 구현 줄에 같은 글이 또 나와 한 화면에 두세 줄만 보였다. 포기 줄은 «give_up» 이었다
      final f = withLogs();
      final long = ['QA 실패: test_fit', for (var k = 1; k <= 12; k++) '판정 이유 $k번째 줄'].join('\n');
      f.problemRows = [];
      f.jobs['job-24'] = {
        ...f.jobs['job-24']!,
        'progress': [
          {'at': '2026-11-06T10:00:40', 'step': 'qa', 'attempt': 1, 'ok': false, 'note': long},
          {'at': '2026-11-06T10:01:00', 'step': 'implement', 'attempt': 2, 'ok': true, 'note': long},
          {'at': '2026-11-06T10:09:00', 'step': 'give_up', 'attempt': 3, 'ok': false, 'note': long},
          {'at': '2026-11-06T10:09:03', 'step': 'submit', 'attempt': 3, 'ok': null, 'note': 'gave_up'},
        ],
      };
      await open(tester, f);
      await tester.tap(find.byKey(const Key('log-24')));
      await settle(tester);
      await tester.tap(find.text('진행 기록'));
      await settle(tester);
      expect(find.text('give_up'), findsNothing);
      expect(find.text('gave_up'), findsNothing);     // 보고 줄의 결과도 한국어로
      expect(find.text('결과: 포기'), findsOneWidget);
      expect(find.text('포기'), findsOneWidget);
      expect(find.textContaining('판정 이유 12번째 줄'), findsNothing);     // 접혀 있다
      expect(find.textContaining('판정 이유 3번째 줄'), findsOneWidget);     // 첫 줄들은 첫 지적에서만 보인다
      expect(find.text('시도 1 · QA 지적을 받아 다시 고쳤다'), findsOneWidget);
      expect(find.text('시도 1 · QA 지적과 같다'), findsOneWidget);
      await tester.tap(find.byKey(const Key('note-more-0')));
      await settle(tester);
      expect(find.textContaining('판정 이유 12번째 줄'), findsOneWidget);
    });

    testWidgets('탭이 진행 기록 도구 문제 원문 성능이고 문제가 있으면 문제 탭으로 연다', (tester) async {
      await openLogs(tester);
      for (final tab in ['진행 기록', '도구 3', '문제 2', '원문', '성능']) {
        expect(find.text(tab), findsOneWidget);
      }
      expect(find.byKey(const Key('problem-0')), findsOneWidget);
    });

    testWidgets('문제를 고르면 그 시점의 도구 기록과 원문이 보인다', (tester) async {
      await openLogs(tester);
      final near = find.byKey(const Key('near-tools'));
      expect(find.descendant(of: near, matching: find.text('git commit')), findsOneWidget);
      expect(find.descendant(of: near, matching: find.text('실행기')), findsOneWidget);     // 진행 기록의 QA 실패가 끼어 든다
      expect(find.descendant(of: find.byKey(const Key('raw-panel')), matching: find.textContaining('web/a.js 를 고친다')), findsOneWidget);
      await tester.tap(find.byKey(const Key('problem-1')));
      await settle(tester);
      expect(find.descendant(of: find.byKey(const Key('near-tools')), matching: find.text('web/b.js')), findsOneWidget);
      expect(find.descendant(of: find.byKey(const Key('raw-panel')), matching: find.textContaining('리뷰 원문')), findsOneWidget);
    });

    testWidgets('도구 줄을 누르면 그 호출의 원문으로 바뀐다', (tester) async {
      await openLogs(tester);
      await tester.tap(find.byKey(const Key('problem-1')));
      await settle(tester);
      await tester.tap(find.descendant(of: find.byKey(const Key('near-tools')), matching: find.text('web/a.js')));
      await settle(tester);
      expect(find.descendant(of: find.byKey(const Key('raw-panel')), matching: find.textContaining('web/a.js 를 고친다')), findsOneWidget);
    });

    testWidgets('호출 전체 보기는 원문 탭에서 그 호출을 연다', (tester) async {
      await openLogs(tester);
      await tester.tap(find.text('호출 전체 보기'));
      await settle(tester);
      for (var i = 0; i < 4; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      await settle(tester);     // 탭이 넘어간 뒤 원문 탭이 원문을 읽는다
      expect(find.text('보낸 프롬프트'), findsOneWidget);
      final raw = tester.widget<SegmentedButton<String>>(find.byType(SegmentedButton<String>).last);
      expect(raw.selected, {'transcript'});
      expect(find.textContaining('web/a.js 를 고친다'), findsWidgets);
    });

    testWidgets('리뷰 지적 · 판정 줄에 오판을 표시하면 호스트에 남긴다', (tester) async {
      final f = await openLogs(tester);
      expect(find.byKey(const Key('misjudge-0')), findsOneWidget);     // QA 판정 줄
      await tester.tap(find.byKey(const Key('misjudge-1')));
      await tester.pump();
      await tester.enterText(find.byKey(const Key('misjudge-note')), '지적이 틀렸다');
      await tester.tap(find.text('오판으로 표시'));
      await settle(tester);
      expect(f.posted.single['path'], '/automation/jobs/job-24/problems/1/misjudged');
      expect(f.posted.single['body'], {'note': '지적이 틀렸다'});
      expect(find.text('오판 표시함'), findsOneWidget);
    });

    testWidgets('리뷰 지적 · 판정이 아닌 줄에는 오판 단추가 없다', (tester) async {
      final f = withLogs();
      f.problemRows = [
        {'n': 0, 'at': '2026-11-06T10:00:24', 'kind': 'denied', 'step': 'implement', 'attempt': 1, 'summary': '막힌 명령', 'call': 3, 'handled': ''},
      ];
      await open(tester, f);
      await tester.tap(find.byKey(const Key('log-24')));
      await settle(tester);
      expect(find.byKey(const Key('misjudge-0')), findsNothing);
    });
  });

  group('화면 대조(look)', () {
    // 1×1 투명 PNG
    const png = [
      137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13, 73, 72, 68, 82, 0, 0, 0, 1, 0, 0, 0, 1, 8, 6, 0, 0, 0, 31, 21, 196, 137, 0, 0, 0, 13, 73, 68, 65, 84, 120, 156,
      99, 96, 0, 0, 0, 2, 0, 1, 229, 39, 222, 252, 0, 0, 0, 0, 73, 69, 78, 68, 174, 66, 96, 130,
    ];

    FakeAutomation withLook() {
      final f = finished();
      f.jobs['job-24'] = {
        ...f.jobs['job-24']!,
        'progress': [
          {'at': '2026-11-06T10:03:00', 'step': 'look', 'attempt': 2, 'ok': false, 'note': '화면 대조 지적(찍은 그림: shots/a2/): FIX'},
        ],
      };
      f.problemRows = [
        {'n': 0, 'at': '2026-11-06T10:03:00', 'kind': 'look_fix', 'step': 'look', 'attempt': 2, 'summary': '화면 대조 지적: 바닥이 평면이다', 'call': null, 'handled': ''},
      ];
      f.shots['job-24/2'] = {'attempt': 2, 'files': ['office.png'], 'verdict': 'FIX\n바닥이 평면이다'};
      f.shotBytes['job-24/2/office.png'] = png;
      return f;
    }

    testWidgets('단계 막대는 리뷰와 QA 사이에 화면 대조 칸이 있다', (tester) async {
      await tester.pumpWidget(MaterialApp(
        theme: buildTheme(Brightness.light),
        home: Scaffold(body: SizedBox(width: 900, child: StageBar(done: const [], current: 'look', moving: false, animation: const AlwaysStoppedAnimation(0)))),
      ));
      final labels = tester.widgetList<Text>(find.descendant(of: find.byType(StageBar), matching: find.byType(Text))).map((t) => t.data).toList();
      expect(labels, ['설계', '인수 시험', '구현', '시험', '리뷰', '화면 대조', 'QA', '보고']);
      expect(stageLabel('look'), '화면 대조');
    });

    testWidgets('화면 대조 지적을 고르면 그 시도의 찍은 그림과 판정 글이 보인다', (tester) async {
      final f = withLook();
      await open(tester, f);
      await tester.tap(find.byKey(const Key('log-24')));
      await settle(tester);
      final panel = find.byKey(const Key('shots-panel'));
      expect(panel, findsOneWidget);
      expect(find.descendant(of: panel, matching: find.textContaining('시도 2')), findsOneWidget);
      expect(find.descendant(of: panel, matching: find.byType(Image)), findsOneWidget);
      expect(find.descendant(of: panel, matching: find.textContaining('바닥이 평면이다')), findsOneWidget);
      expect(f.asked, contains('/automation/jobs/job-24/shots/2'));
      expect(f.asked, contains('/automation/jobs/job-24/shots/2/office.png'));
    });

    testWidgets('진행 기록의 화면 대조 줄에서 찍은 그림을 연다', (tester) async {
      final f = withLook()..problemRows = [];
      await open(tester, f);
      await tester.tap(find.byKey(const Key('log-24')));
      await settle(tester);
      await tester.tap(find.text('찍은 그림 보기'));
      await settle(tester);
      expect(find.byKey(const Key('shots-panel')), findsOneWidget);
      expect(find.descendant(of: find.byKey(const Key('shots-panel')), matching: find.byType(Image)), findsOneWidget);
    });
  });

  test('원문 줄은 CLI 기록 모양이면 읽을 수 있게 줄이고 아니면 그대로 둔다', () {
    expect(readableLine('{"type":"assistant","message":{"content":[{"type":"text","text":"고친다"},{"type":"tool_use","name":"Read","input":{"file_path":"a.py"}}]}}'),
        '답: 고친다\n도구 Read: {"file_path":"a.py"}');
    expect(readableLine('{"type":"user","message":{"content":[{"type":"tool_result","content":"1\\t줄"}]}}'), '결과: 1\t줄');
    expect(readableLine('{"type":"system","subtype":"init","cwd":"x"}'), '시스템: init');
    expect(readableLine('{"type":"assistant","text":"그대로"}'), '{"type":"assistant","text":"그대로"}');
    expect(readableLine('깨진 줄'), '깨진 줄');
    expect(readableLine('{"type":"user","message":{"content":[{"type":"tool_result","content":"${'가' * 500}"}]}}').length, lessThan(320));
  });

  test('원문 줄의 그림은 글자 대신 [그림] 으로, 사용 한도 기록은 한 줄 요약으로 쓴다', () {
    // 11/09 실시험 3 #108: 원문 칸에 그림 base64 글자와 rate_limit_event JSON 이 그대로 찍혀 읽을 수 없었다
    final image = '{"type":"user","message":{"content":[{"type":"tool_result","content":[{"type":"image","source":{"type":"base64","media_type":"image/png",'
        '"data":"${'iVBORw0KGgo' * 40}"}},{"type":"text","text":"찍은 그림"}]}]}}';
    expect(readableLine(image), '결과: [그림] 찍은 그림');
    expect(readableLine('{"type":"rate_limit_event","rate_limit_info":{"status":"allowed","rateLimitType":"five_hour","utilization":0.8,"resetsAt":1794183000}}'),
        '사용 한도: 5시간 창 80% 사용');
    expect(readableLine('{"type":"other_event","blob":"${'x' * 900}"}').length, lessThan(320));     // 모르는 모양도 길면 자른다
  });

  test('비밀값 가림이 이스케이프를 깨뜨린 줄도 고쳐 읽는다', () {
    // 11/09 #23 호출 4: 가림이 «\t» 의 t 를 먹어 «\[가림]» 이 남았고, JSON 으로 읽지 못해 원문 칸에 날 JSON 이 그대로 찍혔다
    final out = readableLine(r'{"type":"user","message":{"content":[{"type":"tool_result","content":"24\[가림]\n25\tdef home"}]}}');
    expect(out, startsWith('결과: 24'));
    expect(out, contains('[가림]'));
    expect(out, isNot(contains('"type"')));
    expect(readableLine('{"type":"user",${'"a":"\\q",' * 200}"b":1').length, lessThan(320));     // 고쳐도 못 읽으면 자른다
  });

  test('보고서는 머리와 «## » 절로 나뉘고 코드 블록 안은 나누지 않는다', () {
    final parts = splitSections('# 제목\n머리 줄\n## 결론\n합침 1\n```\n## 코드 안\n```\n## 성능\n표');
    expect(parts.head, '# 제목\n머리 줄\n');
    expect(parts.sections.length, 2);
    expect(parts.sections.first, contains('## 코드 안'));
    expect(parts.sections.last, startsWith('## 성능'));
  });

  test('문제 근처의 도구 기록은 그 시각 앞뒤와 실행기 기록을 섞는다', () {
    final tools = mergeTools([
      {'id': 'a', 'event': 'start', 'at': '2026-11-06T09:00:00', 'call': 1, 'step': 'design', 'tool': 'Read', 'target': 'old.py'},
      for (var i = 0; i < 20; i++) {'id': 'b$i', 'event': 'start', 'at': '2026-11-06T10:00:${(i + 10).toString()}', 'call': 3, 'step': 'implement', 'tool': 'Read', 'target': 'f$i.py'},
      {'id': 'c', 'event': 'start', 'at': '2026-11-06T10:01:00', 'call': 4, 'step': 'arbitrate', 'tool': 'Read', 'target': 'after.py'},
    ]);
    final progress = [
      {'at': '2026-11-06T10:00:40', 'step': 'qa', 'ok': false, 'note': 'QA 실패: 5개\n자세히'},
      {'at': '2026-11-06T08:00:00', 'step': 'design', 'ok': true, 'note': ''},
    ];
    final rows = nearProblem({'at': '2026-11-06T10:00:40', 'call': null}, tools, progress);
    expect(rows.where((r) => r['target'] == 'old.py'), isEmpty);
    expect(rows.where((r) => r['runner'] == true).single['target'], 'QA 실패: 5개');
    expect(rows.firstWhere((r) => r['focus'] == true)['runner'], isTrue);
    expect(rows.last['target'], 'after.py');
    expect(rows.where((r) => r['runner'] != true).length, 13);     // 앞 12줄 + 뒤 1줄
  });
}
