import 'package:flutter/widgets.dart';

import 'office_plan.dart';
import 'props/office_extra_props.dart' show plantShape;
import 'wall_decor_shapes.dart';

enum NameTagObstacleKind { plant, sign, clock }

/// 이름표가 피할 장애물 하나. [source] 는 화분이면 OfficeProp, 표지판이면 OfficePoster.
class NameTagObstacle {
  final NameTagObstacleKind kind;
  final Rect rect;
  final Object? source;
  const NameTagObstacle(this.kind, this.rect, [this.source]);
}

/// 화분 · 표지판 · 시계마다 사각형 하나씩.
List<NameTagObstacle> nameTagObstacles(OfficeScene scene) => [
      for (final p in scene.props)
        if (p.kind == 'plant') NameTagObstacle(NameTagObstacleKind.plant, plantShape(p).bounds, p),
      for (final ps in scene.room.posters)
        NameTagObstacle(NameTagObstacleKind.sign, posterShape(ps).bounds, ps),
      NameTagObstacle(NameTagObstacleKind.clock, clockShape().bounds),
    ];
