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
    await widget.controller.checkHost(); // 팀 설정이 바뀌었을 수 있다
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

  Future<void> _addChannel(BuildContext context) async {
    final name = await showDialog<String>(context: context, builder: (_) => const _NewChannelDialog());
    if (name == null || name.trim().isEmpty) return;
    final error = await ctrl.createChannel(name.trim());
    if (error != null && context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final label = TextStyle(fontSize: 12, color: c.muted, fontWeight: FontWeight.w600);
    return Container(
      width: 260,
      color: c.sidebar,
      padding: const EdgeInsets.fromLTRB(12, 16, 12, 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.only(left: 8),
          child: Text.rich(
            TextSpan(children: [
              TextSpan(text: 'AI ', style: TextStyle(color: c.text)),
              TextSpan(text: 'Agency', style: TextStyle(color: c.accent)),
            ]),
            style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w800),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 6, 8, 16),
          child: ctrl.teamName != null
              ? Text(ctrl.teamName!, style: TextStyle(fontSize: 19, fontWeight: FontWeight.w800, color: c.text))
              : Tooltip(
                  message: ctrl.teamError ?? '',
                  child: Row(children: [
                    Icon(Icons.info_outline, size: 16, color: c.danger),
                    const SizedBox(width: 6),
                    Text('팀 설정 필요', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: c.danger)),
                  ]),
                ),
        ),
        Row(children: [
          Padding(padding: const EdgeInsets.only(left: 8), child: Text('채널', style: label)),
          const Spacer(),
          IconButton(
            tooltip: '채널 추가',
            visualDensity: VisualDensity.compact,
            iconSize: 18,
            onPressed: ctrl.connected && !ctrl.busy ? () => _addChannel(context) : null,
            icon: Icon(Icons.add, color: c.muted),
          ),
        ]),
        Expanded(
          child: ListView(children: [
            for (final ch in ctrl.channels)
              _SidebarTile(
                title: '# ${ch['name']}',
                selected: ch['id'] == ctrl.channelId,
                onTap: () => ctrl.openChannel(ch['id'] as String),
              ),
            if (ctrl.members.isNotEmpty) ...[
              Padding(padding: const EdgeInsets.fromLTRB(8, 20, 8, 6), child: Text('팀원', style: label)),
              for (final m in ctrl.members) _MemberTile(member: m, isMe: m['id'] == ctrl.meId),
            ],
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

class _SidebarTile extends StatelessWidget {
  const _SidebarTile({required this.title, required this.selected, required this.onTap});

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
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          child: Text(title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 14, color: c.text, fontWeight: selected ? FontWeight.w700 : FontWeight.w500)),
        ),
      ),
    );
  }
}

class _MemberTile extends StatelessWidget {
  const _MemberTile({required this.member, required this.isMe});

  final Map<String, dynamic> member;
  final bool isMe;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final dev = member['role'] == 'dev';
    final tone = dev ? c.accent : const Color(0xFF1E9C8D);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      child: Row(children: [
        Icon(Icons.person_outline, size: 17, color: c.muted),
        const SizedBox(width: 8),
        Text(member['name'] as String, style: TextStyle(fontSize: 14, color: c.text)),
        if (isMe) ...[const SizedBox(width: 4), Text('(나)', style: TextStyle(fontSize: 12, color: c.muted))],
        const Spacer(),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
          decoration: BoxDecoration(color: tone.withValues(alpha: 0.14), borderRadius: BorderRadius.circular(6)),
          child: Text(dev ? '개발자' : '비개발자', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: tone)),
        ),
      ]),
    );
  }
}

class _NewChannelDialog extends StatefulWidget {
  const _NewChannelDialog();

  @override
  State<_NewChannelDialog> createState() => _NewChannelDialogState();
}

class _NewChannelDialogState extends State<_NewChannelDialog> {
  final text = TextEditingController();

  @override
  void dispose() {
    text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('채널 추가'),
        content: TextField(
          controller: text,
          autofocus: true,
          maxLength: 20,
          decoration: const InputDecoration(prefixText: '# ', hintText: '예: 디자인'),
          onSubmitted: (v) => Navigator.pop(context, v),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('취소')),
          FilledButton(onPressed: () => Navigator.pop(context, text.text), child: const Text('만들기')),
        ],
      );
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
      child: Row(children: [
        if (ctrl.channelName != null)
          Padding(
            padding: const EdgeInsets.only(right: 16),
            child: Text('# ${ctrl.channelName}', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: c.text)),
          ),
        if (ctrl.presets.isNotEmpty)
          DropdownButtonHideUnderline(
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
      ]),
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
