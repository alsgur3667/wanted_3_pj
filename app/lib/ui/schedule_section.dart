import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';

import '../api/host_client.dart';
import '../state/chat_controller.dart';
import 'theme.dart';

/// 홈의 "프로젝트 일정" 칸. 원본은 GitHub 마일스톤 하나이고, 글(이름 · 마감 · 배지 · 상태)은 호스트가
/// 내 역할 말투로 만들어 준다. 여기서는 그대로 그리기만 한다. 개발자와 비개발자는 같은 숫자를 다르게 본다.
class ScheduleSection extends StatefulWidget {
  const ScheduleSection({super.key, required this.ctrl, this.onSettings});

  final ChatController ctrl;

  /// 토큰 · 권한 오류일 때 "설정 열기"
  final VoidCallback? onSettings;

  @override
  State<ScheduleSection> createState() => _ScheduleSectionState();
}

class _ScheduleSectionState extends State<ScheduleSection> {
  /// 지금 보이는 일정이 누구의 어느 프로젝트 것인지(계정이나 프로젝트가 바뀌면 다시 읽는다)
  String? _key;
  Map<String, dynamic>? _data;
  String? _failure;
  bool _retried = false;
  Timer? _retry;

  ChatController get ctrl => widget.ctrl;

  @override
  void dispose() {
    _retry?.cancel();
    super.dispose();
  }

  Future<void> _load(String key, String projectId) async {
    try {
      final data = await ctrl.client.schedule(projectId);
      if (!mounted || key != _key) return;
      setState(() {
        _data = data;
        _failure = null;
      });
      // 쉬운 제목을 호스트가 만드는 중이면 5초 뒤 한 번만 다시 읽는다. 그때도 덜 됐으면 다음에 홈에 올 때 보인다
      if (data['plain_pending'] == true && !_retried) {
        _retried = true;
        _retry = Timer(const Duration(seconds: 5), () => _load(key, projectId));
      }
    } on Object catch (e) {
      // 일정 칸은 홈의 일부다. 못 읽어도 홈은 그대로 두고 이유만 보인다
      if (!mounted || key != _key) return;
      setState(() => _failure = e is HostException ? e.message : '일정을 읽지 못했어요. 호스트 연결을 확인해 주세요');
    }
  }

  @override
  Widget build(BuildContext context) {
    final projectId = ctrl.project?['id'] as String?;
    if (projectId == null) return const SizedBox.shrink();
    final key = '${ctrl.meId}|$projectId';
    if (key != _key) {
      _key = key;
      _data = null;
      _failure = null;
      _retried = false;
      _retry?.cancel();
      _load(key, projectId);
    }
    final c = context.colors;
    final dev = ctrl.me?['role'] == 'dev';
    final data = _data;
    final milestones = ((data?['milestones'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final message = data?['message'] as String?;
    return Padding(
      padding: const EdgeInsets.only(top: 32),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // 제목 줄. 일정이 있으면 오른쪽에 "새 일정"(없을 때는 안내 아래에 같은 버튼)
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Text('프로젝트 일정', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: c.text)),
              if (dev && milestones.isNotEmpty) ...[
                const SizedBox(width: 10),
                Text('GitHub 마일스톤 · 열린 것 ${milestones.length}개', style: TextStyle(fontSize: 13, color: c.muted)),
              ],
              const Spacer(),
              if (_failure == null && message == null && milestones.isNotEmpty) _newButton(key, projectId),
            ],
          ),
          const SizedBox(height: 10),
          if (_failure != null)
            _note(c, _failure!)
          else if (data == null)
            _note(c, '일정을 불러오는 중…')
          else if (message != null) ...[
            _note(c, message),
            if (data['error'] == true && widget.onSettings != null) ...[
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: widget.onSettings,
                icon: const Icon(Icons.settings_outlined, size: 16),
                label: const Text('설정 열기'),
              ),
            ],
          ] else if (milestones.isEmpty) ...[
            _note(c, '아직 일정이 없어요'),
            const SizedBox(height: 8),
            _newButton(key, projectId),
          ] else
            for (final m in milestones)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: _MilestoneCard(
                  key: ValueKey('$key|${m['number']}'),
                  milestone: m,
                  dev: dev,
                  nameOf: ctrl.accountName,
                  open: (dialog) => _open(key, projectId, dialog),
                  client: ctrl.client,
                  projectId: projectId,
                ),
              ),
        ],
      ),
    );
  }

  Widget _note(AppColors c, String text) => Text(text, style: TextStyle(fontSize: 14, color: c.muted));

  /// 입력창 · 순서 창을 띄운다. 창이 true로 닫히면(저장 성공) GitHub에서 다시 읽는다
  Future<void> _open(String key, String projectId, Widget dialog) async {
    final saved = await showDialog<bool>(context: context, builder: (_) => dialog);
    if (saved == true && mounted && key == _key) await _load(key, projectId);
  }

  Widget _newButton(String key, String projectId) => TextButton.icon(
        onPressed: () => _open(key, projectId, _ScheduleDialog(client: ctrl.client, projectId: projectId)),
        icon: const Icon(Icons.add, size: 16),
        label: const Text('새 일정'),
      );
}

