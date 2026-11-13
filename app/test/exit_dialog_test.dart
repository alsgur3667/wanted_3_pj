import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/ui/exit_dialog.dart';
import 'package:agent_desktop/ui/theme.dart';

/// 종료 확인 창(11/13)
Future<Future<bool>> ask(WidgetTester tester, int running) async {
  late Future<bool> answer;
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: Builder(builder: (context) {
      return TextButton(onPressed: () => answer = confirmExit(context, running), child: const Text('열기'));
    }),
  ));
  await tester.tap(find.text('열기'));
  await tester.pumpAndSettle();
  return answer;
}

void main() {
  testWidgets('도는 작업 수와 함께 묻고, «종료» 면 참', (tester) async {
    final answer = await ask(tester, 2);
    expect(find.text('프로그램을 완전히 종료할까요?'), findsOneWidget);
    expect(find.textContaining('돌고 있는 자동화 작업 2개를 멈춥니다'), findsOneWidget);
    await tester.tap(find.byKey(const Key('exit-confirm')));
    await tester.pumpAndSettle();
    expect(await answer, isTrue);
  });

  testWidgets('«취소» 나 바깥을 누르면 거짓', (tester) async {
    final answer = await ask(tester, 0);
    await tester.tap(find.byKey(const Key('exit-cancel')));
    await tester.pumpAndSettle();
    expect(await answer, isFalse);
    final again = await ask(tester, 0);
    await tester.tapAt(const Offset(5, 5));
    await tester.pumpAndSettle();
    expect(await again, isFalse);
  });
}
