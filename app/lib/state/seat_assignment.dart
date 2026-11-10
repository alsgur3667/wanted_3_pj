import '../ui/office/office_plan.dart';
import 'office_model.dart';

/// 서 있는 자리에 놓인 세션과 그 세션의 역할.
class StandingSeat {
  const StandingSeat(this.seat, this.role);
  final Seat seat;
  final OfficeRole role;
}

class SeatAssignment {
  const SeatAssignment(this.byDesk, this.keyToDesk, this.overflow,
      [this.standing = const {}, this.roleByDesk = const {}]);

  /// 키는 `scene.standSpots` 안의 번호.
  final Map<int, StandingSeat> standing;

  /// 키는 `scene.desks` 안의 번호.
  final Map<int, Seat> byDesk;

  /// 책상 번호 → 그 책상에 앉은 세션 자신의 역할(빌린 책상이면 책상 역할과 다르다).
  final Map<int, OfficeRole> roleByDesk;

  /// 다음 호출에 이전 배정으로 넘긴다.
  final Map<String, int> keyToDesk;
  final List<Seat> overflow;

  static const SeatAssignment empty = SeatAssignment({}, {}, []);
}

SeatAssignment assignSeats(
  OfficeSnapshot snap,
  OfficeScene scene, {
  Map<String, int> previous = const {},
}) {
  final byDesk = <int, Seat>{};
  final roleByDesk = <int, OfficeRole>{};
  final keyToDesk = <String, int>{};
  final overflow = <Seat>[];
  final standing = <int, StandingSeat>{};

  void sit(int d, Seat s, OfficeRole role) {
    byDesk[d] = s;
    roleByDesk[d] = role;
    keyToDesk[s.sessionKey] = d;
  }

  // (a) 이전 자리 유지(빌린 책상 포함).
  for (final role in OfficeRole.values) {
    for (final s in snap.seats[role] ?? const <Seat>[]) {
      final d = previous[s.sessionKey];
      if (d != null &&
          d >= 0 &&
          d < scene.desks.length &&
          !byDesk.containsKey(d) &&
          !keyToDesk.containsKey(s.sessionKey)) {
        sit(d, s, role);
      }
    }
  }
  // (b) 같은 역할의 빈 책상.
  for (final role in OfficeRole.values) {
    for (final s in snap.seats[role] ?? const <Seat>[]) {
      if (keyToDesk.containsKey(s.sessionKey)) continue;
      for (var d = 0; d < scene.desks.length; d++) {
        if (scene.desks[d].role == role && !byDesk.containsKey(d)) {
          sit(d, s, role);
          break;
        }
      }
    }
  }
  // (c) 남은 빈 책상: 같은 역할 책상이 있는 묶음 먼저.
  for (final role in OfficeRole.values) {
    for (final s in snap.seats[role] ?? const <Seat>[]) {
      if (keyToDesk.containsKey(s.sessionKey)) continue;
      final pods = {
        for (var d = 0; d < scene.desks.length; d++)
          if (scene.desks[d].role == role) scene.desks[d].pod
      };
      int? pick;
      for (var d = 0; d < scene.desks.length && pick == null; d++) {
        if (!byDesk.containsKey(d) && pods.contains(scene.desks[d].pod)) pick = d;
      }
      for (var d = 0; d < scene.desks.length && pick == null; d++) {
        if (!byDesk.containsKey(d)) pick = d;
      }
      if (pick != null) sit(pick, s, role);
    }
  }
  // (d) 책상이 다 찼을 때만 선다.
  var nextStand = 0;
  for (final role in OfficeRole.values) {
    for (final s in snap.seats[role] ?? const <Seat>[]) {
      if (keyToDesk.containsKey(s.sessionKey)) continue;
      if (nextStand < scene.standSpots.length) {
        standing[nextStand++] = StandingSeat(s, role);
      } else {
        overflow.add(s);
      }
    }
  }
  return SeatAssignment(byDesk, keyToDesk, overflow, standing, roleByDesk);
}
