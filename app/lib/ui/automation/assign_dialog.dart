import 'dart:async';

import 'package:flutter/material.dart';

import '../../state/automation_controller.dart';
import '../glass.dart';
import '../theme.dart';

/// 이슈 맡기기 창(11/11 설계 2-3). 있는 이슈를 고르거나 새 이슈를 써서, 고른 이슈들을 «맡긴 묶음» 하나로 맡긴다.
/// 저장소가 바쁘면 호스트가 대기열에 넣는다. 체크한 이슈만 돈다(«전에 승인함» 이슈도 체크하지 않으면 돌지 않는다).
class AssignDialog extends StatefulWidget {
  const AssignDialog({super.key, required this.ctrl});

  final AutomationController ctrl;

  static Future<void> open(BuildContext context, AutomationController ctrl) => showDialog<void>(
        context: context,
        builder: (_) => Dialog(insetPadding: const EdgeInsets.all(16), child: AssignDialog(ctrl: ctrl)),
      );

  @override
  State<AssignDialog> createState() => _AssignDialogState();
}

class _AssignDialogState extends State<AssignDialog> {
  final _search = TextEditingController();
  final _title = TextEditingController();
  final _body = TextEditingController();
  String? _repo;
  String _mode = 'pick', _bundle = '권장';
  int _parallel = 1;
  List<Map<String, dynamic>> _issues = [];
  final List<int> _checked = [];
  String? _error;
  bool _loading = true, _busy = false;

  @override
  void initState() {
    super.initState();
    _search.addListener(() => setState(() {}));
    unawaited(_load());
  }

  @override
  void dispose() {
    for (final x in [_search, _title, _body]) {
      x.dispose();
    }
    super.dispose();
  }

  List<Map<String, dynamic>> get _repos => ((widget.ctrl.options?['repos'] as List?) ?? const []).cast<Map<String, dynamic>>();

  String? get _slug => _repos.where((r) => r['path'] == _repo).map((r) => r['slug'] as String?).firstOrNull;

