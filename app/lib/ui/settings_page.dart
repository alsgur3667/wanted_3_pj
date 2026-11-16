import 'dart:async';

import 'package:flutter/material.dart';

import '../api/host_client.dart';
import '../platform/app_settings.dart';
import 'feedback_dialog.dart';
import '../platform/path_picker.dart';
import '../state/chat_controller.dart';
import 'automation/marks.dart';
import 'glass.dart';
import 'theme.dart';
import 'tools_section.dart';

/// 에이전트 설정. 화면을 에이전트마다 만들지 않는다 — 에이전트가 선언한
/// `settings` 스키마를 보고 폼을 그린다. 새 에이전트를 넣어도 이 파일은 그대로다.
class SettingsPage extends StatefulWidget {
  const SettingsPage({super.key, required this.client, required this.presetId, this.ctrl, this.app});

  final HostClient client;
  final String presetId;

  /// 로그인한 상태면 맨 위에 «내 작업 도구» 칸을 보인다
  final ChatController? ctrl;

  /// 이 PC 의 앱 설정(닫기 동작). 윈도우 앱에서만 넘긴다
  final AppSettings? app;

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
                _FeedbackEntry(client: widget.client),
                if (widget.app != null) _CloseSwitch(app: widget.app!),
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
/// 설정 맨 위 «의견 보내기»(11/16 공유용 배포본)
class _FeedbackEntry extends StatelessWidget {
  const _FeedbackEntry({required this.client});

  final HostClient client;

  @override
  Widget build(BuildContext context) => ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 16),
        leading: const Icon(Icons.feedback_outlined),
        title: const Text('의견 보내기'),
        subtitle: const Text('쓰면서 불편한 점 · 오류를 진단 정보와 함께 파일로 저장해 보내 주세요'),
        trailing: OutlinedButton(key: const Key('feedback-open'), onPressed: () => unawaited(showFeedbackDialog(context, client)), child: const Text('쓰기')),
      );
}

/// X 버튼 동작(11/13). 끄면(기본) 창만 숨기고 알림 영역에서 계속 돈다
class _CloseSwitch extends StatelessWidget {
  const _CloseSwitch({required this.app});

  final AppSettings app;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: app,
        builder: (context, _) => SwitchListTile(
          key: const Key('close-quits'),
          title: const Text('X 버튼을 누르면 완전히 종료'),
          subtitle: const Text('끄면(기본) 창을 닫아도 알림 영역에서 계속 돌아요. 켜면 닫을 때 완전히 종료할지 한 번 더 물어요. 완전히 종료하면 돌던 자동화 작업도 멈춰요'),
          value: app.closeQuits,
          onChanged: (v) => unawaited(app.setCloseQuits(v)),
        ),
      );
}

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
      decoration: glass(context, radius: 12, tint: c.danger, rim: c.danger.withValues(alpha: 0.4)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('불러오지 못한 에이전트', style: TextStyle(fontWeight: FontWeight.w700, color: c.danger)),
        const SizedBox(height: 6),
        for (final e in failures.entries)
          Text('${e.key}: ${e.value}', style: TextStyle(fontSize: 13, color: c.text)),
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
      decoration: glass(context, radius: 14),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Text(widget.agent['name'] as String, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
          if (missing.isNotEmpty) ...[
            const SizedBox(width: 8),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
              decoration: glass(context, radius: 20, tint: c.danger, shadow: false),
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
            id: key,
            label: s['label'] as String,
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
  const _FolderList({required this.id, required this.label, required this.folders, required this.onChanged});

  /// 설정 키(시험 · 찾기용 키에 쓴다)
  final String id;

  /// 선택 창 제목에 쓴다(«다룰 폴더 고르기»)
  final String label;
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

  /// 붙여 넣기 칸을 연 상태. 선택 창을 못 쓰는 PC 에서는 처음부터 연다
  bool pasting = !pathPicker.available;
  String? error;

  void _addPath(String raw) {
    final path = raw.trim().replaceAll('"', '');
    if (path.isEmpty || widget.folders.contains(path)) return;
    widget.onChanged([...widget.folders, path]);
  }

  void _add() {
    _addPath(input.text);
    input.clear();
  }

  /// 11/12: 윈도우 선택 창(win32 패키지, 개발자 모드 없이 빌드됨). 붙여 넣기는 링크로 남긴다
  Future<void> _pick() async {
    try {
      final path = await pathPicker.folder(title: '${widget.label} 고르기');
      if (path != null) _addPath(path);
      if (mounted) setState(() => error = null);
    } on Object catch (e) {
      if (mounted) setState(() => error = '폴더 선택 창을 열지 못했어요: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final f in widget.folders)
        Container(
          margin: const EdgeInsets.only(bottom: 6),
          padding: const EdgeInsets.only(left: 12),
          decoration: glass(context, radius: 8, shadow: false),
          child: Row(children: [
            Icon(Icons.folder_outlined, size: 16, color: c.muted),
            const SizedBox(width: 8),
            Expanded(child: Text(f, style: const TextStyle(fontSize: 13))),
            IconButton(
              tooltip: '빼기',
              icon: const Icon(Icons.close, size: 16),
              onPressed: () => widget.onChanged([...widget.folders]..remove(f)),
            ),
          ]),
        ),
      if (pathPicker.available)
        Wrap(spacing: 12, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
          OutlinedButton.icon(
            key: Key('folders-pick-${widget.id}'),
            onPressed: () => unawaited(_pick()),
            icon: const Icon(Icons.folder_open_outlined, size: 18),
            label: const Text('폴더 고르기'),
          ),
          if (!pasting) LinkText('경로 붙여 넣기', key: Key('folders-paste-${widget.id}'), size: 12, onTap: () => setState(() => pasting = true)),
        ]),
      if (error != null) Padding(padding: const EdgeInsets.only(top: 6), child: Text(error!, style: TextStyle(fontSize: 12.5, color: c.danger))),
      if (pasting) ...[
        if (pathPicker.available) const SizedBox(height: 8),
        _pasteRow(),
      ],
    ]);
  }

  Widget _pasteRow() => Row(children: [
        Expanded(
          child: TextField(
            key: Key('folders-input-${widget.id}'),
            controller: input,
            autofocus: pathPicker.available,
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
      ]);
}
