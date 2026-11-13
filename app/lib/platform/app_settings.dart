import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';

/// 앱 자체 설정(11/13 «알림 영역 상주 · 완전히 종료»). 호스트가 아니라 이 PC 의 파일에 둔다.
/// 위치는 `%LOCALAPPDATA%\AIAgency\settings.json`. 그 폴더가 없는 환경이면 메모리에만 둔다.
class AppSettings extends ChangeNotifier {
  AppSettings({required this.path});

  final String? path;

  /// 켜면 X 버튼이 «완전히 종료» 를 묻는다. 기본은 꺼짐(창만 숨기고 알림 영역에서 계속 돈다)
  bool closeQuits = false;

  /// 처음 숨길 때 한 번만 보이는 알림 풍선을 이미 보였는지
  bool trayHintShown = false;

  static String? defaultPath(Map<String, String> env) {
    final base = env['LOCALAPPDATA'];
    if (base == null || base.isEmpty) return null;
    return '$base\\AIAgency\\settings.json';
  }

  void load() {
    final p = path;
    if (p == null) return;
    try {
      final data = jsonDecode(File(p).readAsStringSync());
      if (data is! Map) return;
      closeQuits = data['closeQuits'] == true;
      trayHintShown = data['trayHintShown'] == true;
    } on Object {
      // 없거나 깨진 파일은 기본값으로 둔다
    }
  }

  Future<void> setCloseQuits(bool value) async {
    closeQuits = value;
    _save();
    notifyListeners();
  }

  Future<void> markTrayHintShown() async {
    trayHintShown = true;
    _save();
  }

  void _save() {
    final p = path;
    if (p == null) return;
    try {
      final file = File(p);
      file.parent.createSync(recursive: true);
      file.writeAsStringSync(jsonEncode({'closeQuits': closeQuits, 'trayHintShown': trayHintShown}));
    } on FileSystemException {
      // 저장하지 못해도 이번 실행 동안은 바꾼 값대로 동작한다
    }
  }
}
