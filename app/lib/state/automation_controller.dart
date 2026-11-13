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

  /// 홈 네 칸(내가 할 일 · 지금 도는 것 · 대기열 · 최근 끝난 것). 화면을 볼 때만 읽는다(11/11)
  Map<String, dynamic>? home;
  Map<String, dynamic>? run;
  Map<String, dynamic>? job;
  List<Map<String, dynamic>> tools = [];
  List<Map<String, dynamic>> problems = [];
  String view = 'a';

  /// 사무실 카드에서 눌러 둔 «열어 달라는» 기록. 작업 화면이 열릴 때 가져간다.
  ({int number, String job, String title})? pendingOpen;

  void requestOpen({required int number, required String job, required String title}) {
    pendingOpen = (number: number, job: job, title: title);
  }

  /// 호스트에 자동화 API 가 있는가(서버 호스트에는 없다). 처음 읽기 전에는 숨긴다
  bool available = false;
  bool disconnected = false;

  /// summary 를 마지막으로 읽은 시각. 한 번도 못 읽었으면 null.
  DateTime? lastSeen;

  int _watching = 0; // 보고 있는 화면 수
  String? _jobId;
  int _toolsNext = 0;
  int _jobToken = 0;
  Future<void>? _reading; // 지금 도는 읽기
  bool _again = false; // 읽는 중에 다시 읽어 달라는 요청이 왔다
  bool _disposed = false;
  Timer? _timer;

  int get running => (summary?['running'] as num?)?.toInt() ?? 0;
  int get waiting => (summary?['waiting'] as num?)?.toInt() ?? 0;
  int get todoCount => ((home?['todo'] as List?) ?? const []).length;
  // 끊겼을 때도 짧게 읽는다. 호스트가 켜지면 메뉴가 바로 나오게 하려는 것이다
  Duration get nextDelay => running > 0 || disconnected || directionActive ? fast : slow;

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

  @visibleForTesting
  int get watching => _watching;

  /// 페이지를 열 때
  Future<void> open() async {
    _watching++;
    await refresh();
    try {
      view = await client.automationView();
    } on Object {
      // 고른 보기를 못 읽어도 기본 보기로 그린다
    }
    _notify();
  }

  void close() {
    if (_watching > 0) _watching--;
    if (_watching == 0) closeJob();
  }

  /// 호스트 기록을 다시 읽는다. 이미 읽는 중이면 버리지 않고, 그 읽기가 끝난 뒤 한 번 더 읽는다.
  /// 11/11 사용자 확인: 2초마다 도는 읽기와 겹쳐 «맡기기» 뒤의 다시 읽기가 버려져, 대기열이 바로 보이지 않았다
  Future<void> refresh() {
    if (_disposed) return Future.value();
    final now = _reading;
    if (now != null) {
      _again = true;
      return now;
    }
    return _reading = _readUntilFresh().whenComplete(() => _reading = null);
  }

  Future<void> _readUntilFresh() async {
    do {
      _again = false;
      await _readOnce();
    } while (_again && !_disposed);
  }

  Future<void> _readOnce() async {
    try {
      summary = await client.automationSummary();
      available = true;
      disconnected = false;
      lastSeen = DateTime.now();
      if (_watching > 0) {
        try {
          home = await client.automationHome();
        } on HostException catch (e) {
          if (e.status != 404) rethrow; // 홈 경로가 없는 옛 호스트다. 나머지 화면은 그대로 그린다
          home = null;
        }
        final latest = summary?['latest'] as String?;
        run = latest == null ? null : await client.automationRun(latest);
        final id = _jobId;
        if (id != null) await _loadJob(id, _jobToken);
        await _loadDirection();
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

  // ---------- 방향(11/08) ----------

  /// 가장 최근 방향. 없으면 null. 방향 API 가 없는 호스트면 그대로 null 이다
  Map<String, dynamic>? direction;
  Map<String, dynamic>? options;

  bool get directionActive {
    final s = direction?['status'] as String?;
    return s != null && s != 'done';
  }

  /// 홈의 «방향 결정 → 열기» 로 고른 방향. 없으면 가장 최근 방향을 보인다(11/11: 대기열로 방향이 여럿 기다릴 수 있다)
  String? _focusDirection;

  Future<void> showDirection(String id) async {
    _focusDirection = id;
    await _loadDirection();
    _notify();
  }

  Future<void> _loadDirection() async {
    try {
      final focus = _focusDirection;
      if (focus != null) {
        direction = await client.direction(focus);
        return;
      }
      final rows = await client.directions(limit: 1);
      direction = rows.isEmpty ? null : await client.direction(rows.first['id'] as String);
    } on Object {
      // 옛 호스트에는 방향 API 가 없다. 실행 기록 화면은 그대로 그린다
    }
  }

  Future<Map<String, dynamic>> loadOptions() async => options = await client.automationOptions();

  /// 저장소 목록을 다시 읽고 화면에 알린다. 다른 창(목록 관리)이 바로 바뀌게 한다(11/12: 받은 저장소가 한참 뒤에야 보였다)
  Future<void> refreshOptions() async {
    await loadOptions();
    _notify();
  }

  Future<Map<String, dynamic>> addRepo(String path) async {
    final row = await client.addAutomationRepo(path);
    await loadOptions();
    _notify();
    return row;
  }

  /// 저장소를 목록에서 뺀다. 기록만 지운다(11/12)
  Future<void> forgetRepo(String path) async {
    await client.forgetAutomationRepo(path);
    await loadOptions();
    _notify();
  }

  /// 폴더를 휴지통으로 보내고 목록에서 뺀다(11/12). 남은 변경이 있으면 호스트가 거절한다
  Future<void> trashRepo(String path) async {
    await client.trashRepo(path);
    await loadOptions();
    _notify();
  }

  Future<void> _act(Future<Map<String, dynamic>> Function() call) async {
    direction = await call();
    _notify();
    await refresh(); // 방향을 시작 · 결정하면 홈의 대기열 · 할 일이 바뀐다
  }

  Future<void> startDirection(Map<String, dynamic> body) => _act(() => client.startDirection(body));

  // 이슈 맡기기 · 대기열(11/11)
  Future<List<Map<String, dynamic>>> issuesOf(String repo) => client.automationIssues(repo);
  Future<Map<String, dynamic>> issuePreview(String repo, int number) => client.automationIssue(repo, number);

  Future<Map<String, dynamic>> createIssue(String repo, String title, String body) => client.createIssue(repo, title, body);

  /// 고른 이슈를 묶음 하나로 맡긴다. 저장소가 바쁘면 호스트가 대기열에 넣는다. 끝나면 홈을 다시 읽는다
  Future<Map<String, dynamic>> assign(String repo, List<int> issues, Map<String, String> models, int parallel) async {
    final got = await client.assignIssues(repo, issues, models, parallel);
    await refresh();
    return got;
  }

  Future<void> removeQueued(String slug, String entry) async {
    await client.removeQueued(slug, entry);
    await refresh();
  }

  /// 할 일을 GitHub 실제 상태와 다시 맞춘다(11/13). 호스트가 기억한 GitHub 상태를 버리고 다시 읽는다
  Future<void> checkGithub() async {
    home = await client.automationHome(refresh: true);
    _notify();
  }

  /// 앱을 끄면서 멈춘 작업(11/13): 이어서 하기 · 처음부터 다시 · 대기열에서 빼기
  Future<void> releaseHeld(String slug, {required bool fresh}) async {
    await client.releaseHeld(slug, fresh: fresh);
    await refresh();
  }

  Future<void> discardHeld(String slug) async {
    await client.discardHeld(slug);
    await refresh();
  }
  Future<void> approveChunk(int chunk, List<Map<String, dynamic>> issues) => _act(() => client.approveChunk(_dir, chunk, issues));
  Future<void> replan(String note) => _act(() => client.replanDirection(_dir, note));
  Future<void> chooseSwitch(String choice, String note) => _act(() => client.chooseSwitch(_dir, choice, note));
  Future<void> setPrUnit(String unit) => _act(() => client.setPrUnit(_dir, unit));
  Future<void> stopDirection(String when) => _act(() => client.stopDirection(_dir, when));
  Future<void> resumeDirection() => _act(() => client.resumeDirection(_dir));

  String get _dir => direction!['id'] as String;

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

  // ---------- 끝난 뒤 · 기록 탭 · 오판(11/08) ----------

  /// 최근 실행에서 사람이 볼 것이 남았나(포기 · 막힘 · 건너뜀, 또는 main 으로 보내지 않은 PR)
  bool get needsReview => summary?['review'] == true || waiting > 0;
  Map<String, dynamic> get counts => (summary?['counts'] as Map?)?.cast<String, dynamic>() ?? const {};

  /// 최근 실행이 끝났고 방향도 더 돌지 않는다. 지금 탭이 «끝난 뒤» 화면이 된다
  bool get latestFinished {
    final r = run;
    if (r == null || r['alive'] == true || directionActive) return false;
    return r['status'] == 'done' || r['status'] == 'stopped';
  }

  Map<String, dynamic>? history;
  String? historyRepo;
  int? historyDays = 30;
  bool historyFailed = false;

  /// 기록 탭의 «문제 원인 순위 · 역할과 모델» 두 상자를 펼쳐 둘지. 앱을 켜 둔 동안 탭을 오가도 남는다
  bool historyPanelsOpen = true;

  void toggleHistoryPanels() {
    historyPanelsOpen = !historyPanelsOpen;
    _notify();
  }

  Future<void> loadHistory() async {
    try {
      history = await client.automationHistory(repo: historyRepo, days: historyDays);
      historyFailed = false;
    } on Object {
      historyFailed = true;
    }
    _notify();
  }

  Future<void> filterHistory({required String? repo, required int? days}) {
    historyRepo = repo;
    historyDays = days;
    _notify();
    return loadHistory();
  }

  Future<Map<String, dynamic>> review(String runId) => client.automationReview(runId);

  Future<Map<String, dynamic>> prState(String runId) => client.automationPr(runId);

  Future<Map<String, dynamic>> merge(String runId, String method, String commit, {bool ownerOk = false}) async {
    final done = await client.mergeRun(runId, method, commit, ownerOk: ownerOk);
    unawaited(refresh());
    return done;
  }

  Future<Map<String, dynamic>> retry(String jobId, String note, int attempts) async {
    final done = await client.retryJob(jobId, note, attempts);
    unawaited(refresh());
    return done;
  }

  Future<void> markMisjudged(String jobId, int n, String note) async {
    await client.markMisjudged(jobId, n, note);
    if (_jobId == jobId) {
      problems = await client.automationProblems(jobId);
      _notify();
    }
  }

  Future<Map<String, dynamic>> shots(String jobId, int attempt) => client.automationShots(jobId, attempt);

  Future<List<int>> shot(String jobId, int attempt, String name) => client.automationShot(jobId, attempt, name);

  Future<Map<String, dynamic>> judge(String jobId) => client.automationJudge(jobId);

  /// 판단하면 홈의 «포기한 작업 판단» 이 빠진다. 바로 다시 읽는다(11/11 사용자 확인 1)
  Future<Map<String, dynamic>> judgeDecide(String jobId, String decision) async {
    final got = await client.automationJudgeDecide(jobId, decision);
    await refresh();
    return got;
  }

  Future<List<int>> jobImage(String jobId, String kind, String name) => client.automationJobImage(jobId, kind, name);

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
