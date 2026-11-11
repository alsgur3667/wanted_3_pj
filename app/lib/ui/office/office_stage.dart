// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:ui';

import '../../state/office_model.dart';
import '../../state/seat_assignment.dart';
import 'character_painter.dart' show phaseOf;
import 'office_plan.dart';
import 'office_walk_map.dart';

/// 사무실 연출 상태(11/11). 누가 일하고 쉬는지는 [OfficeSnapshot] · [SeatAssignment] 가 실제 기록에서 정하고,
/// 이 상태는 사람이 어디에 있고 무엇을 하는지만 정한다. 화면과 떨어져 있어 시험에서 시각을 직접 넘길 수 있다.
/// 규칙은 원본 office.js:476-597(update · newPerson · goTo · wander)과 1515-1533(step)을 옮겼다.
enum ActorMode { work, wander, leave }

enum ActorPose { sit, stand, walk }

/// 그림이 그릴 사람 하나. [at] 은 바닥 칸 좌표(장면 좌표가 아님).
class ActorView {
  final String key;
  final Offset at;
  final ActorPose pose;

  /// 하는 일(쉬는 곳의 놀이: 'couch' · 'coffee' · 'nap' …). 일하는 사람 · 걷는 사람은 null.
  final String? act;

  /// 'front' · 'back' · 'side'.
  final String face;
  final int appearance;
  final SeatStatus status;
  final double phase;
  final Seat seat;
  final OfficeRole role;

  /// 앉은 책상 번호(일하는 중이면).
  final int? desk;

  /// 서 있는 자리 번호(일하는 중이면).
  final int? stand;

  /// 앉는 높이(0 이면 선다).
  final double sit;
  const ActorView({
    required this.key,
    required this.at,
    required this.pose,
    required this.face,
    required this.appearance,
    required this.status,
    required this.phase,
    required this.seat,
    required this.role,
    this.act,
    this.desk,
    this.stand,
    this.sit = 0,
  });
}

class _Person {
  _Person(this.key, this.pos, this.rng);
  final String key;
  Offset pos;
  final math.Random rng;
  List<Offset> path = [];
  ActorMode mode = ActorMode.work;
  late Seat seat;
  OfficeRole role = OfficeRole.worker;
  int? desk;
  int? stand;
  int? poi;
  int? napDesk;
  double until = 0;
  double stay = 0;
  bool arrivedAtPoi = false;
  bool placeOnArrive = false;
  String walkFace = 'front';
}

class OfficeStage {
  OfficeStage(this.scene, {int seed = 0})
      : _map = OfficeWalkMap.fromScene(scene),
        _seed = seed;

  /// 걷는 속도(칸/초, office.js:15).
  static const speed = 2.1;

  final OfficeScene scene;
  final OfficeWalkMap _map;
  final int _seed;
  final _people = <String, _Person>{};
  final _poiTaken = <int, String>{};
  final _napTaken = <int, String>{};
  Set<int> _workingDesks = {};
  bool _first = true;
  int _offDuty = 0;

  int get offDuty => _offDuty;

  // 고양이(원본 office.js:217 · 1432-1448). 걸을 수 있는 아무 곳으로 초당 1.2칸 걸어가 4~12초 쉰다.
  // 시작 자리도 씨앗으로 고른다. 화면을 열 때마다 다른 곳에서 시작한다(11/11). 못 찾으면 장면의 고양이 소품 자리
  late Offset _catAt = _catSpot() ?? () {
    final c = scene.props.where((p) => p.kind == 'cat').firstOrNull;
    return c == null ? Offset(scene.room.w - 3, scene.room.d - 2) : Offset(c.x, c.y);
  }();
  List<Offset> _catPath = [];
  double _catUntil = 0;
  int _catFace = 1;
  late final math.Random _catRng = math.Random(0xCA7 ^ _seed);

  /// 고양이 자리 · 얼굴 방향(1 오른쪽, -1 왼쪽) · 걷는 중인지.
  ({Offset at, int face, bool moving}) get cat => (at: _catAt, face: _catFace, moving: _catPath.isNotEmpty);

  /// 고양이가 갈 수 있는 아무 칸의 가운데. 30번 안에 못 찾으면 null.
  Offset? _catSpot() {
    for (var tries = 0; tries < 30; tries++) {
      final c = Offset(0.6 + _catRng.nextDouble() * (scene.room.w - 1.2), 1 + _catRng.nextDouble() * (scene.room.d - 1.6));
      if (_map.walkable(cellOf(c))) return cellOf(c).center;
    }
    return null;
  }

