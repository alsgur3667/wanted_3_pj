import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/ui/automation/report_markdown.dart';
import 'package:agent_desktop/ui/selection.dart';
import 'package:agent_desktop/ui/theme.dart';

/// 앱 어디서나 글을 끌어서 고르고 복사한다(11/11 2단계).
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

  testWidgets('단추는 그대로 눌린다', (tester) async {
    await boot(tester);
    await tester.tap(find.text('열기'));
    await tester.pumpAndSettle();
    expect(find.text('대화상자 글'), findsOneWidget);
  });
}
