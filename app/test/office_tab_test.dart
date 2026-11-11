import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/ui/office/office_chevron.dart';
import 'package:agent_desktop/ui/office/office_page.dart';

import 'chat_controller_test.dart' show FakeHost;
import 'office_page_test.dart' show goOffice, openHome, summary;

Future<void> openOffice(WidgetTester tester, FakeHost host) async {
  await openHome(tester, host);
  await goOffice(tester);
  await tester.pumpAndSettle();
}

void expectNoEnglish(WidgetTester tester) {
  final texts = find.descendant(of: find.byType(OfficePage), matching: find.byType(Text));
  for (final t in tester.widgetList<Text>(texts)) {
    expect(RegExp(r'[A-Za-z]{2,}').hasMatch(t.data ?? ''), isFalse, reason: t.data);
  }
}

void main() {
  for (final l in ['a', 'b']) {
    testWidgets('$l 배치에도 사무실 자체 머리줄은 없고, 배치 선택은 자동화 머리에 하나 있다(11/10)', (tester) async {
      final host = FakeHost()
        ..automationSummary = summary
        ..officeLayout = l;
      await openOffice(tester, host);
      expect(find.byKey(const Key('office-header')), findsNothing);
      expect(find.byKey(const Key('office-select-bar')), findsOneWidget);
      expect(find.descendant(of: find.byType(OfficePage), matching: find.byKey(const Key('office-select-bar'))), findsNothing);
      expect(find.byKey(const Key('office-top-bar')), findsNothing);
      expect(find.descendant(of: find.byKey(const Key('office-select-bar')), matching: find.text('배치')), findsOneWidget);
      expect(find.descendant(of: find.byKey(const Key('office-select-bar')), matching: find.byKey(const Key('office-layout-select'))), findsOneWidget);
    });
  }

  testWidgets('선택 상자로 B 를 고르면 저장한다', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    await openOffice(tester, host);
    await tester.tap(find.byKey(const Key('office-layout-select')));
    await tester.pumpAndSettle();
    expectNoEnglish(tester);
    await tester.tap(find.text('B: 위 숫자 카드 + 사무실 + 아래 상세').last);
    await tester.pumpAndSettle();
    expect(host.officeLayoutPuts, [
      {'layout': 'b'}
    ]);
    expect(find.byKey(const Key('office-stat-cards')), findsOneWidget);
  });

  testWidgets('연출 단추를 누르면 바뀌고 호스트에 저장한다(11/11)', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    await openOffice(tester, host);
    expect(find.descendant(of: find.byKey(const Key('office-motion')), matching: find.text('연출 일시정지')), findsOneWidget);
    await tester.tap(find.byKey(const Key('office-motion')));
    await tester.pumpAndSettle();
    expect(host.officeMotionPuts, [
      {'motion': 'off'}
    ]);
    expect(find.descendant(of: find.byKey(const Key('office-motion')), matching: find.text('연출 재생')), findsOneWidget);
  });

  testWidgets('저장된 연출 설정을 읽어 그린다', (tester) async {
    final host = FakeHost()
      ..automationSummary = summary
      ..officeMotion = 'off';
    await openOffice(tester, host);
    expect(find.text('연출 재생'), findsOneWidget);
  });

  testWidgets('아이콘 위젯이 없고 화살표는 CustomPaint 다', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    await openOffice(tester, host);
    expect(find.descendant(of: find.byType(OfficePage), matching: find.byType(Icon)), findsNothing);
    expect(find.descendant(of: find.byKey(const Key('office-layout-select')), matching: find.byType(CustomPaint)), findsWidgets);
  });

  testWidgets('선택 상자가 공용 꺾쇠를 쓴다', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    await openOffice(tester, host);
    expect(find.descendant(of: find.byKey(const Key('office-layout-select')), matching: find.byType(OfficeChevron)), findsWidgets);
  });

  testWidgets('호스트가 끊기면 사무실 탭에도 빨간 안내 띠가 뜬다(11/10, 예전 연결 알약 대신)', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    final ctrl = await openHome(tester, host);
    await goOffice(tester);
    await tester.pumpAndSettle();
    expect(find.textContaining('호스트에 연결되지 않았어요'), findsNothing);
    host.automationDown = true;
    await ctrl.automation.refresh();
    await tester.pump();
    expect(find.textContaining('호스트에 연결되지 않았어요'), findsOneWidget);
  });

  testWidgets('화면 글자에 영문 낱말이 없다', (tester) async {
    final host = FakeHost()..automationSummary = summary;
    await openOffice(tester, host);
    expectNoEnglish(tester);
  });
}
