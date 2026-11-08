import 'dart:ui';

import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/props/play_props.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const pal = OfficePalette.dark;
  const kinds = ['pingpong', 'vending', 'foosball', 'booth'];

  test('놀이 네 종류는 true, 다른 종류는 false', () {
    final scene = OfficeScene.standard();
    final c = Canvas(PictureRecorder());
    for (final k in kinds) {
      final p = scene.props.firstWhere((p) => p.kind == k);
      expect(drawPlayProp(c, p, pal), isTrue, reason: k);
    }
    for (final k in ['deskPod', 'counter', 'stool']) {
      expect(drawPlayProp(c, OfficeProp(k, 1, 1, depth: 2), pal), isFalse, reason: k);
    }
  });

  test('놀이 가구를 모두 그려도 예외가 없다', () {
    final rec = PictureRecorder();
    final c = Canvas(rec);
    for (final p in OfficeScene.standard().props.where((p) => kinds.contains(p.kind))) {
      drawPlayProp(c, p, pal);
    }
    rec.endRecording();
  });

  test('자판기 두 대는 색이 다르다', () {
    final v = OfficeScene.standard().props.where((p) => p.kind == 'vending').toList();
    expect(v.length, 2);
    expect(v[0].color, isNot(v[1].color));
  });

  test('자판기 몸통 색이 prop.color 를 따른다', () async {
    Future<int> countColor(Color col) async {
      final rec = PictureRecorder();
      final cv = Canvas(rec)..translate(100, 20);
      drawPlayProp(cv,
          OfficeProp('vending', 0, 0, depth: 0, color: col), pal);
      final img = await rec.endRecording().toImage(200, 200);
      final bd = (await img.toByteData())!;
      var n = 0;
      for (var i = 0; i < bd.lengthInBytes; i += 4) {
        if (bd.getUint8(i) == col.red && bd.getUint8(i + 1) == col.green &&
            bd.getUint8(i + 2) == col.blue && bd.getUint8(i + 3) == 255) {
          n++;
        }
      }
      return n;
    }

    expect(await countColor(const Color(0xFF123456)), greaterThan(0));
    expect(await countColor(const Color(0xFF654321)), greaterThan(0));
  });
}
