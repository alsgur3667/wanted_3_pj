// 앱 «의견 보내기» 창(11/16 공유용 배포본)을 PNG 로 찍는다. 찍을 때만 돌린다.
//
//   cd app
//   set AUTO_SHOT_DIR=<그림을 둘 폴더>
//   flutter test test_shots/feedback_dialog_shot_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/ui/feedback_dialog.dart';

import '../test/fake_picker.dart';
import '../test/feedback_dialog_test.dart' show FakeFeedbackHost;
import 'automation_screens_shot_test.dart' show loadFonts;
import 'tray_exit_shot_test.dart' show pump, shoot;

void main() {
  setUpAll(loadFonts);

  testWidgets('의견 보내기 · 미리 보기와 폴더', (tester) async {
    usePicker().nextFolder = r'D:\보낼 것';
    final host = FakeFeedbackHost();
    await pump(tester, Builder(builder: (context) => TextButton(onPressed: () => showFeedbackDialog(context, host.client), child: const Text('열기'))));
    await tester.tap(find.text('열기'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('fb-text')), '파일 정리에서 «옮기기» 를 눌렀는데 아무 일도 없었어요.');
    await tester.tap(find.byKey(const Key('fb-preview')));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('fb-pick')));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
    await shoot(tester, 'feedback_dialog');
  });
}
