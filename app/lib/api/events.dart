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
            j['approval_id'] as String, j['call_id'] as String, j['summary'] as String, TableData.fromJson(j['table']),
            view: (j['view'] as Map?)?.cast<String, dynamic>()),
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
        'turn_log' => TurnLogEvent.fromJson(j),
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

/// 처리 기록(10/29 시연용): 이 요청을 어느 직원 · 단계가 맡았고, 모델을 몇 번 부르고 토큰을 얼마나 썼는지.
/// 호스트 설정 «처리 기록 보기»가 켜져 있을 때만 온다.
class TurnLogEvent extends HostEvent {
  const TurnLogEvent({required this.staff, this.label, this.intent, this.confidence, this.reason = '',
      required this.llmCalls, this.promptTokens, this.completionTokens, this.tools = const [], this.steps = const [],
      required this.ms});

  factory TurnLogEvent.fromJson(Map<String, dynamic> j) => TurnLogEvent(
        staff: (j['staff'] ?? '') as String,
        label: j['label'] as String?,
        intent: j['intent'] as String?,
        confidence: (j['confidence'] as num?)?.toDouble(),
        reason: (j['reason'] ?? '') as String,
        llmCalls: (j['llm_calls'] as num? ?? 0).toInt(),
        promptTokens: (j['prompt_tokens'] as num?)?.toInt(),
        completionTokens: (j['completion_tokens'] as num?)?.toInt(),
        tools: [for (final t in (j['tools'] as List? ?? const [])) t.toString()],
        steps: [for (final s in (j['steps'] as List? ?? const [])) TurnStep.fromJson((s as Map).cast<String, dynamic>())],
        ms: (j['ms'] as num? ?? 0).toInt(),
      );

  final String staff;
  final String? label;
  final String? intent;
  final double? confidence;
  final String reason;
  final int llmCalls;
  final int? promptTokens;
  final int? completionTokens;
  final List<String> tools;
  final List<TurnStep> steps;
  final int ms;

  static String _n(int v) => v.toString().replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => ',');

  /// 한 줄 요약: «통역 담당 · change@3 · 모델 3번 · 토큰 2,500 → 130 · 4.2초»
  String get summary => [
        if (staff.isNotEmpty) staff,
        ?label,
        '모델 $llmCalls번',
        promptTokens == null ? '토큰 모름' : '토큰 ${_n(promptTokens!)} → ${_n(completionTokens ?? 0)}',
        '${(ms / 1000).toStringAsFixed(1)}초',
      ].join(' · ');
}

/// 처리 기록의 모델 호출 하나: 무엇을 했나 · 토큰 · 이 호출이 요청한 도구 · 걸린 시간
class TurnStep {
  const TurnStep(this.what, this.promptTokens, this.completionTokens, this.tools, this.ms);

  factory TurnStep.fromJson(Map<String, dynamic> j) => TurnStep(
        (j['what'] ?? '') as String,
        (j['prompt_tokens'] as num?)?.toInt(),
        (j['completion_tokens'] as num?)?.toInt(),
        [for (final t in (j['tools'] as List? ?? const [])) t.toString()],
        (j['ms'] as num? ?? 0).toInt(),
      );

  final String what;
  final int? promptTokens;
  final int? completionTokens;
  final List<String> tools;
  final int ms;

  /// «도구 결과 읽고 답 · 토큰 1,200 → 80 · 0.9초 · 도구 요청: 이슈 찾기»
  String get line => [
        what,
        promptTokens == null ? '토큰 모름' : '토큰 ${TurnLogEvent._n(promptTokens!)} → ${TurnLogEvent._n(completionTokens ?? 0)}',
        '${(ms / 1000).toStringAsFixed(1)}초',
        if (tools.isNotEmpty) '도구 요청: ${tools.join(', ')}',
      ].join(' · ');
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
  const ApprovalRequest(this.approvalId, this.callId, this.summary, this.table, {this.view});
  final String approvalId;
  final String callId;
  final String summary;
  final TableData? table;

  /// 파일 정리(answer_layout 흐름)의 전후 구조 · 질문. 다른 도구는 null
  final Map<String, dynamic>? view;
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
