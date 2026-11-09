import 'dart:io';
import 'dart:ui';

import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/props/play_props.dart';
import 'package:flutter/painting.dart' show HSLColor;
import 'package:flutter_test/flutter_test.dart';

void main() {
  final props = OfficeScene.standard().props;
  final foos = props.firstWhere((p) => p.kind == 'foosball');
  final vends = props.where((p) => p.kind == 'vending').toList();
  double light(Color c) => HSLColor.fromColor(c).lightness;

  group('축구 게임대', () {
    final s = foosballShape(foos);
    test('막대 7개, 막대마다 선수 1~2명', () {
      expect(s.rods.length, 7, reason: '막대는 7줄');
      for (final r in s.rods) {
        expect(r.players.length, inInclusiveRange(1, 2), reason: '막대마다 선수 1~2명');
      }
    });
    test('선수는 납작하고 면적이 작다', () {
      var area = 0.0;
      for (final r in s.rods) {
        for (final pl in r.players) {
          expect(pl.rect.width, lessThanOrEqualTo(0.6 * s.rodStep), reason: '선수 폭은 막대 간격의 0.6배 이하');
          expect(pl.h, lessThanOrEqualTo(0.6 * s.rodStep), reason: '선수 높이는 막대 간격의 0.6배 이하');
          area += pl.rect.width * pl.rect.height;
        }
      }
      expect(area, lessThanOrEqualTo(0.2 * s.board.width * s.board.height), reason: '선수 면적 합은 판의 20% 이하');
    });
    test('틀과 다리는 진한 갈색', () {
      for (final c in [s.frame, s.leg]) {
        expect(light(c), lessThanOrEqualTo(0.35), reason: '밝기 0.35 이하');
        expect(HSLColor.fromColor(c).hue, inInclusiveRange(15, 45), reason: '갈색 색상각');
        expect(c.r > c.g && c.g > c.b, isTrue, reason: 'r>g>b');
      }
    });
  });

  group('자판기', () {
    for (var i = 0; i < vends.length; i++) {
      final p = vends[i];
      final s = vendingShape(p);
      test('상품 칸 $i', () {
        expect(s.cells.length, inInclusiveRange(15, 21), reason: '칸 15~21개');
        expect(s.cells.map((c) => c.color.toARGB32()).toSet().length, greaterThanOrEqualTo(5), reason: '색 5가지 이상');
        for (final c in s.cells) {
          expect(light(c.color), greaterThanOrEqualTo(0.6), reason: '연한 색');
        }
        for (final a in s.cells) {
          for (final b in s.cells) {
            if (a.row == b.row && b.col == a.col + 1) {
              expect(a.color, isNot(b.color), reason: '같은 줄 이웃 칸은 색이 다르다');
            }
          }
        }
      });
      test('손잡이 $i', () {
        final h = s.handle, w = s.window;
        expect(h.height / w.height, inInclusiveRange(0.15, 0.3), reason: '손잡이 길이');
        expect((h.midZ - w.midZ).abs(), lessThanOrEqualTo(0.2 * w.height), reason: '손잡이는 상품창 높이 가운데쯤');
        expect(h.midY, greaterThan(p.y + 0.75 / 2), reason: '앞면 왼쪽 절반(y 가 큰 쪽)');
        final hx = iso(s.faceX, h.midY, h.midZ).dx;
        final fx = iso(s.faceX, p.y + 0.375, h.midZ).dx;
        expect(hx, lessThan(fx), reason: '화면에서 앞면 가운데보다 왼쪽');
        expect(h.color.b, greaterThan(h.color.r), reason: '파랑 > 빨강');
        expect(h.color.b, greaterThan(h.color.g), reason: '파랑 > 초록');
        expect(light(h.color), greaterThanOrEqualTo(0.6), reason: '하늘색은 밝다');
      });
    }
  });

  test('모양대로 그려도 예외가 없다', () {
    final rec = PictureRecorder();
    final c = Canvas(rec);
    for (final p in [foos, ...vends]) {
      drawPlayProp(c, p, OfficePalette.dark);
    }
    rec.endRecording();
    expect(true, isTrue, reason: '예외 없이 끝남');
  });

  test('이 파일의 모든 expect 에 reason 이 있다', () {
    final src = File('test/office_play_shape_test.dart').readAsStringSync();
    var missing = 0;
    for (final m in RegExp(r'expect\(').allMatches(src)) {
      var depth = 1, i = m.end;
      while (depth > 0 && i < src.length) {
        if (src[i] == '(') depth++;
        if (src[i] == ')') depth--;
        i++;
      }
      if (!src.substring(m.end, i).contains('reason:')) missing++;
    }
    expect(missing, 0, reason: 'reason 없는 expect 개수');
  });
}