  Future<void> _load() async {
    try {
      final o = await widget.ctrl.loadOptions();
      final repos = ((o['repos'] as List?) ?? const []).cast<Map<String, dynamic>>();
      _repo ??= repos.isEmpty ? null : repos.first['path'] as String; // «새 방향» 과 같은 목록. 맨 앞이 마지막에 쓴 저장소다
      await _loadIssues();
    } on Object catch (e) {
      if (mounted) setState(() => _error = '설정을 읽지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _loadIssues() async {
    final repo = _repo;
    if (repo == null) return;
    try {
      final rows = await widget.ctrl.issuesOf(repo);
      if (mounted) setState(() => _issues = rows);
    } on Object catch (e) {
      if (mounted) setState(() => _error = '이슈를 읽지 못했어요: $e');
    }
  }

  List<String> _tags(Map<String, dynamic> i) => ((i['tags'] as List?) ?? const []).cast<String>();

  bool _locked(Map<String, dynamic> i) => _tags(i).any((t) => t == 'queued' || t == 'running');

  /// 그 저장소에 도는 묶음이 있으면(또는 차례를 기다리는 묶음이 있으면) 대기열 뒤에 선다
  ({int issues, int minutes})? get _ahead {
    final home = widget.ctrl.home;
    final slug = _slug;
    if (home == null || slug == null) return null;
    final running = ((home['running'] as List?) ?? const []).cast<Map<String, dynamic>>().where((r) => r['repo'] == slug).firstOrNull;
    final waiting = ((home['queue'] as List?) ?? const []).cast<Map<String, dynamic>>().where((q) => q['repo'] == slug && q['state'] == 'waiting');
    if (running == null && waiting.isEmpty) return null;
    final started = DateTime.tryParse('${running?['started_at'] ?? ''}');
    return (
      issues: (running?['issues'] as num?)?.toInt() ?? ((waiting.firstOrNull?['issues'] as List?)?.length ?? 0),
      minutes: started == null ? 0 : DateTime.now().difference(started).inMinutes,
    );
  }

  Future<void> _create() async {
    final repo = _repo;
    if (repo == null || _title.text.trim().isEmpty) {
      setState(() => _error = '제목을 적어 주세요');
      return;
    }
    setState(() => _busy = true);
    try {
      final got = await widget.ctrl.createIssue(repo, _title.text.trim(), _body.text);
      final n = (got['number'] as num).toInt();
      setState(() {
        _issues = [{'number': n, 'title': got['title'] ?? _title.text.trim(), 'tags': <String>[]}, ..._issues];
        if (!_checked.contains(n)) _checked.add(n);
        _title.clear();
        _body.clear();
        _mode = 'pick';
        _error = null;
      });
    } on Object catch (e) {
      setState(() => _error = '이슈를 만들지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _go() async {
    final repo = _repo;
    if (repo == null || _checked.isEmpty) return;
    final bundles = (widget.ctrl.options?['bundles'] as Map?)?.cast<String, dynamic>() ?? const {};
    final models = ((bundles[_bundle] as Map?) ?? const {}).map((k, v) => MapEntry('$k', '$v'));
    setState(() => _busy = true);
    try {
      await widget.ctrl.assign(repo, List.of(_checked), models, _checked.length > 1 ? _parallel : 1);
      if (mounted) Navigator.of(context).maybePop();
    } on Object catch (e) {
      setState(() => _error = '맡기지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _label(String text) => Padding(
        padding: const EdgeInsets.only(top: 14, bottom: 6),
        child: Text(text, style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: context.colors.muted)),
      );

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final bundles = ((widget.ctrl.options?['bundles'] as Map?) ?? const {'권장': {}}).keys.cast<String>().toList();
    final ahead = _ahead;
    final n = _checked.length;
    final word = ahead == null ? '$n개 맡기기' : '$n개 대기열에 넣기';
    return ConstrainedBox(
      key: const Key('assign-dialog'),
      constraints: const BoxConstraints(maxWidth: 680),
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('이슈 맡기기', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: c.text)),
            _label('저장소'),
            if (_repos.isEmpty)
              Text('등록한 저장소가 없어요. «새 방향» 창에서 저장소를 먼저 더해 주세요.', style: TextStyle(color: c.muted))
            else
              DropdownButton<String>(
                key: const Key('assign-repo'),
                isExpanded: true,
                value: _repo,
                items: [for (final r in _repos) DropdownMenuItem(value: r['path'] as String, child: Text('${r['slug']}  ·  ${r['path']}', overflow: TextOverflow.ellipsis))],
                onChanged: (v) {
                  setState(() {
                    _repo = v;
                    _issues = [];
                    _checked.clear();
                  });
                  unawaited(_loadIssues());
                },
              ),
            const SizedBox(height: 10),
            Align(
              alignment: Alignment.centerLeft,
              child: SegmentedButton<String>(
                key: const Key('assign-mode'),
                showSelectedIcon: false,
                segments: const [ButtonSegment(value: 'pick', label: Text('있는 이슈')), ButtonSegment(value: 'write', label: Text('새 이슈 쓰기'))],
                selected: {_mode},
                onSelectionChanged: (s) => setState(() => _mode = s.first),
              ),
            ),
            const SizedBox(height: 10),
            if (_mode == 'pick') ..._pickPart(context) else ..._writePart(context),
            if (ahead != null)
              Container(
                margin: const EdgeInsets.only(top: 12),
                padding: const EdgeInsets.all(12),
                decoration: glass(context, radius: 10, tint: const Color(0xFFE8B45A), shadow: false),
                child: Text(
                  '이 저장소는 지금 다른 작업이 도는 중이에요(이슈 ${ahead.issues}개, ${ahead.minutes}분째). 대기열에 넣으면 앞 작업이 끝나는 대로 시작해요. 앱을 꺼 둬도 이어서 돌아요.',
                  style: TextStyle(fontSize: 13, color: c.text, height: 1.5),
                ),
              ),
            _label('모델'),
            DropdownButton<String>(
              key: const Key('assign-bundle'),
              value: bundles.contains(_bundle) ? _bundle : bundles.first,
              items: [for (final b in bundles) DropdownMenuItem(value: b, child: Text(b))],
              onChanged: (v) => setState(() => _bundle = v ?? _bundle),
            ),
            if (n > 1) ...[
              _label('동시에'),
              Align(
                alignment: Alignment.centerLeft,
                child: SegmentedButton<String>(
                  key: const Key('assign-parallel'),
                  showSelectedIcon: false,
                  segments: const [ButtonSegment(value: '1', label: Text('1')), ButtonSegment(value: '2', label: Text('2')), ButtonSegment(value: '3', label: Text('3'))],
                  selected: {'$_parallel'},
                  onSelectionChanged: (s) => setState(() => _parallel = int.parse(s.first)),
                ),
              ),
            ],
            if (_error != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text(_error!, style: TextStyle(color: c.danger))),
            const SizedBox(height: 18),
            Row(mainAxisAlignment: MainAxisAlignment.end, children: [
              TextButton(onPressed: () => Navigator.of(context).maybePop(), child: const Text('닫기')),
              const SizedBox(width: 8),
              FilledButton(key: const Key('assign-go'), onPressed: _busy || n == 0 ? null : _go, child: Text(word)),
            ]),
          ],
        ),
      ),
    );
  }

