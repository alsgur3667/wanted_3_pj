import 'dart:async';

import 'package:flutter/material.dart';

import '../../api/host_client.dart';
import '../../platform/path_picker.dart';
import '../../state/automation_controller.dart';
import '../glass.dart';
import '../theme.dart';
import 'marks.dart';
import 'repo_picker.dart';

/// GitHub 에서 가져오기 창(11/12). 내 GitHub 저장소를 골라 받고(clone), 받은 저장소를 목록에 넣어 돌려준다.
///
/// 받을 기본 위치는 앱이 정하지 않는다. 정한 적이 없으면 먼저 고르게 하고, 고른 곳은 그 PC 호스트에 저장한다.
/// 받을 때마다 «위치 바꾸기» 로 이번 위치를 고르고, 다음에도 쓸지는 체크로 사용자가 정한다(11/12 사용자 지시).
class GithubCloneDialog extends StatefulWidget {
  const GithubCloneDialog({super.key, required this.ctrl});

  final AutomationController ctrl;

  /// 받는 상태를 묻는 간격. 시험에서 줄인다
  static Duration pollEvery = const Duration(seconds: 1);

  /// 고르거나 받은 저장소의 폴더 경로를 돌려준다. 닫으면 null
  static Future<String?> open(BuildContext context, AutomationController ctrl) => showDialog<String>(
        context: context,
        builder: (_) => Dialog(insetPadding: const EdgeInsets.all(16), child: GithubCloneDialog(ctrl: ctrl)),
      );

  @override
  State<GithubCloneDialog> createState() => _GithubCloneDialogState();
}

