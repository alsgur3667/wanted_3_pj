import '../host/host_supervisor.dart';
import 'dart:async';
import 'dart:io' show File;

import 'package:flutter/material.dart' show ThemeMode, ValueNotifier;
import 'package:flutter/foundation.dart';

import '../api/events.dart' show HostEvent;
import '../api/host_client.dart';
import 'automation_controller.dart';
import 'demo_script.dart';
import 'office_controller.dart';
import 'timeline.dart';

/// 가운데에 무엇을 보이는지: 홈 · 대화 · 에이전트 목록 · 모델 관리
enum Screen { home, chat, files, agents, models, automation, office }

/// 화면 전체 상태. 화면은 이 객체만 보고 그린다.
///
/// 데모 계정으로 로그인하면 내가 속한 프로젝트가 보인다. 프로젝트 하나에 매니저와 대화하는
/// 채널 여러 개와 팀원끼리 대화하는 팀 채팅 하나가 있다. 세 계정이 호스트 하나를 같이 쓰므로,
/// 열린 대화를 주기적으로 다시 불러 다른 사람이 쓴 글을 반영한다.
class ChatController extends ChangeNotifier {
  ChatController(this.client, {HostClient? local, this.pollEvery = const Duration(seconds: 1), this.supervisor})
      : local = local ?? client,
        team = client;

  /// 앱이 켜는 내 PC 호스트 관리자. 없으면(시험 · 팀 호스트만) 켜지 않는다
  final HostSupervisor? supervisor;

  /// 연결 안 됨 띠의 문구. 없으면 기본 문구
  String? get hostMessage {
    final s = supervisor;
    if (s == null) return null;
    if (s.state == HostState.starting || s.state == HostState.checking) return '호스트를 켜는 중이에요…';
    return s.message;
  }

  String? get hostLogTail {
    final tail = supervisor?.logTail;
    return tail == null || tail.isEmpty ? null : tail;
  }

  /// 팀 호스트: 로그인 · 프로젝트 · 채널 · 팀 채팅 · 매니저 · 모델 상태. 서버 호스트에 붙이면 여러 PC 가 같은 팀 채팅을 본다.
  /// «로컬로 사용하기» 동안에는 내 PC 호스트([local])를 가리킨다
  HostClient client;

  /// 앱이 처음 받은 팀 호스트. 로컬로 쓰다 로그아웃하면 [client] 를 이것으로 되돌린다
  final HostClient team;

  /// 팀 서버 주소를 따로 받았는가. 아니면 팀 기능도 처음부터 내 PC 호스트가 맡는다
  bool get hasTeamServer => !identical(local, team);

  /// «로컬로 사용하기»(11/09): 팀 서버 없이 내 PC 호스트만으로, 로그인 없이 로컬 계정으로 쓰는 중
  bool localMode = false;

  /// 팀 서버에 닿는가. 팀 서버 주소가 없으면 null
  bool? teamOnline;

  /// 내 PC 호스트에 닿는가
  bool localOnline = false;

  /// 내 PC 호스트: 파일 정리 · 내 대화 · Windows 고르기 창 · 직원 설정. 주소를 따로 주지 않으면 client 와 같다
  final HostClient local;

  /// 자동화 작업 기록 읽기. 기록은 이 PC 의 것이라 내 PC 호스트에서 읽는다
  late final AutomationController automation = AutomationController(local);
  late final OfficeController office = OfficeController(automation);

  /// 팀 호스트와 내 PC 호스트가 다른가(계획 13b). 같으면 지금처럼 한 곳만 쓴다
  bool get split => !identical(local, client);

  /// 정리 요약을 팀 서버에 올리는지(내 PC 호스트의 설정)
  bool localSummaryOn = true;

  /// 처리 기록 보기(호스트 설정, 시연용): 답마다 맡은 직원 · 단계 · 모델 호출 · 토큰을 한 줄로
  bool turnLogOn = false;

  /// 열린 대화를 다시 불러오는 간격. null이면 하지 않는다(시험용).
  /// 서버 호스트로 여러 PC 가 같은 팀 채팅을 볼 때 3초는 늦게 느껴져 1초로 줄였다. 서버가 새 글을 밀어 주는 구독은 이슈로 남김
  final Duration? pollEvery;
  Timer? _poll;

  /// 다크 · 라이트 모드. 처음에는 시스템 설정을 따른다
  final theme = ValueNotifier(ThemeMode.system);

  Screen view = Screen.home;

  /// 홈 · 모델 관리: 모델 상태와 서버 GPU(연결 전이면 available=false)
  Map<String, dynamic>? status;
  bool checkingStatus = false;

  /// 모델 관리 드롭다운: {choice, options, used}. options 가 비면(바꿀 수 없는 호스트) 드롭다운을 숨긴다
  Map<String, dynamic>? modelChoice;
  Map<String, dynamic>? cliModel;
  bool get canPickCliModel => cliModel?['available'] == true;
  bool switchingModel = false;
  bool get canSwitchModel => ((modelChoice?['options'] as List?) ?? const []).isNotEmpty;
  Timer? _statusPoll;

