import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import 'theme.dart';
import 'tool_dialog.dart';

/// 설정 화면 맨 위의 «작업 도구» 칸.
/// 1) 프로젝트마다 팀원 각자가 연결한 도구 목록(구성원 · 직군 · 도구 · 연결 대상). 내 줄만 바꾸고 연결을 확인한다.
/// 2) 내 PC의 토큰: 도구별 입력칸. 호스트가 윈도우 자격 증명 관리자에 두고, 비밀값은 다시 보여 주지 않는다.
class ToolsSection extends StatefulWidget {
  const ToolsSection({super.key, required this.ctrl});

  final ChatController ctrl;

  @override
  State<ToolsSection> createState() => _ToolsSectionState();
}

class _ToolsSectionState extends State<ToolsSection> {
  @override
  void initState() {
    super.initState();
    widget.ctrl.loadCredentials();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final ctrl = widget.ctrl;
    return ListenableBuilder(
      listenable: ctrl,
      builder: (context, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        _Card(children: [
          const Text('팀의 작업 도구', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
          const SizedBox(height: 4),
          Text('팀원마다 자기가 쓰는 도구를 연결해요. 매니저는 각자의 도구에 각자의 말로 남겨요.',
              style: TextStyle(fontSize: 13, color: c.muted)),
          if (ctrl.projects.isEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Text('속한 프로젝트가 없어요', style: TextStyle(fontSize: 13, color: c.muted)),
            ),
          for (final p in ctrl.projects) _ProjectTable(key: ValueKey(p['id']), ctrl: ctrl, project: p),
        ]),
        _Card(children: [_CredentialList(ctrl: ctrl)]),
      ]),
    );
  }
}

class _Card extends StatelessWidget {
  const _Card({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      margin: const EdgeInsets.only(bottom: 16),
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(14)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
    );
  }
}

/// 한 프로젝트의 구성원별 연결 줄
class _ProjectTable extends StatefulWidget {
  const _ProjectTable({super.key, required this.ctrl, required this.project});

  final ChatController ctrl;
  final Map<String, dynamic> project;

  @override
  State<_ProjectTable> createState() => _ProjectTableState();
}

class _ProjectTableState extends State<_ProjectTable> {
  String? message;
  bool ok = false;
  bool checking = false;

  Future<void> _check() async {
    setState(() => checking = true);
    final (good, text) = await widget.ctrl.checkConnection(widget.project['id'] as String);
    if (!mounted) return;
    setState(() {
      checking = false;
      ok = good;
      message = text;
    });
  }

  Future<void> _change() async {
    final changed = await showDialog<bool>(context: context, builder: (_) => ToolDialog(ctrl: widget.ctrl, project: widget.project));
    if (changed == true && mounted) setState(() => message = null);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final members = (widget.project['members'] as List).cast<Map<String, dynamic>>();
    return Padding(
      padding: const EdgeInsets.only(top: 16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(widget.project['name'] as String, style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: c.text)),
        const SizedBox(height: 6),
        for (final m in members) _row(context, m),
        if (message != null)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(message!, style: TextStyle(fontSize: 12.5, color: ok ? c.accent : c.danger)),
          ),
      ]),
    );
  }

  Widget _row(BuildContext context, Map<String, dynamic> m) {
    final c = context.colors;
    final mine = m['id'] == widget.ctrl.meId;
    final kind = m['tracker'] as String? ?? 'none';
    final target = m['target'] as String? ?? '';
    final role = (m['title'] as String?)?.isNotEmpty == true ? m['title'] as String : (m['role'] == 'dev' ? '개발' : '비개발');
    final muted = TextStyle(fontSize: 13, color: c.muted);
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 10),
      margin: const EdgeInsets.only(bottom: 4),
      decoration: BoxDecoration(
        color: mine ? c.accent.withValues(alpha: 0.06) : null,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(children: [
        SizedBox(
          width: 120,
          child: Text(mine ? '${m['name']} (나)' : m['name'] as String,
              style: TextStyle(fontSize: 13.5, fontWeight: mine ? FontWeight.w700 : FontWeight.w500, color: c.text)),
        ),
        SizedBox(width: 60, child: Text(role, style: muted)),
        SizedBox(width: 110, child: Text(toolNames[kind] ?? kind, style: TextStyle(fontSize: 13.5, color: c.text))),
        Expanded(
          child: Text(
            kind == 'none' ? '-' : (target.isEmpty ? '연결 대상 없음' : target),
            style: kind != 'none' && target.isEmpty ? TextStyle(fontSize: 13, color: c.danger) : muted,
            overflow: TextOverflow.ellipsis,
          ),
        ),
        if (mine) ...[
          OutlinedButton(onPressed: _change, child: const Text('바꾸기')),
          const SizedBox(width: 6),
          OutlinedButton(onPressed: checking || kind == 'none' ? null : _check, child: const Text('연결 확인')),
        ],
      ]),
    );
  }
}

