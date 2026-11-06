import 'dart:async';

import 'package:flutter/foundation.dart';

import '../api/host_client.dart';

/// 자동화 작업 화면의 상태. 호스트의 기록을 주기적으로 읽기만 하고 실행을 고치지 않는다.
/// 호스트가 꺼져 있으면 앞의 값을 두고 끊김만 표시한다. 작업은 호스트와 따로 돌기 때문이다.
class AutomationController extends ChangeNotifier {
  AutomationController(
    this.client, {
    this.fast = const Duration(seconds: 2),
    this.slow = const Duration(seconds: 30),
    this.keepTools = 5000,
  });

  final HostClient client;
  final Duration fast, slow;
  final int keepTools;

  Map<String, dynamic>? summary;
  Map<String, dynamic>? run;
  Map<String, dynamic>? job;
  List<Map<String, dynamic>> tools = [];
  List<Map<String, dynamic>> problems = [];
  String view = 'a';

  /// 호스트에 자동화 API 가 있는가(서버 호스트에는 없다). 처음 읽기 전에는 숨긴다
  bool available = false;
  bool disconnected = false;

  bool _watching = false;
  String? _jobId;
  int _toolsNext = 0;
  int _jobToken = 0;
  bool _busy = false;
  bool _disposed = false;
  Timer? _timer;

  int get running => (summary?['running'] as num?)?.toInt() ?? 0;
  int get waiting => (summary?['waiting'] as num?)?.toInt() ?? 0;
  // 끊겼을 때도 짧게 읽는다. 호스트가 켜지면 메뉴가 바로 나오게 하려는 것이다
  Duration get nextDelay => running > 0 || disconnected ? fast : slow;

  /// 앱이 켜져 있는 동안 주기적으로 읽는다
  void start() {
    _timer?.cancel();
    _timer = null;
    unawaited(_tick());
  }

  Future<void> _tick() async {
    await refresh();
    if (_disposed) return;
    _timer = Timer(nextDelay, _tick);
  }

  /// 페이지를 열 때
  Future<void> open() async {
    _watching = true;
    await refresh();
    try {
      view = await client.automationView();
    } on Object {
      // 고른 보기를 못 읽어도 기본 보기로 그린다
    }
    _notify();
  }

  void close() {
    _watching = false;
    closeJob();
  }

  Future<void> refresh() async {
    if (_busy || _disposed) return;
    _busy = true;
    try {
      summary = await client.automationSummary();
      available = true;
      disconnected = false;
      if (_watching) {
        final latest = summary?['latest'] as String?;
        run = latest == null ? null : await client.automationRun(latest);
        final id = _jobId;
        if (id != null) await _loadJob(id, _jobToken);
      }
    } on HostException catch (e) {
      if (e.status == 404 || e.status == 401) {
        available = false;
      } else {
        disconnected = true;
      }
    } on Object {
      disconnected = true;
    } finally {
      _busy = false;
      _notify();
    }
  }

  Future<void> openJob(String id) async {
    final token = ++_jobToken;
    _jobId = id;
    job = null;
    tools = [];
    problems = [];
    _toolsNext = 0;
    _notify();
    try {
      await _loadJob(id, token);
    } on Object {
      disconnected = true;
    }
    _notify();
  }

  void closeJob() {
    _jobToken++;
    _jobId = null;
    job = null;
    tools = [];
    problems = [];
    _toolsNext = 0;
    _notify();
  }

  Future<void> _loadJob(String id, int token) async {
    final detail = await client.automationJob(id);
    if (token != _jobToken) return; // 그 사이 다른 이슈를 열었다
    final found = await client.automationProblems(id);
    if (token != _jobToken) return;
    job = detail;
    problems = found;
    while (true) {
      final after = _toolsNext;
      final page = await client.automationTools(id, after);
      // 다른 이슈를 열었거나, 같은 쪽을 다른 읽기가 먼저 받았다
      if (token != _jobToken || after != _toolsNext) return;
      _toolsNext = (page['next'] as num).toInt();
      final rows = (page['rows'] as List).cast<Map<String, dynamic>>();
      final merged = [...tools, ...rows];
      tools = merged.length > keepTools ? merged.sublist(merged.length - keepTools) : merged;
      if (page['more'] != true) return;
    }
  }

  Future<void> setView(String next) async {
    view = next;
    _notify();
    try {
      await client.automationSetView(next);
    } on Object {
      // 저장하지 못해도 지금 보기는 바뀐다
    }
  }

  Future<Map<String, dynamic>> callText(String jobId, int call, String kind) => client.automationCall(jobId, call, kind);

  Future<String> reportText(String runId) => client.automationReport(runId);

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    super.dispose();
  }
}