  /// 홈의 최근 대화와 왼쪽 «내 대화»(프로젝트 밖 대화)
  List<Map<String, dynamic>> recent = [];
  List<Map<String, dynamic>> personal = [];

  /// 에이전트(직원) 목록: 이름 · 설명 · 빠진 설정
  List<Map<String, dynamic>> agents = [];

  /// 입력칸 안내를 잠깐 바꾼다(예: 홈의 «파일 정리» 카드)
  String? composerHint;

  /// 보내기 전에 붙여 둔 이미지 경로(같은 PC). 보낼 때 호스트가 복사하고 OCR로 글자를 읽는다
  List<String> pendingImages = [];
  String? pendingAudio; // 회의 녹음 경로(내 PC), 한 번에 하나

  /// 시연 대본이 입력칸에 채울 대사. 입력칸은 [draftVersion] 이 바뀔 때마다 이 글로 바꾼다(같은 대사여도 다시 채움)
  String? draft;
  int draftVersion = 0;
  static const maxImages = 4;

  bool connected = false;
  bool checking = false;
  bool busy = false;
  List<Map<String, dynamic>> presets = [];
  Map<String, String> agentNames = {};
  String currentPresetId = 'non_dev';
  Timeline timeline = Timeline();
  String? _lastText;
  String? _lastAudio; // 다시 보내기 때 녹음도 다시 올린다
  int _seen = 0; // 지금 타임라인이 반영한 저장 메시지 수

  // 계정 · 프로젝트
  List<Map<String, dynamic>> accounts = [];
  Map<String, dynamic>? me;
  List<Map<String, dynamic>> projects = [];
  List<Map<String, dynamic>> trackers = [];
  String? projectId;
  String? conversationId;

  String? get meId => me?['id'] as String?;

  Map<String, dynamic>? get project => projects.where((p) => p['id'] == projectId).firstOrNull;

  List<Map<String, dynamic>> get members => ((project?['members'] as List?) ?? const []).cast<Map<String, dynamic>>();

  bool get inTeamChat => conversationId != null && project?['team_chat_id'] == conversationId;

  /// 위쪽 제목: «# 개발» 또는 «팀 채팅»
  bool get inPersonal => personal.any((c) => c['id'] == conversationId);

  /// 이 대화를 맡은 호스트: 내 대화는 내 PC, 프로젝트 채널 · 팀 채팅은 팀 호스트
  HostClient _hostFor(String id) => personal.any((c) => c['id'] == id) ? local : client;

  /// 첨부 미리보기 주소(지금 연 대화를 맡은 호스트)
  String uploadUrl(String id) => (conversationId == null ? client : _hostFor(conversationId!)).uploadUrl(id);

  String? get placeName {
    if (inTeamChat) return '팀 채팅';
    for (final c in personal) {
      if (c['id'] == conversationId) return (c['title'] as String?)?.isNotEmpty == true ? c['title'] as String : '새 대화';
    }
    for (final p in projects) {
      for (final c in (p['channels'] as List).cast<Map<String, dynamic>>()) {
        if (c['id'] == conversationId) return '# ${c['name']}';
      }
    }
    return null;
  }

  bool get canSend => connected && me != null && !busy && conversationId != null && !timeline.waitingApproval;

  String agentName(String id) => agentNames[id] ?? id;

  String accountName(String id) => accounts.where((a) => a['id'] == id).map((a) => a['name'] as String).firstOrNull ?? id;

  Future<void> checkHost() async {
    checking = true;
    notifyListeners();
    final s = supervisor;
    if (s != null) {
      s.removeListener(notifyListeners);
      s.addListener(notifyListeners);   // 켜는 중 문구가 바로 보이게
      await s.ensureRunning();
    }
    // 팀 서버와 내 PC 호스트를 따로 잰다. 팀 서버가 꺼져도 로그인 화면이 «로컬로 사용하기»를 보일 수 있게
    final teamOk = hasTeamServer && !localMode ? await team.health() : null;
    localOnline = await local.health();
    if (hasTeamServer && !localMode) teamOnline = teamOk;
    if (!hasTeamServer) teamOnline = null;
    connected = localOnline && (teamOk ?? true);
    if (connected) {
      try {
        await Future.wait([_loadPresets(), refreshAgents(), _loadAccounts(), _loadTrackers()]);
        if (me != null) await _loadProjects();
      } on Exception {
        connected = false;
      }
    }
    checking = false;
    notifyListeners();
  }

  Future<void> _loadPresets() async {
    presets = (await client.presets()).cast<Map<String, dynamic>>();
  }

  Future<void> _loadAccounts() async {
    accounts = (await client.accounts()).cast<Map<String, dynamic>>();
  }

