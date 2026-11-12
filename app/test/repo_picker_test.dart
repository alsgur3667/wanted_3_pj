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
    } else if (path == '/automation/clone-root') {
      out = {'root': r'D:\code'};
    } else if (path == '/automation/github/repos') {
      out = {
        'repos': [
          {'slug': 'alsgur3667/wanted_3_pj', 'private': true, 'updated_at': '2026-11-10T00:00:00Z', 'size_kb': 21000},
        ]
      };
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

  group('목록 관리', () {
    testWidgets('목록에서 빼면 기록만 지우고, 지금 고른 것을 빼면 남은 첫 저장소로 바꾼다', (tester) async {
      usePicker();
      final (f, _) = await open(tester);
      await openMenu(tester);
      await tester.tap(find.byKey(const Key('repo-manage')));
      await settle(tester);
      expect(find.textContaining('빼도 폴더와 GitHub 저장소는 지워지지 않아요'), findsOneWidget);
      expect(find.textContaining('pjh6954 · $voyage'), findsOneWidget, reason: '목록 관리는 상세 자리라 전체 경로를 보인다');
      await tester.tap(find.byKey(const Key('repo-forget-$voyage')));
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
