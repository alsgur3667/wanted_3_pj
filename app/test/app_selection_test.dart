import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/review_view.dart';
import 'package:flutter/services.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/ui/automation/report_markdown.dart';
import 'package:agent_desktop/ui/selection.dart';
import 'package:agent_desktop/ui/theme.dart';

/// 앱 어디서나 글을 끌어서 고르고 복사한다(11/11 2단계).
const report = '# 자동화 실행 보고서 r1\n\n## 결론\n\n완료 하나\n\n| 이슈 | 결과 |\n|---|---|\n| #69 | 합침 |\n';

void main() {
  String? copied;
  setUp(() => copied = null);

  Future<void> boot(WidgetTester tester) async {
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String?;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    await tester.pumpWidget(MaterialApp(
      builder: appBuilder,
      home: Scaffold(
        body: Builder(
          builder: (context) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('첫째 줄 글'),
            const Text('둘째 줄 글'),
            TextButton(
              onPressed: () => showDialog<void>(context: context, builder: (_) => const AlertDialog(content: Text('대화상자 글'))),
              child: const Text('열기'),
            ),
          ]),
        ),
      ),
    ));
  }

  Future<void> dragCopy(WidgetTester tester, Finder from, Finder to) async {
    final g = await tester.startGesture(tester.getTopLeft(from) + const Offset(1, 2), kind: PointerDeviceKind.mouse);
    await tester.pump();
    await g.moveTo(tester.getBottomRight(to) - const Offset(1, 2));
    await tester.pump();
    await g.up();
    await tester.pump();
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyC);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pump();
  }

  testWidgets('화면 글 여러 줄을 끌어서 복사할 수 있다', (tester) async {
    await boot(tester);
    await dragCopy(tester, find.text('첫째 줄 글'), find.text('둘째 줄 글'));
    expect(copied, contains('첫째 줄 글'));
    expect(copied, contains('둘째 줄 글'));
  });

  testWidgets('대화상자 글도 끌어서 복사할 수 있다', (tester) async {
    await boot(tester);
    await tester.tap(find.text('열기'));
    await tester.pumpAndSettle();
    await dragCopy(tester, find.text('대화상자 글'), find.text('대화상자 글'));
    expect(copied, '대화상자 글');
  });

  testWidgets('md 로 그린 보고서(표 포함)도 끌어서 복사할 수 있다', (tester) async {
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String?;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      builder: appBuilder,
      home: const Scaffold(body: SingleChildScrollView(child: ReportMarkdown('## 결론\n\n완료 하나\n\n| 이슈 | 결과 |\n|---|---|\n| #69 | 합침 |\n'))),
    ));
    await dragCopy(tester, find.text('결론', findRichText: true), find.text('합침', findRichText: true));
    expect(copied, contains('완료 하나'));
    expect(copied, contains('#69'));
    expect(copied, contains('합침'));
  });

  testWidgets('실행 보고서 화면도 제목부터 표까지 끌어서 복사할 수 있다(11/11 사용자 확인: 안 됨)', (tester) async {
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String?;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = HostClient(client: MockClient((req) async {
      final body = req.url.path.endsWith('/report') ? {'text': report} : <String, dynamic>{};
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200, headers: {'content-type': 'application/json'});
    }));
    final poll = ValueNotifier(0); // 실제 앱은 자동화 상태를 몇 초마다 다시 읽고 화면을 다시 그린다
    final ctrl = AutomationController(client);
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      builder: appBuilder,
      home: Scaffold(
        body: ValueListenableBuilder(
          valueListenable: poll,
          builder: (_, _, _) => ReportView(ctrl: ctrl, runId: 'r1', onBack: () {}, backLabel: '돌아가기'),
        ),
      ),
    ));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 100));
    final from = find.text('자동화 실행 보고서 r1', findRichText: true), to = find.text('합침', findRichText: true);
    final g = await tester.startGesture(tester.getTopLeft(from) + const Offset(1, 2), kind: PointerDeviceKind.mouse);
    await tester.pump();
    await g.moveTo(tester.getCenter(to));
    poll.value++; // 끄는 중에 다시 그린다
    await tester.pump();
    await g.moveTo(tester.getBottomRight(to) - const Offset(1, 2));
    await tester.pump();
    await g.up();
    poll.value++; // 고른 뒤에도 다시 그린다
    await tester.pump();
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyC);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pump();
    expect(copied, contains('자동화 실행 보고서 r1'));
    expect(copied, contains('합침'));
  });

  testWidgets('실행 보고서 화면의 원문 복사는 md 원문을 복사한다', (tester) async {
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String?;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    final client = HostClient(client: MockClient((req) async {
      final body = req.url.path.endsWith('/report') ? {'text': report} : <String, dynamic>{};
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200, headers: {'content-type': 'application/json'});
    }));
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(body: ReportView(ctrl: AutomationController(client), runId: 'r1', onBack: () {}, backLabel: '돌아가기')),
    ));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(find.text('원문 복사'));
    await tester.pump();
    expect(copied, report);
  });

  testWidgets('단추는 그대로 눌린다', (tester) async {
    await boot(tester);
    await tester.tap(find.text('열기'));
    await tester.pumpAndSettle();
    expect(find.text('대화상자 글'), findsOneWidget);
  });
}
