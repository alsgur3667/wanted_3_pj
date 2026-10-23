import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import 'theme.dart';

/// 프로젝트 만들기 · 고치기. 이름, 작업 보관소(GitHub · Notion · Jira), 연결 대상, 구성원, 팀 지침.
/// 토큰은 여기서 받지 않는다(host/.env에만 둔다).
class ProjectDialog extends StatefulWidget {
  const ProjectDialog({super.key, required this.ctrl, this.project});

  final ChatController ctrl;

  /// 고칠 프로젝트. null이면 새로 만든다
  final Map<String, dynamic>? project;

  @override
  State<ProjectDialog> createState() => _ProjectDialogState();
}

class _ProjectDialogState extends State<ProjectDialog> {
  late final name = TextEditingController(text: widget.project?['name'] as String? ?? '');
  late final target = TextEditingController(text: widget.project?['target'] as String? ?? '');
  late final guide = TextEditingController(text: widget.project?['guide'] as String? ?? '');
  late String tracker = widget.project?['tracker'] as String? ?? 'none';
  late final Set<String> members = {
    ...(((widget.project?['members'] as List?) ?? const []).map((m) => (m as Map)['id'] as String)),
    if (widget.ctrl.meId != null) widget.ctrl.meId!,
  };
  String? error;
  bool saving = false;

  @override
  void dispose() {
    name.dispose();
    target.dispose();
    guide.dispose();
    super.dispose();
  }

  Map<String, dynamic>? get _kind => widget.ctrl.trackers.where((t) => t['id'] == tracker).firstOrNull;

  Future<void> _save() async {
    setState(() => saving = true);
    final message = await widget.ctrl.saveProject({
      'name': name.text.trim(),
      'tracker': tracker,
      'target': tracker == 'none' ? '' : target.text.trim(),
      'guide': guide.text.trim(),
      'members': members.toList(),
    }, id: widget.project?['id'] as String?);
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
    final kind = _kind;
    final editing = widget.project != null;
    return AlertDialog(
      title: Text(editing ? '프로젝트 설정' : '프로젝트 만들기'),
      content: SizedBox(
        width: 460,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            TextField(
              controller: name,
              autofocus: !editing,
              maxLength: 30,
              decoration: const InputDecoration(labelText: '프로젝트 이름', hintText: '예: 쇼핑앱'),
            ),
            const SizedBox(height: 8),
            DropdownButtonFormField<String>(
              initialValue: tracker,
              decoration: const InputDecoration(labelText: '작업 보관소'),
              items: [
                for (final t in widget.ctrl.trackers)
                  DropdownMenuItem(
                    value: t['id'] as String,
                    child: Text(t['ready'] == true ? t['name'] as String : '${t['name']} (토큰 없음)'),
                  ),
              ],
              onChanged: (v) => setState(() => tracker = v ?? 'none'),
            ),
            if (tracker != 'none') ...[
              const SizedBox(height: 8),
              TextField(
                controller: target,
                decoration: InputDecoration(labelText: '연결 대상', hintText: kind?['hint'] as String? ?? ''),
              ),
              if (kind?['ready'] != true)
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text('host/.env에 ${kind?['name']} 토큰을 넣어야 읽고 쓸 수 있어요',
                      style: TextStyle(fontSize: 12.5, color: c.danger)),
                ),
            ],
            const SizedBox(height: 16),
            Text('구성원', style: TextStyle(fontSize: 12.5, color: c.muted, fontWeight: FontWeight.w600)),
            const SizedBox(height: 6),
            Wrap(spacing: 8, runSpacing: 6, children: [
              for (final a in widget.ctrl.accounts)
                FilterChip(
                  label: Text('${a['name']} · ${a['role'] == 'dev' ? '개발자' : '비개발자'}'),
                  selected: members.contains(a['id']),
                  // 나는 빼지 않는다(만든 · 고친 사람은 늘 구성원)
                  onSelected: a['id'] == widget.ctrl.meId
                      ? null
                      : (on) => setState(() => on ? members.add(a['id'] as String) : members.remove(a['id'])),
                ),
            ]),
            const SizedBox(height: 12),
            TextField(
              controller: guide,
              minLines: 2,
              maxLines: 4,
              decoration: const InputDecoration(labelText: '팀 지침 (선택)', hintText: '예: 답은 짧게, 이슈 제목은 [화면] 문제 형식'),
            ),
            if (error != null) ...[
              const SizedBox(height: 10),
              Text(error!, style: TextStyle(color: c.danger, fontSize: 13)),
            ],
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('취소')),
        FilledButton(onPressed: saving ? null : _save, child: Text(editing ? '저장' : '만들기')),
      ],
    );
  }
}