  Future<void> _loadTrackers() async {
    trackers = (await client.trackers()).cast<Map<String, dynamic>>();
  }

  Future<void> refreshAgents() async {
    final body = await local.agents(currentPresetId);
    agents = (body['agents'] as List).cast<Map<String, dynamic>>();
    agentNames = {for (final a in agents) a['id'] as String: a['name'] as String};
    notifyListeners();
  }

  // --- 계정 ---

  /// 아이디 · 비밀번호로 로그인한다. 실패하면 사용자에게 보일 메시지를 돌려준다.
  Future<String?> login(String id, String password) async {
    if (id.isEmpty || password.isEmpty) return '아이디와 비밀번호를 넣어 주세요';
    try {
      final account = await client.login(id, password);
      client.token = account['token'] as String?; // 서버 호스트가 요구한다(로컬 호스트는 무시)
      await chooseAccount(account['id'] as String);
      return null;
    } on HostException catch (e) {
      return e.message;
    }
  }

  /// «로컬로 사용하기»(11/09): 팀 서버를 쓰지 않고 내 PC 호스트의 로컬 계정으로 로그인 없이 들어간다.
  /// 실패하면 사용자에게 보일 메시지를 돌려주고 팀 서버 쪽으로 되돌린다.
  Future<String?> useLocal() async {
    try {
      final account = await local.localAccount();
      localMode = true;
      client = local;
      connected = true;
      await Future.wait([_loadPresets(), refreshAgents(), _loadAccounts(), _loadTrackers()]);
      await chooseAccount(account['id'] as String);
      return null;
    } on Exception catch (e) {
      localMode = false;
      client = team;
      notifyListeners();
      return e is HostException ? e.message : '이 PC 호스트에 연결하지 못했어요';
    }
  }

  /// 로그인한 계정으로 들어간다. 모드는 그 사람의 직군으로 정한다.
  Future<void> chooseAccount(String id) async {
    me = accounts.firstWhere((a) => a['id'] == id);
    client.account = id;
    local.account = id; // 내 PC 호스트는 토큰을 요구하지 않는다(같은 사람으로 부를 뿐)
    currentPresetId = me!['role'] as String;
    draft = null; // 다른 사람의 입력칸에 앞 사람의 시연 대사가 남지 않게(시연 장면은 계정을 고른 뒤에 채운다)
    projectId = null;
    conversationId = null;
    timeline = Timeline();
    await _loadProjects();
    view = Screen.home;
    await Future.wait([_loadPersonal(), _loadRecent()]);
    _startPolling();
    notifyListeners();
    unawaited(refreshStatus()); // 모델 서버가 꺼져 있으면 몇 초 걸린다. 기다리지 않는다
    unawaited(sendLocalSummary());
    unawaited(loadTurnLog());
  }

  Future<void> loadTurnLog() async {
    try {
      turnLogOn = await client.turnLog();
    } catch (_) {
      return; // 예전 호스트 · 시험용 가짜 호스트는 이 설정이 없다. 끈 채로 둔다
    }
    notifyListeners();
  }

  /// 설정 화면의 «처리 기록 보기». 팀 호스트(프로젝트 채널)와 내 PC 호스트(내 대화)에 함께 건다
  Future<void> setTurnLog(bool on) async {
    await client.setTurnLog(on);
    if (split) await local.setTurnLog(on);
    turnLogOn = on;
    notifyListeners();
  }

  /// 내 PC 호스트의 정리 요약(숫자만)을 팀 서버에 올린다. 주소가 하나면 할 일이 없다. 실패해도 조용히 넘어간다
  Future<void> sendLocalSummary() async {
    if (!split || me == null) return;
    try {
      final r = await local.localSummary();
      localSummaryOn = r['enabled'] as bool? ?? false;
      final summary = r['summary'];
      if (summary is Map<String, dynamic>) await client.reportSummary(summary);
    } on Exception {
      // 다음 로그인 때 다시 올린다
    }
  }

  /// 설정 화면의 «정리 요약 보내기» 켜고 끄기
  Future<void> setLocalSummary(bool on) async {
    await local.setLocalSummary(on);
    localSummaryOn = on;
    notifyListeners();
  }

  // --- 홈 · 에이전트 · 모델 관리 ---

  Future<void> _loadPersonal() async {
    personal = (await local.conversations()).cast<Map<String, dynamic>>();
  }

  Future<void> _loadRecent() async {
    recent = (await client.recent()).cast<Map<String, dynamic>>();
  }

  Future<void> showHome() async {
    view = Screen.home;
    composerHint = null;
    notifyListeners();
    try {
      await _loadRecent();
    } on Exception {
      // 다음에 다시 불러온다
    }
    notifyListeners();
  }

  /// 이미 연 화면의 메뉴를 다시 누른 횟수. 화면이 이 값을 키로 써서 상세 · 보고서에서 맨 위 화면으로 돌아간다(11/09)
  int reopened = 0;