  void _moveCat(double dt, double now) {
    if (_catPath.isEmpty && now > _catUntil) {
      final target = _catSpot() ?? _catAt;
      final cells = _map.findPath(cellOf(_catAt), cellOf(target));
      _catPath = cells == null ? [] : [for (final c in cells.skip(1)) c.center];
      _catUntil = double.infinity;
      if (_catPath.isEmpty) _catUntil = now + 4 + _catRng.nextDouble() * 8;
    }
    if (_catPath.isEmpty) return;
    final n = _catPath.first;
    final d = n - _catAt;
    final dist = d.distance, v = 1.2 * dt;
    if (dist > 0.001) _catFace = d.dx - d.dy >= 0 ? 1 : -1;
    if (dist <= v) {
      _catAt = n;
      _catPath.removeAt(0);
      if (_catPath.isEmpty) _catUntil = now + 4 + _catRng.nextDouble() * 8;
    } else {
      _catAt += d / dist * v;
    }
  }

  /// 탁구 짝 둘이 모두 도착해 있으면 공 자리(바닥 칸 x · y 와 높이 z), 아니면 null(원본 office.js:1478-1496).
  ({double x, double y, double z})? pingPongBall(double now) {
    final pp = [for (var i = 0; i < scene.pois.length; i++) if (scene.pois[i].pair == 'pp') i];
    if (pp.length < 2) return null;
    final players = pp.where((i) {
      final k = _poiTaken[i];
      final p = k == null ? null : _people[k];
      return p != null && p.arrivedAtPoi && p.path.isEmpty;
    });
    if (players.length < 2) return null;
    final xs = [for (final i in pp) scene.pois[i].at.dx]..sort();
    final x0 = xs.first + 0.35, x1 = xs.last - 0.35, y = scene.pois[pp.first].at.dy;
    final k = (now * 1000 / 900) % 2;
    final f = k < 1 ? k : 2 - k;
    return (x: x0 + 0.3 + f * (x1 - x0 - 0.6), y: y, z: 0.8 + (math.sin(f * math.pi * 2)).abs() * 0.45);
  }

  /// 시험용: [key] 사람을 [poi] 쉬는 곳에 도착한 채로 둔다.
  void debugPlaceAtPoi(String key, int poi, double now) {
    final p = _people[key];
    if (p == null) return;
    _release(p);
    p.mode = ActorMode.wander;
    p.poi = poi;
    _poiTaken[poi] = key;
    p.pos = scene.pois[poi].at;
    p.path = [];
    p.arrivedAtPoi = true;
    p.stay = 60;
    p.until = now + 60;
  }

  /// 명단이 바뀔 때 부른다. 새 사람은 문에서, 빠진 사람은 문으로 걷는다. 첫 명단은 제자리에 둔다.
  void update(OfficeSnapshot snap, SeatAssignment seats, double now) {
    _offDuty = snap.offDuty + seats.overflow.length;
    _workingDesks = seats.byDesk.keys.toSet();
    final shown = <String>{};
    for (final e in seats.byDesk.entries) {
      final role = seats.roleByDesk[e.key] ?? scene.desks[e.key].role;
      _work(e.value, role, desk: e.key, target: scene.desks[e.key].seat);
      shown.add(e.value.sessionKey);
    }
    for (final e in seats.standing.entries) {
      _work(e.value.seat, e.value.role, stand: e.key, target: scene.standSpots[e.key]);
      shown.add(e.value.seat.sessionKey);
    }
    for (final i in snap.idle) {
      final key = i.seat.sessionKey;
      if (shown.contains(key)) continue;
      shown.add(key);
      final p = _person(key);
      p.seat = i.seat;
      p.role = i.role;
      if (p.mode != ActorMode.wander) {
        _release(p);
        p.mode = ActorMode.wander;
        p.desk = null;
        p.stand = null;
        p.until = 0;
      }
      // 이 사람이 낮잠 자던 책상에 누가 일하러 앉았다
      if (p.napDesk != null && _workingDesks.contains(p.napDesk)) {
        _release(p);
        p.path = [];
      }
    }
    for (final p in _people.values) {
      if (!shown.contains(p.key) && p.mode != ActorMode.leave) {
        _release(p);
        p.mode = ActorMode.leave;
        p.desk = null;
        p.stand = null;
        _goTo(p, scene.door);
      }
    }
    if (_first) {
      // 첫 명단의 쉬는 사람은 첫 걸음을 기다리지 않고 바로 쉬는 곳에 둔다. 아니면 첫 그림에 문 앞에 겹쳐 보인다(11/11 상주 직원)
      for (final p in _people.values) {
        if (p.mode == ActorMode.wander && p.placeOnArrive && p.poi == null && p.napDesk == null) _wander(p, now);
      }
    }
    _first = false;
  }

