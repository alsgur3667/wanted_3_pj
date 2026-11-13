import 'package:flutter/services.dart';

/// 윈도우 실행 코드(windows/runner, C++)와 주고받는 창 동작(11/13 «알림 영역 상주 · 완전히 종료»).
/// C++ → Dart: `closeRequested`(X 버튼), `quitRequested`(알림 영역 메뉴 «종료»).
/// Dart → C++: `hide`, `quit`, `notify`.
abstract class WindowActions {
  Future<void> hide();
  Future<void> quit();
  Future<void> notify(String title, String body);
}

class NativeWindow implements WindowActions {
  static const channel = MethodChannel('ai_agency/window');

  /// X 버튼과 메뉴 «종료» 를 Dart 가 받는다. 실행 코드는 받는 쪽이 없으면 지금처럼 바로 끝낸다
  void listen({required Future<void> Function() onClose, required Future<void> Function() onQuit}) {
    channel.setMethodCallHandler((call) async {
      switch (call.method) {
        case 'closeRequested':
          await onClose();
        case 'quitRequested':
          await onQuit();
      }
      return null;
    });
  }

  @override
  Future<void> hide() => channel.invokeMethod<void>('hide');

  @override
  Future<void> quit() => channel.invokeMethod<void>('quit');

  @override
  Future<void> notify(String title, String body) => channel.invokeMethod<void>('notify', {'title': title, 'body': body});
}
