import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/third_party_licenses.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('office.js MIT 저작권 표시가 라이선스에 등록된다', () async {
    registerThirdPartyLicenses();
    final all = await LicenseRegistry.licenses.toList();
    final hit = all.where((e) => e.packages.any((p) => p.contains('office.js'))).toList();
    expect(hit, isNotEmpty);
    final body = hit.expand((e) => e.paragraphs).map((p) => p.text).join('\n');
    expect(body, contains('Copyright (c) 2026 cheoyu'));
    expect(body, contains('MIT'));
  });

  test('assets 아래에 claude · codex · gemini 로고 파일이 없다', () {
    final names = Directory('assets')
        .listSync(recursive: true)
        .whereType<File>()
        .map((f) => f.path.toLowerCase())
        .toList();
    for (final n in ['claude', 'codex', 'gemini']) {
      expect(names.where((p) => p.contains(n)), isEmpty, reason: n);
    }
  });
}