  void _work(Seat seat, OfficeRole role, {int? desk, int? stand, required Offset target}) {
    final p = _person(seat.sessionKey);
    p.seat = seat;
    p.role = role;
    _release(p);
    if (p.mode != ActorMode.work || p.desk != desk || p.stand != stand) {
      p.mode = ActorMode.work;
      p.desk = desk;
      p.stand = stand;
      _goTo(p, target);
    }
  }

  _Person _person(String key) => _people.putIfAbsent(key, () {
        final p = _Person(key, scene.door, math.Random(_hash(key) ^ _seed));
        p.placeOnArrive = _first;
        p.mode = ActorMode.leave; // 처음 정해질 때 work · wander 로 바뀐다
        return p;
      });

  void _release(_Person p) {
    if (p.poi != null) _poiTaken.remove(p.poi);
    if (p.napDesk != null) _napTaken.remove(p.napDesk);
    p.poi = null;
    p.napDesk = null;
    p.arrivedAtPoi = false;
  }

  void _goTo(_Person p, Offset target, [double now = 0]) {
    if (p.placeOnArrive) {
      p.pos = target;
      p.path = [];
      p.placeOnArrive = false;
      if (p.mode == ActorMode.wander && (p.poi != null || p.napDesk != null)) {
        // 처음 명단에서 쉬는 곳에 바로 놓인 사람도 도착한 것으로 친다. 아니면 그 자리에 선 채 굳는다(최종 검토 1)
        p.arrivedAtPoi = true;
        p.until = now + p.stay;
      }
      return;
    }
    final cells = _map.findPath(cellOf(p.pos), cellOf(target));
    if (cells == null) {
      p.pos = target; // 방 밖처럼 길이 없으면 옮겨 둔다
      p.path = [];
      return;
    }
    p.path = [for (final c in cells.skip(1)) c.center];
    if (p.path.isEmpty) {
      p.path = [target];
    } else {
      p.path[p.path.length - 1] = target;
    }
  }

  /// 쉬는 곳 고르는 무게(office.js:579-584). 짝 놀이는 상대가 있으면 7, 없으면 1.2. 소파 · 빈백은 1.4.
  double weightOf(int poi, {required bool partnerThere}) {
    final q = scene.pois[poi];
    if (q.act == 'couch' || q.act == 'beanbag' || q.sleepy) return 1.4;
    if (q.pair != null) return partnerThere ? 7 : 1.2;
    return 1;
  }

  void _wander(_Person p, double now) {
    if (p.path.isNotEmpty) return;
    if (p.poi != null || p.napDesk != null) {
      if (!p.arrivedAtPoi || now < p.until) return;
    }
    _release(p);
    final options = <(int?, int?, double)>[]; // (쉬는 곳, 낮잠 책상, 무게)
    for (var i = 0; i < scene.pois.length; i++) {
      if (_poiTaken.containsKey(i)) continue;
      final q = scene.pois[i];
      final partner = q.pair != null &&
          [for (var k = 0; k < scene.pois.length; k++) k].any((k) => k != i && scene.pois[k].pair == q.pair && _poiTaken.containsKey(k));
      options.add((i, null, weightOf(i, partnerThere: partner)));
    }
    for (var d = 0; d < scene.desks.length; d++) {
      if (_workingDesks.contains(d) || _napTaken.containsKey(d)) continue;
      options.add((null, d, 0.25));
    }
    if (options.isEmpty) return;
    var r = p.rng.nextDouble() * options.fold<double>(0, (a, o) => a + o.$3);
    var choice = options.first;
    for (final o in options) {
      r -= o.$3;
      if (r <= 0) {
        choice = o;
        break;
      }
    }
    double rand(double a, double b) => a + p.rng.nextDouble() * (b - a);
    final Offset target;
    if (choice.$2 != null) {
      p.napDesk = choice.$2;
      _napTaken[choice.$2!] = p.key;
      p.stay = rand(25, 60);
      target = scene.desks[choice.$2!].seat;
    } else {
      p.poi = choice.$1;
      _poiTaken[choice.$1!] = p.key;
      final q = scene.pois[choice.$1!];
      p.stay = q.act == 'pingpong' ? rand(15, 30) : rand(8, 20);
      target = q.at;
    }
    p.until = double.infinity; // 도착하면 정한다
    p.arrivedAtPoi = false;
    _goTo(p, target, now);
  }

