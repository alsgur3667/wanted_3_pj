// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'office_actor_paint.dart';
import 'office_stage.dart';
import 'office_text.dart';
import 'office_clock.dart';
import 'dart:math' as math;
import 'dart:typed_data';
import 'package:flutter/foundation.dart' show mapEquals;
import 'package:flutter/widgets.dart';

import 'character_painter.dart';
import 'iso.dart';
import 'name_tag_painter.dart';
import 'wall_decor_shapes.dart' as wd;
import 'office_palette.dart';
import 'package:agent_desktop/state/office_model.dart' show SeatStatus;
import 'office_plan.dart';
import 'props/lounge_props.dart' show drawLampGlow;
import 'props/props.dart';

export 'office_plan.dart' show OfficePoster, OfficeRoomPlan;

/// 캐릭터 머리 위 이름표 자료.
class OfficeNameTag {
  final String text;
  final SeatStatus status;
  const OfficeNameTag(this.text, this.status);

  @override
  bool operator ==(Object o) => o is OfficeNameTag && o.text == text && o.status == status;
  @override
  int get hashCode => Object.hash(text, status);
}

class OfficeRoomPainter extends CustomPainter {
  final OfficePalette palette;
  final OfficeScene scene;

  /// 앉은 사람: 키는 `scene.desks` 번호, 값은 겉모습 번호.
  final Map<int, int> occupants;

  /// 이름표: 키는 `scene.desks` 번호.
  final Map<int, OfficeNameTag> tags;

  /// 책상 번호 → 세션 키.
  final Map<int, String> sessionKeys;

  /// 서 있는 사람: 키는 `scene.standSpots` 번호, 값은 겉모습 번호.
  final Map<int, int> standOccupants;
  final Map<int, OfficeNameTag> standTags;
  final Map<int, String> standKeys;

  /// 시험용: 층을 그릴 때마다 이름을 알린다('furniture', 'nameTags').
  @visibleForTesting
  final void Function(String layer)? onLayer;

  /// 시험용: 이름표 글자를 그릴 때마다 글과 화면 글자 크기(px)를 알린다.
  @visibleForTesting
  final void Function(String text, double fontPx)? onTagText;

  /// 방 그림 위쪽에 비워 두는 높이(장면 제목 자리).
  final double topInset;

  /// 연출 시계(11/11). 있으면 시계가 갈 때마다 다시 그리고, 그 시각으로 동작을 그린다.
  final OfficeClock? clock;

  /// 시계가 없을 때 쓰는 시각(시험 · 멈춘 그림).
  final double time;

  /// 연출 상태(11/11). 있으면 [occupants] 대신 이 상태의 사람(일하는 · 쉬는 · 걷는)을 그리고, 이름표 · 누르기도 사람 키로 찾는다.
  final OfficeStage? stage;

  /// 쉬는 사람의 «끝난 지 3분» ✓ 를 가릴 지금 시각. 없으면 DateTime.now().
  final DateTime? wall;

  /// 지금 그리는 시각(초).
  double get now => clock?.seconds ?? time;

  OfficeRoomPainter(
      {OfficeScene? scene, OfficePalette? palette, this.occupants = const <int, int>{},
      this.tags = const <int, OfficeNameTag>{},
      this.sessionKeys = const <int, String>{},
      this.standOccupants = const <int, int>{},
      this.standTags = const <int, OfficeNameTag>{},
      this.standKeys = const <int, String>{},
      this.onLayer,
      this.onTagText,
      this.topInset = 0,
      this.clock,
      this.time = 0,
      this.stage,
      this.wall})
      : scene = scene ?? OfficeScene.standard(),
        palette = palette ?? OfficePalette.dark,
        super(repaint: clock);

  OfficeRoomPlan get plan => scene.room;

