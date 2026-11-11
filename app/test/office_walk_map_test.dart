import 'dart:ui';

import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/office_walk_map.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('쉬는 곳과 길찾기(11/11)', () {
    final scene = OfficeScene.standard();
    final map = OfficeWalkMap.fromScene(scene);

    test('쉬는 곳은 원본(office.js:317-447)과 같은 종류 · 수다', () {
      var windows = 0;
      for (var x = 1.0; x < scene.room.ow - 2.6; x += 2.4) {
        windows++;
      }
      expect(scene.pois.length, 31 + windows);
      final kinds = {for (final q in scene.pois) q.act};
      expect(kinds, {'window', 'plant', 'pingpong', 'vending', 'foosball', 'phone', 'meeting', 'whiteboard', 'coffee', 'sink', 'fridge',
        'water', 'stool', 'read', 'couch', 'beanbag', 'arcade'});
      expect(scene.pois.where((q) => q.pair == 'pp'), hasLength(2));
      expect(scene.pois.where((q) => q.pair == 'fb'), hasLength(2));
      expect(scene.pois.where((q) => q.act == 'couch').every((q) => q.sit == 0.36), isTrue);
    });

    test('모든 쉬는 곳은 문에서 갈 수 있다', () {
      for (final q in scene.pois) {
        expect(map.findPath(map.doorTile, cellOf(q.at)), isNotNull, reason: '${q.act} ${q.at}');
      }
    });

    test('막힌 칸(앉은 자리)에서도 나가는 길을 찾는다', () {
      for (var k = 0; k < scene.desks.length; k++) {
        expect(map.findPath(map.seatTile(k), map.doorTile), isNotNull, reason: '책상 $k');
      }
    });

    test('고양이 칸은 길을 막지 않는다', () {
      final cat = scene.props.firstWhere((p) => p.kind == 'cat');
      expect(map.walkable(cellOf(Offset(cat.x, cat.y))), isTrue);
    });
  });

  final scene = OfficeScene.standard();
  final map = OfficeWalkMap.fromScene(scene);

  test('문에서 모든 책상 자리까지 길이 있고 길 위 칸은 모두 걸을 수 있다', () {
    expect(map.walkable(map.doorTile), isTrue, reason: '문 앞 칸은 걸을 수 있다');
    for (var i = 0; i < scene.desks.length; i++) {
      final path = map.findPath(map.doorTile, map.seatTile(i));
      expect(path, isNotNull, reason: '책상 $i 까지 길');
      expect(path!.first, map.doorTile, reason: '책상 $i 길의 시작은 문');
      expect(path.last, map.seatTile(i), reason: '책상 $i 길의 끝은 의자 칸');
      for (final c in path.take(path.length - 1)) {
        expect(map.walkable(c), isTrue, reason: '책상 $i 길 위 $c');
        expect(map.isSeat(c), isFalse, reason: '책상 $i 길이 남의 의자 칸 $c 을 지난다');
      }
      for (var k = 1; k < path.length; k++) {
        final d = (path[k].i - path[k - 1].i).abs() + (path[k].j - path[k - 1].j).abs();
        expect(d, 1, reason: '책상 $i 길의 $k 번째 걸음은 한 칸');
      }
    }
  });

  test('모든 가구 바닥 칸은 막혀 있다', () {
    for (final p in scene.props) {
      final cells = footprintCells(p);
      if (propFootprint(p) == null) {
        expect(cells, isEmpty, reason: '${p.kind} 은 바닥을 막지 않는다');
        continue;
      }
      expect(cells, isNotEmpty, reason: '${p.kind} ${p.x},${p.y} 의 바닥 칸');
      if (p.kind == 'cat') continue; // 11/11: 고양이는 돌아다니는 동물이라 길을 막지 않는다
      for (final c in cells) {
        expect(map.walkable(c), isFalse, reason: '${p.kind} ${p.x},${p.y} 칸 $c');
      }
    }
  });

  test('회의실 유리벽은 문 틈 한 칸만 열려 있다', () {
    final gap = WalkCell(18, 8);
    expect(map.walkable(gap), isTrue, reason: '유리벽 문 틈 칸');
    for (var j = 0; j <= 10; j++) {
      if (j == gap.j) continue;
      expect(map.walkable(WalkCell(18, j)), isFalse, reason: '유리벽 줄 칸 (18,$j)');
    }
  });

  test('모든 선 자리에서 문까지 길이 있다', () {
    expect(scene.standSpots.length, 4, reason: '선 자리 수');
    for (var i = 0; i < scene.standSpots.length; i++) {
      expect(map.walkable(map.standTile(i)), isTrue, reason: '선 자리 $i 는 걸을 수 있는 칸');
      expect(map.findPath(map.doorTile, map.standTile(i)), isNotNull, reason: '선 자리 $i 길');
    }
  });

  test('선 캐릭터는 어떤 가구의 그림 경계 상자와도 겹치지 않는다', () {
    for (var i = 0; i < scene.standSpots.length; i++) {
      final body = standBodyRect(scene.standSpots[i]);
      for (final p in scene.props) {
        final r = propDrawnBounds(p);
        if (r == null) continue;
        expect(body.overlaps(r), isFalse, reason: '선 자리 $i vs ${p.kind} ${p.x},${p.y}');
      }
    }
    for (final name in ['booth', 'printer']) {
      expect(scene.props.any((p) => p.kind == name && propDrawnBounds(p) != null), isTrue,
          reason: '$name 의 그림 경계를 구했다');
    }
  });
}
