import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import 'theme.dart';

const toolNames = {
  'none': '연결 안 함', 'github': 'GitHub', 'jira': 'Jira', 'notion': 'Notion', 'confluence': 'Confluence', 'slack': 'Slack',
};
const toolOrder = ['github', 'jira', 'notion', 'confluence', 'slack', 'none'];
const _toolIcons = {
  'github': Icons.code,
  'jira': Icons.view_kanban_outlined,
  'notion': Icons.article_outlined,
  'confluence': Icons.menu_book_outlined,
  'slack': Icons.tag,
  'none': Icons.link_off,
};
const _toolUses = {
  'github': '이슈 · 댓글',
  'jira': '작업 · 댓글',
  'notion': '데이터베이스 페이지',
  'confluence': '스페이스 페이지 · 댓글',
  'slack': '채널 메시지 · 스레드',
  'none': '앱 채널에만 남겨요',
};

/// «내 작업 도구» 고르기. 같은 프로젝트라도 사람마다 GitHub · Jira · Notion · Confluence · Slack 중 자기 도구를 고른다.
/// 연결 대상(저장소 · 프로젝트 키 · 데이터베이스 ID · 스페이스 키 · 채널 ID)만 받는다. 토큰은 설정 > 내 PC의 토큰이나 host/.env 에 둔다.
class ToolDialog extends StatefulWidget {
  const ToolDialog({super.key, required this.ctrl, required this.project});

  final ChatController ctrl;
  final Map<String, dynamic> project;

  @override
  State<ToolDialog> createState() => _ToolDialogState();
}

class _ToolDialogState extends State<ToolDialog> {
  late final mine = widget.ctrl.myConnection(widget.project);
  late String tool = mine['tracker'] as String? ?? 'none';
  late final target = TextEditingController(text: mine['target'] as String? ?? '');
  String? error;
  bool saving = false;

  @override
  void dispose() {
    target.dispose();
    super.dispose();
  }

  Map<String, dynamic>? get _info => widget.ctrl.trackers.where((t) => t['id'] == tool).firstOrNull;

  Future<void> _save() async {
    setState(() => saving = true);
    final message = await widget.ctrl.saveConnection(widget.project['id'] as String, tool, target.text.trim());
    if (!mounted) return;
    if (message == null) {
      Navigator.pop(context, true);
    } else {
      setState(() {
        error = message;
        saving = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final info = _info;
    return AlertDialog(
      title: Text('내 작업 도구 · ${widget.project['name']}'),
      content: SizedBox(
        width: 480,
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
          Text('매니저가 할 일과 진행 보고를 남길 곳이에요. 팀원마다 다른 도구를 써도 돼요.',
              style: TextStyle(fontSize: 13, color: c.muted)),
          const SizedBox(height: 14),
          Wrap(spacing: 10, runSpacing: 10, children: [
            for (final id in toolOrder)
              _ToolCard(
                id: id,
                selected: tool == id,
                ready: widget.ctrl.trackers.where((t) => t['id'] == id).firstOrNull?['ready'] == true,
                onTap: () => setState(() => tool = id),
              ),
          ]),
          if (tool != 'none') ...[
            const SizedBox(height: 16),
            TextField(
              controller: target,
              decoration: InputDecoration(
                labelText: '${toolNames[tool]} 연결 대상',
                hintText: info?['hint'] as String? ?? '',
                border: const OutlineInputBorder(),
                isDense: true,
              ),
            ),
            if (info?['ready'] != true)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text('설정 > 내 PC의 토큰이나 host/.env 에 ${toolNames[tool]} 토큰을 넣어야 실제로 읽고 쓸 수 있어요',
                    style: TextStyle(fontSize: 12.5, color: c.danger)),
              ),
          ],
          if (error != null) ...[
            const SizedBox(height: 10),
            Text(error!, style: TextStyle(color: c.danger, fontSize: 13)),
          ],
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('취소')),
        FilledButton(onPressed: saving ? null : _save, child: const Text('저장')),
      ],
    );
  }
}

class _ToolCard extends StatelessWidget {
  const _ToolCard({required this.id, required this.selected, required this.ready, required this.onTap});

  final String id;
  final bool selected;
  final bool ready;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final tone = selected ? c.accent : c.border;
    return Material(
      color: selected ? c.accent.withValues(alpha: 0.10) : c.card,
      borderRadius: BorderRadius.circular(12),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: onTap,
        child: Container(
          width: 150,
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(border: Border.all(color: tone, width: selected ? 2 : 1), borderRadius: BorderRadius.circular(12)),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Icon(_toolIcons[id], size: 18, color: selected ? c.accent : c.muted),
              const SizedBox(width: 6),
              Flexible(
                child: Text(toolNames[id]!,
                    overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 14, fontWeight: FontWeight.w800, color: c.text)),
              ),
            ]),
            const SizedBox(height: 4),
            Text(_toolUses[id]!, style: TextStyle(fontSize: 11.5, color: c.muted)),
            if (id != 'none' && !ready)
              Text('토큰 없음', style: TextStyle(fontSize: 11, color: c.danger, fontWeight: FontWeight.w600)),
          ]),
        ),
      ),
    );
  }
}

/// 사이드바 · 구성원 목록의 작은 도구 표시. «GitHub», «Slack 설정 필요», «연결 안 함»
class ToolChip extends StatelessWidget {
  const ToolChip({super.key, required this.connection, this.onTap});

  final Map<String, dynamic> connection;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final kind = connection['tracker'] as String? ?? 'none';
    final target = connection['target'] as String? ?? '';
    final ready = kind != 'none' && target.isNotEmpty;
    final text = kind == 'none' ? '도구 고르기' : ready ? toolNames[kind]! : '${toolNames[kind]} 설정 필요';
    final tone = ready ? c.accent : c.muted;
    final chip = Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
      decoration: BoxDecoration(border: Border.all(color: tone.withValues(alpha: 0.5)), borderRadius: BorderRadius.circular(6)),
      child: Text(text, style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: tone)),
    );
    return Tooltip(
      message: ready ? '${toolNames[kind]} $target' : '눌러서 내 작업 도구를 골라요',
      child: onTap == null ? chip : InkWell(borderRadius: BorderRadius.circular(6), onTap: onTap, child: chip),
    );
  }
}