  /// 시험용: 그려진 세션 키(책상 번호 순).
  @visibleForTesting
  List<String> get drawnSessionKeys {
    final actors = stage?.actors;
    if (actors != null) {
      // 연출 상태로 그릴 때는 실제로 책상 · 선 자리에서 일하는 사람(11/11)
      final seated = actors.where((a) => a.desk != null).toList()..sort((a, b) => a.desk!.compareTo(b.desk!));
      final standing = actors.where((a) => a.stand != null).toList()..sort((a, b) => a.stand!.compareTo(b.stand!));
      return [for (final a in seated) a.key, for (final a in standing) a.key];
    }
    final ks = occupants.keys.where((k) => k >= 0 && k < scene.desks.length).toList()..sort();
    final ss = standOccupants.keys
        .where((k) => k >= 0 && k < scene.standSpots.length)
        .toList()
      ..sort();
    return [
      for (final k in ks) sessionKeys[k] ?? '',
      for (final k in ss) standKeys[k] ?? '',
    ];
  }

  /// 가구를 그리는 차례(depth 오름차순, 같으면 넣은 순서).
  @visibleForTesting
  late final List<OfficeProp> drawOrder = depthSorted(scene.props);

  /// 가구와 앉은 사람을 함께 깊이 정렬한 그리기 차례.
  @visibleForTesting
  late final List<Depthed> paintOrder = depthSorted<Depthed>([
    ...scene.props,
    for (final e in occupants.entries)
      if (e.key >= 0 && e.key < scene.desks.length)
        SeatedCharacter(scene.desks[e.key], e.value, status: tags[e.key]?.status, phase: phaseOf(sessionKeys[e.key] ?? '${e.key}')),
    for (final e in standOccupants.entries)
      if (e.key >= 0 && e.key < scene.standSpots.length)
        StandingCharacter(scene.standSpots[e.key], e.value,
            status: standTags[e.key]?.status, phase: phaseOf(standKeys[e.key] ?? 's${e.key}')),
  ]);

  /// 일하는 사람이 앉은 책상 자리(«x,y»). 모니터 코드 줄 · 뒤 불빛에 쓴다(11/11).
  late final Set<String> _workingDesks = {
    for (final e in occupants.entries)
      if (e.key >= 0 && e.key < scene.desks.length && (tags[e.key]?.status ?? SeatStatus.working) == SeatStatus.working)
        '${scene.desks[e.key].x},${scene.desks[e.key].y}',
  };

  /// 지금 일하는 사람 수(서버 불빛).
  late final int _busy = occupants.length + standOccupants.length;

  /// 이름표마다 동작 박자(_tagEntries 와 같은 차례).
  late final List<double> _tagPhases = [
    for (final e in tags.entries)
      if (e.key >= 0 && e.key < scene.desks.length) phaseOf(sessionKeys[e.key] ?? '${e.key}'),
    for (final e in standTags.entries)
      if (e.key >= 0 && e.key < scene.standSpots.length) phaseOf(standKeys[e.key] ?? 's${e.key}'),
  ];

  late final List<OfficeNameTag> _tagEntries = [
    for (final e in tags.entries)
      if (e.key >= 0 && e.key < scene.desks.length) e.value,
    for (final e in standTags.entries)
      if (e.key >= 0 && e.key < scene.standSpots.length) e.value,
  ];
  late final List<double> _tagDepths = [
    for (final e in tags.entries)
      if (e.key >= 0 && e.key < scene.desks.length) SeatedCharacter(scene.desks[e.key], 0).depth,
    for (final e in standTags.entries)
      if (e.key >= 0 && e.key < scene.standSpots.length)
        StandingCharacter(scene.standSpots[e.key], 0).depth,
  ];

  final Map<double, List<NameTagPlacement>> _layouts = {};
  double _lastScale = 1;

  /// 시험용: 마지막으로 그린 배율(없으면 1)로 자리 잡은 이름표(tags 다음 standTags 순서). 장면 좌표.
  @visibleForTesting
  List<NameTagPlacement> get nameTagLayout => nameTagLayoutAt(_lastScale);

