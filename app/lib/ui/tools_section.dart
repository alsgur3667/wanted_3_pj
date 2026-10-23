import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import 'theme.dart';
import 'tool_dialog.dart';

/// 설정 화면 맨 위의 «내 작업 도구» 칸. 10/22의 «팀 저장소» 칸처럼, 프로젝트마다 내가 쓰는
/// 도구(GitHub · Jira · Notion · Slack)와 연결 대상(저장소 · 프로젝트 키 · 데이터베이스 ID · 채널 ID)을 넣고 «연결»한다.
/// 토큰은 host/.env에만 둔다.
class ToolsSection extends StatelessWidget {
  const ToolsSection({super.key, required this.ctrl});

  final ChatController ctrl;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return ListenableBuilder(
      listenable: ctrl,
      builder: (context, _) => Container(
        margin: const EdgeInsets.only(bottom: 16),
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(14)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            const Text('내 작업 도구', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
            const SizedBox(width: 8),
            if (ctrl.me != null) Text('${ctrl.me!['name']} 님', style: TextStyle(fontSize: 12.5, color: c.muted)),
          ]),
          const SizedBox(height: 4),
          Text('프로젝트마다 할 일과 진행 보고를 남길 곳을 골라요. 토큰은 host/.env에 넣어요.',
              style: TextStyle(fontSize: 13, color: c.muted)),
          const SizedBox(height: 12),
          if (ctrl.projects.isEmpty) Text('속한 프로젝트가 없어요', style: TextStyle(fontSize: 13, color: c.muted)),
          for (final p in ctrl.projects) _ProjectTool(key: ValueKey(p['id']), ctrl: ctrl, project: p),
        ]),
      ),
    );
  }
}

class _ProjectTool extends StatefulWidget {
  const _ProjectTool({super.key, required this.ctrl, required this.project});

  final ChatController ctrl;
  final Map<String, dynamic> project;

  @override
  State<_ProjectTool> createState() => _ProjectToolState();
}

class _ProjectToolState extends State<_ProjectTool> {
  late final mine = widget.ctrl.myConnection(widget.project);
  late String tool = mine['tracker'] as String? ?? 'none';
  late final target = TextEditingController(text: mine['target'] as String? ?? '');
  String? message;
  bool failed = false;
  bool saving = false;

  @override
  void dispose() {
    target.dispose();
    super.dispose();
  }

  Map<String, dynamic>? get _info => widget.ctrl.trackers.where((t) => t['id'] == tool).firstOrNull;

  Future<void> _save() async {
    setState(() => saving = true);
    final error = await widget.ctrl.saveConnection(widget.project['id'] as String, tool, target.text.trim());
    if (!mounted) return;
    setState(() {
      saving = false;
      failed = error != null;
      message = error ??
          (tool == 'none'
              ? '연결을 껐어요'
              : _info?['ready'] == true
                  ? '연결됨 · ${toolNames[tool]} ${target.text.trim()}'
                  : '저장했어요 · host/.env에 ${toolNames[tool]} 토큰을 넣어야 읽고 쓸 수 있어요');
    });
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Padding(
      padding: const EdgeInsets.only(top: 10),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(widget.project['name'] as String, style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: c.text)),
        const SizedBox(height: 6),
        Row(children: [
          SizedBox(
            width: 160,
            child: DropdownButtonFormField<String>(
              isExpanded: true,
              initialValue: tool,
              decoration: const InputDecoration(border: OutlineInputBorder(), isDense: true),
              items: [
                for (final id in const ['github', 'jira', 'notion', 'slack', 'none'])
                  DropdownMenuItem(value: id, child: Text(toolNames[id]!)),
              ],
              onChanged: saving ? null : (v) => setState(() => tool = v ?? 'none'),
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: TextField(
              controller: target,
              enabled: tool != 'none',
              decoration: InputDecoration(
                labelText: tool == 'none' ? '연결 안 함' : '${toolNames[tool]} 연결 대상',
                hintText: _info?['hint'] as String? ?? '',
                border: const OutlineInputBorder(),
                isDense: true,
              ),
              onSubmitted: (_) => _save(),
            ),
          ),
          const SizedBox(width: 10),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: c.text, foregroundColor: c.background),
            onPressed: saving ? null : _save,
            child: const Text('연결'),
          ),
        ]),
        if (message != null)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(message!, style: TextStyle(fontSize: 12.5, color: failed ? c.danger : c.accent)),
          ),
      ]),
    );
  }
}
