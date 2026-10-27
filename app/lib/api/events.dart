/// 호스트가 SSE로 보내는 이벤트. 이름과 필드는 호스트 스펙 7절 그대로다.
library;

class TableData {
  TableData(this.columns, this.rows);

  final List<String> columns;
  final List<List<String>> rows;

  static TableData? fromJson(Object? json) {
    if (json is! Map) return null;
    return TableData(
      [for (final c in json['columns'] as List) c.toString()],
      [
        for (final r in json['rows'] as List) [for (final cell in r as List) cell.toString()]
      ],
    );
  }
}

sealed class HostEvent {
  const HostEvent();

  static HostEvent fromSse(String type, Map<String, dynamic> j) => switch (type) {
        'text_delta' => TextDelta(j['text'] as String),
        'tool_call' => ToolCallEvent(j['call_id'] as String, j['agent'] as String, j['tool'] as String, j['args']),
        'approval_request' => ApprovalRequest(
            j['approval_id'] as String, j['call_id'] as String, j['summary'] as String, TableData.fromJson(j['table'])),
        'settings_required' => SettingsRequired(j['agent'] as String, [for (final m in j['missing'] as List) m.toString()]),
        'tool_result' => ToolResultEvent(
            j['call_id'] as String,
            j['ok'] as bool,
            (j['summary'] ?? '') as String,
            TableData.fromJson(j['table']),
            j['error'] as String?,
            (j['denied'] ?? false) as bool,
          ),
        'transcribe_progress' => TranscribeProgress((j['done'] as num).toInt(), (j['total'] as num).toInt()),
        'route' => RouteEvent(j['intent'] as String, j['node'] as String, (j['reason'] ?? '') as String),
        'error' => ErrorEvent(j['message'] as String, (j['retryable'] ?? false) as bool),
        'done' => const Done(),
        _ => throw FormatException('모르는 이벤트: $type'),
      };
}

/// 핵심 흐름이 이 말을 어느 단계(노드)로 처리했는지. docs/superpowers/specs/2026-10-26-core-flow-design.md
class RouteEvent extends HostEvent {
  const RouteEvent(this.intent, this.node, this.reason);
  final String intent;
  final String node;
  final String reason;
}

/// 회의 녹음 받아쓰기 진행: 조각 done / total 개를 받아썼다.
class TranscribeProgress extends HostEvent {
  const TranscribeProgress(this.done, this.total);
  final int done;
  final int total;
}

class TextDelta extends HostEvent {
  const TextDelta(this.text);
  final String text;
}

class ToolCallEvent extends HostEvent {
  const ToolCallEvent(this.callId, this.agent, this.tool, this.args);
  final String callId;
  final String agent;
  final String tool;
  final Object? args;
}

class ApprovalRequest extends HostEvent {
  const ApprovalRequest(this.approvalId, this.callId, this.summary, this.table);
  final String approvalId;
  final String callId;
  final String summary;
  final TableData? table;
}

class SettingsRequired extends HostEvent {
  const SettingsRequired(this.agent, this.missing);
  final String agent;
  final List<String> missing;
}

class ToolResultEvent extends HostEvent {
  const ToolResultEvent(this.callId, this.ok, this.summary, this.table, this.error, this.denied);
  final String callId;
  final bool ok;
  final String summary;
  final TableData? table;
  final String? error;
  final bool denied;
}

class ErrorEvent extends HostEvent {
  const ErrorEvent(this.message, this.retryable);
  final String message;
  final bool retryable;
}

class Done extends HostEvent {
  const Done();
}
