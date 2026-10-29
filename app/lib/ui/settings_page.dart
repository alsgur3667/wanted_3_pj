import 'package:flutter/material.dart';

import '../api/host_client.dart';
import '../state/chat_controller.dart';
import 'theme.dart';
import 'tools_section.dart';

/// 에이전트 설정. 화면을 에이전트마다 만들지 않는다 — 에이전트가 선언한
/// `settings` 스키마를 보고 폼을 그린다. 새 에이전트를 넣어도 이 파일은 그대로다.
class SettingsPage extends StatefulWidget {
  const SettingsPage({super.key, required this.client, required this.presetId, this.ctrl});

  final HostClient client;
  final String presetId;

  /// 로그인한 상태면 맨 위에 «내 작업 도구» 칸을 보인다
  final ChatController? ctrl;

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  late Future<Map<String, dynamic>> future = widget.client.agents(widget.presetId);

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Scaffold(
      appBar: AppBar(
        backgroundColor: c.background,
        surfaceTintColor: Colors.transparent,
        title: const Text('설정', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 18)),
      ),
      body: FutureBuilder(
        future: future,
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('불러오지 못했다: ${snap.error}'));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final agents = (snap.data!['agents'] as List).cast<Map<String, dynamic>>();
          final failures = (snap.data!['failures'] as Map).cast<String, dynamic>();
          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 720),
              child: ListView(padding: const EdgeInsets.all(24), children: [
                if (widget.ctrl?.me != null) ToolsSection(ctrl: widget.ctrl!),
                if (widget.ctrl?.me != null) _TurnLogSwitch(ctrl: widget.ctrl!),
                if (widget.ctrl?.split == true) _SummarySwitch(ctrl: widget.ctrl!),
                if (failures.isNotEmpty) _Failures(failures),
                for (final agent in agents) _AgentSection(client: widget.client, agent: agent),
              ]),
            ),
          );
        },
      ),
    );
  }
}

/// 처리 기록 보기(시연용): 켜면 이 호스트를 쓰는 모두에게 답마다 처리 기록이 보인다
class _TurnLogSwitch extends StatelessWidget {
  const _TurnLogSwitch({required this.ctrl});

  final ChatController ctrl;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: ctrl,
        builder: (context, _) => SwitchListTile(
          title: const Text('처리 기록 보기'),
          subtitle: const Text('답마다 맡은 직원 · 단계, 모델을 부른 횟수, 쓴 토큰, 부른 도구를 한 줄로 보인다. 이 호스트를 쓰는 모두에게 보인다'),
          value: ctrl.turnLogOn,
          onChanged: (on) => ctrl.setTurnLog(on),
        ),
      );
}

/// 주소가 둘(팀 서버 · 내 PC)일 때만: 내 PC 의 정리 요약(숫자만)을 팀 서버에 올릴지
class _SummarySwitch extends StatelessWidget {
  const _SummarySwitch({required this.ctrl});

  final ChatController ctrl;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: ctrl,
        builder: (context, _) => SwitchListTile(
          title: const Text('정리 요약 보내기'),
          subtitle: const Text('파일 정리 · 대화의 횟수와 결과만 팀 서버에 보낸다. 파일 이름 · 경로 · 대화 내용은 보내지 않는다'),
          value: ctrl.localSummaryOn,
          onChanged: (on) => ctrl.setLocalSummary(on),
        ),
      );
}

class _Failures extends StatelessWidget {
  const _Failures(this.failures);
  final Map<String, dynamic> failures;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      margin: const EdgeInsets.only(bottom: 16),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: c.danger.withValues(alpha: 0.08),
        border: Border.all(color: c.danger.withValues(alpha: 0.4)),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('불러오지 못한 에이전트', style: TextStyle(fontWeight: FontWeight.w700, color: c.danger)),
        const SizedBox(height: 6),
        for (final e in failures.entries)
          SelectableText('${e.key}: ${e.value}', style: TextStyle(fontSize: 13, color: c.text)),
      ]),
    );
  }
}

class _AgentSection extends StatefulWidget {
  const _AgentSection({required this.client, required this.agent});

  final HostClient client;
  final Map<String, dynamic> agent;

  @override
  State<_AgentSection> createState() => _AgentSectionState();
}

class _AgentSectionState extends State<_AgentSection> {
  late Map<String, dynamic> values = Map.of(widget.agent['values'] as Map<String, dynamic>);
  late List<String> missing = (widget.agent['missing'] as List).cast<String>();
  String? message;
  bool error = false;
  bool saving = false;

  List<Map<String, dynamic>> get settings => (widget.agent['settings'] as List).cast<Map<String, dynamic>>();

