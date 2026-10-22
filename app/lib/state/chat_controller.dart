import 'package:flutter/foundation.dart';

import '../api/host_client.dart';
import 'timeline.dart';

/// 화면 전체 상태. 화면은 이 객체만 보고 그린다.
///
/// 팀 하나에 전담 매니저가 붙는다. 사이드바의 채널 하나가 매니저와의 대화 하나다.
class ChatController extends ChangeNotifier {
  ChatController(this.client);

  final HostClient client;

  bool connected = false;
  bool checking = false;
  bool busy = false;
  List<Map<String, dynamic>> channels = [];
  List<Map<String, dynamic>> presets = [];
  Map<String, String> agentNames = {};
  String currentPresetId = 'non_dev';
  String? channelId;
  Timeline timeline = Timeline();
  String? _lastText;
  bool _presetChosen = false; // 사용자가 모드를 직접 바꿨으면 내 직군으로 덮어쓰지 않는다

  // 팀(.agency/team.yaml)
  String? teamName;
  String? teamError;
  String? teamWarning;
  List<Map<String, dynamic>> members = [];
  String? meId;
  String teamRepo = '';

  bool get canSend => connected && !busy && channelId != null && !timeline.waitingApproval;

  String agentName(String id) => agentNames[id] ?? id;

  String? get channelName => channels.where((c) => c['id'] == channelId).map((c) => c['name'] as String).firstOrNull;

  Future<void> checkHost() async {
    checking = true;
    notifyListeners();
    connected = await client.health();
    if (connected) {
      try {
        await Future.wait([_loadPresets(), refreshTeam(), refreshAgents()]);
        await _loadChannels();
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

  Future<void> refreshTeam() async {
    _applyTeam(await client.team());
    notifyListeners();
  }

  Future<void> saveTeamConfig({String? repo, String? me}) async {
    _applyTeam(await client.saveTeamConfig(repo: repo, me: me));
    notifyListeners();
  }

  void _applyTeam(Map<String, dynamic> status) {
    teamRepo = (status['repo'] as String?) ?? '';
    if (status['ok'] != true) {
      teamName = null;
      members = [];
      meId = null;
      teamError = status['error'] as String?;
      teamWarning = null;
      return;
    }
    final team = status['team'] as Map<String, dynamic>;
    teamName = team['name'] as String;
    members = (team['members'] as List).cast<Map<String, dynamic>>();
    teamError = null;
    teamWarning = status['warning'] as String?;
    final me = status['me'] as Map<String, dynamic>?;
    meId = me?['id'] as String?;
    if (me != null && !_presetChosen) currentPresetId = me['role'] as String;
  }

  Future<void> _loadChannels() async {
    channels = (await client.channels()).cast<Map<String, dynamic>>();
    final keep = channels.any((c) => c['id'] == channelId);
    if (!keep && channels.isNotEmpty) await openChannel(channels.first['id'] as String);
  }

  Future<void> refreshAgents() async {
    final body = await client.agents(currentPresetId);
    agentNames = {for (final a in (body['agents'] as List).cast<Map<String, dynamic>>()) a['id'] as String: a['name'] as String};
    notifyListeners();
  }

  Future<void> openChannel(String id) async {
    if (busy) return;
    final body = await client.conversation(id);
    channelId = id;
    timeline = Timeline.fromHistory((body['messages'] as List).cast<Map<String, dynamic>>());
    notifyListeners();
  }

  /// 채널을 만들고 연다. 실패하면 사용자에게 보일 메시지를 돌려준다.
  Future<String?> createChannel(String name) async {
    try {
      final made = await client.createChannel(name);
      channels = [...channels, made];
      await openChannel(made['id'] as String);
      return null;
    } on HostException catch (e) {
      return e.message;
    }
  }

  void setPreset(String id) {
    currentPresetId = id;
    _presetChosen = true;
    notifyListeners();
  }

  Future<void> send(String text) async {
    final trimmed = text.trim();
    if (trimmed.isEmpty || !canSend) return;
    _lastText = trimmed;
    busy = true;
    timeline.addUser(trimmed);
    notifyListeners();
    try {
      await for (final event in client.send(channelId!, trimmed, currentPresetId)) {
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