  /// 시계가 [dt] 초 갈 때마다 부른다.
  void step(double dt, double now) {
    final gone = <String>[];
    for (final p in _people.values) {
      if (p.path.isNotEmpty) {
        var left = speed * dt;
        while (left > 0 && p.path.isNotEmpty) {
          final to = p.path.first;
          final d = to - p.pos;
          final dist = d.distance;
          if (dist > 1e-9) p.walkFace = (d.dx + d.dy) >= 0 ? 'front' : 'back';
          if (dist <= left) {
            p.pos = to;
            p.path.removeAt(0);
            left -= dist;
          } else {
            p.pos += d / dist * left;
            left = 0;
          }
        }
        if (p.path.isEmpty) {
          if (p.mode == ActorMode.leave) {
            gone.add(p.key);
          } else if (p.mode == ActorMode.wander && (p.poi != null || p.napDesk != null)) {
            p.arrivedAtPoi = true;
            p.until = now + p.stay;
          }
        }
        continue;
      }
      if (p.mode == ActorMode.leave) {
        gone.add(p.key);
      } else if (p.mode == ActorMode.wander) {
        _wander(p, now);
      }
    }
    for (final k in gone) {
      final p = _people.remove(k);
      if (p != null) _release(p);
    }
    _moveCat(dt, now);
  }

  /// 시계가 멈춰 있을 때(움직임 줄이기 · 연출 일시정지) 부른다. 걷던 사람은 바로 도착하고, 쉬는 사람은 쉬는 곳에 놓이고,
  /// 빠진 사람은 바로 사라진다.
  void settle(double now) {
    for (var round = 0; round < 2; round++) {
      final gone = <String>[];
      for (final p in _people.values) {
        if (p.mode == ActorMode.wander && p.path.isEmpty && p.poi == null && p.napDesk == null) _wander(p, now);
        if (p.path.isNotEmpty) {
          p.pos = p.path.last;
          p.path = [];
          if (p.mode == ActorMode.wander && (p.poi != null || p.napDesk != null)) {
            p.arrivedAtPoi = true;
            p.until = now + p.stay;
          }
        }
        if (p.mode == ActorMode.leave) gone.add(p.key);
      }
      for (final k in gone) {
        final p = _people.remove(k);
        if (p != null) _release(p);
      }
    }
  }

  List<ActorView> get actors => [for (final p in _people.values) _view(p)];

  ActorView _view(_Person p) {
    var pose = ActorPose.stand;
    String? act;
    var face = p.walkFace;
    var sit = 0.0;
    if (p.path.isNotEmpty) {
      pose = ActorPose.walk;
    } else if (p.mode == ActorMode.work) {
      if (p.desk != null) {
        pose = ActorPose.sit;
        face = scene.desks[p.desk!].side == 'n' ? 'front' : 'back';
        sit = 0.34;
      } else {
        face = 'front';
      }
    } else if (p.mode == ActorMode.wander && p.arrivedAtPoi) {
      if (p.napDesk != null) {
        pose = ActorPose.sit;
        act = 'nap';
        sit = 0.34;
        face = scene.desks[p.napDesk!].side == 'n' ? 'front' : 'back';
      } else if (p.poi != null) {
        final q = scene.pois[p.poi!];
        act = q.act;
        sit = q.sit;
        pose = q.sit > 0 ? ActorPose.sit : ActorPose.stand;
        face = q.face == 'side' ? 'front' : q.face;
      }
    }
    return ActorView(
      key: p.key,
      at: p.pos,
      pose: pose,
      act: act,
      face: face,
      appearance: appearanceOf(p.key),
      status: p.mode == ActorMode.wander || p.mode == ActorMode.leave ? SeatStatus.idle : p.seat.status,
      phase: phaseOf(p.key),
      seat: p.seat,
      role: p.role,
      desk: p.mode == ActorMode.work ? p.desk : null,
      stand: p.mode == ActorMode.work ? p.stand : null,
      sit: sit,
    );
  }
}

int _hash(String s) {
  var h = 0x811c9dc5;
  for (final u in s.codeUnits) {
    h = ((h ^ u) * 0x01000193) & 0xffffffff;
  }
  return h;
}
