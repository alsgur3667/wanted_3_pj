import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/demo_script.dart';

import 'chat_controller_test.dart' show FakeHost;
import 'home_page_test.dart' show pump;

String composerText(WidgetTester tester) => tester.widget<TextField>(find.byType(TextField).last).controller!.text;

void main() {
  testWidgets('계정이 바뀌는 장면(현우 → 지수 #진행)에서도 입력칸에 대사가 들어간다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await tester.runAsync(() => ctrl.chooseAccount('hyunwoo'));
    await tester.runAsync(() => ctrl.applyDemoStep(
        const DemoStep(account: 'hyunwoo', channel: '개발', text: '이번 주 리뷰 대기 뭐 있어?'), root: Directory.systemTemp.path));
    await tester.pumpAndSettle();
    expect(composerText(tester), '이번 주 리뷰 대기 뭐 있어?');

    await tester.runAsync(() => ctrl.applyDemoStep(
        const DemoStep(account: 'jisoo', channel: '진행', text: '왜 하루 더 걸려요?'), root: Directory.systemTemp.path));
    await tester.pumpAndSettle();
    expect(ctrl.placeName, '# 진행');
    expect(composerText(tester), '왜 하루 더 걸려요?');
  });

  testWidgets('홈 화면에 있다가 팀 채팅 장면으로 가도 대사가 들어간다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await tester.runAsync(() => ctrl.chooseAccount('jisoo')); // 고른 뒤에는 홈 화면
    await tester.pumpAndSettle();
    await tester.runAsync(() => ctrl.applyDemoStep(
        const DemoStep(account: 'jisoo', channel: '팀 채팅', text: '결제 화면 좀 이상한데…'), root: Directory.systemTemp.path));
    await tester.pumpAndSettle();
    expect(ctrl.inTeamChat, isTrue);
    expect(composerText(tester), '결제 화면 좀 이상한데…');
  });

  testWidgets('보낸 대사는 화면을 오가도 다시 채워지지 않는다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await tester.runAsync(() => ctrl.chooseAccount('hyunwoo'));
    await tester.runAsync(() => ctrl.applyDemoStep(
        const DemoStep(account: 'hyunwoo', channel: '개발', text: '보낼 대사'), root: Directory.systemTemp.path));
    await tester.pumpAndSettle();
    await tester.showKeyboard(find.byType(TextField).last); // 발표자가 입력칸에서 Enter 로 보낸다
    await tester.runAsync(() async {
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await Future<void>.delayed(const Duration(milliseconds: 100));
    });
    await tester.pumpAndSettle();
    expect(ctrl.draft, isNull);
    await tester.runAsync(() => ctrl.openChannelNamed('요청'));
    await tester.pumpAndSettle();
    expect(composerText(tester), isEmpty);
  });

  testWidgets('보내지 않은 대사는 손으로 계정을 바꾸면 남지 않는다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await tester.runAsync(() => ctrl.chooseAccount('hyunwoo'));
    await tester.runAsync(() => ctrl.applyDemoStep(
        const DemoStep(account: 'hyunwoo', channel: '개발', text: '안 보낸 대사'), root: Directory.systemTemp.path));
    await tester.pumpAndSettle();
    await tester.runAsync(() => ctrl.chooseAccount('jisoo'));
    await tester.pumpAndSettle(); // 계정을 바꾸면 홈 화면이 먼저 그려진다
    await tester.runAsync(() => ctrl.openChannelNamed('요청'));
    await tester.pumpAndSettle();
    expect(composerText(tester), isEmpty);
  });
}