/// 내 PC의 토큰: 도구마다 한 줄(저장됨 · host/.env · 없음)과 넣기 버튼
class _CredentialList extends StatelessWidget {
  const _CredentialList({required this.ctrl});

  final ChatController ctrl;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final creds = ctrl.credentials;
    final writable = creds?['writable'] == true;
    final kinds = (creds?['kinds'] as Map?)?.cast<String, dynamic>() ?? const {};
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Text('내 PC의 토큰', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
      const SizedBox(height: 4),
      Text(
        writable
            ? '윈도우 자격 증명 관리자에 저장해요. 저장한 토큰은 다시 보여 주지 않아요. Jira와 Confluence는 같은 아틀라시안 계정을 써요.'
            : '이 호스트에서는 앱으로 토큰을 넣을 수 없어요. host/.env 에 넣어 주세요.',
        style: TextStyle(fontSize: 13, color: c.muted),
      ),
      const SizedBox(height: 8),
      for (final id in toolOrder.where(kinds.containsKey))
        _CredentialRow(ctrl: ctrl, kind: id, fields: (kinds[id] as List).cast<Map<String, dynamic>>(), writable: writable),
    ]);
  }
}

class _CredentialRow extends StatelessWidget {
  const _CredentialRow({required this.ctrl, required this.kind, required this.fields, required this.writable});

  final ChatController ctrl;
  final String kind;
  final List<Map<String, dynamic>> fields;
  final bool writable;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final all = fields.every((f) => f['saved'] == true);
    final fromEnv = all && fields.every((f) => f['source'] == 'env');
    final some = fields.any((f) => f['saved'] == true);
    final state = all ? (fromEnv ? 'host/.env' : '저장됨') : (some ? '일부만 있음' : '없음');
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(children: [
        SizedBox(width: 120, child: Text(toolNames[kind]!, style: TextStyle(fontSize: 13.5, color: c.text))),
        Expanded(child: Text(state, style: TextStyle(fontSize: 13, color: all ? c.accent : c.muted))),
        if (writable)
          TextButton(
            onPressed: () => showDialog<void>(
                context: context, builder: (_) => _CredentialDialog(ctrl: ctrl, kind: kind, fields: fields)),
            child: Text(some ? '바꾸기' : '넣기'),
          ),
      ]),
    );
  }
}

class _CredentialDialog extends StatefulWidget {
  const _CredentialDialog({required this.ctrl, required this.kind, required this.fields});

  final ChatController ctrl;
  final String kind;
  final List<Map<String, dynamic>> fields;

  @override
  State<_CredentialDialog> createState() => _CredentialDialogState();
}

class _CredentialDialogState extends State<_CredentialDialog> {
  // 비밀이 아닌 칸(주소 · 이메일)은 지금 값을 채워 두고, 비밀 칸은 비워 둔다(비워 두면 그대로 둔다)
  late final inputs = {
    for (final f in widget.fields) f['key'] as String: TextEditingController(text: f['secret'] == true ? '' : f['value'] as String? ?? ''),
  };
  String? error;
  bool saving = false;

  @override
  void dispose() {
    for (final t in inputs.values) {
      t.dispose();
    }
    super.dispose();
  }

  Future<void> _save({bool clear = false}) async {
    setState(() => saving = true);
    final values = <String, String>{};
    for (final f in widget.fields) {
      final key = f['key'] as String;
      final text = inputs[key]!.text.trim();
      if (clear) {
        values[key] = '';
      } else if (text.isNotEmpty || f['secret'] != true) {
        values[key] = text;   // 비밀 칸을 비워 두면 보내지 않는다(기존 값 유지)
      }
    }
    final message = await widget.ctrl.saveCredentials(widget.kind, values);
    if (!mounted) return;
    if (message == null) {
      Navigator.pop(context);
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
    return AlertDialog(
      title: Text('${toolNames[widget.kind]} 토큰'),
      content: SizedBox(
        width: 480,
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
          for (final f in widget.fields)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: TextField(
                controller: inputs[f['key']],
                obscureText: f['secret'] == true,
                decoration: InputDecoration(
                  labelText: f['label'] as String,
                  hintText: f['secret'] == true && f['saved'] == true ? '저장됨 · 바꿀 때만 넣어요' : null,
                  border: const OutlineInputBorder(),
                  isDense: true,
                ),
              ),
            ),
          if (error != null) Text(error!, style: TextStyle(color: c.danger, fontSize: 13)),
        ]),
      ),
      actions: [
        TextButton(onPressed: saving ? null : () => _save(clear: true), child: const Text('지우기')),
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('취소')),
        FilledButton(onPressed: saving ? null : _save, child: const Text('저장')),
      ],
    );
  }
}