  /// 이름표 글자 크기는 화면 px 고정이라 자리는 배율마다 다르다.
  List<NameTagPlacement> nameTagLayoutAt(double scale) => _layouts.putIfAbsent(scale, () {
        final inputs = <NameTagInput>[];
        var t = 0;
        for (final e in tags.entries) {
          if (e.key < 0 || e.key >= scene.desks.length) continue;
          inputs.add(NameTagInput(_tagEntries[t].text, _tagEntries[t].status, _tagDepths[t],
              seatedCharacterRect(scene.desks[e.key].seat)));
          t++;
        }
        for (final e in standTags.entries) {
          if (e.key < 0 || e.key >= scene.standSpots.length) continue;
          inputs.add(NameTagInput(_tagEntries[t].text, _tagEntries[t].status, _tagDepths[t],
              standingCharacterRect(scene.standSpots[e.key])));
          t++;
        }
        return layoutNameTags(inputs, scale: scale, dots: clock != null);
      });

  final Map<String, List<NameTagPlacement>> _actorLayouts = {};

  /// 연출 상태 사람들의 이름표 자리(장면 좌표). 사람 위치가 바뀔 때만 다시 계산한다(배율 · 위치 · 상태를 열쇠로 기억).
  List<NameTagPlacement> actorTagLayout(List<ActorView> actors, double scale) {
    final key = StringBuffer('$scale');
    for (final a in actors) {
      key.write('|${a.key}:${(a.at.dx * 20).round()},${(a.at.dy * 20).round()},${a.pose.index},${a.status.index}');
    }
    if (_actorLayouts.length > 64) _actorLayouts.clear();
    return _actorLayouts.putIfAbsent(key.toString(), () {
      final inputs = [
        for (final a in actors)
          NameTagInput(nameTagText(a.status, a.role, a.seat.number), a.status, a.at.dx + a.at.dy + 0.01, actorRect(a)),
      ];
      return layoutNameTags(inputs, scale: scale, dots: clock != null);
    });
  }

  void _paintActorTags(Canvas canvas, ({double scale, Offset translate}) f, List<ActorView> actors, double t) {
    final lay = actorTagLayout(actors, f.scale);
    final idx = List<int>.generate(actors.length, (i) => i)
      ..sort((a, b) => (actors[a].at.dx + actors[a].at.dy).compareTo(actors[b].at.dx + actors[b].at.dy));
    final moving = clock != null;
    final now = wall ?? DateTime.now();
    for (final i in idx) {
      final a = actors[i];
      final p = lay[i].toScreen(f.translate, f.scale);
      final text = nameTagText(a.status, a.role, a.seat.number);
      paintStatusCircle(canvas, p.circle, a.status, t: t);
      paintNameTag(canvas, p, text, a.status, dots: moving);
      if (moving && hasWorkDots(a.status)) paintWorkDots(canvas, p.tag, t, a.phase);
      paintIdleBubble(canvas, Offset(p.group.center.dx, p.group.top - 2), a, t, now);
      onTagText?.call(withStatusLabel(a.status, text), nameTagFontPx);
    }
  }

  /// 연출 상태에서 누른 자리의 사람 키. 이름표나 몸 어디든 맞는다. 없으면 null.
  String? hitActorKey(Offset local, Size size) {
    final actors = stage?.actors;
    if (actors == null) return null;
    final f = fit(size);
    final p = (local - f.translate) / f.scale;
    final lay = actorTagLayout(actors, f.scale);
    for (var i = 0; i < actors.length; i++) {
      if (lay[i].tag.contains(p)) return actors[i].key;
    }
    final order = [...actors]..sort((a, b) => (b.at.dx + b.at.dy).compareTo(a.at.dx + a.at.dy));
    for (final a in order) {
      if (actorRect(a).contains(p)) return a.key;
    }
    return null;
  }

