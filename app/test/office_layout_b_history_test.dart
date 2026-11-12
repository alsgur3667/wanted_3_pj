import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/ui/office/office_chevron.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/theme.dart';

String _reportText = '오늘 보고 내용';

HostClient _fake(List<String> paths, {bool fail = false}) => HostClient(
  client: MockClient((req) async {
    final p = req.url.path;
    paths.add(p);
    Object body = {'layout': 'b'};
    if (p == '/automation/summary') {
      if (fail) return http.Response('x', 500);
      body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
    } else if (p == '/automation/runs/r1') {
      Map<String, dynamic> it(int n, String st, String title) => {
        'number': n,
        'job': 'job-$n',
        'title': title,
        'state': st,
        'current': {'step': 'work'},
      };
      body = {
        'id': 'r1',
        'alive': true,
        'started_at': '2026-11-08T21:00:00',
        'issues': [it(1, 'done', '로그인 화면 고치기'), it(2, 'running', '목록 정렬 추가')],
      };
    } else if (p == '/automation/jobs/job-2') {
      body = {
        'attempts': 2,
        'model_sec': 30,
        'calls': [{}, {}, {}],
      };
    } else if (p == '/automation/runs/r1/report') {
      body = {'text': _reportText};
    } else if (p == '/automation/directions') {
      body = [];
    }
    return http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      200,
      headers: {'content-type': 'application/json'},
    );
  }),
);

Future<(List<String>, List<(int, String, String)>)> _boot(
  WidgetTester tester, {
  bool fail = false,
}) async {
  tester.view.physicalSize = const Size(1600, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final paths = <String>[];
  final opened = <(int, String, String)>[];
  final ctrl = OfficeController(AutomationController(_fake(paths, fail: fail)));
  await tester.pumpWidget(
    MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(
        body: OfficePage(
          ctrl: ctrl,
          onOpenIssue: (n, j, t) => opened.add((n, j, t)),
        ),
      ),
    ),
  );
  await tester.pump(const Duration(milliseconds: 200));
  await tester.pump(const Duration(milliseconds: 200));
  return (paths, opened);
}

void main() {
  testWidgets('운영 패널 접기 단추가 공용 꺾쇠를 쓴다', (tester) async {
    await _boot(tester);
    expect(
      find.descendant(
        of: find.byKey(const Key('office-ops-fold')),
        matching: find.byType(OfficeChevron),
      ),
      findsOneWidget,
    );
  });

  testWidgets('위치 순서와 실행 → 작업 → 상세', (tester) async {
    final (_, opened) = await _boot(tester);
    double top(String k) => tester.getTopLeft(find.byKey(Key(k))).dy;
    expect(top('office-ops-panel'), greaterThan(top('office-room-paint')));
    expect(top('office-history-panel'), greaterThan(top('office-ops-panel')));
    expect(find.text('작업을 선택해 주세요.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('office-history-run-0')));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(find.byKey(const Key('office-history-issue-2')));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('시도 2회'), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('office-history-open')));
    await tester.tap(find.byKey(const Key('office-history-open')));
    expect(opened.single.$1, 2);
    expect(opened.single.$2, 'job-2');
    expect(find.byType(Icon), findsNothing);
    final texts = find.descendant(
      of: find.byKey(const Key('office-b-body')),
      matching: find.byType(Text),
    );
    for (final w in tester.widgetList<Text>(texts)) {
      final s = w.data ?? w.textSpan?.toPlainText() ?? '';
      expect(RegExp(r'[A-Za-z]+').hasMatch(s), isFalse, reason: s);
    }
  });

  testWidgets('일일 보고 대화상자', (tester) async {
    await _boot(tester);
    await tester.ensureVisible(find.text('일일 보고 목록'));
    await tester.tap(find.text('일일 보고 목록'));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 300));
    expect(
      find.descendant(
        of: find.byType(AlertDialog),
        matching: find.text('오늘 보고 내용', findRichText: true),
      ),
      findsOneWidget,
    );
  });

  group('일일 보고를 보기 좋게(11/11)', () {
    const md = '# 자동화 실행 보고서 r1\n\n저장소 `a/b` · 상태 done\n\n## 결론\n\n완료 1.\n\n'
        '| 이슈 | 결과 | 토큰 |\n|---|---|---|\n| #69 | 완료 | 입력 44 · 출력 19,644 · 캐시 읽기 348,206 |\n\n'
        '## 통합 브랜치\n\n- #69 합침: [이 이슈의 변경](https://github.com/pjh6954/quiet-space-voyage/compare/cf3e93022f632396da8060aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa%5E...cf3e93022f632396da8060aaaaaaaaaaaaaaaaaaaa)\n';
    setUp(() => _reportText = md);
    tearDown(() => _reportText = '오늘 보고 내용');

    Future<void> open(WidgetTester tester) async {
      await _boot(tester);
      await tester.ensureVisible(find.text('일일 보고 목록'));
      await tester.tap(find.text('일일 보고 목록'));
      await tester.pump(const Duration(milliseconds: 100));
      await tester.pump(const Duration(milliseconds: 300));
    }

    Iterable<String> shown(WidgetTester tester) => tester
        .widgetList<RichText>(find.descendant(of: find.byType(AlertDialog), matching: find.byType(RichText)))
        .map((w) => w.text.toPlainText());

    testWidgets('md 기호 없이 제목 · 표 · 링크 글자로 보인다', (tester) async {
      await open(tester);
      final all = shown(tester).join(' / ');
      expect(all, contains('자동화 실행 보고서 r1'));
      expect(all, contains('이 이슈의 변경'));
      expect(all, isNot(contains('](https')), reason: '링크 주소가 글로 드러나지 않는다');
      expect(all, isNot(contains('|---')), reason: '표 구분줄이 보이지 않는다');
      expect(all, isNot(contains('## ')), reason: '제목 기호가 보이지 않는다');
      expect(find.descendant(of: find.byType(AlertDialog), matching: find.byType(Table)), findsOneWidget);
    });

    testWidgets('긴 줄이 있어도 대화상자는 창 안에 있다', (tester) async {
      await open(tester);
      expect(tester.takeException(), isNull);
      final box = tester.getRect(find.byType(AlertDialog));
      final view = tester.view.physicalSize / tester.view.devicePixelRatio;
      expect(box.left, greaterThanOrEqualTo(0));
      expect(box.right, lessThanOrEqualTo(view.width), reason: '창 밖으로 밀려나 잘리지 않는다');
    });

    testWidgets('원문 복사 단추는 md 원문을 클립보드에 넣는다', (tester) async {
      String? copied;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
        if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String?;
        return null;
      });
      addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
      await open(tester);
      await tester.tap(find.text('원문 복사'));
      await tester.pump();
      expect(copied, md);
    });
  });

  testWidgets('읽기 오류면 연결 끊김', (tester) async {
    await _boot(tester, fail: true);
    final t = tester.widget<Text>(find.byKey(const Key('office-ops-host')));
    expect(t.data, contains('연결 끊김'));
  });

  testWidgets('전체 새로고침은 읽기를 다시 보낸다', (tester) async {
    final (paths, _) = await _boot(tester);
    final before = paths.where((p) => p == '/automation/summary').length;
    await tester.ensureVisible(find.byKey(const Key('office-history-refresh')));
    await tester.tap(find.byKey(const Key('office-history-refresh')));
    await tester.pump(const Duration(milliseconds: 200));
    expect(
      paths.where((p) => p == '/automation/summary').length,
      greaterThan(before),
    );
  });
}
