import 'dart:io';

import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import '../state/demo_script.dart';
import 'account_page.dart';
import 'archive_dialog.dart';
import 'automation/automation_page.dart';
import 'automation/stage_bar.dart';
import 'chat_view.dart';
import 'composer.dart';
import 'demo_panel.dart';
import 'files_view.dart';
import 'home_view.dart';
import 'office/office_page.dart';
import 'project_dialog.dart';
import 'glass.dart';
import 'theme.dart';
import 'tool_dialog.dart';

class HomePage extends StatefulWidget {
  const HomePage({
    super.key,
    required this.controller,
    required this.openSettings,
    this.demoAccounts = demoBuild,
  });

  /// 시연용 빌드(`run_demo.bat`, --dart-define=DEMO_MODE=true)인가. 시연 패널 · 데모 계정 버튼은 이때만 보인다
  static const demoBuild = bool.fromEnvironment('DEMO_MODE');

  final ChatController controller;
  final Future<void> Function(BuildContext context) openSettings;

  /// 로그인 화면에 데모 계정 버튼을 보일지(11/09: 평소 빌드는 숨긴다). 시험에서 바꿀 수 있게 값으로 받는다
  final bool demoAccounts;

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  /// 시연용 빌드에서만 시연 패널을 켠다. 평소 앱에는 보이지 않는다
  static const demoMode = HomePage.demoBuild;

  // 시연 대본(docs/demo/play). 실행 파일 위치 → 현재 폴더 순서로 저장소를 찾는다. 없으면 시연 패널을 숨긴다
  String? demoRoot;
  List<DemoScript> demoScripts = const [];