  /// 연출 상태 사람들의 몸 영역(화면 좌표). 화면 읽기 도구용.
  List<(ActorView, Rect)> actorRects(Size size) {
    final actors = stage?.actors ?? const <ActorView>[];
    final f = fit(size);
    Rect toScreen(Rect r) => Rect.fromLTRB(f.translate.dx + r.left * f.scale, f.translate.dy + r.top * f.scale,
        f.translate.dx + r.right * f.scale, f.translate.dy + r.bottom * f.scale);
    final rects = separateRects([for (final a in actors) toScreen(actorRect(a))]);
    return [for (var i = 0; i < actors.length; i++) (actors[i], rects[i])];
  }

  /// 장면 좌표 p 는 화면의 `translate + p * scale` 에 그려진다.
  ({double scale, Offset translate}) fit(Size size) {
    final left = iso(0, plan.d).dx;
    final right = iso(plan.w, 0).dx;
    final top = iso(0, 0, wallH).dy - 20;
    final bottom = iso(plan.w, plan.d).dy + 10;
    final bw = right - left, bh = bottom - top;
    final avail = size.height - topInset;
    final s = math.min(2.0, math.min(size.width / bw, avail / bh));
    return (
      scale: s,
      translate: Offset((size.width - bw * s) / 2 - left * s,
          topInset + (avail - bh * s) / 2 - top * s),
    );
  }

  /// 누른 자리([local], 그림 영역 [size] 기준)의 캐릭터. 몸이나 이름표 어디든 맞는다.
  /// 없으면 null.
  ({bool standing, int index})? hitActor(Offset local, Size size) {
    final f = fit(size);
    final p = (local - f.translate) / f.scale;
    final lay = nameTagLayoutAt(f.scale);
    var t = 0;
    for (final e in tags.entries) {
      if (e.key < 0 || e.key >= scene.desks.length) continue;
      if (lay[t++].tag.contains(p)) return (standing: false, index: e.key);
    }
    for (final e in standTags.entries) {
      if (e.key < 0 || e.key >= scene.standSpots.length) continue;
      if (lay[t++].tag.contains(p)) return (standing: true, index: e.key);
    }
    for (final c in paintOrder.reversed) {
      if (c is SeatedCharacter) {
        if (seatedCharacterRect(c.desk.seat).contains(p)) {
          return (standing: false, index: scene.desks.indexOf(c.desk));
        }
      } else if (c is StandingCharacter) {
        if (standingCharacterRect(c.spot).contains(p)) {
          return (standing: true, index: scene.standSpots.indexOf(c.spot));
        }
      }
    }
    return null;
  }

  /// 화면 읽기 도구용 캐릭터 몸 영역([size] 기준 화면 좌표). 그리는 차례대로.
  /// 겹친 영역은 겹친 너비의 절반씩 줄여 서로 겹치지 않게 한다.
  List<({bool standing, int index, Rect rect})> actorTargets(Size size) {
    final f = fit(size);
    Rect toScreen(Rect r) => Rect.fromLTRB(
        f.translate.dx + r.left * f.scale,
        f.translate.dy + r.top * f.scale,
        f.translate.dx + r.right * f.scale,
        f.translate.dy + r.bottom * f.scale);
    final out = <({bool standing, int index, Rect rect})>[];
    for (final c in paintOrder) {
      if (c is SeatedCharacter) {
        out.add((
          standing: false,
          index: scene.desks.indexOf(c.desk),
          rect: toScreen(seatedCharacterRect(c.desk.seat))
        ));
      } else if (c is StandingCharacter) {
        out.add((
          standing: true,
          index: scene.standSpots.indexOf(c.spot),
          rect: toScreen(standingCharacterRect(c.spot))
        ));
      }
    }
    final rects = separateRects([for (final e in out) e.rect]);
    return [
      for (var i = 0; i < out.length; i++)
        (standing: out[i].standing, index: out[i].index, rect: rects[i]),
    ];
  }

