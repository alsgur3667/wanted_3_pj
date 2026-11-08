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
      [this.standing = const {}]);

  /// 키는 `scene.standSpots` 안의 번호.
  final Map<int, StandingSeat> standing;

  /// 키는 `scene.desks` 안의 번호.
  final Map<int, Seat> byDesk;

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
  final keyToDesk = <String, int>{};
  final overflow = <Seat>[];
  final standing = <int, StandingSeat>{};
  var nextStand = 0;

  for (final role in OfficeRole.values) {
    final seats = snap.seats[role] ?? const <Seat>[];
    if (seats.isEmpty) continue;
    final deskIdx = [
      for (var i = 0; i < scene.desks.length; i++)
        if (scene.desks[i].role == role) i
    ];
    final taken = <int>{};
    final placed = <Seat>{};
    for (final s in seats) {
      final d = previous[s.sessionKey];
      if (d != null &&
          deskIdx.contains(d) &&
          !taken.contains(d) &&
          !keyToDesk.containsKey(s.sessionKey)) {
        taken.add(d);
        placed.add(s);
        byDesk[d] = s;
        keyToDesk[s.sessionKey] = d;
      }
    }
    for (final s in seats) {
      if (placed.contains(s)) continue;
      int? free;
      for (final d in deskIdx) {
        if (!taken.contains(d)) {
          free = d;
          break;
        }
      }
      if (free == null || keyToDesk.containsKey(s.sessionKey)) {
        if (!keyToDesk.containsKey(s.sessionKey) &&
            nextStand < scene.standSpots.length) {
          standing[nextStand++] = StandingSeat(s, role);
        } else {
          overflow.add(s);
        }
        continue;
      }
      taken.add(free);
      byDesk[free] = s;
      keyToDesk[s.sessionKey] = free;
    }
  }
  return SeatAssignment(byDesk, keyToDesk, overflow, standing);
}
