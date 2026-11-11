import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// 화면 글을 자르지 않는다. 길면 줄을 바꾼다(11/11 사용자 요청: 잘린 글이 있으면 안 된다).
/// «...» 뿐 아니라 줄 수 제한 · 잘라내기 · 줄바꿈 끄기도 글을 소리 없이 자르므로 함께 막는다. 입력 칸(TextField)의 줄 수는 스크롤되므로 괜찮다.
void main() {
  test('앱 코드에 글 자르기가 없다', () {
    final found = <String>[];
    for (final f in Directory('lib').listSync(recursive: true).whereType<File>().where((f) => f.path.endsWith('.dart'))) {
      final lines = f.readAsLinesSync();
      for (var i = 0; i < lines.length; i++) {
        final l = lines[i];
        final cut = l.contains('TextOverflow.ellipsis') || l.contains('TextOverflow.clip') || l.contains('TextOverflow.fade') || l.contains('softWrap: false');
        final capped = l.contains('maxLines:') && !lines.sublist(i < 8 ? 0 : i - 8, i + 1).any((x) => x.contains('TextField(') || x.contains('TextFormField('));
        if (cut || capped) found.add('${f.path}:${i + 1}: ${l.trim()}');
      }
    }
    expect(found, isEmpty, reason: found.join('\n'));
  });
}