  List<Widget> _pickPart(BuildContext context) {
    final c = context.colors;
    final q = _search.text.trim();
    final shown = _issues.where((i) => q.isEmpty || '${i['title']}'.contains(q) || '${i['number']}'.contains(q)).toList();
    return [
      TextField(key: const Key('assign-search'), controller: _search, decoration: const InputDecoration(isDense: true, hintText: '제목이나 번호로 찾기')),
      const SizedBox(height: 8),
      Container(
        decoration: glass(context, radius: 10, shadow: false),
        child: _loading
            ? const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator()))
            : shown.isEmpty
                ? Padding(padding: const EdgeInsets.all(14), child: Text('열린 이슈가 없어요', style: TextStyle(color: c.muted)))
                // 목록만 그 안에서 굴린다. 이슈가 100개여도 단추 · 안내가 창 안에 남게 한다(11/11 실제 데이터)
                : ConstrainedBox(
                    constraints: const BoxConstraints(maxHeight: 300),
                    child: ListView(shrinkWrap: true, children: [for (final i in shown) _issueRow(context, i)]),
                  ),
      ),
      Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Text('체크한 이슈만 돌립니다. «전에 승인함» 이슈도 체크하지 않으면 돌지 않습니다.', style: TextStyle(fontSize: 12.5, color: c.muted)),
      ),
    ];
  }

  Widget _issueRow(BuildContext context, Map<String, dynamic> i) {
    final c = context.colors;
    final n = (i['number'] as num).toInt();
    final locked = _locked(i);
    final on = _checked.contains(n);
    void toggle() => setState(() => on ? _checked.remove(n) : _checked.add(n));
    return InkWell(
      key: Key('assign-issue-$n'),
      onTap: locked ? null : toggle,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        child: Row(children: [
          Checkbox(value: on, onChanged: locked ? null : (_) => toggle()),
          SizedBox(width: 40, child: Text('#$n', style: TextStyle(color: c.muted, fontSize: 13))),
          Expanded(child: Text('${i['title'] ?? ''}', style: TextStyle(fontSize: 14, color: locked ? c.muted : c.text), overflow: TextOverflow.ellipsis)),
          for (final t in _tags(i)) ...[const SizedBox(width: 6), _tag(context, t)],
        ]),
      ),
    );
  }

  Widget _tag(BuildContext context, String tag) {
    final c = context.colors;
    final word = switch (tag) {
      'approved' => '전에 승인함',
      'queued' => '대기열에 있음',
      'running' => '도는 중',
      _ when tag.startsWith('in_pr:') => 'PR #${tag.substring(6)} 에 있음',
      _ => tag,
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: glass(context, radius: 20, shadow: false),
      child: Text(word, style: TextStyle(fontSize: 11.5, color: c.muted)),
    );
  }

  List<Widget> _writePart(BuildContext context) {
    final c = context.colors;
    return [
      TextField(key: const Key('assign-title'), controller: _title, decoration: const InputDecoration(border: OutlineInputBorder(), hintText: '제목')),
      const SizedBox(height: 8),
      TextField(
        key: const Key('assign-body'),
        controller: _body,
        minLines: 4,
        maxLines: 10,
        decoration: const InputDecoration(border: OutlineInputBorder(), hintText: '무엇이 문제이고 무엇을 바라는지 적어요'),
      ),
      Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Text('«만들기» 를 누르면 GitHub 에 이슈를 만들고 «있는 이슈» 목록에 체크된 채로 넣습니다.', style: TextStyle(fontSize: 12.5, color: c.muted)),
      ),
      Align(
        alignment: Alignment.centerRight,
        child: Padding(
          padding: const EdgeInsets.only(top: 8),
          child: OutlinedButton(key: const Key('assign-create'), onPressed: _busy ? null : _create, child: const Text('만들기')),
        ),
      ),
    ];
  }
}
