import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/automation_page.dart';
import 'package:agent_desktop/ui/automation/direction_bar.dart';
import 'package:agent_desktop/ui/automation/direction_start.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'fake_picker.dart';

const body = '## 만들 것\nx\n\n## 확인 방법\ny';

Map<String, dynamic> planned(String key, String title) =>
    {'key': key, 'chunk': 1, 'title': title, 'body': body, 'after': <String>[], 'number': null, 'state': 'planned'};

/// 방향 API 를 흉내 내는 호스트. 보낸 요청 본문을 남긴다.
class FakeDirections {
  Map<String, dynamic>? direction;
  final posts = <String, Map<String, dynamic>>{};
  Map<String, dynamic> options = {
    'repos': [
      {'path': 'C:/work/voyage', 'slug': 'me/voyage'},
    ],
    'roles': ['chief'],
    'models': ['opus'],
    'bundles': {
      '권장': {'chief': 'opus'},
    },
  };

  late final client = HostClient(client: MockClient(_handle));

  Future<http.Response> _handle(http.Request r) async {
    final path = r.url.path;
    Object? out;
    if (r.method == 'POST') {
      posts[path] = r.body.isEmpty ? {} : (jsonDecode(r.body) as Map).cast<String, dynamic>();
      out = direction ?? {'id': 'd1', 'status': 'planning', 'alive': 'running', 'chunks': [], 'issues': [], 'notices': []};
    } else if (path == '/automation/summary') {
      out = {'running': 0, 'waiting': 0, 'latest': null};
    } else if (path == '/automation/view') {
      out = {'view': 'a'};
    } else if (path == '/automation/options') {
      out = options;
    } else if (path == '/automation/directions') {
      out = direction == null ? [] : [{'id': direction!['id']}];
    } else if (path.startsWith('/automation/directions/')) {
      out = direction;
    } else {
      return http.Response('{}', 404);
    }
    return http.Response.bytes(utf8.encode(jsonEncode(out)), 200);
  }
}

Map<String, dynamic> dir({
  String status = 'running',
  String alive = 'running',
  Map<String, dynamic>? wait,
  List<Map<String, dynamic>>? issues,
  int? limit,
}) =>
    {
      'id': 'd1',
      'text': 'Agent Office 사무실 화면을 옮긴다',
      'status': status,
      'alive': alive,
      'wait': wait,
      'current': 2,
      'limit_reset_at': limit,
      'understood': '사무실을 Flutter 로',
      'pr_reason': '화면이 덩어리마다 달라진다',
      'pr_unit_now': 'chunk',
      'chunks': [
        {'n': 1, 'title': '바닥과 구역', 'goal': 'g', 'result': {'merged': [5]}},
        {'n': 2, 'title': '역할과 세션', 'goal': 'g', 'result': null},
        {'n': 3, 'title': '막힘 표시', 'goal': 'g', 'result': null},
      ],
      'issues': issues ?? [
        {'key': 'a', 'chunk': 1, 'title': '가', 'number': 5, 'state': 'merged'},
      ],
      'notices': [
        {'text': '#7 본문이 바뀌어 건너뜀'},
      ],
    };

Future<AutomationController> pump(WidgetTester tester, FakeDirections f, {Size size = const Size(1400, 900)}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final c = AutomationController(f.client);
  addTearDown(c.dispose);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: MediaQuery(data: MediaQueryData(size: size, disableAnimations: true), child: Scaffold(body: AutomationPage(ctrl: c))),
  ));
  await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
  await tester.pump();
  await tester.tap(find.byKey(const Key('tab-progress')));     // 11/11: 방향 띠는 진행 탭에 있다
  await tester.pump();
  return c;
}

