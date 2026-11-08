// 자동화 화면을 PNG 로 찍어 시안(11/06 «자동화 작업 화면 목업»)과 나란히 본다.
// flutter test 기본 폴더(test/) 밖에 두어 프로젝트 시험에는 끼지 않는다. 찍을 때만 돌린다.
//
//   cd app
//   set AUTO_SHOT_DIR=<그림을 둘 폴더>
//   set AUTO_REAL_DIR=<실제 기록 API 응답 json 폴더>   (선택: 실제 기록으로도 찍는다)
//   flutter test test_shots/automation_screens_shot_test.dart
//
// 시험 글꼴은 글자가 네모로 나오므로 Windows 의 맑은 고딕 · Consolas 와 Material 아이콘을 앱 테마 글꼴 이름으로 불러 둔다.
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/automation_page.dart';
import 'package:agent_desktop/ui/theme.dart';

import '../test/automation_controller_test.dart' show FakeAutomation;

const size = Size(1048, 900);     // 시안 1280 × 900 에서 사이드바 232 를 뺀 본문
final outDir = Platform.environment['AUTO_SHOT_DIR'];
final realDir = Platform.environment['AUTO_REAL_DIR'];

Future<void> loadFonts() async {
  Future<ByteData> read(String path) async => ByteData.view(Uint8List.fromList(await File(path).readAsBytes()).buffer);
  final malgun = FontLoader('Malgun Gothic')
    ..addFont(read(r'C:\Windows\Fonts\malgun.ttf'))
    ..addFont(read(r'C:\Windows\Fonts\malgunbd.ttf'));
  await malgun.load();
  await (FontLoader('Consolas')..addFont(read(r'C:\Windows\Fonts\consola.ttf'))).load();
  final flutterRoot = Platform.environment['FLUTTER_ROOT'] ?? r'C:\src\flutter';
  final icons = File('$flutterRoot/bin/cache/artifacts/material_fonts/materialicons-regular.otf');
  if (icons.existsSync()) await (FontLoader('MaterialIcons')..addFont(read(icons.path))).load();
}

final boundary = GlobalKey();

