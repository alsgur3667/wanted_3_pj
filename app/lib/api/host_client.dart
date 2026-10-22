import 'dart:convert';

import 'package:http/http.dart' as http;

import 'events.dart';
import 'sse.dart';

class HostException implements Exception {
  HostException(this.message, [this.status]);
  final String message;
  final int? status;

  @override
  String toString() => message;
}

/// localhost 에이전트 호스트 클라이언트. 모든 요청에 `X-Agent-Host: 1`을 붙인다
/// (호스트가 다른 웹사이트의 요청을 막는 장치).
class HostClient {
  HostClient({this.baseUrl = 'http://127.0.0.1:8765', http.Client? client}) : _http = client ?? http.Client();

  final String baseUrl;
  final http.Client _http;

  static const _headers = {'X-Agent-Host': '1', 'Content-Type': 'application/json'};

  Uri _u(String path, [Map<String, String>? query]) => Uri.parse('$baseUrl$path').replace(queryParameters: query);

  Future<bool> health() async {
    try {
      final r = await _http.get(_u('/health')).timeout(const Duration(seconds: 2));
      return r.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  Future<dynamic> _json(Future<http.Response> request) async {
    final r = await request;
    final body = r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    if (r.statusCode >= 400) {
      throw HostException(body is Map && body['detail'] != null ? body['detail'].toString() : 'HTTP ${r.statusCode}',
          r.statusCode);
    }
    return body;
  }

  Future<Map<String, dynamic>> agents([String? presetId]) async =>
      await _json(_http.get(_u('/agents', presetId == null ? null : {'preset_id': presetId}), headers: _headers))
          as Map<String, dynamic>;

  Future<Map<String, dynamic>> saveSettings(String agentId, Map<String, dynamic> values) async =>
      await _json(_http.put(_u('/agents/$agentId/settings'), headers: _headers, body: jsonEncode({'values': values})))
          as Map<String, dynamic>;

  Future<List<dynamic>> presets() async => await _json(_http.get(_u('/presets'), headers: _headers)) as List;

  Future<List<dynamic>> conversations() async => await _json(_http.get(_u('/conversations'), headers: _headers)) as List;

  Future<Map<String, dynamic>> conversation(String id) async =>
      await _json(_http.get(_u('/conversations/$id'), headers: _headers)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> createConversation(String presetId) async =>
      await _json(_http.post(_u('/conversations'), headers: _headers, body: jsonEncode({'preset_id': presetId})))
          as Map<String, dynamic>;

  Future<Map<String, dynamic>> team() async => await _json(_http.get(_u('/team'), headers: _headers)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> saveTeamConfig({String? repo, String? me}) async => await _json(_http.put(_u('/team/config'),
      headers: _headers, body: jsonEncode({'repo': ?repo, 'me': ?me}))) as Map<String, dynamic>;

  Future<List<dynamic>> channels() async => await _json(_http.get(_u('/channels'), headers: _headers)) as List;

  Future<Map<String, dynamic>> createChannel(String name) async =>
      await _json(_http.post(_u('/channels'), headers: _headers, body: jsonEncode({'name': name})))
          as Map<String, dynamic>;

  Stream<HostEvent> send(String conversationId, String text, String presetId) async* {
    final request = http.Request('POST', _u('/conversations/$conversationId/messages'))
      ..headers.addAll(_headers)
      ..body = jsonEncode({'text': text, 'preset_id': presetId});
    final response = await _http.send(request);
    if (response.statusCode >= 400) {
      throw HostException('메시지를 보내지 못했다 (HTTP ${response.statusCode})', response.statusCode);
    }
    await for (final (type, data) in parseSse(response.stream)) {
      yield HostEvent.fromSse(type, jsonDecode(data) as Map<String, dynamic>);
    }
  }

  Future<void> approve(String approvalId, bool approve) async {
    await _json(_http.post(_u('/approvals/$approvalId'), headers: _headers, body: jsonEncode({'approve': approve})));
  }
}