  @override
  void initState() {
    super.initState();
    widget.controller.checkHost();
    if (!demoMode) return;
    try {
      demoRoot =
          findDemoRoot(File(Platform.resolvedExecutable).parent.path) ??
          findDemoRoot(Directory.current.path);
      if (demoRoot != null) demoScripts = loadDemoScripts(demoRoot!);
    } on Object {
      demoScripts = const []; // 시연 대본은 부가 기능이다. 못 읽어도 앱은 그대로
    }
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
          return Scaffold(
            body: Stack(
              children: [
                LoginPage(ctrl: ctrl, demoAccounts: widget.demoAccounts),
                Positioned(
                  top: 12,
                  right: 12,
                  child: ThemeToggle(mode: ctrl.theme),
                ),
              ],
            ),
          );
        }
        return Scaffold(
          body: Stack(
            children: [
              Positioned.fill(
                child: Row(
                  children: [
                    _Sidebar(ctrl: ctrl, onSettings: _settings),
                    VerticalDivider(width: 1, color: c.border),
                    Expanded(
                      child: switch (ctrl.view) {
                        Screen.home => HomeView(ctrl: ctrl, onSettings: _settings),
                        Screen.files => FilesView(ctrl: ctrl),
                        Screen.automation => AutomationPage(ctrl: ctrl.automation, reopened: ctrl.reopened),
                        Screen.office => OfficePage(
                          ctrl: ctrl.office,
                          onOpenDashboard: () => ctrl.show(Screen.automation),
                          onOpenIssue: (n, job, t) {
                            ctrl.automation
                                .requestOpen(number: n, job: job, title: t);
                            ctrl.show(Screen.automation);
                          },
                        ),
                        Screen.agents => PanelPage(
                          title: '에이전트',
                          child: AgentListCard(
                            ctrl: ctrl,
                            onSettings: _settings,
                          ),
                        ),
                        Screen.models => PanelPage(
                          title: '모델 관리',
                          child: ModelStatusCard(ctrl: ctrl, detailed: true),
                        ),
                        Screen.chat => Column(
                          children: [
                            _TopBar(ctrl: ctrl),
                            if (!ctrl.connected) _ConnectionBanner(ctrl: ctrl),
                            Expanded(
                              child: ChatView(
                                controller: ctrl,
                                onOpenSettings: _settings,
                              ),
                            ),
                            Center(
                              child: ConstrainedBox(
                                constraints: const BoxConstraints(
                                  maxWidth: maxContentWidth,
                                ),
                                child: Padding(
                                  padding: const EdgeInsets.fromLTRB(
                                    24,
                                    4,
                                    24,
                                    20,
                                  ),
                                  child: Composer(
                                    enabled: ctrl.canSend,
                                    hint: !ctrl.connected
                                        ? '호스트에 연결되지 않았어요'
                                        : ctrl.timeline.waitingApproval
                                        ? '위의 승인 요청에 먼저 답해 주세요'
                                        : ctrl.conversationId == null
                                        ? '프로젝트를 만들거나 골라 주세요'
                                        : ctrl.composerHint ??
                                              (ctrl.inTeamChat
                                                  ? '팀원에게 메시지 보내기 · @매니저로 매니저 부르기'
                                                  : '매니저에게 부탁하기'),
                                    onSend: ctrl.send,
                                    busy: ctrl.busy,
                                    onStop: ctrl.stopSending,
                                    onAttach: () async {
                                      final error = await ctrl.attachImages();
                                      if (error != null && context.mounted) {
                                        ScaffoldMessenger.of(context)
                                            .showSnackBar(
                                              SnackBar(content: Text(error)),
                                            );
                                      }
                                    },
                                    onAttachAudio: () async {
                                      final error = await ctrl.attachAudio();
                                      if (error != null && context.mounted) {
                                        ScaffoldMessenger.of(context)
                                            .showSnackBar(
                                              SnackBar(content: Text(error)),
                                            );
                                      }
                                    },
                                    attachments: ctrl.pendingAttachments,
                                    onRemoveAttachment: ctrl.removePending,
                                    draft: ctrl.draft,
                                    draftVersion: ctrl.draftVersion,
                                  ),
                                ),
                              ),
                            ),
                          ],
                        ),
                      },
                    ),
                  ],
                ),
              ),
              if (demoScripts.isNotEmpty && demoRoot != null)
                MovableDemoPanel(ctrl: ctrl, scripts: demoScripts, root: demoRoot!),
            ],
          ),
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
    final name = await showDialog<String>(
      context: context,
      builder: (_) => const _NewChannelDialog(),
    );
    if (name == null || name.trim().isEmpty) return;
    ctrl.projectId = projectId;
    final error = await ctrl.createChannel(name.trim());
    if (error != null && mounted) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(error)));
    }
  }

  Future<void> _project([Map<String, dynamic>? project]) => showDialog<bool>(
    context: context,
    builder: (_) => ProjectDialog(ctrl: ctrl, project: project),
  );

  Future<void> _tool(Map<String, dynamic> project) => showDialog<bool>(
    context: context,
    builder: (_) => ToolDialog(ctrl: ctrl, project: project),
  );

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final label = TextStyle(
      fontSize: 12,
      color: c.muted,
      fontWeight: FontWeight.w600,
    );
    final me = ctrl.me!;
    final usable = ctrl.connected && !ctrl.busy;
    return Container(
      width: 270,
      color: c.sidebar,
      padding: const EdgeInsets.fromLTRB(12, 16, 12, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.only(left: 4),
            child: Row(
              children: [
                Image.asset('assets/logo.png', width: 26, height: 26),
                const SizedBox(width: 8),
                Text.rich(
                  TextSpan(
                    children: [
                      TextSpan(
                        text: 'AI ',
                        style: TextStyle(color: c.text),
                      ),
                      TextSpan(
                        text: 'Agency',
                        style: TextStyle(color: c.accent),
                      ),
                    ],
                  ),
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(8, 10, 0, 12),
            child: Row(
              children: [
                Text(
                  me['name'] as String,
                  style: TextStyle(
                    fontSize: 19,
                    fontWeight: FontWeight.w800,
                    color: c.text,
                  ),
                ),
                const SizedBox(width: 8),
                RoleBadge(
                  role: me['role'] as String,
                  title: me['title'] as String?,
                ),
                const Spacer(),
                IconButton(
                  tooltip: '로그아웃 · 계정 바꾸기',
                  visualDensity: VisualDensity.compact,
                  iconSize: 18,
                  onPressed: ctrl.busy ? null : ctrl.signOut,
                  icon: Icon(Icons.swap_horiz, color: c.muted),
                ),
              ],
            ),
          ),
          Expanded(
            child: ListView(
              children: [
                _NavTile(
                  icon: Icons.home_outlined,
                  label: '홈',
                  selected: ctrl.view == Screen.home,
                  onTap: ctrl.showHome,
                ),
                ListenableBuilder(
                  listenable: ctrl.automation,
                  builder: (context, _) {
                    final auto = ctrl.automation;
                    if (!auto.available) return const SizedBox.shrink();
                    return _NavTile(
                      icon: Icons.play_circle_outline,
                      label: '자동화 작업',
                      selected: ctrl.view == Screen.automation,
                      onTap: () => ctrl.show(Screen.automation),
                      trailing: auto.running > 0
                          ? _RunningBadge(count: auto.running)
                          : auto.needsReview     // 볼 이슈나 main 으로 보낼 PR 이 남았다
                          ? Text('확인', style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w800, color: c.accent))
                          : null,
                    );
                  },
                ),
                ListenableBuilder(
                  listenable: ctrl.automation,
                  builder: (context, _) {
                    if (!ctrl.automation.available) return const SizedBox.shrink();
                    return _NavTile(
                      icon: Icons.apartment_outlined,
                      label: '사무실',
                      selected: ctrl.view == Screen.office,
                      onTap: () => ctrl.show(Screen.office),
                    );
                  },
                ),
                _NavTile(
                  icon: Icons.folder_open_outlined,
                  label: '파일 정리 · 검색',
                  selected: ctrl.view == Screen.files,
                  onTap: () => ctrl.show(Screen.files),
                ),
                _NavTile(
                  icon: Icons.smart_toy_outlined,
                  label: '에이전트',
                  selected: ctrl.view == Screen.agents,
                  onTap: () => ctrl.show(Screen.agents),
                ),
                _NavTile(
                  icon: Icons.tune,
                  label: '모델 관리',
                  selected: ctrl.view == Screen.models,
                  onTap: () {
                    ctrl.show(Screen.models);
                    ctrl.refreshStatus();
                  },
                ),
                _NavTile(
                  icon: Icons.settings_outlined,
                  label: '설정',
                  selected: false,
                  onTap: ctrl.connected ? widget.onSettings : null,
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(left: 8),
                      child: Text('내 대화', style: label),
                    ),
                    const Spacer(),
                    IconButton(
                      tooltip: '보관함',
                      visualDensity: VisualDensity.compact,
                      iconSize: 18,
                      onPressed: usable
                          ? () => showDialog<void>(context: context, builder: (_) => ArchiveDialog(ctrl: ctrl))
                          : null,
                      icon: Icon(Icons.inventory_2_outlined, color: c.muted),
                    ),
                    IconButton(
                      tooltip: '새 대화(프로젝트 밖)',
                      visualDensity: VisualDensity.compact,
                      iconSize: 18,
                      onPressed: usable ? () => ctrl.newPersonal() : null,
                      icon: Icon(Icons.add, color: c.muted),
                    ),
                  ],
                ),
                for (final conv in ctrl.personal.take(6))
                  _SidebarTile(
                    title: (conv['title'] as String?)?.isNotEmpty == true
                        ? conv['title'] as String
                        : '새 대화',
                    selected:
                        ctrl.view == Screen.chat &&
                        conv['id'] == ctrl.conversationId,
                    onTap: () => ctrl.open(conv['id'] as String),
                    trailing: PopupMenuButton<String>(
                      tooltip: '대화 메뉴',
                      iconSize: 18,
                      icon: Icon(Icons.more_horiz, color: c.muted),
                      onSelected: (_) => ctrl.archivePersonal(conv['id'] as String),
                      itemBuilder: (_) => const [PopupMenuItem(value: 'archive', child: Text('보관'))],
                    ),
                  ),
                const SizedBox(height: 8),
                Row(
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(left: 8),
                      child: Text('프로젝트', style: label),
                    ),
                    const Spacer(),
                    IconButton(
                      tooltip: '프로젝트 만들기',
                      visualDensity: VisualDensity.compact,
                      iconSize: 18,
                      onPressed: usable ? () => _project() : null,
                      icon: Icon(
                        Icons.create_new_folder_outlined,
                        color: c.muted,
                      ),
                    ),
                  ],
                ),
                if (ctrl.projects.isEmpty)
                  Padding(
                    padding: const EdgeInsets.all(8),
                    child: Text(
                      '속한 프로젝트가 없어요. 위의 버튼으로 만들어 보세요',
                      style: TextStyle(fontSize: 13, color: c.muted),
                    ),
                  ),
                for (final p in ctrl.projects)
                  ..._projectTiles(context, p, usable),
                if (ctrl.members.isNotEmpty) ...[
                  Padding(
                    padding: const EdgeInsets.fromLTRB(8, 20, 8, 6),
                    child: Text('구성원 · ${ctrl.project?['name']}', style: label),
                  ),
                  for (final m in ctrl.members)
                    _MemberTile(member: m, isMe: m['id'] == ctrl.meId),
                ],
              ],
            ),
          ),
          Divider(color: c.border),
          Row(
            children: [
              Expanded(child: _ModelMini(ctrl: ctrl)),
              ThemeToggle(mode: ctrl.theme),
            ],
          ),
        ],
      ),
    );
  }

  List<Widget> _projectTiles(
    BuildContext context,
    Map<String, dynamic> p,
    bool usable,
  ) {
    final c = context.colors;
    final id = p['id'] as String;
    final open = !folded.contains(id);
    final channels = (p['channels'] as List).cast<Map<String, dynamic>>();
    return [
      Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Row(
          children: [
            Expanded(
              child: InkWell(
                borderRadius: BorderRadius.circular(8),
                onTap: () =>
                    setState(() => open ? folded.add(id) : folded.remove(id)),
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 4,
                    vertical: 6,
                  ),
                  child: Row(
                    children: [
                      Icon(
                        open ? Icons.expand_more : Icons.chevron_right,
                        size: 18,
                        color: c.muted,
                      ),
                      const SizedBox(width: 2),
                      Flexible(
                        child: Text(
                          p['name'] as String,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w800,
                            color: c.text,
                          ),
                        ),
                      ),
                      const SizedBox(width: 6),
                      ToolChip(
                        connection: ctrl.myConnection(p),
                        onTap: usable ? () => _tool(p) : null,
                      ),
                    ],
                  ),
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
          ],
        ),
      ),
      if (open) ...[
        for (final ch in channels)
          _SidebarTile(
            title: '# ${ch['name']}',
            selected:
                ctrl.view == Screen.chat && ch['id'] == ctrl.conversationId,
            onTap: () => ctrl.open(ch['id'] as String, inProject: id),
          ),
        _SidebarTile(
          title: '+ 채널 추가',
          selected: false,
          muted: true,
          onTap: usable ? () => _addChannel(id) : null,
        ),
        _SidebarTile(
          title: '팀 채팅',
          icon: Icons.forum_outlined,
          selected:
              ctrl.view == Screen.chat &&
              p['team_chat_id'] == ctrl.conversationId,
          onTap: () => ctrl.open(p['team_chat_id'] as String, inProject: id),
        ),
      ],
    ];
  }
}

