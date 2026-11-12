import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/github_clone.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'fake_picker.dart';

/// GitHub 에서 가져오기 창(11/12). 기본 위치는 앱이 정하지 않고, 받을 때마다 위치를 바꿀 수 있다
class FakeClone {
  String? root;
  int polls = 0;
  String cloneState = 'done';
  /// 참이면 받는 중에 머문다(진행률을 보려고)
  bool holdRunning = false;
  final existing = <String>{};
  final posts = <Map<String, dynamic>>[];
  final puts = <String>[];
  int reposStatus = 200;
  List<Map<String, dynamic>> registered = [
    {'path': r'D:\code\small', 'slug': 'me/small', 'exists': true},
  ];

  late final client = HostClient(client: MockClient(_handle));

  http.Response _ok(Object body, [int status = 200]) => http.Response.bytes(utf8.encode(jsonEncode(body)), status);

  Future<http.Response> _handle(http.Request r) async {
    final path = r.url.path;
    if (path == '/automation/options') return _ok({'repos': registered, 'bundles': {'권장': {}}});
    if (path == '/automation/clone-root' && r.method == 'GET') return _ok({'root': root});
    if (path == '/automation/clone-root' && r.method == 'PUT') {
      root = (jsonDecode(r.body) as Map)['root'] as String;
      puts.add(root!);
      return _ok({'root': root});
    }
    if (path == '/automation/github/repos') {
      if (reposStatus != 200) return _ok({'detail': 'GitHub 저장소 목록을 읽지 못했다: gh 실패: authentication required'}, reposStatus);
      return _ok({
        'repos': [
          {'slug': 'me/small', 'private': true, 'updated_at': '2026-11-12T01:00:00Z', 'size_kb': 120},
          {'slug': 'team/app', 'private': false, 'updated_at': '2026-11-10T01:00:00Z', 'size_kb': 52000},
          {'slug': 'me/notes', 'private': true, 'updated_at': '2026-11-01T01:00:00Z', 'size_kb': 8},
        ]
      });
    }
    if (path == '/automation/clones' && r.method == 'POST') {
      final body = (jsonDecode(r.body) as Map).cast<String, dynamic>();
      posts.add(body);
      if (existing.contains(body['dest'])) return _ok({'detail': '그 자리에 같은 이름의 폴더가 이미 있다'}, 409);
      return _ok({'id': 'c1', 'state': 'running'});
    }
    if (path == '/automation/clones/c1') {
      polls++;
      final last = posts.last;
      const progress = {'phase': 'receiving', 'percent': 45, 'current': 123, 'total': 273, 'size': '1.20 MiB'};
      if (holdRunning || polls < 2) return _ok({'id': 'c1', 'state': 'running', 'progress': progress});
      if (cloneState == 'failed') return _ok({'id': 'c1', 'state': 'failed', 'error': 'gh 실패: repository not found'});
      registered = [{'path': last['dest'], 'slug': last['slug'], 'exists': true}, ...registered];
      return _ok({'id': 'c1', 'state': 'done', 'repo': {'path': last['dest'], 'slug': last['slug']}});
    }
    if (path == '/automation/repos' && r.method == 'POST') {
      final p = (jsonDecode(r.body) as Map)['path'] as String;
      posts.add({'add': p});
      return _ok({'path': p, 'slug': 'team/app'});
    }
    return http.Response('{}', 404);
  }
}

String? result;

Future<FakeClone> open(WidgetTester tester, {String? root = r'D:\code'}) async {
  tester.view.physicalSize = const Size(1200, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  GithubCloneDialog.pollEvery = const Duration(milliseconds: 5);
  final f = FakeClone()..root = root;
  final c = AutomationController(f.client);
  addTearDown(c.dispose);
  await tester.runAsync(c.loadOptions);
  result = 'not closed';
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: Scaffold(
      body: Builder(
        builder: (context) => TextButton(
          onPressed: () async => result = await GithubCloneDialog.open(context, c),
          child: const Text('열기'),
        ),
      ),
    ),
  ));
  await tester.tap(find.text('열기'));
  await settle(tester);
  return f;
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 6; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> tapKey(WidgetTester tester, String key) async {
  await tester.ensureVisible(find.byKey(Key(key)));
  await tester.tap(find.byKey(Key(key)));
  await settle(tester);
}

