import 'dart:ui';

import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/props/pantry_props.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const pal = OfficePalette.dark;
  const kinds = ['counter', 'coffee', 'sink', 'fridge', 'cooler', 'roundTable', 'barStool'];

  test('부엌 일곱 종류는 true, 다른 종류는 false', () {
    final scene = OfficeScene.standard();
    final c = Canvas(PictureRecorder());
    for (final k in kinds) {
      final p = scene.props.firstWhere((p) => p.kind == k);
      expect(drawPantryProp(c, p, pal), isTrue, reason: k);
    }
    for (final k in ['deskPod', 'vending', 'stool']) {
      expect(drawPantryProp(c, OfficeProp(k, 1, 1, depth: 2), pal), isFalse, reason: k);
    }
  });

  test('부엌 가구를 모두 그려도 예외가 없다', () {
    final rec = PictureRecorder();
    final c = Canvas(rec);
    for (final p in OfficeScene.standard().props.where((p) => kinds.contains(p.kind))) {
      drawPantryProp(c, p, pal);
    }
    rec.endRecording();
  });
}
