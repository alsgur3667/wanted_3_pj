import '../ui/office/office_plan.dart';
import 'office_model.dart';

class SeatAssignment {
  const SeatAssignment(this.byDesk, this.keyToDesk, this.overflow);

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
        overflow.add(s);
        continue;
      }
      taken.add(free);
      byDesk[free] = s;
      keyToDesk[s.sessionKey] = free;
    }
  }
  return SeatAssignment(byDesk, keyToDesk, overflow);
}