  @override
  void paint(Canvas canvas, Size size) {
    final t = now;
    final f = fit(size);
    canvas.save();
    canvas.translate(f.translate.dx, f.translate.dy);
    canvas.scale(f.scale);
    _floor(canvas);
    canvas.save();
    canvas.clipPath(Path()
      ..addPolygon([
        iso(0, 0),
        iso(plan.w, 0),
        iso(plan.w, plan.d),
        iso(0, plan.d),
      ], true));
    for (final p in scene.props.where((p) => p.kind == 'lamp')) {
      drawLampGlow(canvas, p);
    }
    canvas.restore();
    _walls(canvas);
    _rightWall(canvas);
    _leftWall(canvas);
    final actors = stage?.actors;
    final cat = stage?.cat;
    final order = actors == null
        ? paintOrder
        : depthSorted<Depthed>([
            // 연출 상태로 그릴 때 고양이는 멈춘 소품 대신 돌아다니는 동물로 그린다(11/11)
            ...scene.props.where((p) => p.kind != 'cat'),
            for (final a in actors) MovingCharacter(a),
            if (cat != null) MovingCat(cat.at, cat.face, cat.moving),
          ]);
    final busy = actors == null ? _busy : actors.where((a) => a.desk != null || a.stand != null).length;
    final working = actors == null
        ? _workingDesks
        : {
            for (final a in actors)
              if (a.desk != null && a.status == SeatStatus.working && a.pose == ActorPose.sit) '${scene.desks[a.desk!].x},${scene.desks[a.desk!].y}'
          };
    for (final p in order) {
      if (p is MovingCharacter) {
        drawActor(canvas, p.actor, palette, t);
      } else if (p is MovingCat) {
        drawCatAt(canvas, p, palette, t);
      } else if (p is OfficeProp) {
        drawProp(canvas, p, palette, t: t, busy: busy, working: p.kind == 'deskPod' && working.contains('${p.x},${p.y}'));
      } else if (p is SeatedCharacter) {
        drawSeatedCharacter(canvas, p.desk.seat, p.appearance, palette,
            side: p.desk.side, status: p.status, t: t, phase: p.phase);
      } else if (p is StandingCharacter) {
        paintStandingCharacter(canvas, p.spot, p.appearance, palette, status: p.status, t: t, phase: p.phase);
      }
    }
    final ball = stage?.pingPongBall(t);
    if (ball != null) drawPingPongBall(canvas, ball);
    onLayer?.call('furniture');
    canvas.restore();
    if (stage != null && stage!.offDuty > 0) {
      onLayer?.call('offDuty');
      final d = f.translate + iso(0.2, scene.door.dy + 0.9) * f.scale;
      final tp = officeTextPainter(offDutyLabel(stage!.offDuty), 10, FontWeight.w600, const Color(0xA6E6EDF3));
      tp.paint(canvas, Offset(offDutyLabelLeft(doorX: d.dx, width: tp.width), d.dy + 14));
    }
    onLayer?.call('nameTags');
    if (actors != null) {
      _paintActorTags(canvas, f, actors, t);
      return;
    }
    final lay = nameTagLayoutAt(f.scale);
    _lastScale = f.scale;
    final idx = List<int>.generate(lay.length, (i) => i)
      ..sort((a, b) => _tagDepths[a].compareTo(_tagDepths[b]));
    for (final i in idx) {
      final p = lay[i].toScreen(f.translate, f.scale);
      final moving = clock != null;
      paintStatusCircle(canvas, p.circle, _tagEntries[i].status, t: t);
      paintNameTag(canvas, p, _tagEntries[i].text, _tagEntries[i].status, dots: moving);
      if (moving && hasWorkDots(_tagEntries[i].status)) paintWorkDots(canvas, p.tag, t, _tagPhases[i]);
      onTagText?.call(withStatusLabel(_tagEntries[i].status, _tagEntries[i].text), nameTagFontPx);
    }
  }