/// 왼쪽 위 메뉴(홈 · 에이전트 · 모델 관리 · 설정)
/// 사이드바의 도는 수. 도는 동안 점이 깜빡인다.
class _RunningBadge extends StatefulWidget {
  const _RunningBadge({required this.count});

  final int count;

  @override
  State<_RunningBadge> createState() => _RunningBadgeState();
}

class _RunningBadgeState extends State<_RunningBadge> with SingleTickerProviderStateMixin {
  late final AnimationController _blink = AnimationController(vsync: this, duration: const Duration(milliseconds: 1400));

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (MediaQuery.of(context).disableAnimations) {
      _blink.stop();
    } else if (!_blink.isAnimating) {
      _blink.repeat();
    }
  }

  @override
  void dispose() {
    _blink.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        BlinkDot(key: const Key('automation-running-dot'), animation: _blink, moving: true),
        const SizedBox(width: 6),
        Text('${widget.count}', style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w800, color: c.accent)),
      ],
    );
  }
}

class _NavTile extends StatelessWidget {
  const _NavTile({
    required this.icon,
    required this.label,
    required this.selected,
    required this.onTap,
    this.trailing,
  });

  final IconData icon;
  final String label;
  final bool selected;
  final VoidCallback? onTap;

  /// 줄 끝 표시(자동화 작업의 도는 수)
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return DecoratedBox(
      decoration: selected ? glass(context, radius: 10, tint: c.accent, shadow: false) : const BoxDecoration(),
      child: Material(
        color: Colors.transparent,
        borderRadius: BorderRadius.circular(10),
        child: InkWell(
          borderRadius: BorderRadius.circular(10),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 9),
            child: Row(
              children: [
                Icon(icon, size: 19, color: selected ? c.accent : c.muted),
                const SizedBox(width: 10),
                Text(
                  label,
                  style: TextStyle(
                    fontSize: 14.5,
                    color: c.text,
                    fontWeight: selected ? FontWeight.w800 : FontWeight.w600,
                  ),
                ),
                if (trailing != null) ...[const Spacer(), trailing!],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// 왼쪽 아래 «현재 모델 · 응답함/꺼짐». 누르면 모델 관리로
class _ModelMini extends StatelessWidget {
  const _ModelMini({required this.ctrl});

  final ChatController ctrl;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final model = (ctrl.status?['model'] as Map?)?.cast<String, dynamic>();
    final ok = model?['ok'] == true;
    return InkWell(
      borderRadius: BorderRadius.circular(8),
      onTap: () {
        ctrl.show(Screen.models);
        ctrl.refreshStatus();
      },
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('현재 모델', style: TextStyle(fontSize: 11.5, color: c.muted)),
            Text(
              model?['name'] as String? ??
                  (ctrl.checkingStatus ? '확인 중…' : '모델 없음'),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w700,
                color: c.text,
              ),
            ),
            if (model != null)
              Row(
                children: [
                  Container(
                    width: 7,
                    height: 7,
                    decoration: BoxDecoration(
                      color: ok ? const Color(0xFF2BB673) : c.danger,
                      shape: BoxShape.circle,
                    ),
                  ),
                  const SizedBox(width: 5),
                  Text(
                    ok ? '응답함' : '꺼짐',
                    style: TextStyle(
                      fontSize: 11.5,
                      color: ok ? const Color(0xFF2BB673) : c.danger,
                    ),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

class _SidebarTile extends StatelessWidget {
  const _SidebarTile({
    required this.title,
    required this.selected,
    required this.onTap,
    this.muted = false,
    this.icon,
    this.trailing,
  });

  final String title;
  final bool selected;
  final bool muted;
  final VoidCallback? onTap;

  /// 줄 끝 단추(내 대화의 ⋯ 메뉴)
  final Widget? trailing;

  /// 글자 앞 아이콘(팀 채팅). 이모지는 글꼴에 따라 네모로 보여서 아이콘을 쓴다
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return DecoratedBox(
      decoration: selected ? glass(context, radius: 8, shadow: false) : const BoxDecoration(),
      child: Material(
        color: Colors.transparent,
        borderRadius: BorderRadius.circular(8),
        child: InkWell(
          borderRadius: BorderRadius.circular(8),
          onTap: onTap,
          child: Padding(
            padding: EdgeInsets.fromLTRB(28, trailing == null ? 7 : 0, trailing == null ? 10 : 0, trailing == null ? 7 : 0),
            child: Row(
              children: [
                if (icon != null) ...[
                  Icon(icon, size: 16, color: c.muted),
                  const SizedBox(width: 6),
                ],
                Expanded(
                  child: Text(
                    title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 14,
                      color: muted ? c.muted : c.text,
                      fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
                    ),
                  ),
                ),
                ?trailing,
              ],
            ),
          ),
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
      child: Row(
        children: [
          Icon(Icons.person_outline, size: 17, color: c.muted),
          const SizedBox(width: 8),
          Flexible(
            child: Text(
              member['name'] as String,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 14, color: c.text),
            ),
          ),
          if (isMe) ...[
            const SizedBox(width: 4),
            Text('(나)', style: TextStyle(fontSize: 12, color: c.muted)),
          ],
          const Spacer(),
          if (member['tracker'] != null && member['tracker'] != 'none') ...[
            Text(
              toolNames[member['tracker']] ?? '',
              style: TextStyle(fontSize: 11, color: c.muted),
            ),
            const SizedBox(width: 6),
          ],
          RoleBadge(role: member['role'] as String),
        ],
      ),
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
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('취소'),
      ),
      FilledButton(
        onPressed: () => Navigator.pop(context, text.text),
        child: const Text('만들기'),
      ),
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
      child: Row(
        children: [
          if (ctrl.project != null && !ctrl.inPersonal)
            Text(
              '${ctrl.project!['name']}  ',
              style: TextStyle(
                fontSize: 14,
                color: c.muted,
                fontWeight: FontWeight.w600,
              ),
            ),
          if (ctrl.placeName != null)
            Padding(
              padding: const EdgeInsets.only(right: 16),
              child: Text(
                ctrl.placeName!,
                style: TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w800,
                  color: c.text,
                ),
              ),
            ),
          if (ctrl.presets.isNotEmpty)
            DropdownButtonHideUnderline(
              child: DropdownButton<String>(
                value: ctrl.presets.any((p) => p['id'] == ctrl.currentPresetId)
                    ? ctrl.currentPresetId
                    : null,
                borderRadius: BorderRadius.circular(10),
                style: TextStyle(
                  fontSize: 14,
                  color: c.text,
                  fontWeight: FontWeight.w600,
                ),
                dropdownColor: c.card,
                icon: Icon(Icons.expand_more, color: c.muted),
                items: [
                  for (final p in ctrl.presets)
                    DropdownMenuItem(
                      value: p['id'] as String,
                      child: Text('${p['name']} 모드'),
                    ),
                ],
                onChanged: ctrl.busy
                    ? null
                    : (id) => id == null ? null : ctrl.setPreset(id),
              ),
            ),
        ],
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
      child: Row(
        children: [
          Icon(Icons.link_off, size: 16, color: c.danger),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              ctrl.hostMessage ?? '호스트에 연결할 수 없음 — run_host.bat을 실행했는지 확인해 주세요',
              style: TextStyle(color: c.text, fontSize: 13),
            ),
          ),
          if (ctrl.hostLogTail != null)
            TextButton(
              onPressed: () => showDialog<void>(
                context: context,
                builder: (_) => AlertDialog(
                  title: const Text('호스트 기록'),
                  content: SizedBox(width: 640, child: SingleChildScrollView(child: SelectableText(ctrl.hostLogTail!))),
                ),
              ),
              child: const Text('자세히'),
            ),
          TextButton(
            onPressed: ctrl.checking ? null : ctrl.checkHost,
            child: Text(ctrl.checking ? '확인 중…' : '다시 시도'),
          ),
        ],
      ),
    );
  }
}
