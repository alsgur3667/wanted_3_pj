import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/ui/office/iso.dart';
import 'package:agent_desktop/ui/office/name_tag_obstacles.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/props/office_extra_props.dart';
import 'package:agent_desktop/ui/office/wall_decor_shapes.dart';

const _tol = 0.5;

bool _contains(Rect outer, Rect inner) =>
    outer.left <= inner.left + _tol &&
    outer.top <= inner.top + _tol &&
    outer.right >= inner.right - _tol &&
    outer.bottom >= inner.bottom - _tol;

bool _containsPt(Rect outer, Offset p) =>
    p.dx >= outer.left - _tol &&
    p.dx <= outer.right + _tol &&
    p.dy >= outer.top - _tol &&
    p.dy <= outer.bottom + _tol;

/// 잎 하나의 바운딩 상자를 Path 변환으로 따로 센다(공식을 베끼지 않는다).
Rect _leafBox(PlantLeaf l) {
  final c = math.cos(l.angle), sn = math.sin(l.angle);
  final m = Float64List.fromList([
    c, sn, 0, 0, //
    -sn, c, 0, 0,
    0, 0, 1, 0,
    l.center.dx, l.center.dy, 0, 1,
  ]);
  // getBounds 는 조절점까지 감싸 헐거우므로, 변환한 둘레를 따라 점을 찍어 센다.
  final path = (Path()..addOval(Rect.fromCenter(center: Offset.zero, width: l.w, height: l.h)))
      .transform(m);
  Rect? box;
  for (final metric in path.computeMetrics()) {
    const n = 200;
    for (var i = 0; i <= n; i++) {
      final q = metric.getTangentForOffset(metric.length * i / n)!.position;
      final r = Rect.fromPoints(q, q);
      box = box == null ? r : box.expandToInclude(r);
    }
  }
  return box!;
}

void main() {
  final scene = OfficeScene.standard();
  final obs = nameTagObstacles(scene);
  final plants = [for (final p in scene.props) if (p.kind == 'plant') p];
  final plantObs = [for (final o in obs) if (o.kind == NameTagObstacleKind.plant) o];

  String tag(int i, OfficeProp p) =>
      '화분 #$i (x=${p.x}, y=${p.y}, onPanel=${p.extra['onPanel'] == true})';

  test('화분 수와 plant 장애물 수가 같다', () {
    expect(plants, isNotEmpty, reason: '장면에 화분이 하나도 없다');
    expect(plantObs.length, plants.length,
        reason: '계획 안 화분 ${plants.length}개, plant 장애물 ${plantObs.length}개');
  });

  test('화분마다 사각형이 상자와 모든 잎을 담는다', () {
    for (var i = 0; i < plants.length; i++) {
      final p = plants[i];
      final o = plantObs.firstWhere((o) => identical(o.source, p),
          orElse: () => throw StateError('${tag(i, p)} 장애물이 없다'));
      final s = plantShape(p);
      expect(s.leaves.length, 7, reason: '${tag(i, p)} 잎 수');
      for (final f in s.potFaces) {
        for (final q in f) {
          expect(_containsPt(o.rect, q), isTrue, reason: '${tag(i, p)} 상자 점 $q 가 ${o.rect} 밖');
        }
      }
      for (var j = 0; j < s.leaves.length; j++) {
        final lb = _leafBox(s.leaves[j]);
        expect(_contains(o.rect, lb), isTrue,
            reason: '${tag(i, p)} 잎 $j 상자 $lb 가 ${o.rect} 밖');
      }
    }
  });

  test('같은 화분에 사각형이 둘 이상 나오지 않는다', () {
    for (var i = 0; i < plants.length; i++) {
      final n = plantObs.where((o) => identical(o.source, plants[i])).length;
      expect(n, 1, reason: '${tag(i, plants[i])} 에 사각형 $n개');
    }
    final rects = {for (final o in plantObs) o.rect};
    expect(rects.length, plantObs.length, reason: '같은 사각형이 겹쳐 나온 화분이 있다');
  });

  test('표지판 둘(TESTS · SHIP IT)이 판과 글자를 다 담는다', () {
    final signs = [for (final o in obs) if (o.kind == NameTagObstacleKind.sign) o];
    expect(signs.length, 2, reason: '표지판 장애물 수');
    expect({for (final o in signs) (o.source as OfficePoster).text}, {'SHIP IT', 'TESTS'},
        reason: '표지판 글자');
    for (final o in signs) {
      final ps = o.source as OfficePoster;
      final sh = posterShape(ps);
      for (final q in [...sh.plate, ...sh.contentCorners]) {
        expect(_containsPt(o.rect, q), isTrue, reason: '표지판 "${ps.text}" 점 $q 가 ${o.rect} 밖');
      }
    }
  });

  test('시계 하나가 둘레를 다 담는다', () {
    final clocks = [for (final o in obs) if (o.kind == NameTagObstacleKind.clock) o];
    expect(clocks.length, 1, reason: '시계 장애물 수');
    final m = wallMatrix(WallSide.x0);
    final c = iso(0, 1.0, 1.85);
    const r = clockRadius + 1 / 32;
    for (var i = 0; i < 64; i++) {
      final a = i / 64 * math.pi * 2;
      final lx = math.cos(a) * r, ly = math.sin(a) * r;
      final pt = c + Offset(m[0] * lx + m[4] * ly, m[1] * lx + m[5] * ly);
      expect(_containsPt(clocks.single.rect, pt), isTrue,
          reason: '시계 둘레 점 $i $pt 가 ${clocks.single.rect} 밖');
    }
  });
}