/// 상위 폴더와 이름을 잇는다. 상위 폴더가 쓰는 구분자를 따른다
String joinPath(String base, String name) {
  final sep = base.contains(r'\') || !base.contains('/') ? r'\' : '/';
  return base.endsWith(sep) ? '$base$name' : '$base$sep$name';
}

/// git 받기 단계 이름(호스트가 보낸 이름 → 화면 글)
String phaseName(String phase) => switch (phase) {
      'counting' => '개수 세기',
      'compressing' => '압축',
      'receiving' => '파일 받기',
      'resolving' => '변경 정리',
      'checkout' => '파일 풀기',
      _ => phase,
    };

String sizeText(num kb) => kb < 1024 ? '${kb.round()}KB' : '${(kb / 1024).toStringAsFixed(1)}MB';

class _GithubCloneDialogState extends State<GithubCloneDialog> {
  final _search = TextEditingController();
  bool _rootLoaded = false;
  String? _root;
  List<Map<String, dynamic>>? _repos;
  String? _listError;
  String? _selected;

  /// 이번에만 쓰는 상위 폴더. null 이면 기본 위치
  String? _base;
  bool _remember = false;
  bool _busy = false;

  /// 받는 중의 git 진행(단계 · 퍼센트). 호스트가 아직 못 읽었으면 null
  Map<String, dynamic>? _progress;
  String? _error;

  /// 그 자리에 같은 이름의 폴더가 이미 있을 때의 경로
  String? _existing;

  HostClient get _client => widget.ctrl.client;

  Map<String, String> get _registered => {
        for (final r in ((widget.ctrl.options?['repos'] as List?) ?? const []).cast<Map<String, dynamic>>()) '${r['slug']}': '${r['path']}',
      };

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final root = await _client.cloneRoot();
      if (!mounted) return;
      setState(() {
        _root = root;
        _rootLoaded = true;
      });
      if (root != null) await _loadRepos();
    } on Object catch (e) {
      if (mounted) setState(() => _error = '설정을 읽지 못했어요: $e');
    }
  }

  Future<void> _loadRepos() async {
    try {
      final repos = await _client.githubRepos();
      if (mounted) setState(() => _repos = repos);
    } on Object catch (e) {
      if (mounted) setState(() => _listError = '$e');
    }
  }

  Future<String?> _askFolder(String title) async {
    if (!pathPicker.available) return askPath(context, title: title);
    try {
      return await pathPicker.folder(title: title);
    } on Object catch (e) {
      if (mounted) setState(() => _error = '폴더 선택 창을 열지 못했어요: $e');
      return null;
    }
  }

  Future<void> _pickRoot() async {
    final path = await _askFolder('받을 기본 위치 고르기');
    if (path == null) return;
    try {
      final saved = await _client.setCloneRoot(path);
      if (!mounted) return;
      final first = _root == null;
      setState(() {
        _root = saved;
        _base = null;
        _remember = false;
        _error = null;
      });
      if (first) await _loadRepos();
    } on Object catch (e) {
      if (mounted) setState(() => _error = '기본 위치를 저장하지 못했어요: $e');
    }
  }

  Future<void> _pickBase() async {
    final path = await _askFolder('받을 위치 고르기');
    if (path == null || !mounted) return;
    setState(() {
      _base = path == _root ? null : path;
      _remember = false;
      _existing = null;
      _error = null;
    });
  }

  String get _dest => joinPath(_base ?? _root ?? '', _selected!.split('/').last);

  Future<void> _go() async {
    final slug = _selected;
    if (slug == null) return;
    final dest = _dest;
    setState(() {
      _busy = true;
      _error = null;
      _existing = null;
      _progress = null;
    });
    try {
      final job = await _client.startClone(slug, dest, rememberRoot: _base != null && _remember);
      if (_base != null && _remember) _root = _base;
      while (mounted) {
        await Future<void>.delayed(GithubCloneDialog.pollEvery);
        final got = await _client.cloneStatus(job['id'] as String);
        if (mounted && got['progress'] is Map) setState(() => _progress = (got['progress'] as Map).cast<String, dynamic>());
        if (got['state'] == 'done') {
          await widget.ctrl.refreshOptions();
          if (mounted) Navigator.of(context).pop((got['repo'] as Map)['path'] as String);
          return;
        }
        if (got['state'] == 'failed') {
          if (mounted) setState(() => _error = '받지 못했어요: ${got['error']}');
          return;
        }
      }
    } on HostException catch (e) {
      if (!mounted) return;
      setState(() => e.status == 409 ? _existing = dest : _error = '받기를 시작하지 못했어요: $e');
    } on Object catch (e) {
      if (mounted) setState(() => _error = '받기를 시작하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _useExisting() async {
    final path = _existing;
    if (path == null) return;
    try {
      final row = await widget.ctrl.addRepo(path);
      if (mounted) Navigator.of(context).pop(row['path'] as String);
    } on Object catch (e) {
      if (mounted) setState(() => _error = repoAddError(e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 760, maxHeight: 820),
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
          Text('GitHub 에서 가져오기', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: c.text)),
          const SizedBox(height: 12),
          if (!_rootLoaded && _error == null)
            const Padding(padding: EdgeInsets.all(20), child: Center(child: CircularProgressIndicator()))
          else if (_rootLoaded && _root == null)
            ..._askRoot(context)
          else if (_root != null)
            ..._main(context),
          if (_error != null) Padding(padding: const EdgeInsets.only(top: 10), child: Text(_error!, style: TextStyle(color: c.danger))),
          const SizedBox(height: 14),
          Row(children: [
            const Spacer(),
            TextButton(onPressed: _busy ? null : () => Navigator.of(context).pop(), child: const Text('닫기')),
            if (_root != null) ...[
              const SizedBox(width: 8),
              FilledButton(
                key: const Key('clone-go'),
                onPressed: _busy || _selected == null || _existing != null ? null : () => unawaited(_go()),
                child: const Text('받기'),
              ),
            ],
          ]),
        ]),
      ),
    );
  }

  List<Widget> _askRoot(BuildContext context) {
    final c = context.colors;
    return [
      Text('받을 기본 위치를 먼저 정해 주세요', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: c.text)),
      const SizedBox(height: 4),
      Text('저장소를 받을 상위 폴더예요. 고른 곳은 이 PC 에 저장하고, 받을 때마다 다른 곳으로 바꿀 수 있어요.', style: TextStyle(color: c.muted)),
      const SizedBox(height: 12),
      Align(
        alignment: Alignment.centerLeft,
        child: OutlinedButton.icon(
          key: const Key('clone-root-pick'),
          onPressed: () => unawaited(_pickRoot()),
          icon: const Icon(Icons.folder_open_outlined, size: 18),
          label: const Text('폴더 고르기'),
        ),
      ),
    ];
  }

  List<Widget> _main(BuildContext context) {
    final c = context.colors;
    final q = _search.text.trim().toLowerCase();
    final registered = _registered;
    final shown = (_repos ?? const <Map<String, dynamic>>[]).where((r) => q.isEmpty || '${r['slug']}'.toLowerCase().contains(q)).toList();
    return [
      Row(children: [
        Expanded(child: Text('기본 위치: $_root', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12.5, color: c.muted))),
        const SizedBox(width: 8),
        LinkText('바꾸기', key: const Key('clone-root-change'), size: 12, onTap: () => unawaited(_pickRoot())),
      ]),
      const SizedBox(height: 10),
      TextField(key: const Key('clone-search'), controller: _search, onChanged: (_) => setState(() {}), decoration: const InputDecoration(isDense: true, hintText: '저장소 이름으로 찾기')),
      const SizedBox(height: 8),
      Flexible(
        child: Container(
          constraints: const BoxConstraints(minHeight: 120, maxHeight: 360),
          decoration: glass(context, radius: 10, shadow: false),
          child: _listError != null
              ? Padding(
                  padding: const EdgeInsets.all(14),
                  child: Text('$_listError\n터미널에서 gh auth login 으로 GitHub 에 로그인돼 있는지 확인해 주세요.', style: TextStyle(color: c.danger)),
                )
              : _repos == null
                  ? const Center(child: CircularProgressIndicator())
                  : shown.isEmpty
                      ? Padding(padding: const EdgeInsets.all(14), child: Text('맞는 저장소가 없어요', style: TextStyle(color: c.muted)))
                      : ListView.builder(shrinkWrap: true, itemCount: shown.length, itemBuilder: (context, k) => _row(context, shown[k], registered)),
        ),
      ),
      if (_selected != null) ..._destPart(context),
    ];
  }

  Widget _row(BuildContext context, Map<String, dynamic> r, Map<String, String> registered) {
    final c = context.colors;
    final slug = '${r['slug']}';
    final have = registered[slug];
    final updated = '${r['updated_at'] ?? ''}';
    final meta = [
      r['private'] == true ? '비공개' : '공개',
      if (updated.length >= 10) '갱신 ${updated.substring(0, 10)}',
      if (r['size_kb'] is num) sizeText(r['size_kb'] as num),
    ].join(' · ');
    return Material(
      color: _selected == slug ? c.accent.withValues(alpha: 0.14) : Colors.transparent,
      child: InkWell(
        key: Key('clone-repo-$slug'),
        onTap: _busy
            ? null
            : () {
                if (have != null) {
                  Navigator.of(context).pop(have);     // 이미 받은 저장소는 받지 않고 고른다
                  return;
                }
                setState(() {
                  _selected = slug;
                  _existing = null;
                  _error = null;
                });
              },
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
          child: Row(children: [
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text.rich(TextSpan(children: [
                  TextSpan(text: repoName(slug), style: TextStyle(fontWeight: FontWeight.w700, color: c.text)),
                  TextSpan(text: '  ${repoOwner(slug)}', style: TextStyle(fontSize: 12, color: c.muted)),
                ])),
                Text(meta, style: TextStyle(fontSize: 11.5, color: c.muted)),
              ]),
            ),
            if (have != null)
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                decoration: glass(context, radius: 20, shadow: false),     // 이슈 맡기기의 표시와 같은 모양
                child: Text('이미 받음', style: TextStyle(fontSize: 11.5, color: c.muted)),
              ),
          ]),
        ),
      ),
    );
  }

  List<Widget> _destPart(BuildContext context) {
    final c = context.colors;
    final dest = _dest;
    return [
      const SizedBox(height: 14),
      Text('받을 위치', style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: c.muted)),
      const SizedBox(height: 4),
      Row(children: [
        Expanded(child: SelectableText(dest, key: const Key('clone-dest'), style: TextStyle(color: c.text))),
        const SizedBox(width: 8),
        OutlinedButton.icon(
          key: const Key('clone-dest-pick'),
          onPressed: _busy ? null : () => unawaited(_pickBase()),
          icon: const Icon(Icons.folder_open_outlined, size: 18),
          label: const Text('위치 바꾸기'),
        ),
      ]),
      if (_base != null)
        Row(children: [
          Checkbox(key: const Key('clone-remember'), value: _remember, onChanged: _busy ? null : (v) => setState(() => _remember = v ?? false)),
          Text('다음에도 이 위치에 받기', style: TextStyle(fontSize: 13, color: c.text)),
        ]),
      if (_existing != null) ...[
        const SizedBox(height: 8),
        Text('$dest 에 같은 이름의 폴더가 이미 있어요. 그 폴더가 이 저장소라면 받지 않고 목록에만 넣을 수 있어요.', style: TextStyle(fontSize: 13, color: c.text)),
        const SizedBox(height: 6),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(key: const Key('clone-use-existing'), onPressed: () => unawaited(_useExisting()), child: const Text('이 폴더를 목록에 넣기')),
        ),
      ],
      if (_busy) ..._busyPart(context),
    ];
  }

  /// 돌아가는 표시는 «앱이 멈춘 게 아니라 받는 중» 을, 막대는 지금 단계가 얼마나 끝났는지를 보인다(11/12)
  List<Widget> _busyPart(BuildContext context) {
    final c = context.colors;
    final p = _progress;
    final percent = (p?['percent'] as num?)?.toDouble();
    final detail = [
      if (p?['current'] != null && p?['total'] != null) '${p!['current']}/${p['total']}',
      if (p?['size'] != null) '${p!['size']}',
    ].join(' · ');
    final label = p == null ? '받기를 시작하는 중…' : '${phaseName('${p['phase']}')} ${percent?.round() ?? 0}%${detail.isEmpty ? '' : ' ($detail)'}';
    return [
      const SizedBox(height: 10),
      Row(children: [
        const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
        const SizedBox(width: 10),
        Expanded(child: Text(label, style: TextStyle(color: c.text))),
        Text('저장소가 크면 몇 분 걸려요', style: TextStyle(fontSize: 12, color: c.muted)),
      ]),
      if (percent != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: LinearProgressIndicator(key: const Key('clone-progress'), value: (percent / 100).clamp(0, 1), minHeight: 6, borderRadius: BorderRadius.circular(3)),
        ),
    ];
  }
}