  void _floor(Canvas c) {
    final p = palette;
    final ow = plan.ow, w = plan.w, d = plan.d, mr = plan.mr, py = plan.py;
    Offset P(double x, double y) => iso(x, y);
    void quad(double x0, double y0, double x1, double y1, Color col) =>
        isoPoly(c, [P(x0, y0), P(x1, y0), P(x1, y1), P(x0, y1)], col);

    for (var x = 0; x < ow.ceil(); x++) {
      for (var y = 0; y < d.ceil(); y++) {
        quad(x.toDouble(), y.toDouble(), math.min(ow, x + 1.0), math.min(d, y + 1.0),
            (x + y) % 2 == 1 ? p.wood1 : p.wood2);
      }
    }
    for (double y = 0.5; y < d; y += 0.5) {
      quad(0, y, ow, y + 0.012, p.woodLine);
    }
    quad(ow, 0, w, mr, p.carpet);
    for (double x = ow + 0.5; x < w; x += 0.5) {
      quad(x, 0, x + 0.015, mr, p.carpetLine);
    }
    for (var i = 0; i < ((w - ow) * 2).ceil(); i++) {
      for (var j = 0; j < ((py - mr) * 2).ceil(); j++) {
        final x = ow + i / 2, y = mr + j / 2;
        quad(x, y, math.min(w, x + 0.5), math.min(py, y + 0.5),
            (i + j) % 2 == 1 ? p.tileA : p.tileB);
      }
    }
    for (var x = ow.floor(); x < w; x++) {
      for (double y = py; y < d; y++) {
        quad(math.max(ow, x.toDouble()), y, math.min(w, x + 1.0), math.min(d, y + 1),
            (x + y.floor()) % 2 == 1 ? p.wood1 : p.wood2);
      }
    }
    quad(ow + 0.3, py + 0.6, ow + 4.3, d - 0.4, p.rug);
    isoPoly(c, [P(ow + 0.5, py + 0.8), P(ow + 4.1, py + 0.8), P(ow + 4.1, d - 0.6), P(ow + 0.5, d - 0.6)],
        null, stroke: p.rugEdge);
  }

  void _walls(Canvas c) {
    final p = palette;
    final w = plan.w, d = plan.d;
    Offset P(double x, double y, double z) => iso(x, y, z);
    isoPoly(c, [P(0, 0, 0), P(w, 0, 0), P(w, 0, wallH), P(0, 0, wallH)], p.wallL);
    isoPoly(c, [P(0, 0, 0), P(0, d, 0), P(0, d, wallH), P(0, 0, wallH)], p.wallR);
    isoPoly(c, [
      P(0, 0, wallH), P(w, 0, wallH), P(w, -0.15, wallH),
      P(-0.15, -0.15, wallH), P(-0.15, d, wallH), P(0, d, wallH)
    ], p.wallTop);
    isoPoly(c, [P(0, 0, 0), P(w, 0, 0), P(w, 0, 0.12), P(0, 0, 0.12)], p.trim);
    isoPoly(c, [P(0, 0, 0), P(0, d, 0), P(0, d, 0.12), P(0, 0, 0.12)], p.trim);
  }

  void _text(Canvas c, String text, double size, FontWeight weight, Color color,
      {bool center = false}) {
    final tp = officeTextPainter(text, size, weight, color);
    // 글줄 기준선이 (0,0) 에 오도록 올린다.
    final base = tp.computeDistanceToActualBaseline(TextBaseline.alphabetic);
    tp.paint(c, Offset(center ? -tp.width / 2 : 0, -base));
  }

