import 'dart:async';

import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/platform/app_settings.dart';
import 'package:agent_desktop/platform/exit_flow.dart';
import 'package:agent_desktop/platform/window_channel.dart';

/// 창 닫기 · 종료 결정(11/13 «알림 영역 상주 · 완전히 종료»)
class FakeWindow implements WindowActions {
  final calls = <String>[];

  @override
  Future<void> hide() async => calls.add('hide');

  @override
  Future<void> quit() async => calls.add('quit');

  @override
  Future<void> notify(String title, String body) async => calls.add('notify:$body');
}

class World {
  World({bool closeQuits = false, this.running = 0, this.answer = true, this.pauseFails = false, this.pauseHangs = false}) {
    settings = AppSettings(path: null)..load();
    settings.closeQuits = closeQuits;
    flow = ExitFlow(
      window: window,
      settings: settings,
      pauseAll: () async {
        paused++;
        if (pauseFails) throw Exception('호스트 없음');
        if (pauseHangs) await Completer<void>().future;
      },
      runningCount: () async => running,
      confirm: (n) async {
        asked.add(n);
        return answer;
      },
      pauseWait: const Duration(milliseconds: 50),
    );
  }

  final window = FakeWindow();
  late final AppSettings settings;
  late final ExitFlow flow;
  final int running;
  final bool answer, pauseFails, pauseHangs;
  final asked = <int>[];
  int paused = 0;
}

void main() {
  test('기본은 닫으면 숨기고, 처음 한 번만 알림 풍선을 띄운다', () async {
    final w = World();
    await w.flow.onClose();
    await w.flow.onClose();
    expect(w.window.calls.where((c) => c == 'hide').length, 2);
    expect(w.window.calls.where((c) => c.startsWith('notify:')).length, 1);
    expect(w.window.calls.firstWhere((c) => c.startsWith('notify:')), contains('알림 영역에서 계속 돌고 있어요'));
    expect(w.settings.trayHintShown, isTrue);
    expect(w.paused, 0);
    expect(w.asked, isEmpty);
  });

  test('«X 버튼을 누르면 완전히 종료» 를 켜면 묻고, 예면 작업을 멈춘 뒤 끝낸다', () async {
    final w = World(closeQuits: true, running: 2);
    await w.flow.onClose();
    expect(w.asked, [2]);
    expect(w.paused, 1);
    expect(w.window.calls, ['quit']);
  });

  test('묻는 창에서 취소하면 아무것도 하지 않는다', () async {
    final w = World(closeQuits: true, answer: false);
    await w.flow.onClose();
    expect(w.paused, 0);
    expect(w.window.calls, isEmpty);
  });

  test('메뉴 «종료» 는 묻지 않고 멈춘 뒤 끝낸다', () async {
    final w = World(running: 3);
    await w.flow.onQuit();
    expect(w.asked, isEmpty);
    expect(w.paused, 1);
    expect(w.window.calls, ['quit']);
  });

  test('호스트가 없어도 끝낸다', () async {
    final w = World(pauseFails: true);
    await w.flow.onQuit();
    expect(w.window.calls, ['quit']);
  });

  test('호스트가 답하지 않아도 기다리는 시간이 지나면 끝낸다', () async {
    final w = World(pauseHangs: true);
    await w.flow.onQuit().timeout(const Duration(seconds: 2));
    expect(w.window.calls, ['quit']);
  });

  test('종료를 두 번 눌러도 한 번만 멈추고 끝낸다', () async {
    final w = World();
    await Future.wait([w.flow.onQuit(), w.flow.onQuit()]);
    expect(w.paused, 1);
    expect(w.window.calls, ['quit']);
  });

  test('도는 작업 수를 못 읽으면 0개로 묻는다', () async {
    final settings = AppSettings(path: null)..load();
    settings.closeQuits = true;
    final asked = <int>[];
    final window = FakeWindow();
    final flow = ExitFlow(
      window: window,
      settings: settings,
      pauseAll: () async {},
      runningCount: () async => throw Exception('끊김'),
      confirm: (n) async {
        asked.add(n);
        return false;
      },
    );
    await flow.onClose();
    expect(asked, [0]);
  });

  test('종료 확인 문장: 도는 작업이 있으면 수와 이어서 할 수 있다는 말을 넣는다', () {
    expect(exitMessage(2), contains('돌고 있는 자동화 작업 2개를 멈춥니다'));
    expect(exitMessage(2), contains('이어서 하거나 처음부터 다시'));
    expect(exitMessage(0), isNot(contains('자동화 작업')));
  });
}
