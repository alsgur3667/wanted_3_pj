import 'dart:io';

import 'package:flutter/services.dart';

/// 촬영용 한국어 글꼴을 올린다. 파일이 하나도 없으면 건너뛴다.
Future<void> loadShotFonts() async {
  final env = Platform.environment['AUTO_SHOT_FONT'];
  final candidates = [
    if (env != null && env.isNotEmpty) env,
    r'C:\Windows\Fonts\malgun.ttf',
    '/System/Library/Fonts/AppleSDGothicNeo.ttc',
  ];
  for (final path in candidates) {
    final f = File(path);
    if (!f.existsSync()) continue;
    final bytes = f.readAsBytesSync();
    for (final name in ['Malgun Gothic', 'Roboto']) {
      await (FontLoader(name)..addFont(Future.value(ByteData.sublistView(bytes)))).load();
    }
    return;
  }
}