  void show(Screen next) {
    if (next == view) reopened++;
    view = next;
    notifyListeners();
  }

  Future<void> refreshStatus() async {
    checkingStatus = true;
    notifyListeners();
    try {
      status = await client.status();
    } on Exception catch (e) {
      status = {
        'model': {'ok': false, 'message': '호스트에서 상태를 읽지 못했다: $e'},
        'gpu': {'available': false, 'message': ''},
      };
    }
    try {
      modelChoice = await client.modelChoice();
    } on Exception {
      modelChoice = null; // 예전 호스트(이 API 가 없음)면 드롭다운을 숨긴다
    }
    try {
      cliModel = await client.cliModel();
    } on Exception {
      cliModel = null;
    }
    checkingStatus = false;
    notifyListeners();
  }

  /// CLI 모델을 고른다. 다음 호출부터 쓴다
  Future<void> setCliModel(String alias) async {
    switchingModel = true;
    notifyListeners();
    try {
      cliModel = await client.setCliModel(alias);
    } on Exception catch (e) {
      status = {
        ...?status,
        'model': {...?(status?['model'] as Map?)?.cast<String, dynamic>(), 'ok': false, 'message': 'CLI 모델을 바꾸지 못했어요: $e'},
      };
    }
    switchingModel = false;
    await refreshStatus();
  }

  /// 드롭다운에서 모델을 고른다. 호스트에 저장한 뒤 상태를 다시 읽는다(예전 이름이 남지 않게)
  Future<void> setModelChoice(String choice) async {
    switchingModel = true;
    notifyListeners();
    try {
      modelChoice = await client.setModelChoice(choice);
    } on Exception catch (e) {
      status = {
        ...?status,
        'model': {...?(status?['model'] as Map?)?.cast<String, dynamic>(), 'ok': false, 'message': '모델을 바꾸지 못했다: $e'},
      };
    }
    switchingModel = false;
    await refreshStatus();
  }

  /// 프로젝트 밖의 «내 대화»를 새로 열어 바로 쓴다. hint는 입력칸 안내(예: 파일 정리 예시).
  Future<void> newPersonal({String? hint}) async {
    final made = await local.createConversation(currentPresetId);
    personal = [made, ...personal];
    await open(made['id'] as String);
    composerHint = hint;
    notifyListeners();
  }

  /// 내 대화를 보관함에 넣는다. 열려 있던 대화면 홈으로 간다
  Future<void> archivePersonal(String id) async {
    await local.archiveConversation(id, true);
    personal = personal.where((c) => c['id'] != id).toList();
    if (conversationId == id) {
      conversationId = null;
      timeline = Timeline();
      _seen = 0;
      await showHome();
    }
    notifyListeners();
  }

  /// 보관함의 대화(최신순)
  Future<List<Map<String, dynamic>>> archivedPersonal() async =>
      (await local.conversations(archived: true)).cast<Map<String, dynamic>>();

  /// 보관함에서 내 대화로 되돌린다
  Future<void> restorePersonal(String id) async {
    await local.archiveConversation(id, false);
    await _loadPersonal();
    notifyListeners();
  }

  /// 보관함의 대화를 완전히 지운다(되돌릴 수 없다)
  Future<void> deleteArchived(String id) async {
    await local.deleteConversation(id);
    notifyListeners();
  }

  /// 프로젝트의 이름으로 채널을 찾아 연다(홈 카드: 진행 보고 → #개발, 할 일 → #요청)
  Future<bool> openChannelNamed(String name) async {
    final p = project ?? projects.firstOrNull;
    final channel = ((p?['channels'] as List?) ?? const []).cast<Map<String, dynamic>>().where((c) => c['name'] == name).firstOrNull;
    if (p == null || channel == null) return false;
    await open(channel['id'] as String, inProject: p['id'] as String);
    return true;
  }

  /// 시연 대본 한 줄을 적용한다: 계정을 바꾸고 → 채널(또는 팀 채팅)을 열고 → 첨부를 붙이고 → 입력칸에 대사를 채운다.
  /// 보내기 · 승인은 하지 않는다(발표자가 누른다). 붙이지 못한 것이 있으면 알릴 글을 돌려준다
  Future<String?> applyDemoStep(DemoStep step, {required String root}) async {
    final warnings = <String>[];
    if (me?['id'] != step.account) await chooseAccount(step.account);
    if (step.channel == '팀 채팅') {
      final teamChat = (project ?? projects.firstOrNull)?['team_chat_id'] as String?;
      if (teamChat == null) {
        warnings.add('팀 채팅이 없다');
      } else {
        await open(teamChat, inProject: (project ?? projects.first)['id'] as String);
      }
    } else if (!await openChannelNamed(step.channel)) {
      warnings.add('채널이 없다: ${step.channel}');
    }
    String? resolve(String path) {
      final file = File(path).isAbsolute ? File(path) : File('$root/$path');
      if (file.existsSync()) return file.absolute.path;
      warnings.add('파일이 없다: $path');
      return null;
    }

    pendingImages = step.images.map(resolve).whereType<String>().take(maxImages).toList();
    pendingAudio = step.audio == null ? null : resolve(step.audio!);
    draft = step.text;
    draftVersion++;
    notifyListeners();
    return warnings.isEmpty ? null : warnings.join(' · ');
  }

