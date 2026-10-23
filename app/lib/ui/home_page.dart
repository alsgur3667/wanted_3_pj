import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import 'account_page.dart';
import 'chat_view.dart';
import 'composer.dart';
import 'project_dialog.dart';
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
    await widget.controller.checkHost(); // 설정이 바뀌었을 수 있다
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = widget.controller;
    final c = context.colors;
    return ListenableBuilder(
      listenable: ctrl,
      builder: (context, _) {
        if (ctrl.me == null) {
          return Scaffold(body: AccountPage(ctrl: ctrl));
        }
        return Scaffold(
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
                                : ctrl.conversationId == null
                                    ? '프로젝트를 만들거나 골라 주세요'
                                    : ctrl.inTeamChat
                                        ? '팀원에게 메시지 보내기 · @매니저로 매니저 부르기'
                                        : '매니저에게 부탁하기',
                        onSend: ctrl.send,
                      ),
                    ),
                  ),
                ),
              ]),
            ),
          ]),
        );
      },
    );
  }
}

class _Sidebar extends StatefulWidget {
  const _Sidebar({required this.ctrl, required this.onSettings});

  final ChatController ctrl;
  final VoidCallback onSettings;

  @override
  State<_Sidebar> createState() => _SidebarState();
}

class _SidebarState extends State<_Sidebar> {
  final Set<String> folded = {};

  ChatController get ctrl => widget.ctrl;

  Future<void> _addChannel(String projectId) async {
    final name = await showDialog<String>(context: context, builder: (_) => const _NewChannelDialog());
    if (name == null || name.trim().isEmpty) return;
    ctrl.projectId = projectId;
    final error = await ctrl.createChannel(name.trim());
    if (error != null && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error)));
    }
  }

  Future<void> _project([Map<String, dynamic>? project]) =>
      showDialog<bool>(context: context, builder: (_) => ProjectDialog(ctrl: ctrl, project: project));

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final label = TextStyle(fontSize: 12, color: c.muted, fontWeight: FontWeight.w600);
    final me = ctrl.me!;
    final usable = ctrl.connected && !ctrl.busy;
    return Container(
      width: 270,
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
          padding: const EdgeInsets.fromLTRB(8, 10, 0, 12),
          child: Row(children: [
            Text(me['name'] as String, style: TextStyle(fontSize: 19, fontWeight: FontWeight.w800, color: c.text)),
            const SizedBox(width: 8),
            RoleBadge(role: me['role'] as String, title: me['title'] as String?),
            const Spacer(),
            IconButton(
              tooltip: '계정 바꾸기',
              visualDensity: VisualDensity.compact,
              iconSize: 18,
              onPressed: ctrl.busy ? null : ctrl.signOut,
              icon: Icon(Icons.swap_horiz, color: c.muted),
            ),
          ]),
        ),
        Row(children: [
          Padding(padding: const EdgeInsets.only(left: 8), child: Text('프로젝트', style: label)),
          const Spacer(),
          IconButton(
            tooltip: '프로젝트 만들기',
            visualDensity: VisualDensity.compact,
            iconSize: 18,
            onPressed: usable ? () => _project() : null,
            icon: Icon(Icons.create_new_folder_outlined, color: c.muted),
          ),
        ]),
        Expanded(
          child: ListView(children: [
            if (ctrl.projects.isEmpty)
              Padding(
                padding: const EdgeInsets.all(8),
                child: Text('속한 프로젝트가 없어요. 위의 버튼으로 만들어 보세요', style: TextStyle(fontSize: 13, color: c.muted)),
              ),
            for (final p in ctrl.projects) ..._projectTiles(context, p, usable),
            if (ctrl.members.isNotEmpty) ...[
              Padding(padding: const EdgeInsets.fromLTRB(8, 20, 8, 6), child: Text('구성원 · ${ctrl.project?['name']}', style: label)),
              for (final m in ctrl.members) _MemberTile(member: m, isMe: m['id'] == ctrl.meId),
            ],
          ]),
        ),
        Divider(color: c.border),
        TextButton.icon(
          style: TextButton.styleFrom(alignment: Alignment.centerLeft, foregroundColor: c.text),
          onPressed: ctrl.connected ? widget.onSettings : null,
          icon: const Icon(Icons.settings_outlined, size: 18),
          label: const Text('설정'),
        ),
      ]),
    );
  }

  List<Widget> _projectTiles(BuildContext context, Map<String, dynamic> p, bool usable) {
    final c = context.colors;
    final id = p['id'] as String;
    final open = !folded.contains(id);
    final channels = (p['channels'] as List).cast<Map<String, dynamic>>();
    return [
      Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Row(children: [
          Expanded(
            child: InkWell(
              borderRadius: BorderRadius.circular(8),
              onTap: () => setState(() => open ? folded.add(id) : folded.remove(id)),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 6),
                child: Row(children: [
                  Icon(open ? Icons.expand_more : Icons.chevron_right, size: 18, color: c.muted),
                  const SizedBox(width: 2),
                  Flexible(
                    child: Text(p['name'] as String,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: c.text)),
                  ),
                  const SizedBox(width: 6),
                  _TrackerChip(project: p),
                ]),
              ),
            ),
          ),
          IconButton(
            tooltip: '프로젝트 설정',
            visualDensity: VisualDensity.compact,
            iconSize: 16,
            onPressed: usable ? () => _project(p) : null,
            icon: Icon(Icons.tune, color: c.muted),
          ),
        ]),
      ),
      if (open) ...[
        for (final ch in channels)
          _SidebarTile(
            title: '# ${ch['name']}',
            selected: ch['id'] == ctrl.conversationId,
            onTap: () => ctrl.open(ch['id'] as String, inProject: id),
          ),
        _SidebarTile(
          title: '+ 채널 추가',
          selected: false,
          muted: true,
          onTap: usable ? () => _addChannel(id) : null,
        ),
        _SidebarTile(
          title: '💬 팀 채팅',
          selected: p['team_chat_id'] == ctrl.conversationId,
          onTap: () => ctrl.open(p['team_chat_id'] as String, inProject: id),
        ),
      ],
    ];
  }
}