/// 일정 하나. 남은 할 일은 3개까지 보이고, 넘으면 "N개 더 보기"로 펼친다
class _MilestoneCard extends StatefulWidget {
  const _MilestoneCard({
    super.key,
    required this.milestone,
    required this.dev,
    required this.nameOf,
    required this.open,
    required this.client,
    required this.projectId,
  });

  final Map<String, dynamic> milestone;
  final bool dev;

  /// GitHub 로그인 → 앱 계정 이름(못 바꾸면 로그인 그대로)
  final String Function(String login) nameOf;

  /// 고치기 · 할 일 넣기 · 순서 정하기 창을 띄운다(저장되면 칸이 다시 읽는다)
  final Future<void> Function(Widget dialog) open;
  final HostClient client;
  final String projectId;

  @override
  State<_MilestoneCard> createState() => _MilestoneCardState();
}

class _MilestoneCardState extends State<_MilestoneCard> {
  static const shown = 3;
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final m = widget.milestone;
    final dev = widget.dev;
    final client = widget.client;
    final projectId = widget.projectId;
    final closed = m['closed'] as int;
    final total = m['total'] as int;
    final left = total - closed;
    // 마감이 가깝거나 지났다(호스트가 "진행 중"이 아닌 배지를 붙였다)
    final urgent = m['badge'] != '진행 중';
    final items = ((m['items'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final visible = _expanded ? items : items.take(shown).toList();
    final more = items.length - visible.length;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: c.card,
        border: Border.all(color: c.border),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // 이름 줄. 오른쪽에 마감 표시와 "고치기" · "할 일 넣기" · "순서 정하기"
          Row(
            children: [
              Expanded(
                child: Text(
                  m['title'] as String,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: c.text),
                ),
              ),
              const SizedBox(width: 8),
              if (dev)
                Text(
                  m['due_text'] as String,
                  style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                    color: urgent ? c.danger : c.muted,
                  ),
                )
              else
                _Badge(text: m['badge'] as String, urgent: urgent),
              const SizedBox(width: 8),
              _action('고치기', () => _ScheduleDialog(client: client, projectId: projectId, milestone: m)),
              _action('할 일 넣기',
                  () => _AddItemsDialog(client: client, projectId: projectId, number: m['number'] as int, dev: dev)),
              _action('순서 정하기', () => _OrderDialog(client: client, projectId: projectId, milestone: m, dev: dev)),
            ],
          ),
          if (!dev) ...[
            const SizedBox(height: 4),
            Wrap(
              children: [
                Text(m['due_text'] as String, style: TextStyle(fontSize: 13, color: c.muted)),
                Text(' · ', style: TextStyle(fontSize: 13, color: c.muted)),
                Text(m['status'] as String? ?? '', style: TextStyle(fontSize: 13, color: c.text)),
              ],
            ),
          ],
          const SizedBox(height: 10),
          ClipRRect(
            borderRadius: BorderRadius.circular(4),
            child: LinearProgressIndicator(
              value: total == 0 ? 0 : closed / total,
              minHeight: 6,
              color: c.accent,
              backgroundColor: c.border,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            dev ? '닫힘 $closed · 열림 $left (${m['percent']}%)' : '할 일 $total개 중 $closed개 끝남 · $left개 남음',
            style: TextStyle(fontSize: 12.5, color: c.muted),
          ),
          if (items.isNotEmpty) ...[
            const SizedBox(height: 10),
            if (!dev)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Text('먼저 할 일', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: c.text)),
              ),
            for (final i in visible) dev ? _devItem(c, i) : _plainItem(c, i),
            if (more > 0)
              TextButton(
                onPressed: () => setState(() => _expanded = true),
                style: TextButton.styleFrom(padding: EdgeInsets.zero, visualDensity: VisualDensity.compact),
                child: Text('$more개 더 보기'),
              ),
          ],
          if (dev && m['url'] is String) ...[
            const SizedBox(height: 6),
            TextButton.icon(
              onPressed: () => unawaited(_openInBrowser(m['url'] as String)),
              style: TextButton.styleFrom(padding: EdgeInsets.zero, visualDensity: VisualDensity.compact),
              icon: const Icon(Icons.open_in_new, size: 15),
              label: const Text('GitHub에서 열기'),
            ),
          ],
        ],
      ),
    );
  }

  Widget _action(String label, Widget Function() dialog) => TextButton(
        onPressed: () => widget.open(dialog()),
        style: TextButton.styleFrom(visualDensity: VisualDensity.compact),
        child: Text(label),
      );

  /// 개발자: 앞에 우선순위 숫자, `#14 제목 · 담당`
  Widget _devItem(AppColors c, Map<String, dynamic> i) {
    final login = i['assignee'] as String?;
    final who = login == null ? '담당 없음' : widget.nameOf(login);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 20,
            child: Text(
              i['priority'] == null ? '' : '${i['priority']}',
              style: TextStyle(fontSize: 13, fontWeight: FontWeight.w800, color: c.accent),
            ),
          ),
          Expanded(
            child: Text('#${i['number']} ${i['title']} · $who', style: TextStyle(fontSize: 13.5, color: c.text)),
          ),
        ],
      ),
    );
  }

  /// 비개발자: 쉬운 말 제목 + 맡은 사람. 번호는 보이지 않는다
  Widget _plainItem(AppColors c, Map<String, dynamic> i) {
    final login = i['assignee'] as String?;
    final who = login == null ? '(아직 맡은 사람 없음)' : '(${widget.nameOf(login)}님이 맡음)';
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(width: 14, child: Text('·', style: TextStyle(fontSize: 13.5, color: c.muted))),
          Expanded(child: Text('${i['title']} $who', style: TextStyle(fontSize: 13.5, color: c.text))),
        ],
      ),
    );
  }
}

