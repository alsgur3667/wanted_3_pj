import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('props 아래에 그리기 도우미 사본과 박아 둔 숫자가 없다', () {
    final files = Directory('lib/ui/office/props')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.endsWith('.dart'));
    expect(files, isNotEmpty);
    const banned = [
      '_ellipse', '_rect(', '_quadY(', '_quadX(', '_line(', '45.25', '22.6',
    ];
    for (final f in files) {
      final src = f.readAsStringSync();
      for (final b in banned) {
        expect(src.contains(b), isFalse, reason: '${f.path} 에 $b');
      }
    }
  });
}
