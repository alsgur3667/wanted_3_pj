import 'dart:async';

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/ui/home_page.dart';
import 'package:agent_desktop/ui/selection.dart';
import 'package:agent_desktop/ui/theme.dart';
import 'chat_controller_test.dart' show FakeHost;

const _report = '# 자동화 실행 보고서 r1\n\n## 결론\n\n완료 하나\n\n| 이슈 | 결과 |\n|---|---|\n| #69 | 합침 |\n';

/// 실제 앱처럼 옆 메뉴가 있는 바탕 화면에서 실행 보고서를 열고 끌어서 복사한다(11/11 사용자 확인: 옆 메뉴만 골라짐)
void main() {
  testWidgets('바탕 화면 안의 실행 보고서도 끌어서 복사한다', (tester) async {
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String?;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final host = FakeHost()
      ..automationSummary = {'running': 1, 'waiting': 0, 'latest': 'r1'}
      ..automationRuns['r1'] = {'id': 'r1', 'alive': true, 'status': 'running', 'has_report': true, 'repo': 'a/b', 'issues': []}
      ..automationReports['r1'] = _report;
    final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      builder: (context, child) => appBuilder(context, MediaQuery(data: MediaQuery.of(context).copyWith(disableAnimations: true), child: child!)),
      home: HomePage(controller: ctrl, openSettings: (_) async {}),
    ));
    await tester.pumpAndSettle();
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    await ctrl.automation.refresh();
    await tester.pumpAndSettle();
    await tester.tap(find.text('자동화 작업').first);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('tab-progress')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('실행 보고서'));
    await tester.pumpAndSettle();
    final from = find.text('자동화 실행 보고서 r1', findRichText: true), to = find.text('합침', findRichText: true);
    expect(from, findsOneWidget);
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
    expect(copied, contains('자동화 실행 보고서 r1'));
    expect(copied, contains('합침'));
    expect(copied, isNot(contains('파일 정리')), reason: '옆 메뉴 글이 섞이지 않는다');

    // 대화상자에서 끌어도 뒤의 옆 메뉴 글은 섞이지 않는다(11/11 사용자 확인 3번)
    copied = null;
    unawaited(showDialog<void>(context: tester.element(find.byType(HomePage)), builder: (_) => const AlertDialog(title: Text('일일 보고'), content: Text('대화상자 본문'))));
    await tester.pumpAndSettle();
    final title = find.text('일일 보고');
    final g2 = await tester.startGesture(tester.getTopLeft(title) + const Offset(1, 2), kind: PointerDeviceKind.mouse);
    await tester.pump();
    await g2.moveTo(const Offset(20, 500)); // 옆 메뉴 쪽으로 끈다
    await tester.pump();
    await g2.up();
    await tester.pump();
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyC);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pump();
    expect(copied ?? '', isNot(contains('파일 정리')), reason: '대화상자 고르기가 옆 메뉴로 번지지 않는다');
  });
}