  void _rightWall(Canvas c) {
    final p = palette;
    Offset P(double x, double y, double z) => iso(x, y, z);
    for (final x in plan.windows) {
      isoPoly(c, [P(x, 0, 0.85), P(x + 1.5, 0, 0.85), P(x + 1.5, 0, 2.0), P(x, 0, 2.0)],
          const Color(0xFF1B2440));
      onWall(c, WallSide.y0, x + 0.3, 1.75, (cv) {
        cv.drawCircle(Offset.zero, 3, Paint()..color = const Color(0xFFF4F1D0));
      });
      onWall(c, WallSide.y0, x + 1.1, 1.55, (cv) {
        cv.drawRect(const Rect.fromLTWH(0, 0, 1.5, 1.5),
            Paint()..color = const Color(0xB3FFFFFF));
      });
      isoPoly(c, [P(x + 0.74, 0, 0.85), P(x + 0.76, 0, 0.85), P(x + 0.76, 0, 2.0), P(x + 0.74, 0, 2.0)], p.trim);
      isoPoly(c, [P(x, 0, 0.85), P(x + 1.5, 0, 0.85), P(x + 1.5, 0, 0.9), P(x, 0, 0.9)], p.trim);
      isoPoly(c, [P(x, 0.05, 0), P(x + 1.5, 0.05, 0), P(x + 1.95, 1.2, 0), P(x + 0.45, 1.2, 0)],
          const Color(0x0F788CC8));
    }
    final wx = plan.ow + 2.4;
    isoPoly(c, [P(wx, 0, 0.8), P(wx + 2.6, 0, 0.8), P(wx + 2.6, 0, 1.95), P(wx, 0, 1.95)],
        const Color(0xFFFDFDFB), stroke: p.trim);
    onWall(c, WallSide.y0, wx + 0.25, 1.75, (cv) {
      Paint pen(Color col) => Paint()
        ..color = col
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.4;
      cv.drawPath(
          Path()
            ..moveTo(0, 0)
            ..lineTo(22, 0)
            ..moveTo(0, 7)
            ..lineTo(36, 7),
          pen(const Color(0xFF3B8EE0)));
      final red = pen(const Color(0xFFC96442));
      cv.drawRect(const Rect.fromLTWH(44, -1, 12, 8), red);
      cv.drawRect(const Rect.fromLTWH(62, 11, 12, 8), red);
      cv.drawLine(const Offset(56, 3), const Offset(62, 15), red);
      final g = Path()..moveTo(0, 26);
      for (var i = 0; i < 8; i++) {
        g.lineTo(i * 8.0, 26 - ((i * 37) % 13) * 0.6);
      }
      cv.drawPath(g, pen(const Color(0xFF5F9A4C)));
    });
    onWall(c, WallSide.y0, plan.ow + 0.5, 2.2, (cv) {
      _text(cv, 'MEETING', 9, FontWeight.w700, shade(p.trim, -60));
    });
  }

  void _leftWall(Canvas c) {
    for (final ps in plan.posters) {
      isoPoly(c, wd.posterShape(ps).plate,
          ps.color);
      onWall(c, WallSide.x0, ps.y + 0.45, 1.4, (cv) {
        const white = Color(0xFFFFFFFF);
        if (!ps.check) {
          _text(cv, ps.text, 8, FontWeight.w800, white, center: true);
          return;
        }
        // 체크 표시는 글꼴 없이 꺾인 선으로 그린다.
        final tp = officeTextPainter(ps.text, 8, FontWeight.w800, white);
        const cw = wd.posterCheckWidth, gap = wd.posterCheckGap;
        final total = tp.width + gap + cw;
        final base = tp.computeDistanceToActualBaseline(TextBaseline.alphabetic);
        tp.paint(cv, Offset(-total / 2, -base));
        final x0 = -total / 2 + tp.width + gap;
        cv.drawPath(
            Path()
              ..moveTo(x0, -3.2)
              ..lineTo(x0 + 2.4, -0.6)
              ..lineTo(x0 + cw, -6.2),
            Paint()
              ..color = white
              ..style = PaintingStyle.stroke
              ..strokeWidth = 1.6
              ..strokeCap = StrokeCap.round
              ..strokeJoin = StrokeJoin.round);
      });
    }
    _clock(c);
    _door(c);
  }

  /// 왼쪽 벽 모서리 근처의 둥근 시계.
  void _clock(Canvas c) {
    final p = palette;
    onWallUnits(c, WallSide.x0, 1.0, 1.85, (cv) {
      final face = Path()..addOval(Rect.fromCircle(center: Offset.zero, radius: clockRadius));
      cv.drawPath(face, Paint()..color = p.bubble);
      cv.drawPath(
          face,
          Paint()
            ..color = p.trim
            ..style = PaintingStyle.stroke
            ..strokeWidth = 2 / 32);
      for (final h in wd.clockHands()) {
        cv.drawLine(
            Offset.zero,
            h.tip,
            Paint()
              ..color = p.bubbleInk
              ..strokeWidth = h.width);
      }
    });
  }

