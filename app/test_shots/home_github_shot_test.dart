// 홈 «내가 할 일» 을 GitHub 와 맞춘 화면(11/13)을 PNG 로 찍는다. 찍을 때만 돌린다.
//
//   cd app
//   set AUTO_SHOT_DIR=<그림을 둘 폴더>
//   flutter test test_shots/home_github_shot_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/ui/automation/header.dart';
import 'package:agent_desktop/ui/automation/home_view.dart';

import '../test/automation_controller_test.dart' show FakeAutomation;
import '../test/automation_home_view_test.dart' show full;
import 'automation_screens_shot_test.dart' show loadFonts;
import 'tray_exit_shot_test.dart' show pump, shoot;

void main() {
  setUpAll(loadFonts);

  testWidgets('홈 · GitHub 와 맞추기', (tester) async {
    final f = FakeAutomation()
      ..homeData = {
        ...full(),
        'todo': [
          ...(full()['todo'] as List),
          {'kind': 'pending', 'repo': 'pjh6954/quiet-space-voyage', 'at': null, 'title': '#69 scene.js 를 node 에서 불러 시험할 수 있게 한다',
           'reason': '판단할 작업 기록이 없어요. GitHub 에서 확인해 주세요', 'url': 'https://github.com/pjh6954/quiet-space-voyage/issues/69', 'main_conflict': false},
        ],
        'hidden': [
          {'kind': 'judge', 'repo': 'pjh6954/agent-office-trial', 'title': '#125 축구 게임대와 자판기 모양', 'reason': '방향이 거둬들였어요'},
          {'kind': 'merge', 'repo': 'pjh6954/agent-office-trial', 'title': 'PR #130', 'reason': 'PR 이 닫혔거나 병합됐어요'},
          {'kind': 'judge', 'repo': 'pjh6954/quiet-space-voyage', 'title': '#63 도움말 창', 'reason': 'GitHub 에서 이미 정리됐어요'},
        ],
        'checked': {'at': DateTime(2026, 11, 13, 14, 5).millisecondsSinceEpoch / 1000, 'repos': {'pjh6954/agent-office-trial': 'ok'}},
      };
    final c = AutomationController(f.client);
    addTearDown(c.dispose);
    await tester.runAsync(c.open);
    Widget header(String? subtitle, List<Widget> trailing) => AutomationHeader(tab: 'home', onTab: (_) {}, subtitle: subtitle, trailing: trailing);
    await pump(tester, AutomationHome(ctrl: c, header: header, onOpenRun: (_) {}, onJudge: (_) {}, onProgress: () {}, onAssign: () {}, onNewDirection: () {}));
    await tester.tap(find.byKey(const Key('gh-hidden-toggle')));
    await shoot(tester, 'home_github');
  });
}
