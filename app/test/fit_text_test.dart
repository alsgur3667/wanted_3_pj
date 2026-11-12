import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/ui/fit_text.dart';

/// 요약 자리의 글은 줄이고, 잘렸을 때만 마우스를 올리면 전체 글을 보인다(11/11 다시 판단)
void main() {
  Future<void> pump(WidgetTester tester, String text, double width) => tester.pumpWidget(MaterialApp(
        home: Scaffold(body: Center(child: SizedBox(width: width, child: FitText(text, key: const Key('fit'), maxLines: 1)))),
      ));

  testWidgets('잘리면 «...» 로 줄이고 말풍선에 전체 글을 둔다', (tester) async {
    const long = '사무실 화면을 이 앱의 새 도구 화면으로 옮긴다. 앞선 시도는 평면 상자 칸으로 만들어 원본과 달랐다';
    await pump(tester, long, 160);
    final t = tester.widget<Text>(find.descendant(of: find.byKey(const Key('fit')), matching: find.byType(Text)).first);
    expect(t.maxLines, 1);
    expect(t.overflow, TextOverflow.ellipsis);
    expect(find.byWidgetPredicate((w) => w is Tooltip && w.message == long), findsOneWidget);
  });

  testWidgets('다 들어가면 말풍선이 없다', (tester) async {
    await pump(tester, '짧은 글', 400);
    expect(find.byType(Tooltip), findsNothing);
  });
}
