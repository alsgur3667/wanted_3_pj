import 'package:flutter/foundation.dart';

import '../api/host_client.dart';
import 'automation_controller.dart';
import '../ui/office/office_plan.dart';
import 'office_model.dart';
import 'seat_assignment.dart';

/// 배치 B 탭: all 전체 칩, seated 자리에 앉은 세션 칩만, linked 이슈가 붙은 세션 칩만.
enum OfficeChipFilter { all, seated, linked }

/// 사무실 화면의 상태. run 은 AutomationController 가 읽고, 여기서는 방향 목록과 배치 선택을 더한다.
class OfficeController extends ChangeNotifier {
  OfficeController(this.auto);

  final AutomationController auto;
  HostClient get client => auto.client;

  String layout = 'a';
  String? selectedJob;

  /// 선택한 세션의 키(작업이 없는 자리도 고를 수 있다).
  String? selectedKey;
  List<Map<String, dynamic>> directions = [];

  bool _busy = false;
  bool _disposed = false;
  bool _open = false;

  /// 장면은 한 번만 만든다(painter 의 shouldRepaint 비교용).
  final OfficeScene scene = OfficeScene.standard();
  SeatAssignment _seats = SeatAssignment.empty;
  SeatAssignment get seats => _seats;

  void _reassign() {
    _seats = assignSeats(snapshot, scene, previous: _seats.keyToDesk);
    if (selectedKey != null && selectedSeat == null) {
      selectedKey = null;
      selectedJob = null;
    }
  }

  Iterable<({Seat seat, OfficeRole role})> get _placed sync* {
    for (final e in _seats.byDesk.entries) {
      yield (seat: e.value, role: _seats.roleByDesk[e.key] ?? scene.desks[e.key].role);
    }
    for (final e in _seats.standing.values) {
      yield (seat: e.seat, role: e.role);
    }
  }

  /// 선택한 자리와 그 역할. 자리에 앉지도 서지도 않았으면 null.
  ({Seat seat, OfficeRole role})? get selectedSeat {
    final k = selectedKey;
    if (k == null) return null;
    for (final p in _placed) {
      if (p.seat.sessionKey == k) return p;
    }
    return null;
  }

  OfficeSnapshot get snapshot => OfficeSnapshot.from(auto.run, directions);

  OfficeCounts get counts => snapshot.counts;
  List<BlockedIssue> get blockedIssues => snapshot.blockedIssues;
  ({int done, int total}) get progress => snapshot.progress;
  Map<OfficeRole, String> get roleActivity => snapshot.roleActivity;

  /// 배치 B 탭에서 고른 칩 필터. 칩 줄이 생기면 이 값으로 거른다.
  OfficeChipFilter chipFilter = OfficeChipFilter.all;

  void setChipFilter(OfficeChipFilter f) {
    chipFilter = f;
    _notify();
  }

  /// 지금 방향의 제목. 살아 있고 대기 중이 아닌 첫 방향의 글. 없으면 null.
  String? get directionTitle {
    for (final d in directions) {
      if (d['alive'] != 'dead' && d['waiting'] == null) {
        final t = d['text'];
        if (t is String && t.trim().isNotEmpty) return t;
      }
    }
    return null;
  }

  Future<void> open() async {
    if (!_open) {
      _open = true;
      auto.addListener(_onAuto);
    }
    await auto.open();
    try {
      layout = await client.officeLayout();
    } on Object {
      layout = 'a';
    }
    await _loadDirections();
    _reassign();
    _notify();
  }

  void close() {
    if (_open) {
      _open = false;
      auto.removeListener(_onAuto);
      auto.close();
    }
    selectedJob = null;
    selectedKey = null;
    _seats = SeatAssignment.empty;
  }

  void _onAuto() {
    if (_busy) {
      _reassign();
      _notify();
      return;
    }
    _loadDirections().whenComplete(() {
      _reassign();
      _notify();
    });
  }

  Future<void> _loadDirections() async {
    if (_busy) return;
    _busy = true;
    try {
      directions = await client.directions();
    } on Object {
      // 옛 호스트에는 방향 API 가 없다. 앞 값을 둔다
    } finally {
      _busy = false;
    }
  }

  Future<void> setLayout(String next) async {
    final prev = layout;
    layout = next;
    _notify();
    try {
      await client.setOfficeLayout(next);
    } on Object {
      layout = prev;
      _notify();
    }
  }

  void select(String? jobId) {
    selectedJob = jobId;
    selectedKey = null;
    if (jobId != null) {
      for (final p in _placed) {
        if (p.seat.job == jobId) {
          selectedKey = p.seat.sessionKey;
          break;
        }
      }
    }
    _notify();
  }

  /// 작업이 없는 자리(총괄)도 세션 키로 고른다.
  void selectKey(String? key) {
    selectedKey = key;
    selectedJob = null;
    if (key != null) selectedJob = selectedSeat?.seat.job;
    _notify();
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    if (_open) {
      _open = false;
      auto.removeListener(_onAuto);
    }
    _disposed = true;
    super.dispose();
  }
}