void main() {
  testWidgets('start shows approval scope only in confirm mode', (tester) async {
    final f = FakeDirections();
    final c = await pump(tester, f);
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: Scaffold(body: DirectionStart(ctrl: c))));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await tester.pump();
    expect(find.byKey(const Key('approve-scope')), findsOneWidget);
    await tester.tap(find.text('바로 실행'));
    await tester.pump();
    expect(find.byKey(const Key('approve-scope')), findsNothing);
    await tester.enterText(find.byKey(const Key('direction-text')), '성운을 사실적으로');
    await tester.tap(find.byKey(const Key('direction-go')));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await tester.pump();
    final sent = f.posts['/automation/directions']!;
    expect(sent['repo_path'], 'C:/work/voyage');
    expect((sent['settings'] as Map)['mode'], 'direct');
    expect((sent['settings'] as Map)['models'], {'chief': 'opus'});
  });

  testWidgets('새 방향 창: 저장소 옆에 폴더 고르기, 참고 자료는 고르기 단추로 더하고 칩의 ✕ 로 뺀다(11/12)', (tester) async {
    final p = usePicker()
      ..nextFiles = [r'C:\docs\우주 화면 기획.md', r'C:\docs\palette.png']
      ..nextFolder = r'C:\pics\nebula-refs';
    final f = FakeDirections();
    final c = await pump(tester, f);
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: Scaffold(body: DirectionStart(ctrl: c))));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await tester.pump();
    expect(find.byKey(const Key('repo-pick-folder')), findsOneWidget);
    await tester.tap(find.byKey(const Key('refs-pick-files')));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await tester.pump();
    await tester.tap(find.byKey(const Key('refs-pick-folder')));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await tester.pump();
    expect(p.titles, ['참고 파일 고르기', '참고 폴더 고르기']);
    for (final name in ['우주 화면 기획.md', 'palette.png', 'nebula-refs']) {
      expect(find.text(name), findsOneWidget, reason: '칩은 요약 자리라 이름만 보인다');
    }
    final tip = tester.widget<Tooltip>(find.ancestor(of: find.text('palette.png'), matching: find.byType(Tooltip)).first);
    expect(tip.message, r'C:\docs\palette.png');
    await tester.tap(find.byKey(const Key(r'ref-remove-C:\docs\palette.png')));
    await tester.pump();
    expect(find.text('palette.png'), findsNothing);
    await tester.tap(find.byKey(const Key('refs-paste-link')));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.enterText(find.byKey(const Key('refs-paste')), '"C:\\notes\\a.txt"\n\nC:\\notes\\b');
    await tester.tap(find.byKey(const Key('refs-paste-add')));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.enterText(find.byKey(const Key('direction-text')), '성운을 사실적으로');
    await tester.ensureVisible(find.byKey(const Key('direction-go')));
    await tester.tap(find.byKey(const Key('direction-go')));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await tester.pump();
    expect(f.posts['/automation/directions']!['refs'], [r'C:\docs\우주 화면 기획.md', r'C:\pics\nebula-refs', r'C:\notes\a.txt', r'C:\notes\b']);
  });

  testWidgets('start sends edited issues on approve', (tester) async {
    final f = FakeDirections()
      ..direction = dir(status: 'waiting', alive: 'dead', wait: {'kind': 'approval', 'chunk': 1}, issues: [planned('a', '가'), planned('b', '나')]);
    await pump(tester, f);
    expect(find.byKey(const Key('approval-panel')), findsOneWidget);
    await tester.enterText(find.byKey(const Key('title-a')), '고친 제목');
    await tester.tap(find.descendant(of: find.byKey(const Key('issue-b')), matching: find.byIcon(Icons.remove_circle_outline)));
    await tester.pump();
    await tester.tap(find.byKey(const Key('approve')));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await tester.pump();
    final sent = f.posts['/automation/directions/d1/approve']!;
    expect(sent['chunk'], 1);
    expect((sent['issues'] as List).map((i) => (i as Map)['title']).toList(), ['고친 제목']);
  });

  testWidgets('bar shows chunk progress and limit time', (tester) async {
    final f = FakeDirections()..direction = dir(status: 'limit', limit: DateTime(2026, 11, 9, 4, 30).millisecondsSinceEpoch ~/ 1000);
    await pump(tester, f);
    expect(find.text('덩어리 1/3'), findsOneWidget);
    expect(find.text('합친 이슈 1'), findsOneWidget);
    expect(find.text('사용 한도 대기'), findsOneWidget);
    expect(find.text('풀리는 시각 11/09 04:30'), findsOneWidget);
    expect(find.text('알림 1'), findsOneWidget);
  });

  // 11/09 실시험 3: 총괄이 계획하는 5~7분 · 덩어리 끝 점검 동안 «지금» 탭이 비어 진행 중인지 알 수 없었다
  for (final (kind, text) in [
    ('planning', '총괄이 다음 묶음을 계획하는 중 · 13:18부터'),
    ('checking', '묶음 끝 점검 중(통합 리뷰 · 화면 대조) · 13:18부터'),
    ('reporting', '방향 마무리 보고를 쓰는 중 · 13:18부터'),
  ]) {
    testWidgets('계획 중에는 총괄이 계획하는 중을 시각과 보인다 · $kind', (tester) async {
      final f = FakeDirections()..direction = {...dir(), 'phase': {'kind': kind, 'at': '2026-11-09T13:18:29'}};
      await pump(tester, f);
      expect(find.text(text), findsOneWidget);
    });
  }

  for (final phase in [null, {'kind': 'issues', 'at': '2026-11-09T13:18:29'}]) {
    testWidgets('이슈가 도는 단계나 단계가 없으면 단계 줄이 없다 · ${phase?['kind']}', (tester) async {
      final f = FakeDirections()..direction = {...dir(), 'phase': phase};
      await pump(tester, f);
      expect(find.byKey(const Key('direction-phase')), findsNothing);
    });
  }

  testWidgets('switch card sends choice with note', (tester) async {
    final f = FakeDirections()
      ..direction = dir(status: 'waiting', alive: 'dead', wait: {'kind': 'switch', 'chunk': 2, 'reason': '다시 쓴 이슈도 실패', 'evidence': '#6', 'proposal': '캔버스 2D 로 근사'});
    await pump(tester, f);
    expect(find.textContaining('캔버스 2D 로 근사'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('switch-note')), '그림자는 빼도 된다');
    await tester.tap(find.byKey(const Key('choice-alternative')));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await tester.pump();
    expect(f.posts['/automation/directions/d1/choice'], {'choice': 'alternative', 'note': '그림자는 빼도 된다'});
  });

  testWidgets('카드는 정할 것을 제목으로 쉬운 단추 이름을 보인다', (tester) async {
    // 11/09 실시험 3: «방향을 바꿔야 할 것 같아요» · «대안으로 진행» 같은 문장을 이해하기 어려웠다
    final f = FakeDirections()
      ..direction = dir(status: 'waiting', alive: 'dead', wait: {
        'kind': 'switch', 'chunk': 11, 'ask': '남은 이슈 2개가 또 실패했습니다. 계속 고칠지 넘어갈지 정해 주세요',
        'reason': '#123 이름표 배치가 #122 규칙과 부딪쳤습니다', 'evidence': '시도 3회 모두 같은 시험에서 실패',
        'proposal': '제안대로 계속: 이름표만 다시 씁니다\n같은 일 다시: 두 이슈를 다시 씁니다\n여기서 끝내기: 남은 차이를 보고에 남깁니다',
        'issues': [{'number': 123, 'name': '이름표 배치'}],
      });
    await pump(tester, f);
    expect(find.text('남은 이슈 2개가 또 실패했습니다. 계속 고칠지 넘어갈지 정해 주세요'), findsOneWidget);
    for (final word in ['제안대로 계속', '같은 일 다시', '여기서 끝내기']) {
      expect(find.text(word), findsOneWidget, reason: word);
    }
    expect(find.textContaining('alternative'), findsNothing);
    expect(find.text('#123 이름표 배치'), findsOneWidget);
    expect(find.textContaining('시도 3회 모두'), findsNothing);     // 근거는 접혀 있다
    await tester.tap(find.text('근거 보기'));
    await tester.pump();
    expect(find.textContaining('시도 3회 모두'), findsOneWidget);
  });

  testWidgets('옛 카드는 지금 제목을 쓰고 실패 카드는 다시 계획 단추를 보인다', (tester) async {
    final f = FakeDirections()..direction = dir(status: 'waiting', alive: 'dead', wait: {'kind': 'failed', 'chunk': 2, 'reason': '계획 검사 실패'});
    await pump(tester, f);
    expect(find.text('계획을 세우지 못했어요'), findsOneWidget);
    expect(find.text('다시 계획'), findsOneWidget);
  });

  testWidgets('카드의 이슈 칩을 누르면 판단하기로 이어진다', (tester) async {
    final f = FakeDirections();
    final c = AutomationController(f.client);
    addTearDown(c.dispose);
    final picked = <int>[];
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.light),
      home: Scaffold(body: SwitchCard(ctrl: c, wait: const {'kind': 'switch', 'ask': '정해 주세요', 'issues': [{'number': 123, 'name': '이름표 배치'}]}, onJudge: picked.add)),
    ));
    await tester.tap(find.byKey(const Key('judge-123')));
    expect(picked, [123]);
  });

  testWidgets('dead runner shows resume', (tester) async {
    final f = FakeDirections()..direction = dir(status: 'running', alive: 'dead');
    await pump(tester, f);
    expect(find.textContaining('실행기가 멈췄어요'), findsOneWidget);
    await tester.tap(find.byKey(const Key('direction-resume')));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    expect(f.posts.containsKey('/automation/directions/d1/resume'), isTrue);
  });

  testWidgets('390px width has no overflow', (tester) async {
    final f = FakeDirections()
      ..direction = dir(status: 'waiting', alive: 'dead', wait: {'kind': 'switch', 'chunk': 2, 'reason': '긴 이유 ' * 20, 'evidence': '근거', 'proposal': '대안 ' * 10});
    await pump(tester, f, size: const Size(390, 900));
    expect(tester.takeException(), isNull);
    expect(find.byKey(const Key('direction-bar')), findsOneWidget);
  });
}