Future<AutomationController> openPage(WidgetTester tester, FakeAutomation f) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final c = AutomationController(f.client);
  addTearDown(c.dispose);
  await tester.pumpWidget(MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: buildTheme(Brightness.light),
    home: MediaQuery(
      data: const MediaQueryData(size: size, disableAnimations: true),
      child: RepaintBoundary(key: boundary, child: Scaffold(body: AutomationPage(ctrl: c))),
    ),
  ));
  await settle(tester);
  return c;
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 4; i++) {
    await tester.runAsync(() async {
      await Future<void>.delayed(const Duration(milliseconds: 30));
    });
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> shoot(WidgetTester tester, String name) async {
  await settle(tester);
  await tester.runAsync(() async {
    final render = boundary.currentContext!.findRenderObject()! as RenderRepaintBoundary;
    final image = await render.toImage(pixelRatio: 1);
    final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
    final file = File('$outDir/$name.png');
    await file.parent.create(recursive: true);
    await file.writeAsBytes(bytes!.buffer.asUint8List());
  });
}

// ---------- 시안과 같은 예시 값 ----------

const pr = 'https://github.com/pjh6954/quiet-space-voyage/pull/28';

Map<String, dynamic> issue(int n, String title, String state, String status, {int attempts = 1, int problems = 0, String? reason, String? job}) => {
  'number': n, 'job': job ?? 'job-$n', 'title': title, 'state': state, 'status': status, 'attempts': attempts, 'problems': problems,
  'current': null, 'now': '', 'done_steps': const <String>[], 'started_at': '2026-11-06T13:00:00', 'ended_at': null, 'merged': status == 'done',
  'reason': ?reason,
};

FakeAutomation mockWorld() {
  final issues = [
    issue(20, '비행 물리', 'done', 'done', attempts: 3, problems: 2),
    issue(21, '먼 별계로 건너뛰고 첫 화면으로 삼는다', 'skipped', 'skipped', attempts: 0, reason: '앞 이슈 #24 가 합쳐지지 않아 시작하지 않음', job: null)..['job'] = null,
    issue(23, '비행선을 직접 몰고 3차원 우주를 나아간다', 'done', 'done', problems: 2),
    issue(24, '예시: 우주를 실사에 가깝게 그린다', 'waiting', 'gave_up', attempts: 3, problems: 3, reason: '인수 시험 실패 1개 · 이 브랜치에 안 합쳐짐'),
    issue(27, '예시: 일지를 별계 단위로 넓힌다', 'done', 'done'),
  ];
  final f = FakeAutomation()
    ..summary = {'running': 0, 'waiting': 2, 'latest': 'r1', 'counts': {'merged': 3, 'gave_up': 1, 'blocked': 0, 'skipped': 1}, 'review': true}
    ..run = {'id': 'r1', 'repo': 'pjh6954/quiet-space-voyage', 'status': 'done', 'alive': false, 'has_report': true, 'issues': issues};
  f.reviews['r1'] = {
    'run': 'r1', 'repo': 'pjh6954/quiet-space-voyage', 'status': 'done', 'alive': false, 'branch': 'auto/2026-11-06', 'pr': pr, 'tip': '6b715f2aa',
    'issues': issues, 'counts': {'merged': 3, 'gave_up': 1, 'blocked': 0, 'skipped': 1}, 'merge': null, 'owner': 'pjh6954', 'method': 'merge',
    'final_failed': [], 'main_conflict': false, 'review_note': '', 'report': '# 보고서', 'direction': null,
  };
  f.prs['r1'] = {'url': pr, 'state': 'OPEN', 'draft': true, 'head': '6b715f2aa', 'me': 'pjh6954', 'owner': 'pjh6954', 'is_owner': true};
  f.reports['r1'] = mockReport;
  f.history = {
    'repos': ['pjh6954/quiet-space-voyage'],
    'totals': {'merged': 8, 'tried': 8, 'first_try': 6, 'false_done': 0, 'avg_issue_sec': 840, 'avg_issue_tokens': null},
    'problems': [
      {'kind': 'qa_test', 'count': 9}, {'kind': 'denied', 'count': 6}, {'kind': 'review_fix', 'count': 4}, {'kind': 'cli_error', 'count': 1},
    ],
    'roles': [
      {'step': 'implement', 'model': 'sonnet', 'calls': 12, 'avg_sec': 174, 'flags': null, 'misjudged': null},
      {'step': 'acceptance', 'model': 'haiku', 'calls': 3, 'avg_sec': 30, 'flags': null, 'misjudged': 3},
      {'step': 'acceptance', 'model': 'opus', 'calls': 9, 'avg_sec': 216, 'flags': null, 'misjudged': 0},
      {'step': 'review', 'model': 'haiku', 'calls': 12, 'avg_sec': 54, 'flags': 4, 'misjudged': 0},
    ],
    'rows': [
      {'kind': 'run', 'id': 'a', 'open': 'r1', 'started_at': '2026-11-06T08:55:00', 'merged': 0, 'gave_up': 3, 'skipped': 0, 'sec': 1080, 'tokens': null,
       'result': '실행기 결함: 시험이 올바른 코드를 떨어뜨림', 'bad': true},
      {'kind': 'run', 'id': 'b', 'open': 'r1', 'started_at': '2026-11-06T09:59:00', 'merged': 3, 'gave_up': 0, 'skipped': 0, 'sec': 1080, 'tokens': null, 'result': '병합함', 'bad': false},
      {'kind': 'run', 'id': 'c', 'open': 'r1', 'started_at': '2026-11-06T11:57:00', 'merged': 2, 'gave_up': 0, 'skipped': 0, 'sec': 1740, 'tokens': null, 'result': '병합함', 'bad': false},
      {'kind': 'run', 'id': 'd', 'open': 'r1', 'started_at': '2026-11-06T13:28:00', 'merged': 2, 'gave_up': 0, 'skipped': 0, 'sec': 1620, 'tokens': null, 'result': '병합함', 'bad': false},
    ],
  };
  f.jobs['job-23'] = {
    'job': 'job-23', 'state': 'done', 'status': 'done', 'attempts': 1, 'calls': [], 'calls_count': 9, 'turns': 212, 'model_sec': 1020, 'tokens': null,
    'progress': [
      {'at': '2026-11-06T14:24:40', 'step': 'qa', 'attempt': 1, 'ok': null, 'note': '깨끗한 폴더에서 인수 시험'},
      {'at': '2026-11-06T14:24:43', 'step': 'qa', 'attempt': 1, 'ok': false, 'note': 'QA 실패: 5개 실패'},
    ],
  };
  f.problemRows = [
    {'n': 0, 'at': '2026-11-06T14:24:43', 'kind': 'qa_test', 'step': 'arbitrate', 'attempt': 1, 'summary': '구역 경계를 넘을 때 끊김을 보는 시험 등 5개 실패', 'call': null, 'handled': '시험 다시 씀'},
    {'n': 1, 'at': '2026-11-06T14:21:24', 'kind': 'denied', 'step': 'implement', 'attempt': 1, 'summary': '사용자 이름을 지어낸 git commit', 'call': 3, 'handled': '실행기가 커밋'},
  ];
  Map<String, dynamic> tool(String id, String at, String step, String name, String target, num? sec, {bool ok = true, int call = 3}) =>
      {'id': id, 'event': 'start', 'at': at, 'call': call, 'step': step, 'tool': name, 'target': target};
  f.tools = [
    tool('t1', '2026-11-06T14:21:02', 'implement', 'Write', 'web/space.js', 0.1), {'id': 't1', 'event': 'end', 'ok': true, 'sec': 0.1},
    tool('t2', '2026-11-06T14:21:09', 'implement', 'Bash', 'python -m pytest -q', 27), {'id': 't2', 'event': 'end', 'ok': true, 'sec': 27},
    tool('t3', '2026-11-06T14:21:24', 'implement', 'Bash', 'git -c user.name=... commit', null), {'id': 't3', 'event': 'end', 'ok': false},
    tool('t4', '2026-11-06T14:25:03', 'arbitrate', 'Read', 'web/space.js', 0.1, call: 7), {'id': 't4', 'event': 'end', 'ok': true, 'sec': 0.1},
  ];
  f.calls['job-23/3/transcript'] = {'hidden': false, 'truncated': false, 'text': '판정 호출 14:25:40\n첫 줄: TEST\n이유(예시): 이 시험은 ...\n[경로 가림]/web/space.js 를 읽음\n...'};
  return f;
}

const mockReport = '''# 자동화 실행 보고서 20261106-132800

저장소 `pjh6954/quiet-space-voyage` · 상태 done

## 결론

합침 3 · 포기 1 · 건너뜀 1. 첫 시도 통과 2개. 실행 시간 2시간 10분. 사용 한도 대기 0회.

## 이슈별 결과

| 이슈 | 결과 | 시도 | 시간 | 문제 |
|---|---|---|---|---|
| #20 | 완료 | 3 | 17분 | 2 |
| #23 | 완료 | 1 | 21분 | 2 |
| #24 | 포기 | 3 | 48분 | 3 |

## 문제와 원인

- **#24 QA 실패(코드 쪽) 3회:** 인수 시험이 실사 그래픽의 밝기를 잰다.
- **차단된 동작 1건:** 사용자 이름을 지어낸 커밋.
''';

Map<String, dynamic> readJson(String name) => jsonDecode(File('$realDir/$name').readAsStringSync()) as Map<String, dynamic>;

void main() {
  setUpAll(loadFonts);

  group('시안 예시 값', () {
    testWidgets('끝난 뒤', (tester) async {
      await openPage(tester, mockWorld());
      await shoot(tester, 'app-Review');
    }, skip: outDir == null);

    testWidgets('기록 탭', (tester) async {
      await openPage(tester, mockWorld());
      await tester.tap(find.byKey(const Key('tab-history')));
      await shoot(tester, 'app-History');
    }, skip: outDir == null);

    testWidgets('이슈 로그', (tester) async {
      await openPage(tester, mockWorld());
      await tester.tap(find.byKey(const Key('log-23')));
      await shoot(tester, 'app-Logs');
    }, skip: outDir == null);

    testWidgets('화면 대조 지적의 찍은 그림', (tester) async {
      final f = mockWorld();
      f.problemRows = [
        {'n': 0, 'at': '2026-11-06T14:24:43', 'kind': 'look_fix', 'step': 'look', 'attempt': 2, 'summary': '화면 대조 지적: 바닥이 평면이다. 기준 그림은 비스듬히 내려다본 입체다', 'call': null, 'handled': ''},
      ];
      f.shots['job-23/2'] = {'attempt': 2, 'files': ['office.png'], 'verdict': 'FIX\n1. 바닥이 마름모 격자다: 다름. 찍은 그림은 위에서 본 평면 상자다.\n2. 벽 두 면: 다름. 벽이 없다.'};
      final sample = File('$outDir/mock-Review.png');     // 그림 칸이 실제 PNG 를 그리는지 보려고 시안 그림 하나를 찍은 그림 대신 쓴다
      if (sample.existsSync()) f.shotBytes['job-23/2/office.png'] = sample.readAsBytesSync();
      await openPage(tester, f);
      await tester.tap(find.byKey(const Key('log-23')));
      await settle(tester);
      await tester.runAsync(() async {
        for (final e in find.byType(Image).evaluate()) {
          await precacheImage((e.widget as Image).image, e);
        }
      });
      await shoot(tester, 'app-Look');
    }, skip: outDir == null);

    testWidgets('실행 보고서', (tester) async {
      await openPage(tester, mockWorld());
      await tester.tap(find.text('실행 보고서'));
      await shoot(tester, 'app-Report');
    }, skip: outDir == null);
  });

  group('실제 기록(복사본)', () {
    FakeAutomation realWorld() {
      final summary = readJson('summary.json');
      final run = readJson('run.json');
      final latest = summary['latest'] as String;
      final f = FakeAutomation()
        ..summary = summary
        ..run = run
        ..history = readJson('history.json');
      f.runs[latest] = run;
      f.reviews[latest] = readJson('review.json');
      f.prs[latest] = readJson('pr.json');
      final job = readJson('job.json');
      f.jobs[job['job'] as String] = job;
      f.problemRows = (jsonDecode(File('$realDir/problems.json').readAsStringSync()) as List).cast<Map<String, dynamic>>();
      f.tools = (readJson('tools.json')['rows'] as List).cast<Map<String, dynamic>>();
      final transcripts = Directory('$realDir/transcript');
      if (transcripts.existsSync()) {
        for (final file in transcripts.listSync().whereType<File>()) {
          final n = file.uri.pathSegments.last.split('.').first;
          f.calls['${job['job']}/$n/transcript'] = {'hidden': false, 'truncated': false, 'text': file.readAsStringSync()};
        }
      }
      // 실제 run 의 id 가 r1 이 아니므로 지금 탭이 그 실행을 읽게 한다
      return f;
    }

    testWidgets('끝난 뒤 · 실제', (tester) async {
      final f = realWorld();
      await openPage(tester, f);
      await shoot(tester, 'real-Review');
      await tester.tap(find.byKey(Key('log-${(f.run['issues'] as List).first['number']}')));
      await shoot(tester, 'real-Logs');
    }, skip: outDir == null || realDir == null);

    testWidgets('기록 탭 · 실제', (tester) async {
      await openPage(tester, realWorld());
      await tester.tap(find.byKey(const Key('tab-history')));
      await shoot(tester, 'real-History');
    }, skip: outDir == null || realDir == null);
  });
}