class _TrackerChip extends StatelessWidget {
  const _TrackerChip({required this.project});
  final Map<String, dynamic> project;

  static const names = {'github': 'GitHub', 'notion': 'Notion', 'jira': 'Jira'};

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final kind = project['tracker'] as String;
    final ready = kind != 'none' && (project['target'] as String).isNotEmpty;
    final text = kind == 'none' ? '연결 안 함' : ready ? names[kind]! : '${names[kind]} 설정 필요';
    final tone = ready ? c.accent : c.muted;
    return Tooltip(
      message: ready ? '${names[kind]} ${project['target']}' : '프로젝트 설정에서 작업 보관소를 연결해요',
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
        decoration: BoxDecoration(border: Border.all(color: tone.withValues(alpha: 0.5)), borderRadius: BorderRadius.circular(6)),
        child: Text(text, style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: tone)),
      ),
    );
  }
}

class _SidebarTile extends StatelessWidget {
  const _SidebarTile({required this.title, required this.selected, required this.onTap, this.muted = false});

  final String title;
  final bool selected;
  final bool muted;
  final VoidCallback? onTap;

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
          padding: const EdgeInsets.fromLTRB(28, 7, 10, 7),
          child: Text(title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                  fontSize: 14,
                  color: muted ? c.muted : c.text,
                  fontWeight: selected ? FontWeight.w700 : FontWeight.w500)),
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
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      child: Row(children: [
        Icon(Icons.person_outline, size: 17, color: c.muted),
        const SizedBox(width: 8),
        Text(member['name'] as String, style: TextStyle(fontSize: 14, color: c.text)),
        if (isMe) ...[const SizedBox(width: 4), Text('(나)', style: TextStyle(fontSize: 12, color: c.muted))],
        const Spacer(),
        RoleBadge(role: member['role'] as String),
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
        if (ctrl.project != null)
          Text('${ctrl.project!['name']}  ', style: TextStyle(fontSize: 14, color: c.muted, fontWeight: FontWeight.w600)),
        if (ctrl.placeName != null)
          Padding(
            padding: const EdgeInsets.only(right: 16),
            child: Text(ctrl.placeName!, style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: c.text)),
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
                for (final p in ctrl.presets) DropdownMenuItem(value: p['id'] as String, child: Text('${p['name']} 모드')),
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