/// 비개발자 마감 배지. 마감이 가깝거나 지났으면 붉게
class _Badge extends StatelessWidget {
  const _Badge({required this.text, required this.urgent});

  final String text;
  final bool urgent;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final tone = urgent ? c.danger : c.muted;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(
        color: tone.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(text, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: tone)),
    );
  }
}

/// 쓰기 실패 이유. 호스트가 준 `detail`이 있으면 그대로, 연결이 안 되면 안내 문장
String _reason(Object e, String fallback) => e is HostException ? e.message : fallback;

const _saveFailed = '저장하지 못했어요. 호스트 연결을 확인해 주세요';
const _noSuggestion = '제안을 만들지 못했어요. 직접 순서를 정할 수 있어요.';

/// 할 일 한 줄 이름. 개발자는 `#14 제목`, 비개발자는 (호스트가 쉬운 말로 바꾼) 제목만. 번호는 보이지 않는다
String _itemLabel(Map<String, dynamic> i, bool dev) => dev ? '#${i['number']} ${i['title']}' : '${i['title']}';

String _ymd(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

/// 저장 실패 이유(창 안에 붉게)
Widget _errorText(AppColors c, String? error) => error == null
    ? const SizedBox.shrink()
    : Padding(
        padding: const EdgeInsets.only(top: 12),
        child: Text(error, style: TextStyle(fontSize: 13, color: c.danger)),
      );

/// "새 일정" · "고치기" 입력창(이름 · 마감일 · 설명). 저장에 성공하면 true로 닫는다.
/// 실패하면 창을 닫지 않고 호스트가 준 이유를 창 안에 보인다. 화면의 기존 값은 다시 읽기 전까지 그대로다
class _ScheduleDialog extends StatefulWidget {
  const _ScheduleDialog({required this.client, required this.projectId, this.milestone});

  final HostClient client;
  final String projectId;

  /// 고칠 일정. 없으면 새 일정. 비개발자에게는 호스트가 버전 번호를 뺀 이름을 주고,
  /// 저장할 때 호스트가 원래 버전 번호를 다시 붙이므로 보이는 이름 그대로 보낸다
  final Map<String, dynamic>? milestone;

  @override
  State<_ScheduleDialog> createState() => _ScheduleDialogState();
}

class _ScheduleDialogState extends State<_ScheduleDialog> {
  late final _title = TextEditingController(text: widget.milestone?['title'] as String? ?? '');
  late final _description = TextEditingController(text: widget.milestone?['description'] as String? ?? '');

  /// YYYY-MM-DD 또는 null(마감일 없음). GitHub `due_on`은 앞 10자만 날짜로 쓴다
  late String? _due = switch (widget.milestone?['due_on']) {
    final String d when d.length >= 10 => d.substring(0, 10),
    _ => null,
  };
  String? _error;
  bool _saving = false;

  @override
  void dispose() {
    _title.dispose();
    _description.dispose();
    super.dispose();
  }

  Future<void> _pickDate() async {
    final picked = await showDatePicker(
      context: context,
      initialDate: DateTime.tryParse(_due ?? '') ?? DateTime.now(),
      firstDate: DateTime(2000),
      lastDate: DateTime(2100),
    );
    if (picked != null && mounted) setState(() => _due = _ymd(picked));
  }

  Future<void> _save() async {
    setState(() {
      _saving = true;
      _error = null;
    });
    final title = _title.text.trim();
    final m = widget.milestone;
    try {
      // 지운 마감일도 due_on: null 로 함께 보낸다(호스트가 마감일을 없앤다)
      if (m == null) {
        await widget.client.createSchedule(widget.projectId, title: title, dueOn: _due, description: _description.text);
      } else {
        // 비개발자에게 숨긴 설명(번호 · 버전 · 개발 용어가 든 원문)은 칸을 비워 둔 채면 보내지 않아 원문을 남긴다
        final keep = m['description_hidden'] == true && _description.text.trim().isEmpty;
        await widget.client.updateSchedule(widget.projectId, m['number'] as int,
            title: title, dueOn: _due, description: keep ? null : _description.text);
      }
      if (mounted) Navigator.of(context).pop(true);
    } on Object catch (e) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = _reason(e, _saveFailed);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return AlertDialog(
      title: Text(widget.milestone == null ? '새 일정' : '일정 고치기'),
      content: SizedBox(
        width: 440,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            TextField(controller: _title, autofocus: true, decoration: const InputDecoration(labelText: '이름')),
            const SizedBox(height: 12),
            Row(
              children: [
                Text('마감일', style: TextStyle(fontSize: 13, color: c.muted)),
                const SizedBox(width: 12),
                Text(_due ?? '마감일 없음', style: TextStyle(fontSize: 14, color: c.text)),
                const Spacer(),
                TextButton.icon(
                  onPressed: _saving ? null : _pickDate,
                  icon: const Icon(Icons.calendar_today_outlined, size: 16),
                  label: const Text('날짜 고르기'),
                ),
                if (_due != null)
                  IconButton(
                    tooltip: '마감일 지우기',
                    onPressed: _saving ? null : () => setState(() => _due = null),
                    icon: const Icon(Icons.close, size: 18),
                  ),
              ],
            ),
            const SizedBox(height: 4),
            TextField(
              controller: _description,
              minLines: 2,
              maxLines: 5,
              decoration: const InputDecoration(labelText: '설명'),
            ),
            _errorText(c, _error),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: _saving ? null : () => Navigator.of(context).pop(false), child: const Text('취소')),
        // 이름이 비어 있으면 저장할 수 없다
        ListenableBuilder(
          listenable: _title,
          builder: (context, _) => FilledButton(
            onPressed: _saving || _title.text.trim().isEmpty ? null : _save,
            child: const Text('저장'),
          ),
        ),
      ],
    );
  }
}