  Future<void> _save() async {
    setState(() => saving = true);
    try {
      final saved = await widget.client.saveSettings(widget.agent['id'] as String, values);
      setState(() {
        missing = (saved['missing'] as List).cast<String>();
        message = '저장했어요';
        error = false;
      });
    } on HostException catch (e) {
      setState(() {
        message = e.message;
        error = true;
      });
    } finally {
      setState(() => saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      margin: const EdgeInsets.only(bottom: 16),
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(14)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Text(widget.agent['name'] as String, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
          if (missing.isNotEmpty) ...[
            const SizedBox(width: 8),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
              decoration: BoxDecoration(color: c.danger.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(20)),
              child: Text('설정 필요', style: TextStyle(fontSize: 11.5, color: c.danger, fontWeight: FontWeight.w600)),
            ),
          ],
        ]),
        const SizedBox(height: 4),
        Text(widget.agent['description'] as String, style: TextStyle(fontSize: 13, color: c.muted)),
        const SizedBox(height: 14),
        for (final s in settings) ...[_field(s), const SizedBox(height: 14)],
        Row(children: [
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: c.text, foregroundColor: c.background),
            onPressed: saving ? null : _save,
            child: const Text('저장'),
          ),
          const SizedBox(width: 12),
          if (message != null)
            Expanded(child: Text(message!, style: TextStyle(fontSize: 13, color: error ? c.danger : c.muted))),
        ]),
      ]),
    );
  }

  Widget _field(Map<String, dynamic> s) {
    final key = s['key'] as String;
    final label = '${s['label']}${s['required'] == true ? ' *' : ''}';
    final labelText = Text(label, style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600));
    switch (s['type']) {
      case 'bool':
        return SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: labelText,
          value: values[key] == true,
          onChanged: (v) => setState(() => values[key] = v),
        );
      case 'choice':
        return Row(children: [
          Expanded(child: labelText),
          DropdownButton<String>(
            value: values[key] as String?,
            items: [for (final ch in (s['choices'] as List).cast<String>()) DropdownMenuItem(value: ch, child: Text(ch))],
            onChanged: (v) => setState(() => values[key] = v),
          ),
        ]);
      case 'folders':
        return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          labelText,
          const SizedBox(height: 6),
          _FolderList(
            folders: ((values[key] as List?) ?? const []).cast<String>(),
            onChanged: (list) => setState(() => values[key] = list),
          ),
        ]);
      default:
        return TextFormField(
          initialValue: (values[key] ?? '') as String,
          decoration: InputDecoration(labelText: label, border: const OutlineInputBorder(), isDense: true),
          onChanged: (v) => values[key] = v,
        );
    }
  }
}

class _FolderList extends StatefulWidget {
  const _FolderList({required this.folders, required this.onChanged});

  final List<String> folders;
  final void Function(List<String>) onChanged;

  @override
  State<_FolderList> createState() => _FolderListState();
}

class _FolderListState extends State<_FolderList> {
  final input = TextEditingController();

  @override
  void dispose() {
    input.dispose();
    super.dispose();
  }

  void _add() {
    // ponytail: 경로 붙여넣기만 지원. 윈도우 개발자 모드를 켜면 file_selector로 폴더 선택 창을 붙인다
    final path = input.text.trim().replaceAll('"', '');
    if (path.isEmpty || widget.folders.contains(path)) return;
    widget.onChanged([...widget.folders, path]);
    input.clear();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final f in widget.folders)
        Container(
          margin: const EdgeInsets.only(bottom: 6),
          padding: const EdgeInsets.only(left: 12),
          decoration: BoxDecoration(color: c.background, borderRadius: BorderRadius.circular(8)),
          child: Row(children: [
            Icon(Icons.folder_outlined, size: 16, color: c.muted),
            const SizedBox(width: 8),
            Expanded(child: SelectableText(f, style: const TextStyle(fontSize: 13))),
            IconButton(
              tooltip: '빼기',
              icon: const Icon(Icons.close, size: 16),
              onPressed: () => widget.onChanged([...widget.folders]..remove(f)),
            ),
          ]),
        ),
      Row(children: [
        Expanded(
          child: TextField(
            controller: input,
            onSubmitted: (_) => _add(),
            style: const TextStyle(fontSize: 13),
            decoration: const InputDecoration(
              hintText: r'폴더 경로 붙여넣기 (예: C:\Users\나\Downloads)',
              border: OutlineInputBorder(),
              isDense: true,
            ),
          ),
        ),
        const SizedBox(width: 8),
        OutlinedButton(onPressed: _add, child: const Text('추가')),
      ]),
    ]);
  }
}
