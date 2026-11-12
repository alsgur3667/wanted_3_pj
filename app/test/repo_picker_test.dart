import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/github_clone.dart';
import 'package:agent_desktop/ui/automation/repo_picker.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'fake_picker.dart';

const voyage = r'C:\Users\me\AppData\Local\AgentHost\test-repos\quiet-space-voyage';
const team = r'C:\work\wanted_3_pj';

/// 저장소 목록 API 만 흉내 내는 호스트(11/12 저장소 · 파일 고르기)
class FakeRepos {
  List<Map<String, dynamic>> repos = [
    {'path': voyage, 'slug': 'pjh6954/quiet-space-voyage', 'exists': true},
    {'path': team, 'slug': 'alsgur3667/wanted_3_pj', 'exists': true},
  ];
  final calls = <String>[];

  /// 저장소별 git 상태(목록에서 뺄 때). 없으면 깨끗하다
  final states = <String, Map<String, dynamic>>{};

  /// 원격이 없는 폴더(POST 가 422)
  final noRemote = <String>{};

  late final client = HostClient(client: MockClient(_handle));

  Future<http.Response> _handle(http.Request r) async {
    final path = r.url.path;
    Object out;
    if (path == '/automation/options') {
      out = {'repos': repos, 'bundles': {'권장': {}}};
    } else if (path == '/automation/repos' && r.method == 'POST') {
      final p = (jsonDecode(r.body) as Map)['path'] as String;
      calls.add('add $p');
      if (noRemote.contains(p)) return http.Response.bytes(utf8.encode(jsonEncode({'detail': 'GitHub 원격(origin)을 읽지 못했다'})), 422);
      final row = {'path': p, 'slug': 'me/${p.split(r'\').last}', 'exists': true};
      repos = [row, ...repos.where((x) => x['path'] != p)];
      out = row;
    } else if (path == '/automation/repos' && r.method == 'DELETE') {
      final p = (jsonDecode(r.body) as Map)['path'] as String;
      calls.add('forget $p');
      repos = repos.where((x) => x['path'] != p).toList();
      out = {'repos': repos};
    } else if (path == '/automation/repos/state') {
      final p = r.url.queryParameters['path']!;
      out = states[p] ?? {'path': p, 'exists': true, 'dirty': [], 'dirty_count': 0, 'unpushed': [], 'stash': 0, 'blocked': null, 'clean': true};
    } else if (path == '/automation/repos/trash') {
      final p = (jsonDecode(r.body) as Map)['path'] as String;
      calls.add('trash $p');
      repos = repos.where((x) => x['path'] != p).toList();
      out = {'repos': repos};
    } else if (path == '/automation/clone-root') {
      out = {'root': r'D:\code'};
    } else if (path == '/automation/github/repos') {
      out = {
        'repos': [
          {'slug': 'alsgur3667/wanted_3_pj', 'private': true, 'updated_at': '2026-11-10T00:00:00Z', 'size_kb': 21000},
          {'slug': 'me/fresh', 'private': true, 'updated_at': '2026-11-12T00:00:00Z', 'size_kb': 10},
        ]
      };
    } else if (path == '/automation/clones' && r.method == 'POST') {
      out = {'id': 'c1', 'state': 'running'};
    } else if (path == '/automation/clones/c1') {
      const row = {'path': r'D:\code\fresh', 'slug': 'me/fresh', 'exists': true};
      repos = [row, ...repos.where((x) => x['path'] != row['path'])];
      out = {'id': 'c1', 'state': 'done', 'repo': {'path': row['path'], 'slug': row['slug']}};
    } else {
      return http.Response('{}', 404);
    }
    return http.Response.bytes(utf8.encode(jsonEncode(out)), 200);
  }
}

String? picked;