/// "할 일 넣기" 창. 아직 일정이 없는 열린 할 일에 체크하고 "넣기"로 이 일정에 넣는다
class _AddItemsDialog extends StatefulWidget {
  const _AddItemsDialog({required this.client, required this.projectId, required this.number, required this.dev});

  final HostClient client;
  final String projectId;
  final int number;
  final bool dev;

  @override
  State<_AddItemsDialog> createState() => _AddItemsDialogState();
}

class _AddItemsDialogState extends State<_AddItemsDialog> {
  List<Map<String, dynamic>>? _candidates;
  String? _loadError;
  final Set<int> _picked = {};
  String? _error;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _fetch();
  }

  Future<void> _fetch() async {
    try {
      final list = await widget.client.scheduleCandidates(widget.projectId);
      if (mounted) setState(() => _candidates = list.cast<Map<String, dynamic>>());
    } on Object catch (e) {
      if (mounted) setState(() => _loadError = _reason(e, '할 일을 읽지 못했어요. 호스트 연결을 확인해 주세요'));
    }
  }

  Future<void> _save() async {
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final numbers = [
        for (final i in _candidates!)
          if (_picked.contains(i['number'])) i['number'] as int,
      ];
      await widget.client.addScheduleItems(widget.projectId, widget.number, numbers);
      if (mounted) Navigator.of(context).pop(true);
    } on Object catch (e) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = _reason(e, _saveFailed);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final candidates = _candidates;
    final Widget body;
    if (_loadError != null) {
      body = Text(_loadError!, style: TextStyle(fontSize: 14, color: c.danger));
    } else if (candidates == null) {
      body = Text('할 일을 불러오는 중…', style: TextStyle(fontSize: 14, color: c.muted));
    } else if (candidates.isEmpty) {
      body = Text('넣을 수 있는 할 일이 없어요', style: TextStyle(fontSize: 14, color: c.muted));
    } else {
      body = ConstrainedBox(
        constraints: const BoxConstraints(maxHeight: 360),
        child: ListView(
          shrinkWrap: true,
          children: [
            for (final i in candidates)
              CheckboxListTile(
                dense: true,
                controlAffinity: ListTileControlAffinity.leading,
                value: _picked.contains(i['number']),
                onChanged: _saving
                    ? null
                    : (on) => setState(() => on == true ? _picked.add(i['number'] as int) : _picked.remove(i['number'])),
                title: Text(_itemLabel(i, widget.dev)),
              ),
          ],
        ),
      );
    }
    return AlertDialog(
      title: const Text('할 일 넣기'),
      content: SizedBox(
        width: 480,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          body,
          _errorText(c, _error),
        ]),
      ),
      actions: [
        TextButton(onPressed: _saving ? null : () => Navigator.of(context).pop(false), child: const Text('취소')),
        FilledButton(onPressed: _saving || _picked.isEmpty ? null : _save, child: const Text('넣기')),
      ],
    );
  }
}