  /// 시연 앱 «대화 비우기»: 지금 프로젝트의 채널 전부와 팀 채팅의 메시지를 지우고, 내 대화(보관함 포함)는 통째로 지운다 → 지운 메시지 수.
  /// 시연 저장소(GitHub)의 이슈 · 연결 설정은 그대로다
  /// 시연 기록 정리(GitHub 이슈 · Notion 기록). 토큰이 있는 내 PC 호스트에 묻는다
  Future<Map<String, dynamic>> demoResetPlan() => local.demoResetPlan();

  Future<Map<String, dynamic>> runDemoReset(Map<String, dynamic> plan) {
    final issues = ((plan['github'] as Map?)?['issues'] as List?) ?? const [];
    final pages = ((plan['notion'] as Map?)?['pages'] as List?) ?? const [];
    return local.demoReset([for (final i in issues) (i as Map)['number'] as int],
        [for (final p in pages) (p as Map)['id'] as String]);
  }

  Future<int> clearProjectChats() async {
    var removed = 0;
    final mine = [...personal, ...await archivedPersonal()];
    for (final c in mine) {
      final id = c['id'] as String;
      removed += await local.clearMessages(id);
      if (c['archived'] != true && c['archived'] != 1) await local.archiveConversation(id, true);
      await local.deleteConversation(id);
    }
    personal = [];
    if (conversationId != null && mine.any((c) => c['id'] == conversationId)) {
      conversationId = null;
      timeline = Timeline();
      _seen = 0;
      view = Screen.home;
    }
    final p = project ?? projects.firstOrNull;
    final ids = [
      if (p != null) ...[
        for (final c in (p['channels'] as List).cast<Map<String, dynamic>>()) c['id'] as String,
        if (p['team_chat_id'] != null) p['team_chat_id'] as String,
      ],
    ];
    for (final id in ids) {
      removed += await client.clearMessages(id);
    }
    if (conversationId != null && ids.contains(conversationId)) {
      timeline = Timeline();
      _seen = 0;
    }
    notifyListeners();
    return removed;
  }

  void signOut() {
    _poll?.cancel();
    _statusPoll?.cancel();
    me = null;
    client.account = null;
    client.token = null;
    local.account = null;
    if (localMode) {
      // 로컬로 쓰던 것을 끝내고 팀 서버 쪽으로 돌아간다. 계정 목록 · 연결 상태도 팀 서버 기준으로 다시 읽는다
      localMode = false;
      client = team;
      unawaited(checkHost());
    }
    projects = [];
    projectId = null;
    conversationId = null;
    timeline = Timeline();
    notifyListeners();
  }

  void _startPolling() {
    _poll?.cancel();
    final every = pollEvery;
    if (every != null) _poll = Timer.periodic(every, (_) => refreshOpen());
    // 모델 상태도 30초마다 다시 읽는다. 호스트를 끄거나 모델을 바꿔도 예전 값이 남아 있었다(11/02)
    _statusPoll?.cancel();
    if (every != null) _statusPoll = Timer.periodic(const Duration(seconds: 30), (_) => refreshStatus());
    if (every != null) automation.start();
  }

  @override
  void dispose() {
    office.dispose();
    automation.dispose();
    theme.dispose();
    _poll?.cancel();
    _statusPoll?.cancel();
    super.dispose();
  }

  // --- 프로젝트 · 채널 ---

  Future<void> _loadProjects() async {
    projects = (await client.projects()).cast<Map<String, dynamic>>();
    if (project == null) {
      final first = projects.firstOrNull;
      projectId = first?['id'] as String?;
      final channel = ((first?['channels'] as List?) ?? const []).firstOrNull as Map?;
      if (channel != null) {
        await open(channel['id'] as String);
        return;
      }
      conversationId = null;
      timeline = Timeline();
    }
  }

  /// 채널이나 팀 채팅을 연다.
  Future<void> open(String conversationId, {String? inProject}) async {
    if (busy) return;
    final body = await _hostFor(conversationId).conversation(conversationId);
    final inPersonal = personal.any((c) => c['id'] == conversationId);
    projectId = inPersonal ? projectId : inProject ?? _projectOf(conversationId) ?? projectId;
    this.conversationId = conversationId;
    view = Screen.chat;
    composerHint = null;
    _show((body['messages'] as List).cast<Map<String, dynamic>>());
    notifyListeners();
  }

