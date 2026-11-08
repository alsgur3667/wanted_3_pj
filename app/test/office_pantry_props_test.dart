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

  test('정수기 물통은 돔 모양이다', () {
    final p = OfficeScene.standard().props.firstWhere((p) => p.kind == 'cooler');
    final path = coolerBottlePath(p);
    final b = path.getBounds();
    final cx = (b.left + b.right) / 2;
    expect(path.contains(Offset(cx, b.top + 2)), isTrue);
    expect(path.contains(Offset(b.left + 0.5, b.top + 1)), isFalse);
    expect(path.contains(Offset(b.right - 0.5, b.top + 1)), isFalse);
    expect(path.contains(Offset(cx, b.center.dy)), isTrue);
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