/// "순서 정하기" 창. 열면 AI 매니저에게 순서 제안을 받고(GitHub에는 쓰지 않는다), 사람이 끌어서 고친 뒤
/// "이 순서로 정하기"를 누를 때만 저장한다. 제안이 실패하면 지금 순서로 시작해 직접 정한다
class _OrderDialog extends StatefulWidget {
  const _OrderDialog({required this.client, required this.projectId, required this.milestone, required this.dev});

  final HostClient client;
  final String projectId;
  final Map<String, dynamic> milestone;
  final bool dev;

  @override
  State<_OrderDialog> createState() => _OrderDialogState();
}

class _OrderDialogState extends State<_OrderDialog> {
  /// 지금 보이는 순서 [{number, title, reason}]. 제안을 받기 전에는 null
  List<Map<String, dynamic>>? _items;

  /// 제안이 실패했을 때의 안내
  String? _notice;
  String? _error;
  bool _saving = false;

  int get _number => widget.milestone['number'] as int;

  @override
  void initState() {
    super.initState();
    _suggest();
  }

  Future<void> _suggest() async {
    final current = [
      for (final i in ((widget.milestone['items'] as List?) ?? const []).cast<Map<String, dynamic>>())
        {'number': i['number'], 'title': i['title'], 'reason': ''},
    ];
    try {
      final r = await widget.client.suggestOrder(widget.projectId, _number);
      if (!mounted) return;
      setState(() {
        if (r['ok'] == true) {
          _items = ((r['items'] as List?) ?? const []).cast<Map<String, dynamic>>().toList();
        } else {
          _items = current;
          _notice = r['message'] as String? ?? _noSuggestion;
        }
      });
    } on Object catch (_) {
      if (!mounted) return;
      setState(() {
        _items = current;
        _notice = _noSuggestion;
      });
    }
  }