  /// 벽시계 반지름(칸).
  static const double clockRadius = wd.clockRadius;

  @visibleForTesting
  static Float64List clockMatrix() => wallMatrix(WallSide.x0);

  void _door(Canvas c) {
    final p = palette;
    Offset P(double x, double y, double z) => iso(x, y, z);
    final dy = plan.doorY;
    isoPoly(c, [P(0, dy - 0.6, 0), P(0, dy + 0.6, 0), P(0, dy + 0.6, 1.8), P(0, dy - 0.6, 1.8)], p.trim);
    isoPoly(c, [P(0, dy - 0.52, 0), P(0, dy + 0.52, 0), P(0, dy + 0.52, 1.72), P(0, dy - 0.52, 1.72)],
        shade(p.deskL, -10));
    onWall(c, WallSide.x0, dy - 0.25, 0.85, (cv) {
      cv.drawCircle(Offset.zero, 1.8, Paint()..color = const Color(0xFFD8C48A));
    });
    isoPoly(c, [iso(0.05, dy - 0.6), iso(0.9, dy - 0.6), iso(0.9, dy + 0.6), iso(0.05, dy + 0.6)],
        const Color(0xFF5A3B2E));
  }

  @override
  bool shouldRepaint(OfficeRoomPainter old) =>
      old.scene != scene ||
      old.topInset != topInset ||
      old.palette != palette ||
      !mapEquals(old.occupants, occupants) ||
      !mapEquals(old.tags, tags) ||
      !mapEquals(old.sessionKeys, sessionKeys) ||
      !mapEquals(old.standOccupants, standOccupants) ||
      !mapEquals(old.standTags, standTags) ||
      !mapEquals(old.standKeys, standKeys) ||
      old.clock != clock ||
      old.time != time ||
      old.stage != stage;
}

/// 겹친 사각형을 겹친 너비(높이)의 절반씩 줄여 서로 겹치지 않게 한다(화면 읽기 · 누르기 영역).
List<Rect> separateRects(List<Rect> input) {
  final rects = [...input];
  for (var i = 0; i < rects.length; i++) {
    for (var j = i + 1; j < rects.length; j++) {
      final o = rects[i].intersect(rects[j]);
      if (o.width <= 0 || o.height <= 0) continue;
      if (o.width <= o.height) {
        final h = o.width / 2 + 0.01;
        if (rects[i].center.dx <= rects[j].center.dx) {
          rects[i] = Rect.fromLTRB(rects[i].left, rects[i].top, rects[i].right - h, rects[i].bottom);
          rects[j] = Rect.fromLTRB(rects[j].left + h, rects[j].top, rects[j].right, rects[j].bottom);
        } else {
          rects[j] = Rect.fromLTRB(rects[j].left, rects[j].top, rects[j].right - h, rects[j].bottom);
          rects[i] = Rect.fromLTRB(rects[i].left + h, rects[i].top, rects[i].right, rects[i].bottom);
        }
      } else {
        final h = o.height / 2 + 0.01;
        if (rects[i].center.dy <= rects[j].center.dy) {
          rects[i] = Rect.fromLTRB(rects[i].left, rects[i].top, rects[i].right, rects[i].bottom - h);
          rects[j] = Rect.fromLTRB(rects[j].left, rects[j].top + h, rects[j].right, rects[j].bottom);
        } else {
          rects[j] = Rect.fromLTRB(rects[j].left, rects[j].top, rects[j].right, rects[j].bottom - h);
          rects[i] = Rect.fromLTRB(rects[i].left, rects[i].top + h, rects[i].right, rects[i].bottom);
        }
      }
    }
  }
  return rects;
}
