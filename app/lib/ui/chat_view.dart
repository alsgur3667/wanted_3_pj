import 'package:flutter/material.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';

import '../state/chat_controller.dart';
import '../state/timeline.dart';
import 'cards/approval_card.dart';
import 'cards/settings_required_card.dart';
import 'cards/tool_card.dart';
import 'theme.dart';

const maxContentWidth = 760.0;

class ChatView extends StatefulWidget {
  const ChatView({super.key, required this.controller, required this.onOpenSettings});

  final ChatController controller;
  final VoidCallback onOpenSettings;

  @override
  State<ChatView> createState() => _ChatViewState();
}

class _ChatViewState extends State<ChatView> {
  final scroll = ScrollController();
  int _lastCount = 0;

  @override
  void dispose() {
    scroll.dispose();
    super.dispose();
  }

  void _followBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (scroll.hasClients) scroll.jumpTo(scroll.position.maxScrollExtent);
    });
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = widget.controller;
    final items = ctrl.timeline.items;
    if (items.length != _lastCount || ctrl.busy) {
      _lastCount = items.length;
      _followBottom();
    }
    if (items.isEmpty) return _Empty(ctrl: ctrl);
    return ListView.builder(
      controller: scroll,
      padding: const EdgeInsets.symmetric(vertical: 24),
      itemCount: items.length + (ctrl.busy ? 1 : 0),
      itemBuilder: (context, i) {
        final child = i == items.length ? const _Thinking() : _item(context, items[i]);
        return Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: maxContentWidth),
            child: Padding(padding: const EdgeInsets.symmetric(horizontal: 24), child: child),
          ),
        );
      },
    );
  }

  Widget _item(BuildContext context, TimelineItem item) {
    final c = context.colors;
    final ctrl = widget.controller;
    return switch (item) {
      // 내 말은 오른쪽, 다른 사람 말은 이름과 함께 왼쪽(여러 사람이 같은 채널을 쓴다)
      UserMessage(:final text, :final author) when author != null && author != ctrl.meId => Align(
          alignment: Alignment.centerLeft,
          child: Padding(
            padding: const EdgeInsets.only(top: 16, bottom: 8, right: 80),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Padding(
                padding: const EdgeInsets.only(left: 4, bottom: 4),
                child: Text(ctrl.accountName(author), style: TextStyle(fontSize: 12.5, color: c.muted, fontWeight: FontWeight.w700)),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 11),
                decoration: BoxDecoration(
                    color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(18)),
                child: SelectableText(text, style: TextStyle(fontSize: 15, color: c.text, height: 1.45)),
              ),
            ]),
          ),
        ),
      UserMessage(:final text) => Align(
          alignment: Alignment.centerRight,
          child: Container(
            margin: const EdgeInsets.only(top: 16, bottom: 8, left: 80),
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 11),
            decoration: BoxDecoration(color: c.userBubble, borderRadius: BorderRadius.circular(18)),
            child: SelectableText(text, style: TextStyle(fontSize: 15, color: c.text, height: 1.45)),
          ),
        ),
      AssistantMessage(:final text) => Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: MarkdownBody(
            data: text,
            selectable: true,
            styleSheet: MarkdownStyleSheet.fromTheme(Theme.of(context)).copyWith(
              p: TextStyle(fontSize: 15, height: 1.6, color: c.text),
              code: TextStyle(fontFamily: 'Consolas', fontSize: 13, backgroundColor: c.userBubble),
            ),
          ),
        ),
      ToolCard() => ToolCardView(card: item, agentName: ctrl.agentName(item.agent)),
      ApprovalCard() => ApprovalCardView(
          card: item,
          agentName: ctrl.agentName(_agentOf(item.callId)),
          onDecide: (approve) => ctrl.approve(item.approvalId, approve),
        ),
      SettingsCard() => SettingsRequiredCardView(
          card: item, agentName: ctrl.agentName(item.agent), onOpenSettings: widget.onOpenSettings),
      ErrorItem(:final message, :final retryable) => Container(
          margin: const EdgeInsets.symmetric(vertical: 6),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          decoration: BoxDecoration(
            color: c.danger.withValues(alpha: 0.08),
            border: Border.all(color: c.danger.withValues(alpha: 0.4)),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Row(children: [
            Icon(Icons.error_outline, size: 16, color: c.danger),
            const SizedBox(width: 8),
            Expanded(child: SelectableText(message, style: TextStyle(color: c.text, fontSize: 13.5))),
            if (retryable) TextButton(onPressed: ctrl.canSend ? ctrl.retryLast : null, child: const Text('다시 보내기')),
          ]),
        ),
    };
  }

  String _agentOf(String callId) =>
      widget.controller.timeline.items.whereType<ToolCard>().where((t) => t.callId == callId).firstOrNull?.agent ?? '';
}

class _Thinking extends StatelessWidget {
  const _Thinking();

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 10),
        child: Row(children: [
          SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 1.8, color: context.colors.accent)),
        ]),
      );
}

class _Empty extends StatelessWidget {
  const _Empty({required this.ctrl});
  final ChatController ctrl;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final names = ctrl.agentNames.values.join(', ');
    return Center(
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        Text.rich(
          TextSpan(children: [
            TextSpan(text: 'AI ', style: TextStyle(color: c.text)),
            TextSpan(text: 'Agency', style: TextStyle(color: c.accent)),
          ]),
          style: const TextStyle(fontSize: 34, fontWeight: FontWeight.w800, letterSpacing: -0.5),
        ),
        const SizedBox(height: 10),
        Text(
          ctrl.conversationId == null
              ? '프로젝트를 만들거나 골라 주세요'
              : ctrl.inTeamChat
                  ? '팀원끼리 대화하는 방이에요. @매니저로 매니저를 부를 수 있어요'
                  : '${ctrl.placeName} 채널에서 매니저에게 말해 보세요',
          style: TextStyle(fontSize: 18, color: c.muted),
        ),
        if (names.isNotEmpty && !ctrl.inTeamChat) ...[
          const SizedBox(height: 6),
          Text('사용할 수 있는 에이전트: $names', style: TextStyle(fontSize: 13, color: c.muted)),
        ],
      ]),
    );
  }
}
