// 실제 창 · 글꼴 · 호스트로 자동화 화면을 찍는다. 호스트가 떠 있어야 하며 그 주소를 넘긴다.
// flutter test integration_test/automation_view_test.dart -d windows --dart-define=SHOT_HOST=http://127.0.0.1:8766 --dart-define=SHOT_DIR=C:/shots
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/automation_page.dart';
import 'package:agent_desktop/ui/theme.dart';

const host = String.fromEnvironment('SHOT_HOST');
const dir = String.fromEnvironment('SHOT_DIR');

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  Future<void> shot(GlobalKey key, String name) async {
    final boundary = key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
    final image = await boundary.toImage(pixelRatio: 1);
    final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
    File('$dir/$name.png')
      ..createSync(recursive: true)
      ..writeAsBytesSync(bytes!.buffer.asUint8List());
  }

  Future<void> wait(WidgetTester tester, [int ms = 1200]) async {
    await tester.runAsync(() => Future<void>.delayed(Duration(milliseconds: ms)));
    await tester.pump(const Duration(milliseconds: 100));
  }

  testWidgets('자동화 화면', (tester) async {
    if (host.isEmpty || dir.isEmpty) return;
    for (final brightness in [Brightness.light, Brightness.dark]) {
      final word = brightness == Brightness.light ? 'light' : 'dark';
      final key = GlobalKey();
      final ctrl = AutomationController(HostClient(baseUrl: host));
      await tester.pumpWidget(MaterialApp(
        key: ValueKey(word),
        debugShowCheckedModeBanner: false,
        theme: buildTheme(brightness),
        home: RepaintBoundary(key: key, child: Scaffold(body: AutomationPage(ctrl: ctrl))),
      ));
      await wait(tester);
      for (final view in const {'a': 'A 목록', 'b': 'B 칸반', 'ab': 'A+B'}.entries) {
        await tester.tap(find.text(view.value));
        await wait(tester, 300);
        await shot(key, '$word-${view.key}');
      }
      await tester.tap(find.text('A 목록'));
      await wait(tester, 300);
      final cards = find.byType(InkWell);
      if (cards.evaluate().length > 3) {
        await tester.tap(cards.at(cards.evaluate().length - 1));
        await wait(tester);
        await shot(key, '$word-job');
        for (final tab in ['도구', '문제', '호출', '성능']) {
          // 요약 칸의 «호출» 이 아니라 탭을 누른다
          final found = find.descendant(of: find.byType(TabBar), matching: find.textContaining(tab));
          if (found.evaluate().isEmpty) continue;
          await tester.tap(found.first);
          await wait(tester, 500);
          await shot(key, '$word-job-$tab');
        }
      }
      await tester.pumpWidget(const SizedBox());
      ctrl.dispose();
    }
  });
}
