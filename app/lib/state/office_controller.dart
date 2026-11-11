import 'package:flutter/foundation.dart';

import '../api/host_client.dart';
import 'automation_controller.dart';
import '../ui/office/office_plan.dart';
import 'office_model.dart';
import 'seat_assignment.dart';

/// 배치 B 탭: all 전체 칩, seated 자리에 앉은 세션 칩만, linked 이슈가 붙은 세션 칩만.
enum OfficeChipFilter { all, seated, linked }

/// 호스트 연결 상태: 확인 중 · 연결됨 · 끊김.
enum OfficeHostState { checking, connected, disconnected }

/// 작업 이력 칸의 기록 선택: current 지금 실행, directions 최근 방향.
enum OfficeHistorySource { current, directions }

/// 실행 카드 하나. issueCount 는 실행을 열기 전에는 null.
class HistoryRun {
  const HistoryRun({required this.id, required this.title, this.at, this.issueCount});
  final String id;
  final String title;
  final String? at;
  final int? issueCount;
}

/// 사무실 화면의 상태. run 은 AutomationController 가 읽고, 여기서는 방향 목록과 배치 선택을 더한다.
class OfficeController extends ChangeNotifier {
  OfficeController(this.auto);

  final AutomationController auto;
  HostClient get client => auto.client;

  String layout = 'a';

  /// 사무실 연출을 재생하나(일시정지면 거짓). 호스트에 기억한다(11/11)
  bool motion = true;
  String? selectedJob;

  /// 선택한 세션의 키(작업이 없는 자리도 고를 수 있다).
  String? selectedKey;
  List<Map<String, dynamic>> directions = [];

  OfficeHistorySource historySource = OfficeHistorySource.current;
  String? historyRunId;
  Map<String, dynamic>? historyRun;
  Map<String, dynamic>? historyIssue;
  Map<String, dynamic>? historyJob;
  int _histToken = 0;

  List<HistoryRun> get historyRuns {
    if (historySource == OfficeHistorySource.current) {
      final r = auto.run;
      if (r == null) return const [];
      return [
        HistoryRun(
          id: (r['id'] ?? '').toString(),
          title: directionTitle ?? '지금 실행',
          at: r['started_at']?.toString(),
          issueCount: (r['issues'] as List?)?.length,
        ),
      ];
    }
    final chunks = ((auto.direction?['chunks'] as List?) ?? const []).whereType<Map>();
    final text = (auto.direction?['text'] ?? '').toString();
    return [
      for (final c in chunks)
        if (c['run_id'] != null)
          HistoryRun(
            id: c['run_id'].toString(),
            title: '덩어리 ${c['n'] ?? ''} · $text'.trim(),
            at: c['created_at']?.toString(),
            issueCount: historyRunId == c['run_id'].toString()
                ? (historyRun?['issues'] as List?)?.length
                : null,
          ),
    ];
  }

  List<Map<String, dynamic>> get historyIssues => [
    for (final e in (historyRun?['issues'] as List? ?? const []))
      if (e is Map) Map<String, dynamic>.from(e),
  ];

  void setHistorySource(OfficeHistorySource s) {
    if (s == historySource) return;
    historySource = s;
    _clearHistory();
    _notify();
  }

  void _clearHistory() {
    _histToken++;
    historyRunId = null;
    historyRun = null;
    historyIssue = null;
    historyJob = null;
  }

  Future<void> selectRun(String id) async {
    final token = ++_histToken;
    historyRunId = id;
    historyIssue = null;
    historyJob = null;
    historyRun = auto.run != null && auto.run!['id']?.toString() == id ? auto.run : null;
    _notify();
    if (historyRun != null) return;
    try {
      final r = await client.automationRun(id);
      if (token != _histToken) return;
      historyRun = r;
    } on Object {
      // 읽지 못하면 빈 칸으로 둔다
    }
    _notify();
  }

  Future<void> selectHistoryIssue(Map<String, dynamic> issue) async {
    final token = ++_histToken;
    historyIssue = issue;
    historyJob = null;
    _notify();
    final job = issue['job'];
    if (job == null) return;
    try {
      final d = await client.automationJob(job.toString());
      if (token != _histToken) return;
      historyJob = d;
    } on Object {
      // 요약만 보인다
    }
    _notify();
  }

  Future<void> refreshAll() async {
    await auto.refresh();
    await _loadDirections();
    final id = historyRunId;
    if (id != null) {
      try {
        final r = await client.automationRun(id);
        if (id == historyRunId) historyRun = r;
      } on Object {
        // 앞 값을 둔다
      }
    }
    _reassign();
    _notify();
  }

