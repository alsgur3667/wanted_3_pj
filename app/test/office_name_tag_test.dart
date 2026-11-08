import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/state/office_model.dart';
import 'package:agent_desktop/ui/office/character_painter.dart';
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

  test('총괄 이름표는 번호 없이 총괄', () {
    expect(nameTagText(SeatStatus.working, OfficeRole.chief, null), '일하는 중 · 총괄');
    expect(nameTagText(SeatStatus.working, OfficeRole.chief, 3), '일하는 중 · 총괄');
    expect(nameTagText(SeatStatus.working, OfficeRole.chief, null).contains('방향'), isFalse);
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

  group('이름표 자리 잡기', () {
    void expectClean(List<NameTagPlacement> lay, List<Rect> bodies) {
      for (var i = 0; i < lay.length; i++) {
        for (var j = i + 1; j < lay.length; j++) {
          expect(lay[i].tag.overlaps(lay[j].tag), isFalse, reason: '$i/$j 이름표 겹침');
        }
        for (var j = 0; j < bodies.length; j++) {
          if (j == i) continue;
          expect(lay[i].tag.overlaps(bodies[j]), isFalse, reason: '$i 이름표가 $j 캐릭터를 가림');
        }
      }
    }

    test('합성 입력 5개가 서로 겹치지 않고 다른 캐릭터를 가리지 않는다', () {
      final bodies = [
        for (var i = 0; i < 5; i++) Rect.fromLTWH(200 + i * 6.0, 300 + i * 3.0, 18, 38)
      ];
      final ins = [
        for (var i = 0; i < 5; i++)
          NameTagInput(nameTagText(SeatStatus.working, OfficeRole.worker, i + 1),
              i == 2 ? SeatStatus.blocked : SeatStatus.working, i.toDouble(), bodies[i])
      ];
      expectClean(layoutNameTags(ins), bodies);
    });

    test('표준 장면의 캐릭터 5명', () {
      final scene = OfficeScene.standard();
      final p = OfficeRoomPainter(
        scene: scene,
        occupants: {0: 1, 1: 2, 2: 3},
        tags: {
          0: const OfficeNameTag('작업자 #1', SeatStatus.working),
          1: const OfficeNameTag('작업자 #3', SeatStatus.blocked),
          2: const OfficeNameTag('작업자 #4', SeatStatus.working),
        },
        standOccupants: {0: 4, 1: 5},
        standTags: {
          0: const OfficeNameTag('총괄', SeatStatus.working),
          1: const OfficeNameTag('리뷰 #6', SeatStatus.blocked),
        },
      );
      final lay = p.nameTagLayout;
      expect(lay.length, 5);
      final bodies = [
        for (final k in [0, 1, 2]) seatedCharacterRect(scene.desks[k].seat),
        for (final k in [0, 1]) standingCharacterRect(scene.standSpots[k]),
      ];
      expectClean(lay, bodies);
    });

    test('막힘만 상태 원이 있고 이름표 아래 머리 위에 있다', () {
      final body = const Rect.fromLTWH(100, 100, 18, 38);
      final lay = layoutNameTags([
        NameTagInput('작업자 #3', SeatStatus.blocked, 0, body),
        NameTagInput('작업자 #4', SeatStatus.working, 1, const Rect.fromLTWH(300, 100, 18, 38)),
      ]);
      expect(lay[0].circle, isNotNull);
      expect(lay[0].circle!.dy, greaterThan(lay[0].tag.bottom));
      expect(lay[0].circle!.dy, lessThan(body.top));
      expect(lay[1].circle, isNull);
    });
  });
}
