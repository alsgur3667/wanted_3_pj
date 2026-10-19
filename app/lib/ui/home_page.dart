import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import 'chat_view.dart';
import 'composer.dart';
import 'theme.dart';

class HomePage extends StatefulWidget {
  const HomePage({super.key, required this.controller, required this.openSettings});

  final ChatController controller;
  final Future<void> Function(BuildContext context) openSettings;

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  @override
  void initState() {
    super.initState();
    widget.controller.checkHost();
  }

  Future<void> _settings() async {
    await widget.openSettings(context);
    await widget.controller.refreshAgents();
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = widget.controller;
    final c = context.colors;
    return ListenableBuilder(
      listenable: ctrl,
      builder: (context, _) => Scaffold(
        body: Row(children: [
          _Sidebar(ctrl: ctrl, onSettings: _settings),
          VerticalDivider(width: 1, color: c.border),
          Expanded(
            child: Column(children: [
              _TopBar(ctrl: ctrl),
              if (!ctrl.connected) _ConnectionBanner(ctrl: ctrl),
              Expanded(child: ChatView(controller: ctrl, onOpenSettings: _settings)),
              Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: maxContentWidth),
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(24, 4, 24, 20),
                    child: Composer(
                      enabled: ctrl.canSend,
                      hint: !ctrl.connected
                          ? '호스트에 연결되지 않았어요'
                          : ctrl.timeline.waitingApproval
                              ? '위의 승인 요청에 먼저 답해 주세요'
                              : '무엇을 도와드릴까요?',
                      onSend: ctrl.send,
                    ),
                  ),
                ),
              ),
            ]),
          ),
        ]),
      ),
    );
  }
}

class _Sidebar extends StatelessWidget {
  const _Sidebar({required this.ctrl, required this.onSettings});

  final ChatController ctrl;
  final VoidCallback onSettings;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      width: 260,
      color: c.sidebar,
      padding: const EdgeInsets.fromLTRB(12, 16, 12, 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.only(left: 8, bottom: 14),
          child: Text.rich(
            TextSpan(children: [
              TextSpan(text: 'AI ', style: TextStyle(color: c.text)),
              TextSpan(text: 'CONNECT', style: TextStyle(color: c.accent)),
            ]),
            style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
          ),
        ),
        OutlinedButton.icon(
          style: OutlinedButton.styleFrom(
            alignment: Alignment.centerLeft,
            foregroundColor: c.text,
            side: BorderSide(color: c.border),
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 14),
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
          ),
          onPressed: ctrl.busy ? null : ctrl.newConversation,
          icon: const Icon(Icons.add, size: 18),
          label: const Text('새 대화'),
        ),
        const SizedBox(height: 16),
        Padding(
          padding: const EdgeInsets.only(left: 8, bottom: 6),
          child: Text('대화', style: TextStyle(fontSize: 12, color: c.muted, fontWeight: FontWeight.w600)),
        ),
        Expanded(
          child: ListView(children: [
            for (final conv in ctrl.conversations)
              _ConversationTile(
                title: (conv['title'] as String).isEmpty ? '새 대화' : conv['title'] as String,
                selected: conv['id'] == ctrl.conversationId,
                onTap: () => ctrl.open(conv['id'] as String),
              ),
          ]),
        ),
        Divider(color: c.border),
        TextButton.icon(
          style: TextButton.styleFrom(alignment: Alignment.centerLeft, foregroundColor: c.text),
          onPressed: ctrl.connected ? onSettings : null,
          icon: const Icon(Icons.settings_outlined, size: 18),
          label: const Text('설정'),
        ),
      ]),
    );
  }
}

class _ConversationTile extends StatelessWidget {
  const _ConversationTile({required this.title, required this.selected, required this.onTap});

  final String title;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Material(
      color: selected ? c.border.withValues(alpha: 0.7) : Colors.transparent,
      borderRadius: BorderRadius.circular(8),
      child: InkWell(
        borderRadius: BorderRadius.circular(8),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 9),
          child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13.5, color: c.text)),
        ),
      ),
    );
  }
}

class _TopBar extends StatelessWidget {
  const _TopBar({required this.ctrl});
  final ChatController ctrl;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      height: 52,
      padding: const EdgeInsets.symmetric(horizontal: 16),
      alignment: Alignment.centerLeft,
      child: ctrl.presets.isEmpty
          ? const SizedBox.shrink()
          : DropdownButtonHideUnderline(
              child: DropdownButton<String>(
                value: ctrl.presets.any((p) => p['id'] == ctrl.currentPresetId) ? ctrl.currentPresetId : null,
                borderRadius: BorderRadius.circular(10),
                style: TextStyle(fontSize: 14, color: c.text, fontWeight: FontWeight.w600),
                dropdownColor: c.card,
                icon: Icon(Icons.expand_more, color: c.muted),
                items: [
                  for (final p in ctrl.presets)
                    DropdownMenuItem(value: p['id'] as String, child: Text('${p['name']} 모드')),
                ],
                onChanged: ctrl.busy ? null : (id) => id == null ? null : ctrl.setPreset(id),
              ),
            ),
    );
  }
}

class _ConnectionBanner extends StatelessWidget {
  const _ConnectionBanner({required this.ctrl});
  final ChatController ctrl;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      width: double.infinity,
      color: c.danger.withValues(alpha: 0.1),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      child: Row(children: [
        Icon(Icons.link_off, size: 16, color: c.danger),
        const SizedBox(width: 8),
        Expanded(
          child: Text('호스트에 연결할 수 없음 — run_host.bat을 실행했는지 확인해 주세요',
              style: TextStyle(color: c.text, fontSize: 13)),
        ),
        TextButton(onPressed: ctrl.checking ? null : ctrl.checkHost, child: Text(ctrl.checking ? '확인 중…' : '다시 시도')),
      ]),
    );
  }
}
