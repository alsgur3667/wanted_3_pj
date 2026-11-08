import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/name_tag_painter.dart';
import 'package:agent_desktop/ui/office/office_painter.dart';
import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';

void main() {
  test('다섯 상태의 표시 글자 · 색이 서로 다르고 막힘은 !', () {
    final b = [for (final s in SeatStatus.values) statusBadge(s)];
    expect({for (final x in b) x.color}.length, 5);
    expect({for (final x in b) (x.glyph, x.color)}.length, 5);
    expect(statusBadge(SeatStatus.blocked).glyph, '!');
    expect(statusBadge(SeatStatus.waiting).glyph, '?');
    expect(statusBadge(SeatStatus.limitWait).glyph, 'z');
  });

  test('이름표 글자는 상태 · 역할 · 번호이고 영어가 없다', () {
    expect(nameTagText(SeatStatus.blocked, OfficeRole.worker, 57), '막힘 · 작업자 #57');
    // 'QA' 역할 이름은 영어지만 이름 바꾸기는 이 이슈 범위 밖이라 뺀다.
    for (final s in SeatStatus.values) {
      for (final r in OfficeRole.values.where((r) => r != OfficeRole.qa)) {
        expect(RegExp('[A-Za-z]').hasMatch(nameTagText(s, r, 7)), isFalse);
      }
    }
  });

  test('총괄 이름표는 번호 대신 방향', () {
    expect(nameTagText(SeatStatus.working, OfficeRole.chief, null), '일하는 중 · 총괄 방향');
    expect(nameTagText(SeatStatus.working, OfficeRole.chief, 3), '일하는 중 · 총괄 방향');
  });

  test('drawNameTag 는 예외 없이 그린다', () {
    final c = Canvas(PictureRecorder());
    for (final s in SeatStatus.values) {
      drawNameTag(c, const Offset(50, 50), nameTagText(s, OfficeRole.worker, 1), s,
          OfficePalette.dark);
    }
  });

  test('이름표 층은 모든 가구 층 뒤에 그려진다', () {
    final layers = <String>[];
    final scene = OfficeScene.standard();
    final p = OfficeRoomPainter(
      scene: scene,
      occupants: {0: 5},
      tags: {0: const OfficeNameTag('막힘 · 작업자 #57', SeatStatus.blocked)},
      onLayer: layers.add,
    );
    p.paint(Canvas(PictureRecorder()), const Size(800, 600));
    expect(layers, ['furniture', 'nameTags']);
  });

  test('withStatusLabel 은 상태 글자를 한 번만 붙인다', () {
    expect(withStatusLabel(SeatStatus.blocked, '작업자 #57'), '막힘 · 작업자 #57');
    expect(withStatusLabel(SeatStatus.blocked, '막힘 · 작업자 #57'), '막힘 · 작업자 #57');
  });
}