  String? _projectOf(String conversationId) => projects
      .where((p) =>
          p['team_chat_id'] == conversationId ||
          (p['channels'] as List).any((c) => (c as Map)['id'] == conversationId))
      .map((p) => p['id'] as String)
      .firstOrNull;

  void _show(List<Map<String, dynamic>> messages) {
    timeline = Timeline.fromHistory(messages);
    _seen = messages.length;
  }

  /// 열린 대화를 다시 불러, 다른 사람이 쓴 글이 있으면 반영한다. 보내는 중 · 승인 대기 중에는 쉰다.
  Future<void> refreshOpen() async {
    final id = conversationId;
    if (id == null || view != Screen.chat || busy || timeline.waitingApproval || !connected) return;
    try {
      final messages = ((await _hostFor(id).conversation(id))['messages'] as List).cast<Map<String, dynamic>>();
      if (id != conversationId || busy || messages.length == _seen) return;
      _show(messages);
      notifyListeners();
    } on Exception {
      // 잠깐 끊긴 것은 다음 확인에서 다시 본다
    }
  }

  /// 채널을 만들고 연다. 실패하면 사용자에게 보일 메시지를 돌려준다.
  Future<String?> createChannel(String name) async {
    final pid = projectId;
    if (pid == null) return '프로젝트를 먼저 고른다';
    try {
      final made = await client.createChannel(pid, name);
      await _loadProjects();
      await open(made['id'] as String, inProject: pid);
      return null;
    } on HostException catch (e) {
      return e.message;
    }
  }

  /// 프로젝트를 만들거나(id 없음) 고친다. 실패하면 메시지를 돌려준다.
  Future<String?> saveProject(Map<String, dynamic> body, {String? id}) async {
    try {
      final saved = await client.saveProject(body, id: id);
      await _loadProjects();
      if (id == null) {
        projectId = saved['id'] as String;
        await open(((saved['channels'] as List).first as Map)['id'] as String, inProject: projectId);
      }
      notifyListeners();
      return null;
    } on HostException catch (e) {
      return e.message;
    }
  }

  /// 이 프로젝트에서 내가 고른 작업 도구(구성원 정보의 tracker · target)
  Map<String, dynamic> myConnection(Map<String, dynamic> project) =>
      ((project['members'] as List).cast<Map<String, dynamic>>()).where((m) => m['id'] == meId).firstOrNull ??
      const {'tracker': 'none', 'target': ''};

  /// 내 작업 도구를 고른다. 실패하면 메시지를 돌려준다.
  Future<String?> saveConnection(String projectId, String tracker, String target) async {
    try {
      await client.saveConnection(projectId, tracker, target);
      await _loadProjects();
      notifyListeners();
      return null;
    } on HostException catch (e) {
      return e.message;
    }
  }

  /// 도구별 토큰 입력칸과 저장 여부(내 PC 호스트). null 이면 아직 못 읽었다
  Map<String, dynamic>? credentials;

  Future<void> loadCredentials() async {
    try {
      credentials = await local.credentials();
    } on HostException {
      credentials = null;
    }
    notifyListeners();
  }

  /// 토큰을 저장한다(빈 값은 지운다). 실패하면 메시지를 돌려준다. 저장 뒤 도구 준비 여부도 다시 읽는다
  Future<String?> saveCredentials(String kind, Map<String, String> values) async {
    try {
      credentials = await local.saveCredentials(kind, values);
      await _loadTrackers();
      notifyListeners();
      return null;
    } on HostException catch (e) {
      return e.message;
    }
  }

  /// 내 작업 도구로 실제 한 번 읽어 본다. (성공 여부, 사용자에게 보일 문장)
  Future<(bool, String)> checkConnection(String projectId) async {
    try {
      final r = await client.checkConnection(projectId);
      return (r['ok'] == true, r['message'] as String? ?? '');
    } on HostException catch (e) {
      return (false, e.message);
    }
  }

  /// 연결 대상 후보(Notion 데이터베이스). (후보 목록, 못 찾은 이유 — 찾았으면 빈 문장)
  Future<(List<Map<String, dynamic>>, String)> trackerTargets(String kind) async {
    try {
      final r = await client.trackerTargets(kind);
      return ((r['items'] as List).cast<Map<String, dynamic>>(), r['message'] as String? ?? '');
    } on HostException catch (e) {
      return (const <Map<String, dynamic>>[], e.message);
    }
  }

  /// 고르기 창으로 이미지를 붙인다(최대 4장). 실패하면 메시지를 돌려준다.
  Future<String?> attachImages() async {
    try {
      final picked = await local.pick('images'); // 고르기 창은 내 PC 에 뜬다
      pendingImages = [...pendingImages, ...picked].take(maxImages).toList();
      notifyListeners();
      return null;
    } on Exception catch (e) {
      return '이미지를 고르지 못했다: $e';
    }
  }

