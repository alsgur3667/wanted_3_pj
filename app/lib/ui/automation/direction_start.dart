import 'dart:async';

import 'package:flutter/material.dart';

import '../../state/automation_controller.dart';
import '../theme.dart';

/// 새 방향 시작 창(11/08 설계 «앱 화면» 시작 창 왼쪽). 시작하면 닫히고, 계획 · 승인은 지금 탭 맨 위 카드에서 한다.
class DirectionStart extends StatefulWidget {
  const DirectionStart({super.key, required this.ctrl});

  final AutomationController ctrl;

  static Future<void> open(BuildContext context, AutomationController ctrl) => showDialog<void>(
        context: context,
        builder: (_) => Dialog(insetPadding: const EdgeInsets.all(16), child: DirectionStart(ctrl: ctrl)),
      );

  @override
  State<DirectionStart> createState() => _DirectionStartState();
}

class _DirectionStartState extends State<DirectionStart> {
  final _text = TextEditingController();
  final _refs = TextEditingController();
  final _newRepo = TextEditingController();
  String? _repo;
  String _mode = 'confirm', _approve = 'first', _prUnit = 'chief', _bundle = '권장';
  int _parallel = 2;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final o = await widget.ctrl.loadOptions();
      final repos = ((o['repos'] as List?) ?? const []).cast<Map<String, dynamic>>();
      if (mounted) setState(() => _repo ??= repos.isEmpty ? null : repos.first['path'] as String);
    } on Object catch (e) {
      if (mounted) setState(() => _error = '설정을 읽지 못했어요: $e');
    }
  }

  @override
  void dispose() {
    for (final x in [_text, _refs, _newRepo]) {
      x.dispose();
    }
    super.dispose();
  }

  Future<void> _addRepo() async {
    final path = _newRepo.text.trim();
    if (path.isEmpty) return;
    try {
      final row = await widget.ctrl.addRepo(path);
      setState(() {
        _repo = row['path'] as String;
        _newRepo.clear();
        _error = null;
      });
    } on Object catch (e) {
      setState(() => _error = '저장소를 등록하지 못했어요: $e');
    }
  }

  Future<void> _start() async {
    if (_repo == null || _text.text.trim().isEmpty) {
      setState(() => _error = '저장소와 방향을 적어 주세요');
      return;
    }
    final bundles = (widget.ctrl.options?['bundles'] as Map?)?.cast<String, dynamic>() ?? const {};
    setState(() => _busy = true);
    try {
      await widget.ctrl.startDirection({
        'repo_path': _repo,
        'text': _text.text.trim(),
        'settings': {
          'mode': _mode,
          'approve': _approve,
          'pr_unit': _prUnit,
          'parallel': _parallel,
          'models': (bundles[_bundle] as Map?)?.cast<String, dynamic>() ?? const {},
        },
        'refs': [for (final line in _refs.text.split('\n')) if (line.trim().isNotEmpty) line.trim()],
      });
      if (mounted) Navigator.of(context).maybePop();
    } on Object catch (e) {
      setState(() => _error = '시작하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _label(String text) => Padding(
        padding: const EdgeInsets.only(top: 14, bottom: 6),
        child: Text(text, style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: context.colors.muted)),
      );

  Widget _seg(String value, List<(String, String)> items, void Function(String) on, {Key? key}) => SegmentedButton<String>(
        key: key,
        showSelectedIcon: false,
        segments: [for (final (v, l) in items) ButtonSegment(value: v, label: Text(l))],
        selected: {value},
        onSelectionChanged: (s) => setState(() => on(s.first)),
      );

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final repos = ((widget.ctrl.options?['repos'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final bundles = ((widget.ctrl.options?['bundles'] as Map?) ?? const {'권장': {}}).keys.cast<String>().toList();
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 720),
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('새 방향', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: c.text)),
            _label('저장소'),
            if (repos.isNotEmpty)
              DropdownButton<String>(
                key: const Key('repo-pick'),
                isExpanded: true,
                itemHeight: null, // 긴 경로는 «...» 대신 줄을 바꾼다(11/11)
                value: _repo,
                items: [for (final r in repos) DropdownMenuItem(value: r['path'] as String, child: Text('${r['slug']}  ·  ${r['path']}'))],
                onChanged: (v) => setState(() => _repo = v),
              ),
            Row(children: [
              Expanded(child: TextField(controller: _newRepo, decoration: const InputDecoration(isDense: true, hintText: '저장소 폴더 경로를 붙여 넣어 추가'))),
              TextButton(onPressed: _addRepo, child: const Text('추가')),
            ]),
            _label('방향'),
            TextField(key: const Key('direction-text'), controller: _text, minLines: 3, maxLines: 8,
                decoration: const InputDecoration(border: OutlineInputBorder(), hintText: '무엇을 만들지 한두 줄로 적어요')),
            _label('참고 자료 (저장소 밖 파일 · 폴더 경로, 한 줄에 하나)'),
            TextField(controller: _refs, minLines: 1, maxLines: 4, decoration: const InputDecoration(isDense: true)),
            _label('시작 방식'),
            _seg(_mode, const [('confirm', '확인하고 실행'), ('direct', '바로 실행')], (v) => _mode = v, key: const Key('mode')),
            if (_mode == 'confirm') ...[
              _label('승인 범위'),
              _seg(_approve, const [('first', '첫 덩어리만'), ('each', '매 덩어리')], (v) => _approve = v, key: const Key('approve-scope')),
            ],
            _label('PR 단위'),
            _seg(_prUnit, const [('chief', '총괄 추천'), ('chunk', '덩어리마다'), ('end', '끝에 하나')], (v) => _prUnit = v),
            _label('역할별 모델'),
            DropdownButton<String>(
              value: bundles.contains(_bundle) ? _bundle : bundles.first,
              items: [for (final b in bundles) DropdownMenuItem(value: b, child: Text(b))],
              onChanged: (v) => setState(() => _bundle = v ?? _bundle),
            ),
            _label('동시 실행 수'),
            _seg('$_parallel', const [('1', '1'), ('2', '2'), ('3', '3')], (v) => _parallel = int.parse(v)),
            if (_error != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text(_error!, style: TextStyle(color: c.danger))),
            const SizedBox(height: 18),
            Row(mainAxisAlignment: MainAxisAlignment.end, children: [
              TextButton(onPressed: () => Navigator.of(context).maybePop(), child: const Text('닫기')),
              const SizedBox(width: 8),
              FilledButton(
                key: const Key('direction-go'),
                onPressed: _busy ? null : _start,
                child: Text(_mode == 'confirm' ? '총괄에게 계획 받기' : '바로 시작'),
              ),
            ]),
          ],
        ),
      ),
    );
  }
}
