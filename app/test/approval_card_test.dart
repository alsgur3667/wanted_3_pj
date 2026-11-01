import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/events.dart';
import 'package:agent_desktop/state/timeline.dart';
import 'package:agent_desktop/ui/cards/approval_card.dart';
import 'package:agent_desktop/ui/cards/result_table.dart';
import 'package:agent_desktop/ui/theme.dart';

final body = List.generate(20, (i) => '본문 ${i + 1}째 줄').join('\n');
final longLine = '남기지 않음 — 지수의 작업 도구: Notion 연결 대상이 비어 있다: 프로젝트 설정에서 데이터베이스 ID 를 넣어 주세요 ' * 3;

Widget wrap(Widget child) => MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(body: Center(child: SizedBox(width: 700, child: SingleChildScrollView(child: child)))),
    );

Future<void> openPreview(WidgetTester tester, TableData table) async {
  await tester.pumpWidget(wrap(ApprovalCardView(
    card: ApprovalCard('a1', 'c1', '현우의 GitHub 에 할 일을 만든다', table),
    agentName: '작업 도구 담당',
    onDecide: (_) {},
  )));
  await tester.tap(find.textContaining('미리보기'));
  await tester.pumpAndSettle();
}

void main() {
  final preview = TableData(['칸', '내용'], [
    ['제목', '쿠폰 적용 시 결제 금액이 이상해요'],
    ['내용', body],
    ['기록', longLine],
  ]);

  testWidgets('미리보기의 여러 줄 내용은 32px 칸에 갇히지 않고, 12줄 남짓에서 안쪽으로 스크롤한다', (tester) async {
    await openPreview(tester, preview);
    final value = find.byKey(const ValueKey('preview-value-내용'));
    expect(value, findsOneWidget);
    final height = tester.getSize(value).height;
    expect(height, greaterThan(150)); // 예전에는 32px 줄 하나
    expect(height, lessThanOrEqualTo(260)); // B 안: 높이 제한
    expect(find.descendant(of: value, matching: find.byType(Scrollbar)), findsOneWidget); // 넘치면 보이는 스크롤 막대
  });

  testWidgets('미리보기는 가로로 스크롤하지 않고 긴 줄을 줄바꿈한다', (tester) async {
    await openPreview(tester, preview);
    final horizontal = find.byWidgetPredicate((w) => w is Scrollable && w.axisDirection == AxisDirection.right);
    expect(find.descendant(of: find.byType(ApprovalCardView), matching: horizontal), findsNothing);
    final record = find.byKey(const ValueKey('preview-value-기록'));
    expect(tester.getSize(record).width, lessThanOrEqualTo(700));
    expect(tester.getSize(record).height, greaterThan(32)); // 여러 줄로 감김
    expect(find.byType(ResultTable), findsNothing);
  });

  testWidgets('칸이 두 개가 아닌 표는 공용 표로 보이고, 여러 줄 칸도 잘리지 않는다', (tester) async {
    await openPreview(tester, TableData(['항목', '제목', '상태'], [['#2', '줄 하나\n줄 둘\n줄 셋', '닫힘']]));
    expect(find.byType(ResultTable), findsOneWidget);
    final row = find.ancestor(of: find.text('줄 하나\n줄 둘\n줄 셋'), matching: find.byType(SelectableText));
    expect(tester.getSize(row.first).height, greaterThan(32));
  });
}
