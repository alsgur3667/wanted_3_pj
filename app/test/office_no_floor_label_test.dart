import 'dart:io';
import 'dart:ui';

import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_text.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('사람이 없는 사무실 그림에 역할 이름 글자가 없다', () {
    final texts = <String>[];
    debugOfficeTextHook = texts.add;
    addTearDown(() => debugOfficeTextHook = null);
    OfficeRoomPainter().paint(Canvas(PictureRecorder()), const Size(1200, 800));
    final roles = OfficeRole.values.map((r) => r.label).toSet();
    expect(texts.where(roles.contains), isEmpty);
    expect(texts, contains('MEETING'));
  });

  test('drawDeskRoleLabels 가 lib 어디에도 없다', () {
    for (final f in Directory('lib').listSync(recursive: true).whereType<File>()) {
      if (f.path.endsWith('.dart')) {
        expect(f.readAsStringSync().contains('drawDeskRoleLabels'), isFalse, reason: f.path);
      }
    }
  });
}
