import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/demo_script.dart';
import 'package:agent_desktop/ui/composer.dart';
import 'package:agent_desktop/ui/demo_panel.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost, signedIn;

const script = DemoScript(title: '현우의 하루', steps: [
  DemoStep(account: 'hyunwoo', channel: '개발', text: '지금 열려 있는 이슈 보여줘', note: '목록과 링크'),
  DemoStep(account: 'jisoo', channel: '진행', text: '왜 하루 더 걸려요?'),
]);

Widget wrap(Widget child) =>
    MaterialApp(theme: buildTheme(Brightness.light), home: Scaffold(body: Center(child: child)));

void main() {
  testWidgets('«다음 대사»를 누르면 장면을 적용하고 몇 번째인지 보인다. 끝나면 버튼을 끈다', (tester) async {
    final ctrl = await tester.runAsync(() => signedIn(FakeHost(), 'jisoo'));
    await tester.pumpWidget(wrap(DemoPanel(ctrl: ctrl!, scripts: const [script], root: Directory.systemTemp.path)));
    expect(find.text('현우의 하루'), findsOneWidget);
    expect(find.textContaining('0 / 2'), findsOneWidget);

    await tester.runAsync(() async {
      await tester.tap(find.textContaining('다음 대사'));
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pump();
    expect(ctrl.me!['id'], 'hyunwoo');
    expect(ctrl.draft, '지금 열려 있는 이슈 보여줘');
    expect(find.textContaining('1 / 2'), findsOneWidget);
    expect(find.text('목록과 링크'), findsOneWidget);

    await tester.runAsync(() async {
      await tester.tap(find.textContaining('다음 대사'));
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pump();
    expect(ctrl.me!['id'], 'jisoo');
    expect(find.textContaining('2 / 2'), findsOneWidget);
    final button = tester.widget<FilledButton>(find.ancestor(of: find.textContaining('다음 대사'), matching: find.byType(FilledButton)));
    expect(button.onPressed, isNull);

    await tester.tap(find.text('처음부터'));
    await tester.pump();
    expect(find.textContaining('0 / 2'), findsOneWidget);
  });

  testWidgets('접으면 «시연» 단추만 남는다', (tester) async {
    final ctrl = await tester.runAsync(() => signedIn(FakeHost(), 'jisoo'));
    await tester.pumpWidget(wrap(DemoPanel(ctrl: ctrl!, scripts: const [script], root: Directory.systemTemp.path)));
    await tester.tap(find.byTooltip('접기'));
    await tester.pump();
    expect(find.textContaining('다음 대사'), findsNothing);
    expect(find.text('시연'), findsOneWidget);
  });

  testWidgets('입력칸은 대사 판이 바뀌면 그 대사로 바뀐다', (tester) async {
    Widget composer(String? draft, int version) => wrap(SizedBox(
          width: 600,
          child: Composer(enabled: true, hint: '', onSend: (_) {}, draft: draft, draftVersion: version),
        ));
    await tester.pumpWidget(composer(null, 0));
    await tester.enterText(find.byType(TextField), '내가 친 글');
    await tester.pumpWidget(composer('대본 대사', 1));
    expect(find.text('대본 대사'), findsOneWidget);
    await tester.pumpWidget(composer('대본 대사', 1)); // 판이 같으면 그대로
    await tester.enterText(find.byType(TextField), '고친 글');
    await tester.pumpWidget(composer('대본 대사', 1));
    expect(find.text('고친 글'), findsOneWidget);
  });

  testWidgets('«대화 비우기»는 한 번 묻고, 비우면 몇 개 지웠는지 보이고 대본을 처음으로 돌린다', (tester) async {
    final host = FakeHost();
    final ctrl = await tester.runAsync(() => signedIn(host, 'jisoo'));
    await tester.pumpWidget(wrap(DemoPanel(ctrl: ctrl!, scripts: const [script], root: Directory.systemTemp.path)));

    await tester.tap(find.byTooltip('대화 비우기'));
    await tester.pumpAndSettle();
    expect(find.textContaining('쇼핑앱'), findsWidgets); // 무엇을 지우는지 확인 창에 보인다
    await tester.tap(find.text('취소'));
    await tester.pumpAndSettle();
    expect(host.messages['c1'], isNotNull);

    await tester.tap(find.byTooltip('대화 비우기'));
    await tester.pumpAndSettle();
    await tester.runAsync(() async {
      await tester.tap(find.widgetWithText(FilledButton, '비우기'));
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pumpAndSettle();
    expect(host.messages['c1'], isNull);
    expect(find.textContaining('메시지 1개를 지웠다'), findsOneWidget);
    expect(find.textContaining('0 / 2'), findsOneWidget);
  });

  testWidgets('«시연 기록 정리»는 지울 목록을 보이고, 확인하면 그 목록만 지우고 결과를 보인다', (tester) async {
    final host = FakeHost();
    final ctrl = await tester.runAsync(() => signedIn(host, 'jisoo'));
    await tester.pumpWidget(wrap(DemoPanel(ctrl: ctrl!, scripts: const [script], root: Directory.systemTemp.path)));

    await tester.runAsync(() async {
      await tester.tap(find.byTooltip('시연 기록 정리(GitHub 이슈 · Notion)'));
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pumpAndSettle();
    expect(find.textContaining('이슈 1개'), findsOneWidget);
    expect(find.textContaining('#44 쿠폰 적용 후 결제 금액 이상'), findsOneWidget);
    expect(find.textContaining('페이지 1개'), findsOneWidget);
    await tester.tap(find.text('취소'));
    await tester.pumpAndSettle();
    expect(host.demoResets, isEmpty);

    await tester.runAsync(() async {
      await tester.tap(find.byTooltip('시연 기록 정리(GitHub 이슈 · Notion)'));
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pumpAndSettle();
    await tester.runAsync(() async {
      await tester.tap(find.widgetWithText(FilledButton, '지우기'));
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pumpAndSettle();
    expect(host.demoResets.single, {'numbers': [44], 'page_ids': ['p1']});
    expect(find.textContaining('GitHub 이슈 1개 · Notion 1개를 정리했다'), findsOneWidget);
  });

  testWidgets('지울 것이 없으면 묻지 않고 알린다', (tester) async {
    final host = FakeHost()
      ..demoPlan = {'github': {'repo': 'o/demo', 'issues': []}, 'notion': {'target': 'x', 'pages': []}, 'problems': []};
    final ctrl = await tester.runAsync(() => signedIn(host, 'jisoo'));
    await tester.pumpWidget(wrap(DemoPanel(ctrl: ctrl!, scripts: const [script], root: Directory.systemTemp.path)));
    await tester.runAsync(() async {
      await tester.tap(find.byTooltip('시연 기록 정리(GitHub 이슈 · Notion)'));
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pumpAndSettle();
    expect(find.textContaining('정리할 것이 없다'), findsOneWidget);
    expect(host.demoResets, isEmpty);
  });

  testWidgets('손잡이를 끌면 패널이 움직이고, 화면 밖으로는 나가지 않는다', (tester) async {
    final ctrl = await tester.runAsync(() => signedIn(FakeHost(), 'jisoo'));
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.light),
      home: Scaffold(
        body: Stack(children: [
          MovableDemoPanel(ctrl: ctrl!, scripts: const [script], root: Directory.systemTemp.path),
        ]),
      ),
    ));
    Positioned at() => tester.widget<Positioned>(
        find.ancestor(of: find.byType(DemoPanel), matching: find.byType(Positioned)).first);
    expect((at().right, at().bottom), (20.0, 120.0));
    await tester.drag(find.byTooltip('끌어서 옮기기'), const Offset(-100, -50));
    await tester.pumpAndSettle();
    // 왼쪽 · 위로 옮겨졌다(끌기 시작 전 손떨림 거리만큼은 덜 움직인다)
    expect(at().right!, greaterThan(90.0));
    expect(at().bottom!, greaterThan(150.0));
    await tester.drag(find.byTooltip('끌어서 옮기기'), const Offset(500, 500));
    await tester.pumpAndSettle();
    expect((at().right, at().bottom), (0.0, 0.0));          // 오른쪽 아래 끝에서 멈춘다
  });
}
