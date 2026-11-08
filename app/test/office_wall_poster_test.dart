import 'dart:ui';

import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_text.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('TESTS 포스터는 «TESTS ✓» 한 줄로 쓴다', () {
    final texts = <String>[];
    debugOfficeTextHook = texts.add;
    addTearDown(() => debugOfficeTextHook = null);
    OfficeRoomPainter().paint(Canvas(PictureRecorder()), const Size(1200, 800));
    expect(texts, contains('TESTS ✓'));
    expect(texts, isNot(contains('TESTS')));
    expect(texts.where((t) => t.contains('\n')), isEmpty);
  });
}
