import 'dart:ui';

import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/office_text.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('TESTS 포스터 글자에는 ✓ 글자를 쓰지 않는다(체크는 Path)', () {
    final texts = <String>[];
    debugOfficeTextHook = texts.add;
    addTearDown(() => debugOfficeTextHook = null);
    OfficeRoomPainter().paint(Canvas(PictureRecorder()), const Size(1200, 800));
    expect(texts, contains('TESTS'));
    expect(texts.where((t) => t.contains('✓')), isEmpty);
    expect(texts.where((t) => t.contains('\n')), isEmpty);
    final plan = OfficeRoomPlan.standard();
    expect(plan.posters.where((p) => p.text.contains('✓')), isEmpty);
    expect(plan.posters.any((p) => p.check), isTrue);
  });
}