  /// 고르기 창으로 회의 녹음 하나를 붙인다. 다시 고르면 앞의 것을 바꾼다.
  Future<String?> attachAudio() async {
    try {
      final picked = await local.pick('audio');
      if (picked.isNotEmpty) pendingAudio = picked.first;
      notifyListeners();
      return null;
    } on Exception catch (e) {
      return '녹음을 고르지 못했다: $e';
    }
  }

  /// 입력칸 위에 보이는 첨부(이미지들 + 녹음)
  List<String> get pendingAttachments => [...pendingImages, ?pendingAudio];

  void removePending(String path) {
    pendingImages = pendingImages.where((p) => p != path).toList();
    if (pendingAudio == path) pendingAudio = null;
    notifyListeners();
  }

  void setPreset(String id) {
    currentPresetId = id;
    notifyListeners();
  }

  StreamSubscription<HostEvent>? _sending;
  void Function()? _finishSending;

  /// 받고 있는 답을 멈춘다(11/02: 서버 모델이 같은 말을 122초 되풀이해도 멈출 방법이 없었다).
  /// 연결을 끊으면 호스트가 모델 호출을 닫고, 게이트웨이 · vLLM 도 생성을 멈춘다
  Future<void> stopSending() async {
    final sub = _sending;
    if (sub == null) return;
    _sending = null;
    _stoppedByUser = true;
    await sub.cancel();
    _finishSending?.call(); // send 가 끝나며 화면을 다시 그린 뒤 «답을 멈췄어요»를 남긴다
  }

  bool _stoppedByUser = false;

  /// withAttachments 가 false 이면 올려 둔 첨부를 싣지도 비우지도 않는다(파일 정리 카드의 고칠 부분)
  Future<void> send(String text, {bool withAttachments = true}) async {
    draft = null; // 보낸 시연 대사는 화면을 오가도 다시 채우지 않는다
    final images = withAttachments ? pendingImages : const <String>[];
    final audio = withAttachments ? pendingAudio : null;
    final trimmed = text.trim().isNotEmpty
        ? text.trim()
        : audio != null
        ? '(녹음 첨부)'
        : images.isNotEmpty
        ? '(이미지 첨부)'
        : '';
    if (trimmed.isEmpty || !canSend) return;
    _lastText = trimmed;
    _lastAudio = audio;
    busy = true;
    if (withAttachments) {
      pendingImages = [];
      pendingAudio = null;
    }
    timeline.addUser(trimmed, author: meId, images: [
      for (final p in images) {'name': p.split(RegExp(r'[\\/]')).last, 'reading': true},
      if (audio != null) {'name': audio.split(RegExp(r'[\\/]')).last, 'kind': 'audio'},
    ]);
    notifyListeners();
    final id = conversationId!;
    final host = _hostFor(id);
    var refused = false; // 호스트가 거절함(저장되지 않음)
    try {
      // 팀 호스트가 따로 있으면 경로를 보낼 수 없다: 내 PC 가 읽고(OCR) 앱이 내용을 올린 뒤 id 로 보낸다
      final upload = split && identical(host, client) && images.isNotEmpty;
      final ids = upload ? await _uploadToTeam(images) : const <String>[];
      // 녹음은 경로로 보내지 않는다: 내 PC 가 복사한 뒤, 팀 호스트가 따로 있으면 내용을 올린다
      final audioIds = audio == null
          ? const <String>[]
          : split && identical(host, client)
          ? await _uploadToTeam([audio])
          : [(await local.prepareImage(audio))['id'] as String];
      // 구독으로 받는다: 멈추기(stopSending)가 구독을 끊으면 연결이 닫혀 호스트 → 게이트웨이 → 모델 생성도 멈춘다
      final done = Completer<void>();
      _finishSending = () {
        if (!done.isCompleted) done.complete();
      };
      _sending = host
          .send(id, trimmed, currentPresetId, images: upload ? const [] : images, imageIds: ids, audioIds: audioIds)
          .listen((event) {
        timeline.apply(event);
        notifyListeners();
      }, onError: (Object e, StackTrace st) {
        if (!done.isCompleted) done.completeError(e, st);
      }, onDone: () {
        if (!done.isCompleted) done.complete();
      }, cancelOnError: true);
      await done.future;
    } on Exception catch (e) {
      // 호스트가 요청을 거절한 것(4xx)은 같은 것을 다시 보내도 같다: 안내만 보이고 다시 보내기는 띄우지 않는다
      refused = e is HostException && e.status != null && e.status! < 500;
      timeline.items.add(refused ? ErrorItem(e.message, false) : ErrorItem('호스트와 통신하지 못했다: $e', true));
      connected = await host.health();
    } finally {
      _sending = null;
      _finishSending = null;
      busy = false;
      notifyListeners();
    }
    if (!refused) await _syncSeen(id); // 거절된 말은 저장되지 않아 다시 그리면 안내까지 사라진다
    if (_stoppedByUser) {
      _stoppedByUser = false;
      timeline.items.add(ErrorItem('답을 멈췄어요', false));
      notifyListeners();
    }
    if (personal.any((c) => c['id'] == id)) {
      try {
        await _loadPersonal(); // 첫 말이 대화 제목이 된다
        notifyListeners();
      } on Exception {
        // 다음에 다시 불러온다
      }
    }
  }

