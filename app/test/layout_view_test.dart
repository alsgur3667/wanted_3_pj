import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/ui/cards/layout_view.dart';
import 'package:agent_desktop/ui/theme.dart';

/// 호스트 layout.view() 모양(계획서 예시)
Map<String, dynamic> sampleView({int? choice, int open = 1}) => {
      'plan_id': 'ab12cd34',
      'root': r'C:\Users\u\Downloads',
      'before': [
        {'name': 'my-app', 'dir': true, 'mark': 'bundle', 'note': '코드 프로젝트(.git)', 'item': 7},
        {'name': '회의록_1103.hwp', 'dir': false, 'mark': null, 'item': 2},
        {'name': 'data.zip', 'dir': false, 'mark': 'ask', 'item': 4},
      ],
      'after': [
        {
          'name': '문서',
          'path': r'C:\Users\u\Documents',
          'dir': true,
          'mark': null,
          'children': [
            {
              'name': '회의록',
              'dir': true,
              'mark': 'new',
              'children': [
                {'name': '회의록_1103.hwp', 'dir': false, 'item': 2, 'mark': null},
              ],
            },
          ],
        },
        {
          'name': '다운로드',
          'path': r'C:\Users\u\Downloads',
          'dir': true,
          'mark': 'remain',
          'children': [
            {'name': 'data.zip', 'dir': false, 'item': 4, 'mark': 'ask'},
          ],
        },
      ],
      'questions': [
        {'id': 1, 'item': 4, 'text': 'data.zip은 어디에 둘까요?', 'options': ['문서/압축', '그대로 두기'], 'choice': choice},
      ],
      'open': open,
      'summary': '5개 이동 · 폴더 2개 새로 만듦 · 덩어리 2개 · 확인할 것 1개',
    };

Widget wrap(Widget child, {double width = 700}) => MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(body: Center(child: SizedBox(width: width, child: SingleChildScrollView(child: child)))),
    );

void main() {
  testWidgets('전후 나무와 덩어리 근거, 질문 보기를 그리고 보기를 누르면 onAnswer', (tester) async {
    final answers = <List<int>>[];
    await tester.pumpWidget(wrap(LayoutView(
      view: sampleView(),
      pending: true,
      answering: false,
      onAnswer: (q, o) => answers.add([q, o]),
      onRevise: (_) {},
    )));
    expect(find.text('문서'), findsOneWidget);
    expect(find.text('회의록_1103.hwp'), findsNWidgets(2)); // 전 · 후 양쪽
    expect(find.textContaining('코드 프로젝트(.git)'), findsOneWidget);
    expect(find.byIcon(Icons.lock_outline), findsOneWidget);
    expect(find.textContaining('data.zip은 어디에 둘까요?'), findsOneWidget);
    await tester.tap(find.text('그대로 두기'));
    expect(answers, [
      [1, 1]
    ]);
  });

  testWidgets('답하는 중이거나 결정이 끝나면 보기를 누를 수 없다', (tester) async {
    final answers = <List<int>>[];
    for (final (pending, answering) in [(true, true), (false, false)]) {
      await tester.pumpWidget(wrap(LayoutView(
        view: sampleView(),
        pending: pending,
        answering: answering,
        onAnswer: (q, o) => answers.add([q, o]),
        onRevise: (_) {},
      )));
      await tester.tap(find.text('그대로 두기'), warnIfMissed: false);
    }
    expect(answers, isEmpty);
  });

  testWidgets('고친 부분을 적어 보내면 onRevise, 오류는 보인다', (tester) async {
    final revised = <String>[];
    await tester.pumpWidget(wrap(LayoutView(
      view: sampleView(),
      pending: true,
      answering: false,
      error: '답을 반영하지 못했어요: 없는 보기',
      onAnswer: (_, _) {},
      onRevise: revised.add,
    )));
    expect(find.text('답을 반영하지 못했어요: 없는 보기'), findsOneWidget);
    expect(find.widgetWithText(TextField, '그 밖에 고칠 부분을 말해 주세요'), findsOneWidget);
    await tester.enterText(find.byType(TextField), '회의록은 문서/회의로');
    await tester.testTextInput.receiveAction(TextInputAction.send);
    await tester.pump();
    expect(revised, ['회의록은 문서/회의로']);
  });

  testWidgets('좁으면 전 · 후 나무를 위아래로, 넓으면 나란히 놓는다', (tester) async {
    Future<double> gap(double width) async {
      await tester.pumpWidget(wrap(
          LayoutView(view: sampleView(), pending: true, answering: false, onAnswer: (_, _) {}, onRevise: (_) {}),
          width: width));
      final before = tester.getTopLeft(find.text('정리 전'));
      final after = tester.getTopLeft(find.text('정리 후'));
      return after.dy - before.dy;
    }

    expect(await gap(700), 0);
    expect(await gap(400), greaterThan(0));
  });
}
