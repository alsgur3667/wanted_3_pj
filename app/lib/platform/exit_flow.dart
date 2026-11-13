import 'dart:async';

import 'app_settings.dart';
import 'window_channel.dart';

const trayHintTitle = 'AI Agency';
const trayHintBody = 'AI Agency 는 알림 영역에서 계속 돌고 있어요. 끄려면 아이콘을 오른쪽 클릭해 «종료» 를 누르세요.';

/// 종료 확인 창 본문. 도는 자동화 작업이 있으면 멈춘다는 것과 다음에 이어서 할 수 있다는 것을 알린다
String exitMessage(int running) => running > 0
    ? '돌고 있는 자동화 작업 $running개를 멈춥니다. 기록은 남고, 다음에 켜면 이어서 하거나 처음부터 다시 할 수 있어요.'
    : '창과 내 PC 호스트를 모두 닫습니다.';

/// 창 닫기 · 종료 결정(11/13 «알림 영역 상주 · 완전히 종료»).
/// X 버튼: 기본은 창만 숨긴다. 설정 «X 버튼을 누르면 완전히 종료» 를 켰으면 묻고 끝낸다.
/// 메뉴 «종료»: 묻지 않고 끝낸다. 끝내기 전에 호스트에 «모두 멈추기» 를 보내되, 답이 없어도 [pauseWait] 뒤에 끝낸다.
class ExitFlow {
  ExitFlow({
    required this.window,
    required this.settings,
    required this.pauseAll,
    required this.runningCount,
    required this.confirm,
    this.pauseWait = const Duration(seconds: 5),
  });

  final WindowActions window;
  final AppSettings settings;
  final Future<void> Function() pauseAll;
  final Future<int> Function() runningCount;

  /// 종료 확인 창. 도는 작업 수를 받아 «종료» 면 참
  final Future<bool> Function(int running) confirm;
  final Duration pauseWait;

  Future<void>? _quitting;

  Future<void> onClose() async {
    if (!settings.closeQuits) {
      await window.hide();
      if (!settings.trayHintShown) {
        await settings.markTrayHintShown();
        await window.notify(trayHintTitle, trayHintBody);
      }
      return;
    }
    var running = 0;
    try {
      running = await runningCount().timeout(const Duration(seconds: 2));
    } on Object {
      running = 0;
    }
    if (await confirm(running)) await onQuit();
  }

  Future<void> onQuit() => _quitting ??= _quit();

  Future<void> _quit() async {
    try {
      await pauseAll().timeout(pauseWait);
    } on Object {
      // 호스트가 없거나 늦어도 앱은 끝낸다. 멈추지 못한 작업은 다음 실행 때 지금처럼 이어진다
    }
    await window.quit();
  }
}
