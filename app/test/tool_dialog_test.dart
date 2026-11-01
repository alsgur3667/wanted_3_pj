import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'chat_controller_test.dart' show FakeHost;
import 'tools_section_test.dart' show pump;

const shopDb = {'id': '2f1c9a8b7e6d4c3ba1b2c3d4e5f6a7b8', 'title': '쇼핑앱 기록', 'url': 'u1'};
const memoDb = {'id': '11111111222233334444555555555555', 'title': '회의 메모', 'url': 'u2'};

TextField targetField(WidgetTester tester) => tester.widget<TextField>(find.byType(TextField).last);

Future<void> openDialog(WidgetTester tester) async {
  await tester.tap(find.widgetWithText(OutlinedButton, '바꾸기'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Notion 연결 대상이 비어 있으면 처음 열 때 데이터베이스를 찾아 어느 것을 쓸지 묻는다', (tester) async {
    final host = FakeHost()..notionTargets = {'items': [shopDb, memoDb], 'message': ''};
    await pump(tester, host);
    await openDialog(tester);
    expect(host.calls, contains('GET /trackers/notion/targets'));
    expect(find.text('어느 데이터베이스에 남길까요?'), findsOneWidget);
    expect(targetField(tester).controller!.text, isEmpty); // 여럿이면 사용자가 고른다
    await tester.tap(find.text('회의 메모'));
    await tester.pumpAndSettle();
    expect(targetField(tester).controller!.text, memoDb['id']);
    await tester.tap(find.widgetWithText(FilledButton, '저장'));
    await tester.pumpAndSettle();
    final me = (host.projects.first['members'] as List).cast<Map<String, dynamic>>().firstWhere((m) => m['id'] == 'jisoo');
    expect(me['target'], memoDb['id']);
  });

  testWidgets('보이는 데이터베이스가 하나뿐이면 그것을 채워 둔다', (tester) async {
    final host = FakeHost()..notionTargets = {'items': [shopDb], 'message': ''};
    await pump(tester, host);
    await openDialog(tester);
    expect(targetField(tester).controller!.text, shopDb['id']);
    expect(find.text('쇼핑앱 기록'), findsOneWidget);
  });

  testWidgets('찾지 못하면 이유(통합 연결 안내)를 보여 준다', (tester) async {
    final host = FakeHost()..notionTargets = {'items': [], 'message': '보이는 데이터베이스가 없다: 노션에서 데이터베이스 ··· > 연결 > 통합 추가'};
    await pump(tester, host);
    await openDialog(tester);
    expect(find.textContaining('보이는 데이터베이스가 없다'), findsOneWidget);
    expect(find.widgetWithText(TextButton, '다시 찾기'), findsOneWidget);
  });

  testWidgets('이미 연결 대상이 있으면 저절로 찾지 않고, 단추로 다시 고를 수 있다', (tester) async {
    final host = FakeHost();
    final members = (host.projects.first['members'] as List).cast<Map<String, dynamic>>();
    members.firstWhere((m) => m['id'] == 'jisoo')['target'] = shopDb['id'];
    host.notionTargets = {'items': [shopDb, memoDb], 'message': ''};
    await pump(tester, host);
    await openDialog(tester);
    expect(host.calls, isNot(contains('GET /trackers/notion/targets')));
    await tester.tap(find.widgetWithText(TextButton, '목록에서 고르기'));
    await tester.pumpAndSettle();
    expect(find.text('회의 메모'), findsOneWidget);
  });
}
