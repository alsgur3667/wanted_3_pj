import 'dart:io';

import 'package:flutter/foundation.dart';

/// 폴더를 탐색기로 연다. 시험은 이 값을 바꿔 끼워 실제로 탐색기를 열지 않는다(11/16).
Future<void> Function(String path) openFolder = _explorer;

Future<void> _explorer(String path) async {
  try {
    if (Platform.isWindows) {
      await Process.start('explorer', [path]);
    } else if (Platform.isMacOS) {
      await Process.start('open', [path]);
    } else {
      await Process.start('xdg-open', [path]);
    }
  } on Object catch (e) {
    debugPrint('폴더를 열지 못했다: $e');
  }
}

/// 앱이 띄운 호스트의 기록이 있는 폴더(host_supervisor.dart hostLogPath 와 같은 곳)
String hostLogFolder(Map<String, String> env) => '${env['LOCALAPPDATA'] ?? '.'}\\AgentHost';