  Future<List<String>> _uploadToTeam(List<String> paths) async {
    final ids = <String>[];
    for (final path in paths) {
      final ready = await local.prepareImage(path);
      try {
        final bytes = await local.download(ready['id'] as String);
        final up = await client.uploadImage(ready['name'] as String, bytes, ready['text'] as String? ?? '', ready['error'] as String?);
        ids.add(up['id'] as String);
      } finally {
        if (ready['kind'] == 'audio' || RegExp(r'\.(m4a|mp3|wav|webm|ogg)$', caseSensitive: false).hasMatch(path)) {
          try {
            await local.deleteUpload(ready['id'] as String); // 녹음 복사본을 내 PC 에 쌓아 두지 않는다
          } on Exception {
            // 내 PC 호스트가 1시간 뒤 청소한다
          }
        }
      }
    }
    return ids;
  }

  /// 보낸 뒤 저장된 메시지 수를 맞춘다. 다음 확인에서 내 글을 «새 글»로 착각하지 않게.
  Future<void> _syncSeen(String id) async {
    try {
      final messages = ((await _hostFor(id).conversation(id))['messages'] as List).cast<Map<String, dynamic>>();
      if (id != conversationId || busy) return;
      // 보내는 사이에 다른 사람이 쓴 글이 있으면 다시 그린다
      final mine = timeline.items.whereType<UserMessage>().length;
      final stored = messages.where((m) => m['role'] == 'user').length;
      // 첨부가 있으면 미리보기 주소 · 읽은 글자를 받으려고 다시 그린다
      final hasImages = messages.any((m) => m['images'] != null) &&
          timeline.items.whereType<UserMessage>().any((u) => u.images.any((i) => i['id'] == null));
      if (stored != mine || hasImages) {
        _show(messages);
        notifyListeners();
      } else {
        _seen = messages.length;
      }
    } on Exception {
      // 다음 확인에서 맞춘다
    }
  }

  Future<void> retryLast() async {
    final text = _lastText;
    if (text == null) return;
    if (_lastAudio != null) pendingAudio = _lastAudio;
    await send(text);
  }

  /// 승인 결정을 보낸다. note 는 거절에 실어 보내는 고칠 말이다. 전달하지 못하면 오류를 보이고 false
  Future<bool> approve(String approvalId, bool approve, {String? note}) async {
    timeline.markDecided(approvalId, approve);
    notifyListeners();
    try {
      await (conversationId == null ? client : _hostFor(conversationId!)).approve(approvalId, approve, note: note);
      return true;
    } on Exception catch (e) {
      timeline.items.add(ErrorItem('결정을 전달하지 못했다: $e', false));
      notifyListeners();
      return false;
    }
  }

  /// 파일 정리 카드의 질문에 답한다(question 은 질문 id, option 은 보기 순서 0부터). 실패하면 앞 구조를 그대로 둔다
  Future<void> answerLayout(ApprovalCard card, int question, int option) async {
    final planId = card.layout?['plan_id'];
    if (planId == null || card.answering) return;
    card.answering = true;
    card.layoutError = null;
    notifyListeners();
    try {
      final out = await (conversationId == null ? client : _hostFor(conversationId!))
          .runTool('fileflow', 'answer_layout', {'plan_id': planId, 'question': question, 'option': option});
      final view = out['view'];
      if (view is Map) {
        card.layout = view.cast<String, dynamic>();
      } else {
        card.layoutError = '답을 반영하지 못했어요: 새 구조를 받지 못했어요';
      }
    } on Exception catch (e) {
      card.layoutError = '답을 반영하지 못했어요: $e';
    } finally {
      card.answering = false;
      notifyListeners();
    }
  }

  /// 파일 정리 카드에서 고칠 부분을 적었다: 그 말을 이번 카드의 거절에 실어 보낸다.
  /// 매니저는 같은 차례 · 같은 단계에서 그 말을 받아 다시 제안한다. 채팅 메시지는 따로 보내지 않는다
  Future<void> reviseLayout(ApprovalCard card, String text) async {
    // 거절이 닿으면 곧바로 매니저의 답이 이어진다. 그 앞에 보이도록 먼저 넣는다
    final shown = UserMessage('고칠 부분: $text', author: meId);
    timeline.items.add(shown);
    if (await approve(card.approvalId, false, note: text)) return;
    // 전달하지 못했다: 적은 말을 버리지 않고 입력칸에 되돌린다
    timeline.items.remove(shown);
    draft = text;
    draftVersion++;
    notifyListeners();
  }
}
