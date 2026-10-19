import 'package:flutter/foundation.dart';

import '../api/host_client.dart';
import 'timeline.dart';

/// 화면 전체 상태. 화면은 이 객체만 보고 그린다.
class ChatController extends ChangeNotifier {
  ChatController(this.client);

  final HostClient client;

  bool connected = false;
  bool checking = false;
  bool busy = false;
  List<Map<String, dynamic>> conversations = [];
  List<Map<String, dynamic>> presets = [];
  Map<String, String> agentNames = {};
  String currentPresetId = 'general';
  String? conversationId;
  Timeline timeline = Timeline();
  String? _lastText;

  bool get canSend => connected && !busy && !timeline.waitingApproval;

  String agentName(String id) => agentNames[id] ?? id;

  Future<void> checkHost() async {
    checking = true;
    notifyListeners();
    connected = await client.health();
    if (connected) {
      try {
        await Future.wait([_loadPresets(), refreshConversations(), refreshAgents()]);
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

  Future<void> refreshConversations() async {
    conversations = (await client.conversations()).cast<Map<String, dynamic>>();
    notifyListeners();
  }

  Future<void> refreshAgents() async {
    final body = await client.agents(currentPresetId);
    agentNames = {for (final a in (body['agents'] as List).cast<Map<String, dynamic>>()) a['id'] as String: a['name'] as String};
    notifyListeners();
  }

  void newConversation() {
    if (busy) return;
    conversationId = null;
    timeline = Timeline();
    notifyListeners();
  }

  Future<void> open(String id) async {
    if (busy) return;
    final body = await client.conversation(id);
    conversationId = id;
    currentPresetId = (body['conversation'] as Map)['preset_id'] as String;
    timeline = Timeline.fromHistory((body['messages'] as List).cast<Map<String, dynamic>>());
    notifyListeners();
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
    timeline.addUser(trimmed);
    notifyListeners();
    try {
      conversationId ??= (await client.createConversation(currentPresetId))['id'] as String;
      await for (final event in client.send(conversationId!, trimmed, currentPresetId)) {
        timeline.apply(event);
        notifyListeners();
      }
    } on Exception catch (e) {
      timeline.items.add(ErrorItem('호스트와 통신하지 못했다: $e', true));
      connected = await client.health();
    } finally {
      busy = false;
      notifyListeners();
      if (connected) await refreshConversations();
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
