import 'dart:convert';

import '../api/events.dart';

/// 대화 화면에 그릴 것들. Flutter에 의존하지 않는 순수 Dart라 단위 테스트한다.
sealed class TimelineItem {}

class UserMessage extends TimelineItem {
  UserMessage(this.text, {this.author, this.images = const []});
  final String text;

  /// 쓴 사람(계정 id). 예전 대화에는 없다
  final String? author;

  /// 첨부 이미지: {id, name, text(OCR), error}. 보내기 직전에는 id 없이 name만
  final List<Map<String, dynamic>> images;
}

class AssistantMessage extends TimelineItem {
  AssistantMessage(this.text);
  String text;
}

enum ToolStatus { running, ok, failed, denied }

class ToolCard extends TimelineItem {
  ToolCard(this.callId, this.agent, this.tool, this.args);
  final String callId;
  final String agent;
  final String tool;
  final Object? args;
  ToolStatus status = ToolStatus.running;
  String summary = '';
  TableData? table;
  String? error;
}

class ApprovalCard extends TimelineItem {
  ApprovalCard(this.approvalId, this.callId, this.summary, this.table);
  final String approvalId;
  final String callId;
  final String summary;
  final TableData? table;

  /// null이면 아직 결정 전
  bool? decided;

  /// 파일 정리 카드의 전후 구조 · 질문(호스트 layout.view). 다른 도구는 null
  Map<String, dynamic>? layout;

  /// 질문에 답을 보내는 중(그동안 보기 · 승인 버튼을 잠근다)
  bool answering = false;

  /// 답을 반영하지 못한 이유. 구조는 앞의 것을 그대로 둔다
  String? layoutError;
}

class SettingsCard extends TimelineItem {
  SettingsCard(this.agent, this.missing);
  final String agent;
  final List<String> missing;
}

/// 매니저가 이 말을 어느 단계로 처리했는지 보여 주는 작은 줄
class RouteItem extends TimelineItem {
  RouteItem(this.node);
  final String node;

  static const labels = {
    'request': '요청 정리',
    'status': '진행 답변',
    'change': '통역',
    'report': '진행 보고',
    'files': '파일 정리',
    'chat': '일반 대화',
    'unclear': '되묻기',
    'meeting': '회의 정리',
    'out_of_scope': '범위 안내',
  };

  String get label => labels[node] ?? node;
}

/// 처리 기록 줄(설정 «처리 기록 보기»). 누르면 분류 · 이유 · 부른 도구를 펼친다
class TurnLogItem extends TimelineItem {
  TurnLogItem(this.log);
  final TurnLogEvent log;
}

/// 회의 녹음 받아쓰기 진행 줄. 진행이 올 때마다 같은 줄을 고쳐 쓴다.
class TranscribeItem extends TimelineItem {
  TranscribeItem(this.done, this.total);
  int done;
  int total;

  String get label => '녹취 중 $done/$total';
}

class ErrorItem extends TimelineItem {
  ErrorItem(this.message, this.retryable);
  final String message;
  final bool retryable;
}

class Timeline {
  Timeline();

  final List<TimelineItem> items = [];

  bool get waitingApproval => items.whereType<ApprovalCard>().any((c) => c.decided == null && !_answered(c.callId));

  bool _answered(String callId) =>
      items.whereType<ToolCard>().any((t) => t.callId == callId && t.status != ToolStatus.running);

  void addUser(String text, {String? author, List<Map<String, dynamic>> images = const []}) =>
      items.add(UserMessage(text, author: author, images: images));

  void markDecided(String approvalId, bool approve) {
    for (final c in items.whereType<ApprovalCard>()) {
      if (c.approvalId == approvalId) c.decided = approve;
    }
  }

  void apply(HostEvent e) {
    switch (e) {
      case TextDelta(:final text):
        final last = items.isEmpty ? null : items.last;
        if (last is AssistantMessage) {
          last.text += text;
        } else {
          items.add(AssistantMessage(text));
        }
      case ToolCallEvent(:final callId, :final agent, :final tool, :final args):
        items.add(ToolCard(callId, agent, tool, args));
      case ApprovalRequest(:final approvalId, :final callId, :final summary, :final table, :final view):
        items.add(ApprovalCard(approvalId, callId, summary, table)..layout = view);
      case SettingsRequired(:final agent, :final missing):
        items.add(SettingsCard(agent, missing));
      case ToolResultEvent():
        _finish(e);
      case RouteEvent(:final node):
        items.add(RouteItem(node));
      case TurnLogEvent():
        items.add(TurnLogItem(e));
      case TranscribeProgress(:final done, :final total):
        final line = items.whereType<TranscribeItem>().lastOrNull;
        if (line != null && identical(items.last, line)) {
          line
            ..done = done
            ..total = total;
        } else {
          items.add(TranscribeItem(done, total));
        }
      case ErrorEvent(:final message, :final retryable):
        items.add(ErrorItem(message, retryable));
      case Done():
        break;
    }
  }

  void _finish(ToolResultEvent r) {
    for (final card in items.whereType<ToolCard>()) {
      if (card.callId != r.callId) continue;
      card
        ..status = r.denied
            ? ToolStatus.denied
            : r.ok
                ? ToolStatus.ok
                : ToolStatus.failed
        ..summary = r.summary
        ..table = r.table
        ..error = r.error;
    }
  }

  /// 저장된 대화(OpenAI 메시지 형식)를 같은 아이템으로 되살린다.
  factory Timeline.fromHistory(List<Map<String, dynamic>> messages) {
    final t = Timeline();
    for (final m in messages) {
      switch (m['role']) {
        case 'user':
          final audio = m['audio'] as Map?;
          t.addUser(m['content'] as String, author: m['author'] as String?, images: [
            ...((m['images'] as List?) ?? const []).cast<Map<String, dynamic>>(),
            if (audio != null) {'name': audio['name'] as String? ?? '녹음', 'kind': 'audio'},
          ]);
        case 'assistant':
          final content = m['content'] as String?;
          if (content != null && content.isNotEmpty) t.items.add(AssistantMessage(content));
          for (final call in (m['tool_calls'] as List?) ?? const []) {
            final fn = call['function'] as Map;
            final name = fn['name'] as String;
            final sep = name.indexOf('__');
            Object? args;
            try {
              args = jsonDecode(fn['arguments'] as String);
            } on FormatException {
              args = fn['arguments'];
            }
            t.apply(ToolCallEvent(call['id'] as String, sep < 0 ? name : name.substring(0, sep),
                sep < 0 ? name : name.substring(sep + 2), args));
          }
        case 'route':
          t.items.add(RouteItem(m['node'] as String));
        case 'turn_log':
          t.items.add(TurnLogItem(TurnLogEvent.fromJson(m)));
        case 'tool':
          final r = jsonDecode(m['content'] as String) as Map<String, dynamic>;
          t.apply(HostEvent.fromSse('tool_result', {...r, 'call_id': m['tool_call_id']}));
      }
    }
    return t;
  }
}
