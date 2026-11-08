import 'dart:ui';

import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/props/desk_props.dart';
import 'package:agent_desktop/ui/office/props/props.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const pal = OfficePalette.dark;
  Canvas newCanvas() => Canvas(PictureRecorder());

  test('desk · chair · panel 은 true, vending 은 false', () {
    final scene = OfficeScene.standard();
    final c = newCanvas();
    for (final side in ['n', 's']) {
      final p = scene.props.firstWhere((p) => p.kind == 'deskPod' && p.extra['side'] == side);
      expect(drawDeskProp(c, p, pal), isTrue);
    }
    expect(drawDeskProp(c, scene.props.firstWhere((p) => p.kind == 'panel' && p.extra['side'] == true), pal), isTrue);
    expect(drawDeskProp(c, scene.props.firstWhere((p) => p.kind == 'panel' && p.extra['piece'] != null), pal), isTrue);
    expect(drawDeskProp(c, const OfficeProp('chair', 1, 1, depth: 2, extra: {'side': 'n'}), pal), isTrue);
    expect(drawDeskProp(c, const OfficeProp('vending', 1, 1, depth: 2), pal), isFalse);
  });

  test('모든 가구를 그려도 예외가 없다', () {
    final rec = PictureRecorder();
    final c = Canvas(rec);
    for (final p in OfficeScene.standard().props) {
      drawProp(c, p, pal);
    }
    rec.endRecording();
  });

  test('역할 글 여덟 개', () {
    final labels = drawDeskRoleLabels(newCanvas(), OfficeScene.standard(), pal);
    expect(labels.length, 8);
    expect([...labels]..sort(),
        equals(['총괄', '설계자', '인수 시험', '작업자', '작업자', '리뷰', 'QA', '판정자']..sort()));
  });
}