Future<(FakeRepos, AutomationController)> open(WidgetTester tester, {String? value = voyage, bool buttons = false, bool compact = false}) async {
  tester.view.physicalSize = const Size(1200, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final f = FakeRepos();
  final c = AutomationController(f.client);
  addTearDown(c.dispose);
  await tester.runAsync(c.loadOptions);
  picked = value;
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: Scaffold(
      body: Padding(
        padding: const EdgeInsets.all(20),
        child: StatefulBuilder(
          builder: (context, set) => SizedBox(
            width: 520,
            child: RepoPicker(ctrl: c, value: picked, buttons: buttons, compact: compact, onChanged: (v) => set(() => picked = v)),
          ),
        ),
      ),
    ),
  ));
  await tester.pump();
  return (f, c);
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 4; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> openMenu(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('repo-field')));
  await tester.pump(const Duration(milliseconds: 300));
}

void main() {
  testWidgets('닫힌 칸은 저장소 이름을 크게, 계정 이름을 작게 보이고 전체 경로는 말풍선에 둔다', (tester) async {
    usePicker();
    await open(tester);
    final field = find.byKey(const Key('repo-field'));
    expect(find.descendant(of: field, matching: find.text('quiet-space-voyage')), findsOneWidget);
    expect(find.descendant(of: field, matching: find.textContaining('pjh6954')), findsOneWidget);
    final tip = tester.widget<Tooltip>(find.ancestor(of: find.text('quiet-space-voyage'), matching: find.byType(Tooltip)).first);
    expect(tip.message, contains(voyage));
  });

  testWidgets('메뉴는 저장소마다 이름과 위치 두 줄을 보이고 지금 것에 표시를 붙인다. 다른 것을 고르면 바뀐다', (tester) async {
    usePicker();
    await open(tester);
    await openMenu(tester);
    final item = find.byKey(const Key('repo-item-$team'));
    expect(find.descendant(of: item, matching: find.text('wanted_3_pj')), findsOneWidget);
    expect(find.descendant(of: item, matching: find.textContaining('alsgur3667')), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('repo-item-$voyage')), matching: find.byKey(const Key('repo-current'))), findsOneWidget);
    await tester.tap(item);
    await tester.pump(const Duration(milliseconds: 300));
    expect(picked, team);
  });

  testWidgets('폴더에서 추가하면 선택 창에서 고른 폴더를 등록하고 바로 고른다', (tester) async {
    final p = usePicker()..nextFolder = r'C:\work\new-repo';
    final (f, _) = await open(tester);
    await openMenu(tester);
    await tester.tap(find.byKey(const Key('repo-add-folder')));
    await settle(tester);
    expect(p.titles, ['저장소 폴더 고르기']);
    expect(f.calls, [r'add C:\work\new-repo']);
    expect(picked, r'C:\work\new-repo');
  });

  testWidgets('선택 창을 취소하면 아무것도 바뀌지 않는다', (tester) async {
    usePicker();
    final (f, _) = await open(tester);
    await openMenu(tester);
    await tester.tap(find.byKey(const Key('repo-add-folder')));
    await settle(tester);
    expect(f.calls, isEmpty);
    expect(picked, voyage);
  });

  testWidgets('GitHub 원격이 없는 폴더면 이유를 보인다', (tester) async {
    usePicker().nextFolder = r'C:\work\plain';
    final (f, _) = await open(tester, buttons: true);
    f.noRemote.add(r'C:\work\plain');
    await tester.tap(find.byKey(const Key('repo-pick-folder')));
    await settle(tester);
    expect(find.text('이 폴더에는 GitHub 원격(origin)이 없어요. git 저장소 폴더인지 확인해 주세요.'), findsOneWidget);
    expect(picked, voyage);
  });

  testWidgets('경로 붙여 넣기로도 더한다', (tester) async {
    usePicker();
    final (f, _) = await open(tester, buttons: true);
    await tester.tap(find.byKey(const Key('repo-paste-link')));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.enterText(find.byKey(const Key('repo-paste')), r'"C:\work\pasted"');
    await tester.tap(find.byKey(const Key('repo-paste-add')));
    await settle(tester);
    expect(f.calls, [r'add C:\work\pasted'], reason: '탐색기의 «경로로 복사» 가 붙이는 따옴표를 뗀다');
    expect(picked, r'C:\work\pasted');
  });

  testWidgets('선택 창을 못 쓰는 PC 에서는 고르기 단추 · 메뉴를 숨기고 붙여 넣기만 둔다', (tester) async {
    usePicker(available: false);
    await open(tester, buttons: true);
    expect(find.byKey(const Key('repo-pick-folder')), findsNothing);
    expect(find.byKey(const Key('repo-paste-link')), findsOneWidget);
    await openMenu(tester);
    expect(find.byKey(const Key('repo-add-folder')), findsNothing);
    expect(find.byKey(const Key('repo-add-paste')), findsOneWidget);
  });

  testWidgets('저장소가 없으면 안내와 고르기 단추를 보인다', (tester) async {
    usePicker();
    final f = FakeRepos()..repos = [];
    tester.view.physicalSize = const Size(1200, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final c = AutomationController(f.client);
    addTearDown(c.dispose);
    await tester.runAsync(c.loadOptions);
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: Scaffold(body: SizedBox(width: 520, child: RepoPicker(ctrl: c, value: null, compact: true, onChanged: (_) {})))));
    await tester.pump();
    expect(find.textContaining('등록한 저장소가 없어요'), findsOneWidget);
    expect(find.byKey(const Key('repo-pick-folder')), findsOneWidget);
  });

  testWidgets('메뉴의 «GitHub 에서 가져오기» 에서 고른 저장소를 바로 고른다(11/12)', (tester) async {
    usePicker();
    await open(tester);
    await openMenu(tester);
    await tester.tap(find.byKey(const Key('repo-add-github')));
    await settle(tester);
    expect(find.text('GitHub 에서 가져오기'), findsOneWidget);
    await tester.tap(find.byKey(const Key('clone-repo-alsgur3667/wanted_3_pj')));
    await settle(tester);
    expect(picked, team, reason: '이미 받은 저장소는 받지 않고 고른다');
  });

  testWidgets('목록 관리 창에서도 GitHub 에서 가져오기를 연다(11/12)', (tester) async {
    usePicker();
    await open(tester);
    await openMenu(tester);
    await tester.tap(find.byKey(const Key('repo-manage')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('repo-list-github')));
    await settle(tester);
    expect(find.byType(GithubCloneDialog), findsOneWidget);
  });

  group('목록에서 빼기 확인(11/12)', () {
    Future<FakeRepos> openRemove(WidgetTester tester, {Map<String, dynamic>? state}) async {
      usePicker();
      final (f, _) = await open(tester);
      if (state != null) f.states[team] = {'path': team, 'exists': true, ...state};
      await openMenu(tester);
      await tester.tap(find.byKey(const Key('repo-manage')));
      await settle(tester);
      await tester.tap(find.byKey(const Key('repo-forget-$team')));
      await settle(tester);
      return f;
    }

    testWidgets('깨끗한 저장소는 폴더도 지우기를 고를 수 있고, 휴지통으로 보낸다', (tester) async {
      final f = await openRemove(tester);
      expect(find.textContaining('휴지통'), findsWidgets);
      await tester.tap(find.byKey(const Key('remove-trash')));
      await settle(tester);
      expect(f.calls, ['trash $team']);
    });

    testWidgets('남은 변경이 있으면 무엇이 남았는지 보이고 폴더 지우기는 막는다', (tester) async {
      final f = await openRemove(tester, state: {
        'dirty': [' M a.txt', '?? 새 파일.txt'],
        'dirty_count': 2,
        'unpushed': [
          {'branch': 'feat/x', 'count': 1},
        ],
        'stash': 1,
        'blocked': null,
        'clean': false,
      });
      expect(find.text('커밋하지 않은 변경 2개'), findsOneWidget);
      expect(find.textContaining('?? 새 파일.txt'), findsOneWidget);
      expect(find.text('올리지 않은 커밋: feat/x 1개'), findsOneWidget);
      expect(find.text('stash 1개'), findsOneWidget);
      expect(find.textContaining('커밋 · push 한 뒤 다시'), findsOneWidget);
      expect(find.byKey(const Key('remove-trash')), findsNothing);
      await tester.tap(find.byKey(const Key('remove-list-only')));
      await settle(tester);
      expect(f.calls, ['forget $team']);
    });

    testWidgets('지우지 않는 폴더면 이유를 보이고 목록에서만 뺄 수 있다', (tester) async {
      final f = await openRemove(tester, state: {
        'dirty': [], 'dirty_count': 0, 'unpushed': [], 'stash': 0,
        'blocked': '이 호스트가 돌고 있는 폴더(또는 그 상위)라 지우지 않는다', 'clean': false,
      });
      expect(find.textContaining('이 호스트가 돌고 있는 폴더'), findsOneWidget);
      expect(find.byKey(const Key('remove-trash')), findsNothing);
      await tester.tap(find.byKey(const Key('remove-close')));
      await settle(tester);
      expect(f.calls, isEmpty);
    });
  });

  testWidgets('목록 관리 창에서 GitHub 에서 받으면 창의 목록이 바로 바뀐다(11/12 사용자 지적)', (tester) async {
    usePicker();
    GithubCloneDialog.pollEvery = const Duration(milliseconds: 5);
    await open(tester);
    await openMenu(tester);
    await tester.tap(find.byKey(const Key('repo-manage')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('repo-list-github')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('clone-repo-me/fresh')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('clone-go')));
    await settle(tester);
    expect(find.byType(GithubCloneDialog), findsNothing, reason: '다 받으면 받기 창이 닫힌다');
    expect(find.byKey(const Key(r'repo-forget-D:\code\fresh')), findsOneWidget, reason: '목록 관리 창에 바로 보인다');
  });

  group('목록 관리', () {
    testWidgets('목록에서 빼면 기록만 지우고, 지금 고른 것을 빼면 남은 첫 저장소로 바꾼다', (tester) async {
      usePicker();
      final (f, _) = await open(tester);
      await openMenu(tester);
      await tester.tap(find.byKey(const Key('repo-manage')));
      await settle(tester);
      expect(find.textContaining('폴더도 지울지 물어봐요'), findsOneWidget);
      expect(find.textContaining('pjh6954 · $voyage'), findsOneWidget, reason: '목록 관리는 상세 자리라 전체 경로를 보인다');
      await tester.tap(find.byKey(const Key('repo-forget-$voyage')));
      await settle(tester);
      await tester.tap(find.byKey(const Key('remove-list-only')));
      await settle(tester);
      expect(f.calls, ['forget $voyage']);
      await tester.tap(find.text('닫기'));
      await settle(tester);
      expect(picked, team);
    });

    testWidgets('폴더가 없어진 저장소는 알리고, 다시 고르면 새 위치로 바꾼다', (tester) async {
      final p = usePicker()..nextFolder = r'C:\work\moved\wanted_3_pj';
      final (f, c) = await open(tester);
      f.repos[1]['exists'] = false;
      await tester.runAsync(c.loadOptions);
      await openMenu(tester);
      await tester.tap(find.byKey(const Key('repo-manage')));
      await settle(tester);
      expect(find.text('폴더를 찾지 못했어요: $team'), findsOneWidget);
      await tester.tap(find.byKey(const Key('repo-repick-$team')));
      await settle(tester);
      expect(p.titles, ['저장소 폴더 고르기']);
      expect(f.calls, [r'add C:\work\moved\wanted_3_pj', 'forget $team']);
    });
  });
}