void main() {
  testWidgets('기본 위치를 정한 적이 없으면 위치부터 고르게 하고, 그 전에는 목록을 보이지 않는다', (tester) async {
    final p = usePicker()..nextFolder = r'E:\repos';
    final f = await open(tester, root: null);
    expect(find.text('받을 기본 위치를 먼저 정해 주세요'), findsOneWidget);
    expect(find.byKey(const Key('clone-repo-team/app')), findsNothing);
    await tapKey(tester, 'clone-root-pick');
    expect(p.titles, ['받을 기본 위치 고르기']);
    expect(f.puts, [r'E:\repos']);
    expect(find.byKey(const Key('clone-repo-team/app')), findsOneWidget);
  });

  testWidgets('목록은 찾기로 거르고, 이미 받은 저장소는 표시하며 누르면 받지 않고 그 저장소를 고른다', (tester) async {
    usePicker();
    final f = await open(tester);
    expect(find.descendant(of: find.byKey(const Key('clone-repo-me/small')), matching: find.text('이미 받음')), findsOneWidget);
    await tester.enterText(find.byKey(const Key('clone-search')), 'app');
    await tester.pump();
    expect(find.byKey(const Key('clone-repo-me/notes')), findsNothing);
    await tester.enterText(find.byKey(const Key('clone-search')), '');
    await tester.pump();
    await tapKey(tester, 'clone-repo-me/small');
    expect(result, r'D:\code\small');
    expect(f.posts, isEmpty);
  });

  testWidgets('받으면 기본 위치 + 이름으로 받고, 끝나면 그 저장소를 고른다', (tester) async {
    usePicker();
    final f = await open(tester);
    await tapKey(tester, 'clone-repo-team/app');
    expect(find.text(r'D:\code\app'), findsOneWidget);
    expect(find.byKey(const Key('clone-remember')), findsNothing, reason: '기본 위치 그대로면 체크를 묻지 않는다');
    await tapKey(tester, 'clone-go');
    await settle(tester);
    expect(f.posts.single, {'slug': 'team/app', 'dest': r'D:\code\app', 'remember_root': false});
    expect(result, r'D:\code\app');
  });

  testWidgets('받는 중에는 돌아가는 표시와 함께 단계 · 퍼센트 막대를 보인다(11/12)', (tester) async {
    usePicker();
    final f = await open(tester);
    f.holdRunning = true;
    await tapKey(tester, 'clone-repo-team/app');
    await tester.tap(find.byKey(const Key('clone-go')));
    await settle(tester);
    expect(find.byType(CircularProgressIndicator), findsOneWidget, reason: '앱이 멈춘 게 아니라 받는 중이라는 표시');
    final bar = tester.widget<LinearProgressIndicator>(find.byKey(const Key('clone-progress')));
    expect(bar.value, closeTo(0.45, 0.001));
    expect(find.text('파일 받기 45% (123/273 · 1.20 MiB)'), findsOneWidget);
    f.holdRunning = false;
    await settle(tester);
  });

  testWidgets('받을 때마다 위치를 바꿀 수 있고, 다음에도 쓸지는 체크로 고른다', (tester) async {
    final p = usePicker()..nextFolder = r'F:\work';
    final f = await open(tester);
    await tapKey(tester, 'clone-repo-team/app');
    await tapKey(tester, 'clone-dest-pick');
    expect(p.titles, ['받을 위치 고르기']);
    expect(find.text(r'F:\work\app'), findsOneWidget);
    final box = tester.widget<Checkbox>(find.byKey(const Key('clone-remember')));
    expect(box.value, isFalse, reason: '처음에는 꺼져 있다');
    await tapKey(tester, 'clone-remember');
    await tapKey(tester, 'clone-go');
    await settle(tester);
    expect(f.posts.single, {'slug': 'team/app', 'dest': r'F:\work\app', 'remember_root': true});
  });

  testWidgets('그 자리에 폴더가 이미 있으면 받지 않고 그 폴더를 목록에 넣기를 권한다', (tester) async {
    usePicker();
    final f = await open(tester);
    f.existing.add(r'D:\code\app');
    await tapKey(tester, 'clone-repo-team/app');
    await tapKey(tester, 'clone-go');
    expect(find.textContaining('같은 이름의 폴더가 이미 있어요'), findsOneWidget);
    await tapKey(tester, 'clone-use-existing');
    expect(f.posts.last, {'add': r'D:\code\app'});
    expect(result, r'D:\code\app');
  });

  testWidgets('받기가 실패하면 이유를 보이고 창을 닫지 않는다', (tester) async {
    usePicker();
    final f = await open(tester);
    f.cloneState = 'failed';
    await tapKey(tester, 'clone-repo-team/app');
    await tapKey(tester, 'clone-go');
    await settle(tester);
    expect(find.textContaining('repository not found'), findsOneWidget);
    expect(result, 'not closed');
  });

  testWidgets('목록을 못 읽으면 gh 로그인을 안내한다', (tester) async {
    usePicker();
    tester.view.physicalSize = const Size(1200, 900);
    final f = FakeClone()..root = r'D:\code';
    f.reposStatus = 502;
    final c = AutomationController(f.client);
    addTearDown(c.dispose);
    addTearDown(tester.view.reset);
    await tester.runAsync(c.loadOptions);
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: Scaffold(body: GithubCloneDialog(ctrl: c))));
    await settle(tester);
    expect(find.textContaining('authentication required'), findsOneWidget);
    expect(find.textContaining('gh auth login'), findsOneWidget);
  });
}
