import 'dart:async';

import 'package:flutter/material.dart';

import '../../platform/path_picker.dart';
import '../../state/automation_controller.dart';
import '../theme.dart';
import 'marks.dart';
import 'repo_picker.dart';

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
  /// 참고 자료 경로. 칩으로 보이고 ✕ 로 뺀다(11/12)
  final _refs = <String>[];
  final _refFolders = <String>{};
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
    _text.dispose();
    super.dispose();
  }

  void _addRefs(Iterable<String> paths, {bool folder = false}) => setState(() {
        for (final path in paths) {
          if (_refs.contains(path)) continue;
          _refs.add(path);
          if (folder) _refFolders.add(path);
        }
      });

  Future<void> _pickRefs({required bool folder}) async {
    try {
      if (folder) {
        final path = await pathPicker.folder(title: '참고 폴더 고르기');
        if (path != null) _addRefs([path], folder: true);
      } else {
        _addRefs(await pathPicker.files(title: '참고 파일 고르기'));
      }
    } on Object catch (e) {
      if (mounted) setState(() => _error = '선택 창을 열지 못했어요: $e');
    }
  }

  /// 경로 붙여 넣기. 한 줄에 하나, 탐색기의 «경로로 복사» 가 붙이는 따옴표는 뗀다
  Future<void> _pasteRefs() async {
    final input = TextEditingController();
    final got = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('참고 자료 경로 붙여 넣기'),
        content: SizedBox(
          width: 480,
          child: TextField(
            key: const Key('refs-paste'),
            controller: input,
            autofocus: true,
            minLines: 2,
            maxLines: 6,
            decoration: const InputDecoration(hintText: '파일 · 폴더 경로를 한 줄에 하나씩'),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('닫기')),
          FilledButton(key: const Key('refs-paste-add'), onPressed: () => Navigator.of(context).pop(input.text), child: const Text('추가')),
        ],
      ),
    );
    input.dispose();
    if (got == null) return;
    _addRefs([
      for (final line in got.split('\n'))
        if (line.replaceAll('"', '').trim().isNotEmpty) line.replaceAll('"', '').trim(),
    ]);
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
        'refs': List.of(_refs),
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

  /// 참고 자료 칩 + 고르기 단추(11/12). 칩은 요약 자리라 이름만 보이고, 전체 경로는 말풍선에 둔다
  Widget _refsPart(BuildContext context) {
    final c = context.colors;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (_refs.isNotEmpty)
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Wrap(spacing: 6, runSpacing: 6, children: [
            for (final path in _refs)
              Tooltip(
                message: path,
                waitDuration: const Duration(milliseconds: 400),
                child: InputChip(
                  avatar: Icon(_refFolders.contains(path) ? Icons.folder_outlined : Icons.description_outlined, size: 16, color: c.muted),
                  label: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 220),
                    child: Text(path.split(RegExp(r'[\\/]')).lastWhere((s) => s.isNotEmpty, orElse: () => path), overflow: TextOverflow.ellipsis),
                  ),
                  deleteIcon: Icon(Icons.close, key: Key('ref-remove-$path'), size: 16),
                  deleteButtonTooltipMessage: '빼기',
                  onDeleted: () => setState(() {
                    _refs.remove(path);
                    _refFolders.remove(path);
                  }),
                ),
              ),
          ]),
        ),
      Wrap(spacing: 10, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
        if (pathPicker.available) ...[
          OutlinedButton.icon(
              key: const Key('refs-pick-files'), onPressed: () => unawaited(_pickRefs(folder: false)), icon: const Icon(Icons.add, size: 18), label: const Text('파일 고르기')),
          OutlinedButton.icon(
              key: const Key('refs-pick-folder'), onPressed: () => unawaited(_pickRefs(folder: true)), icon: const Icon(Icons.add, size: 18), label: const Text('폴더 고르기')),
        ],
        LinkText('경로 붙여 넣기', key: const Key('refs-paste-link'), size: 12, onTap: () => unawaited(_pasteRefs())),
      ]),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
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
            // 11/12: 이름을 크게 · 위치를 작게 보이고, 옆의 «폴더 고르기» 로 더한다
            RepoPicker(key: const Key('repo-pick'), ctrl: widget.ctrl, value: _repo, buttons: true, onChanged: (v) => setState(() => _repo = v)),
            _label('방향'),
            TextField(key: const Key('direction-text'), controller: _text, minLines: 3, maxLines: 8,
                decoration: const InputDecoration(border: OutlineInputBorder(), hintText: '무엇을 만들지 한두 줄로 적어요')),
            _label('참고 자료 (저장소 밖 파일 · 폴더)'),
            _refsPart(context),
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