  /// 지금 실행의 보고 글. 실행이 없으면 null.
  Future<String?> reportText() async {
    final id = auto.run?['id'];
    if (id == null) return null;
    return auto.reportText(id.toString());
  }

  bool _busy = false;
  bool _disposed = false;
  bool _open = false;

  /// 장면은 한 번만 만든다(painter 의 shouldRepaint 비교용).
  final OfficeScene scene = OfficeScene.standard();
  SeatAssignment _seats = SeatAssignment.empty;
  SeatAssignment get seats => _seats;

  /// 호스트 연결 판단의 유일한 자리. 끊김을 먼저 본다(첫 읽기가 실패하면 lastSeen 은 null).
  OfficeHostState get hostConnected {
    if (auto.disconnected) return OfficeHostState.disconnected;
    if (auto.lastSeen == null) return OfficeHostState.checking;
    return OfficeHostState.connected;
  }

  DateTime? get hostLastSeen => auto.lastSeen;

  /// 칩 줄에 보일 세션과 역할: 현재 탭 기준.
  List<({Seat seat, OfficeRole role})> get chipEntries {
    final all = _placed.toList();
    final seatedCount = _seats.byDesk.length;
    if (chipFilter == OfficeChipFilter.seated) return all.take(seatedCount).toList();
    if (chipFilter == OfficeChipFilter.linked) {
      return all.where((e) => e.seat.job != null).toList();
    }
    return all;
  }

  List<Seat> get chipSeats => chipEntries.map((e) => e.seat).toList();

  /// 마지막으로 자리를 배정한 명단(쉬는 사람 포함). 사무실 연출 상태가 읽는다(11/11).
  OfficeSnapshot lastSnapshot = OfficeSnapshot({for (final r in OfficeRole.values) r: <Seat>[]}, const OfficeCounts());

  void _reassign() {
    lastSnapshot = snapshot;
    _seats = assignSeats(lastSnapshot, scene, previous: _seats.keyToDesk);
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
    for (final i in lastSnapshot.idle) {
      if (i.seat.sessionKey == k) return (seat: i.seat, role: i.role); // 쉬는 사람도 고를 수 있다(11/11)
    }
    return null;
  }

  /// 앞 명단의 직원 배정을 이어받는다(직원이 맡던 이슈를 바꾸지 않게, 최종 검토 I2).
  OfficeSnapshot get snapshot => OfficeSnapshot.from(auto.run, directions, previousStaff: lastSnapshot.staffJobs);

  OfficeCounts get counts => snapshot.counts;
  List<BlockedIssue> get blockedIssues => snapshot.blockedIssues;
  ({int done, int total}) get progress => snapshot.progress;
  Map<OfficeRole, String> get roleActivity => snapshot.roleActivity;
  Map<OfficeRole, int?> get roleLead => snapshot.roleLead;

  /// 배치 B 탭에서 고른 칩 필터. 칩 줄이 생기면 이 값으로 거른다.
  OfficeChipFilter chipFilter = OfficeChipFilter.all;

  void setChipFilter(OfficeChipFilter f) {
    chipFilter = f;
    _notify();
  }

  /// 지금 방향의 제목. 글이 빈 방향은 건너뛴다. 없으면 null.
  String? get directionTitle => currentDirectionTitle(directions);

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
    try {
      motion = await client.officeMotion() != 'off';
    } on Object {
      motion = true;
    }
    await _loadDirections();
    _reassign();
    loaded = true;
    _notify();
  }

  /// 화면을 연 뒤 명단을 한 번 다 읽었는가. 그 전에는 사무실 연출이 «첫 명단» 을 쓰지 않는다(최종 검토 2: 첫 화면은 걷지 않고 제자리)
  bool loaded = false;

  void close() {
    if (_open) {
      _open = false;
      auto.removeListener(_onAuto);
      auto.close();
    }
    selectedJob = null;
    selectedKey = null;
    _clearHistory();
    _seats = SeatAssignment.empty;
    loaded = false;
    lastSnapshot = OfficeSnapshot({for (final r in OfficeRole.values) r: <Seat>[]}, const OfficeCounts());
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

  Future<void> setMotion(bool next) async {
    final prev = motion;
    motion = next;
    _notify();
    try {
      await client.setOfficeMotion(next ? 'on' : 'off');
    } on Object {
      motion = prev;
      _notify();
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
      for (final p in [..._placed, for (final i in lastSnapshot.idle) (seat: i.seat, role: i.role)]) {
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