  /// to 는 옮긴 줄을 뺀 뒤의 자리(onReorderItem 이 이미 맞춰 준다)
  void _move(int from, int to) {
    setState(() {
      final items = _items!;
      items.insert(to, items.removeAt(from));
    });
  }

  Future<void> _save() async {
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await widget.client.saveOrder(widget.projectId, _number, [for (final i in _items!) i['number'] as int]);
      if (mounted) Navigator.of(context).pop(true);
    } on Object catch (e) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = _reason(e, _saveFailed);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final items = _items;
    return AlertDialog(
      title: const Text('순서 정하기'),
      content: SizedBox(
        width: 520,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (items == null)
              Text('순서 제안을 받는 중…', style: TextStyle(fontSize: 14, color: c.muted))
            else ...[
              if (_notice != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Text(_notice!, style: TextStyle(fontSize: 13.5, color: c.muted)),
                ),
              ConstrainedBox(
                constraints: const BoxConstraints(maxHeight: 400),
                child: ReorderableListView.builder(
                  shrinkWrap: true,
                  buildDefaultDragHandles: false,
                  itemCount: items.length,
                  onReorderItem: _saving ? (_, _) {} : _move,
                  itemBuilder: (context, index) {
                    final i = items[index];
                    final reason = i['reason'] as String? ?? '';
                    return ListTile(
                      key: ValueKey(i['number']),
                      dense: true,
                      leading: Text('${index + 1}',
                          style: TextStyle(fontSize: 14, fontWeight: FontWeight.w800, color: c.accent)),
                      title: Text(_itemLabel(i, widget.dev)),
                      subtitle: reason.isEmpty ? null : Text(reason),
                      trailing: ReorderableDragStartListener(index: index, child: const Icon(Icons.drag_handle)),
                    );
                  },
                ),
              ),
            ],
            _errorText(c, _error),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: _saving ? null : () => Navigator.of(context).pop(false), child: const Text('취소')),
        FilledButton(
          onPressed: _saving || items == null || items.isEmpty ? null : _save,
          child: const Text('이 순서로 정하기'),
        ),
      ],
    );
  }
}

/// "GitHub에서 열기"로 열어도 되는 주소면 해석한 주소, 아니면 null. https 의 github.com 만 연다
Uri? githubPageUri(String url) {
  final u = Uri.tryParse(url);
  if (u == null || u.scheme != 'https' || u.host != 'github.com') return null;
  return u;
}

/// 마일스톤 페이지를 기본 브라우저로 연다(데스크톱 앱이라 OS 기본 처리기에 맡긴다).
/// 처리기를 못 띄워도 앱은 그대로 두고 로그만 남긴다
Future<void> _openInBrowser(String url) async {
  final u = githubPageUri(url);
  if (u == null) return;
  final target = u.toString();
  try {
    if (Platform.isWindows) {
      await Process.start('rundll32', ['url.dll,FileProtocolHandler', target]);
    } else if (Platform.isMacOS) {
      await Process.start('open', [target]);
    } else {
      await Process.start('xdg-open', [target]);
    }
  } on Object catch (e) {
    debugPrint('GitHub 페이지를 열지 못했다: $e');
  }
}
