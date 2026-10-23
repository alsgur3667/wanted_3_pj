import 'dart:async';

import 'package:flutter/foundation.dart';

import '../api/host_client.dart';
import 'timeline.dart';

/// 화면 전체 상태. 화면은 이 객체만 보고 그린다.
///
/// 데모 계정을 고르면(비밀번호 없음) 내가 속한 프로젝트가 보인다. 프로젝트 하나에 매니저와 대화하는
/// 채널 여러 개와 팀원끼리 대화하는 팀 채팅 하나가 있다. 세 계정이 호스트 하나를 같이 쓰므로,
/// 열린 대화를 주기적으로 다시 불러 다른 사람이 쓴 글을 반영한다.
class ChatController extends ChangeNotifier {
  ChatController(this.client, {this.pollEvery = const Duration(seconds: 3)});

  final HostClient client;

  /// 열린 대화를 다시 불러오는 간격. null이면 하지 않는다(시험용).
  final Duration? pollEvery;
  Timer? _poll;

  bool connected = false;
  bool checking = false;
  bool busy = false;
  List<Map<String, dynamic>> presets = [];
  Map<String, String> agentNames = {};
  String currentPresetId = 'non_dev';
  Timeline timeline = Timeline();
  String? _lastText;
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
  String? get placeName {
    if (inTeamChat) return '팀 채팅';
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
    connected = await client.health();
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
    final body = await client.agents(currentPresetId);
    agentNames = {for (final a in (body['agents'] as List).cast<Map<String, dynamic>>()) a['id'] as String: a['name'] as String};
    notifyListeners();
  }

  // --- 계정 ---

  /// 데모 계정으로 들어간다. 모드는 그 사람의 직군으로 정한다.
  Future<void> chooseAccount(String id) async {
    me = accounts.firstWhere((a) => a['id'] == id);
    client.account = id;
    currentPresetId = me!['role'] as String;
    projectId = null;
    conversationId = null;
    timeline = Timeline();
    await _loadProjects();
    _startPolling();
    notifyListeners();
  }

  void signOut() {
    _poll?.cancel();
    me = null;
    client.account = null;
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
  }

  @override
  void dispose() {
    _poll?.cancel();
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
    final body = await client.conversation(conversationId);
    projectId = inProject ?? _projectOf(conversationId) ?? projectId;
    this.conversationId = conversationId;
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
    if (id == null || busy || timeline.waitingApproval || !connected) return;
    try {
      final messages = ((await client.conversation(id))['messages'] as List).cast<Map<String, dynamic>>();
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

  void setPreset(String id) {
    currentPresetId = id;
    notifyListeners();
  }

  Future<void> send(String text) async {
    final trimmed = text.trim();
    if (trimmed.isEmpty || !canSend) return;
    _lastText = trimmed;
    busy = true;
    timeline.addUser(trimmed, author: meId);
    notifyListeners();
    final id = conversationId!;
    try {
      await for (final event in client.send(id, trimmed, currentPresetId)) {
        timeline.apply(event);
        notifyListeners();
      }
    } on Exception catch (e) {
      timeline.items.add(ErrorItem('호스트와 통신하지 못했다: $e', true));
      connected = await client.health();
    } finally {
      busy = false;
      notifyListeners();
    }
    await _syncSeen(id);
  }

  /// 보낸 뒤 저장된 메시지 수를 맞춘다. 다음 확인에서 내 글을 «새 글»로 착각하지 않게.
  Future<void> _syncSeen(String id) async {
    try {
      final messages = ((await client.conversation(id))['messages'] as List).cast<Map<String, dynamic>>();
      if (id != conversationId || busy) return;
      // 보내는 사이에 다른 사람이 쓴 글이 있으면 다시 그린다
      final mine = timeline.items.whereType<UserMessage>().length;
      final stored = messages.where((m) => m['role'] == 'user').length;
      if (stored != mine) {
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
    if (text != null) await send(text);
  }

  Future<void> approve(String approvalId, bool approve) async {
    timeline.markDecided(approvalId, approve);
    notifyListeners();
    try {
      await client.approve(approvalId, approve);
    } on Exception catch (e) {
      timeline.items.add(ErrorItem('결정을 전달하지 못했다: $e', false));
      notifyListeners();
    }
  }
}
