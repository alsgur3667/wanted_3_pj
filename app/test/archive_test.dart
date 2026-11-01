import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'chat_controller_test.dart' show FakeHost, signedIn;
import 'home_page_test.dart' show pump;

void main() {
  test('보관하면 내 대화에서 빠지고, 보관함에서 되돌리거나 완전히 지운다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'hyunwoo');
    await ctrl.newPersonal();
    await ctrl.newPersonal();
    final [newer, older] = ctrl.personal.map((c) => c['id'] as String).toList();
    await ctrl.archivePersonal(newer); // 열려 있던 대화를 보관하면 홈으로
    expect(ctrl.personal.map((c) => c['id']), [older]);
    expect(ctrl.conversationId, isNot(newer));
    expect((await ctrl.archivedPersonal()).map((c) => c['id']), [newer]);

    await ctrl.restorePersonal(newer);
    expect(ctrl.personal.map((c) => c['id']), containsAll([newer, older]));

    await ctrl.archivePersonal(older);
    await ctrl.deleteArchived(older);
    expect(await ctrl.archivedPersonal(), isEmpty);
    expect(host.personal.map((c) => c['id']), [newer]);
  });

  test('시연 «대화 비우기»는 내 대화도 모두 지운다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'hyunwoo');
    await ctrl.newPersonal();
    await ctrl.openChannelNamed('개발');
    await ctrl.clearProjectChats();
    expect(host.personal, isEmpty);
    expect(ctrl.personal, isEmpty);
  });

  testWidgets('사이드바: 내 대화의 ⋯ 메뉴로 보관하고, 보관함에서 완전히 삭제한다', (tester) async {
    final host = FakeHost();
    final ctrl = await pump(tester, host);
    await tester.runAsync(() async {
      await ctrl.chooseAccount('hyunwoo');
      await ctrl.newPersonal();
    });
    await tester.pumpAndSettle();
    final id = ctrl.personal.single['id'];

    await tester.tap(find.byTooltip('대화 메뉴'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('보관'));
    await tester.pumpAndSettle();
    expect(ctrl.personal, isEmpty);

    await tester.tap(find.byTooltip('보관함'));
    await tester.pumpAndSettle();
    expect(find.text('보관함'), findsWidgets);
    expect(find.text('새 대화'), findsOneWidget);
    await tester.tap(find.widgetWithText(TextButton, '완전히 삭제'));
    await tester.pumpAndSettle();
    expect(find.text('대화를 완전히 지울까요?'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, '삭제'));
    await tester.pumpAndSettle();
    expect(host.personal.where((c) => c['id'] == id), isEmpty);
    expect(find.text('보관한 대화가 없어요'), findsOneWidget);
  });
}
