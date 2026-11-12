import 'dart:async';

import 'package:flutter/material.dart';

import '../../api/host_client.dart';
import '../../platform/path_picker.dart';
import '../../state/automation_controller.dart';
import '../glass.dart';
import '../theme.dart';
import 'github_clone.dart';
import 'marks.dart';

/// 저장소 고르기(11/12). «새 방향» · «이슈 맡기기» 가 같이 쓴다.
///
/// 닫힌 칸은 요약 자리라 이름을 크게, 계정 · 위치는 작게 줄여 보이고 전체 경로는 말풍선에 둔다.
/// 메뉴 맨 아래 항목(폴더에서 추가 · 붙여 넣기 · 목록 관리)은 목록이라, 나중에 «GitHub 에서 가져오기» 를 한 줄로 더한다.
class RepoPicker extends StatefulWidget {
  const RepoPicker({super.key, required this.ctrl, required this.value, required this.onChanged, this.buttons = false, this.compact = false});

  final AutomationController ctrl;

  /// 지금 고른 저장소 폴더 경로
  final String? value;
  final ValueChanged<String?> onChanged;

  /// 칸 옆에 «폴더 고르기» 단추, 아래에 «경로를 직접 붙여 넣기» 링크를 둔다(새 방향 창)
  final bool buttons;

  /// 한 줄로 이름 · 계정만 보인다(이슈 맡기기 머리)
  final bool compact;

  @override
  State<RepoPicker> createState() => _RepoPickerState();
}

const pickRepoTitle = '저장소 폴더 고르기';

String repoName(String slug) => slug.contains('/') ? slug.split('/').last : slug;
String repoOwner(String slug) => slug.contains('/') ? slug.split('/').first : '';

/// 긴 경로를 끝 세 칸만 남겨 줄인다. 요약 자리에만 쓴다
String shortPath(String path, {int keep = 3}) {
  final sep = path.contains(r'\') ? r'\' : '/';
  final parts = path.split(RegExp(r'[\\/]')).where((p) => p.isNotEmpty).toList();
  return parts.length <= keep + 1 ? path : '…$sep${parts.sublist(parts.length - keep).join(sep)}';
}

/// 저장소 등록 실패를 사람이 읽는 문장으로
String repoAddError(Object e) => e is HostException && e.status == 422
    ? '이 폴더에는 GitHub 원격(origin)이 없어요. git 저장소 폴더인지 확인해 주세요.'
    : '저장소를 등록하지 못했어요: $e';

/// 저장소 경로를 붙여 넣는 작은 창. 탐색기의 «경로로 복사» 가 붙이는 따옴표는 뗀다
Future<String?> askRepoPath(BuildContext context) => askPath(context, title: '저장소 경로 붙여 넣기');

/// 경로를 붙여 넣는 작은 창(선택 창을 못 쓰는 PC · 경로를 이미 복사해 둔 경우). 예시 경로는 두지 않는다
Future<String?> askPath(BuildContext context, {required String title}) async {
  final input = TextEditingController();
  final got = await showDialog<String>(
    context: context,
    builder: (context) => AlertDialog(
      title: Text(title),
      content: SizedBox(
        width: 460,
        child: TextField(
          key: const Key('repo-paste'),
          controller: input,
          autofocus: true,
          decoration: const InputDecoration(hintText: '폴더 경로를 붙여 넣어 주세요'),
          onSubmitted: (v) => Navigator.of(context).pop(v),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('닫기')),
        FilledButton(key: const Key('repo-paste-add'), onPressed: () => Navigator.of(context).pop(input.text), child: const Text('추가')),
      ],
    ),
  );
  input.dispose();
  final path = got?.trim().replaceAll('"', '');
  return path == null || path.isEmpty ? null : path;
}

class _RepoPickerState extends State<RepoPicker> {
  String? _error;
  bool _busy = false;

  List<Map<String, dynamic>> get _repos => ((widget.ctrl.options?['repos'] as List?) ?? const []).cast<Map<String, dynamic>>();

  Future<void> _add(String? path) async {
    if (path == null) return;
    setState(() => _busy = true);
    try {
      final row = await widget.ctrl.addRepo(path);
      if (!mounted) return;
      setState(() => _error = null);
      widget.onChanged(row['path'] as String);
    } on Object catch (e) {
      if (mounted) setState(() => _error = repoAddError(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _fromFolder() async {
    try {
      await _add(await pathPicker.folder(title: pickRepoTitle));
    } on Object catch (e) {
      if (mounted) setState(() => _error = '폴더 선택 창을 열지 못했어요: $e');
    }
  }

  Future<void> _fromPaste() async => _add(await askRepoPath(context));

  /// GitHub 에서 가져오기(11/12). 받았거나 이미 받은 저장소를 바로 고른다
  Future<void> _fromGithub() async {
    final path = await GithubCloneDialog.open(context, widget.ctrl);
    if (path == null || !mounted) return;
    setState(() => _error = null);
    widget.onChanged(path);
  }

  Future<void> _manage() async {
    final added = await RepoListDialog.open(context, widget.ctrl);
    if (!mounted) return;
    final paths = _repos.map((r) => r['path'] as String).toList();
    if (!paths.contains(widget.value)) widget.onChanged(added ?? (paths.isEmpty ? null : paths.first));
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final repos = _repos;
    final error = _error == null
        ? null
        : Padding(padding: const EdgeInsets.only(top: 6), child: Text(_error!, key: const Key('repo-error'), style: TextStyle(fontSize: 12.5, color: c.danger)));
    if (repos.isEmpty) {
      return Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
        Text('등록한 저장소가 없어요. 저장소 폴더를 골라 더해 주세요.', style: TextStyle(color: c.muted)),
        const SizedBox(height: 8),
        _addRow(),
        ?error,
      ]);
    }
    final field = _menu(context, repos);
    if (!widget.buttons) {
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [field, ?error]);
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
      Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
        Expanded(child: field),
        if (pathPicker.available) ...[const SizedBox(width: 10), _folderButton()],
      ]),
      const SizedBox(height: 6),
      Align(alignment: Alignment.centerLeft, child: LinkText('경로를 직접 붙여 넣기', key: const Key('repo-paste-link'), size: 12, onTap: () => unawaited(_fromPaste()))),
      ?error,
    ]);
  }

  Widget _folderButton() => OutlinedButton.icon(
        key: const Key('repo-pick-folder'),
        onPressed: _busy ? null : () => unawaited(_fromFolder()),
        icon: const Icon(Icons.folder_open_outlined, size: 18),
        label: const Text('폴더 고르기'),
      );

  Widget _addRow() => Wrap(spacing: 12, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
        if (pathPicker.available) _folderButton(),
        LinkText('경로를 직접 붙여 넣기', key: const Key('repo-paste-link'), size: 12, onTap: () => unawaited(_fromPaste())),
      ]);

  Widget _menu(BuildContext context, List<Map<String, dynamic>> repos) {
    final c = context.colors;
    final now = repos.where((r) => r['path'] == widget.value).firstOrNull;
    return MenuAnchor(
      alignmentOffset: const Offset(0, 4),
      menuChildren: [
        for (final r in repos) _item(context, r, r['path'] == widget.value),
        const Divider(height: 10),
        if (pathPicker.available)
          MenuItemButton(
            key: const Key('repo-add-folder'),
            leadingIcon: const Icon(Icons.folder_open_outlined, size: 18),
            onPressed: () => unawaited(_fromFolder()),
            child: const Text('폴더에서 저장소 추가…'),
          ),
        MenuItemButton(
          key: const Key('repo-add-github'),
          leadingIcon: const Icon(Icons.cloud_download_outlined, size: 18),
          onPressed: () => unawaited(_fromGithub()),
          child: const Text('GitHub 에서 가져오기…'),
        ),
        MenuItemButton(
          key: const Key('repo-add-paste'),
          leadingIcon: const Icon(Icons.content_paste_outlined, size: 18),
          onPressed: () => unawaited(_fromPaste()),
          child: const Text('경로를 붙여 넣어 추가…'),
        ),
        MenuItemButton(
          key: const Key('repo-manage'),
          leadingIcon: const Icon(Icons.tune, size: 18),
          onPressed: () => unawaited(_manage()),
          child: const Text('목록 관리…'),
        ),
      ],
      builder: (context, menu, _) {
        final slug = '${now?['slug'] ?? ''}';
        final path = '${now?['path'] ?? ''}';
        final Widget label;
        if (now == null) {
          label = Text('저장소를 골라 주세요', style: TextStyle(color: c.muted));
        } else if (widget.compact) {
          label = Text.rich(
            TextSpan(children: [
              TextSpan(text: repoName(slug), style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: c.text)),
              TextSpan(text: '  ${repoOwner(slug)}', style: TextStyle(fontSize: 12, color: c.muted)),
            ]),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
          );
        } else {
          label = Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            Text(repoName(slug), maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w700, color: c.text)),
            Text('${repoOwner(slug)} · ${shortPath(path)}', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: c.muted)),
          ]);
        }
        return Tooltip(
          message: now == null ? '' : '$slug\n$path',
          waitDuration: const Duration(milliseconds: 400),
          child: InkWell(
            key: const Key('repo-field'),
            onTap: () => menu.isOpen ? menu.close() : menu.open(),
            child: Container(
              padding: const EdgeInsets.fromLTRB(2, 4, 2, 6),
              decoration: BoxDecoration(border: Border(bottom: BorderSide(color: c.muted.withValues(alpha: 0.6)))),
              child: Row(children: [
                Expanded(child: label),
                const SizedBox(width: 8),
                Icon(Icons.arrow_drop_down, color: c.text),
              ]),
            ),
          ),
        );
      },
    );
  }

  Widget _item(BuildContext context, Map<String, dynamic> r, bool current) {
    final c = context.colors;
    final slug = '${r['slug'] ?? ''}';
    final path = '${r['path'] ?? ''}';
    return MenuItemButton(
      key: Key('repo-item-$path'),
      onPressed: () => widget.onChanged(path),
      child: Tooltip(
        message: path,
        waitDuration: const Duration(milliseconds: 600),
        child: SizedBox(
          width: 380,
          child: Row(children: [
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
                Text(repoName(slug), maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontWeight: FontWeight.w700, color: c.text)),
                Text('${repoOwner(slug)} · ${shortPath(path)}', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 11.5, color: c.muted)),
              ]),
            ),
            if (current) Icon(Icons.check, key: const Key('repo-current'), size: 18, color: c.accent),
          ]),
        ),
      ),
    );
  }
}

/// 저장소 목록 관리 창(11/12). 상세 자리라 전체 경로를 보인다.
/// 돌려주는 값은 이 창에서 마지막으로 더한 저장소 경로다(지금 고른 것을 뺐을 때 대신 고른다)
class RepoListDialog extends StatefulWidget {
  const RepoListDialog({super.key, required this.ctrl});

  final AutomationController ctrl;

  static Future<String?> open(BuildContext context, AutomationController ctrl) => showDialog<String>(
        context: context,
        builder: (_) => Dialog(insetPadding: const EdgeInsets.all(16), child: RepoListDialog(ctrl: ctrl)),
      );

  @override
  State<RepoListDialog> createState() => _RepoListDialogState();
}

class _RepoListDialogState extends State<RepoListDialog> {
  String? _added;
  String? _error;

  Future<void> _run(Future<void> Function() job) async {
    try {
      await job();
      if (mounted) setState(() => _error = null);
    } on Object catch (e) {
      if (mounted) setState(() => _error = e is HostException && e.status == 422 ? repoAddError(e) : '바꾸지 못했어요: $e');
    }
  }

  Future<void> _addFolder() => _run(() async {
        final path = await pathPicker.folder(title: pickRepoTitle);
        if (path == null) return;
        _added = (await widget.ctrl.addRepo(path))['path'] as String;
      });

  Future<void> _fromGithub() async {
    final path = await GithubCloneDialog.open(context, widget.ctrl);
    if (path != null) _added = path;
  }

  Future<void> _repick(String old) => _run(() async {
        final path = await pathPicker.folder(title: pickRepoTitle);
        if (path == null) return;
        _added = (await widget.ctrl.addRepo(path))['path'] as String;
        await widget.ctrl.forgetRepo(old);
      });

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return ListenableBuilder(
      listenable: widget.ctrl,
      builder: (context, _) {
        final repos = ((widget.ctrl.options?['repos'] as List?) ?? const []).cast<Map<String, dynamic>>();
        return ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
              Text('저장소 목록', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: c.text)),
              const SizedBox(height: 4),
              Text('«목록에서 빼기» 를 누르면 폴더도 지울지 물어봐요. GitHub 저장소는 지우지 않아요. 최근에 쓴 10개까지 기억합니다.',
                  style: TextStyle(fontSize: 12.5, color: c.muted)),
              const SizedBox(height: 12),
              Flexible(
                child: Container(
                  decoration: glass(context, radius: 10, shadow: false),
                  child: repos.isEmpty
                      ? Padding(padding: const EdgeInsets.all(14), child: Text('등록한 저장소가 없어요', style: TextStyle(color: c.muted)))
                      : ListView.separated(
                          shrinkWrap: true,
                          itemCount: repos.length,
                          separatorBuilder: (_, _) => Divider(height: 1, color: c.border),
                          itemBuilder: (context, k) => _row(context, repos[k]),
                        ),
                ),
              ),
              if (_error != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(_error!, style: TextStyle(color: c.danger))),
              const SizedBox(height: 14),
              Row(children: [
                if (pathPicker.available)
                  OutlinedButton.icon(
                    key: const Key('repo-list-add'),
                    onPressed: () => unawaited(_addFolder()),
                    icon: const Icon(Icons.folder_open_outlined, size: 18),
                    label: const Text('폴더에서 저장소 추가'),
                  ),
                const SizedBox(width: 8),
                OutlinedButton.icon(
                  key: const Key('repo-list-github'),
                  onPressed: () => unawaited(_fromGithub()),
                  icon: const Icon(Icons.cloud_download_outlined, size: 18),
                  label: const Text('GitHub 에서 가져오기'),
                ),
                const Spacer(),
                TextButton(onPressed: () => Navigator.of(context).pop(_added), child: const Text('닫기')),
              ]),
            ]),
          ),
        );
      },
    );
  }

  Widget _row(BuildContext context, Map<String, dynamic> r) {
    final c = context.colors;
    final slug = '${r['slug'] ?? ''}';
    final path = '${r['path'] ?? ''}';
    final missing = r['exists'] == false;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      child: Row(children: [
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(repoName(slug), style: TextStyle(fontWeight: FontWeight.w700, color: c.text)),
            if (missing)
              Text('폴더를 찾지 못했어요: $path', key: Key('repo-missing-$path'), style: TextStyle(fontSize: 12.5, color: c.danger))
            else
              Text('${repoOwner(slug)} · $path', style: TextStyle(fontSize: 12.5, color: c.muted)),
          ]),
        ),
        const SizedBox(width: 10),
        if (missing && pathPicker.available) ...[
          OutlinedButton(key: Key('repo-repick-$path'), onPressed: () => unawaited(_repick(path)), child: const Text('다시 고르기')),
          const SizedBox(width: 6),
        ],
        OutlinedButton(
          key: Key('repo-forget-$path'),
          // 11/12: 폴더도 지울지 묻는다. 남은 변경이 있으면 알리고 폴더 지우기는 막는다
          onPressed: () => unawaited(RepoRemoveDialog.open(context, widget.ctrl, path: path, name: repoName(slug))),
          child: const Text('목록에서 빼기'),
        ),
      ]),
    );
  }
}

/// «목록에서 빼기» 확인 창(11/12). 먼저 호스트가 그 폴더의 git 상태를 본다.
/// 깨끗하면 «목록에서만 빼기 · 폴더도 지우기(휴지통) · 닫기», 남은 변경이 있거나 지우지 않는 폴더면 «목록에서만 빼기 · 닫기» 만 둔다.
class RepoRemoveDialog extends StatefulWidget {
  const RepoRemoveDialog({super.key, required this.ctrl, required this.path, required this.name});

  final AutomationController ctrl;
  final String path;
  final String name;

  static Future<void> open(BuildContext context, AutomationController ctrl, {required String path, required String name}) => showDialog<void>(
        context: context,
        builder: (_) => Dialog(insetPadding: const EdgeInsets.all(16), child: RepoRemoveDialog(ctrl: ctrl, path: path, name: name)),
      );

  @override
  State<RepoRemoveDialog> createState() => _RepoRemoveDialogState();
}

class _RepoRemoveDialogState extends State<RepoRemoveDialog> {
  Map<String, dynamic>? _state;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final got = await widget.ctrl.client.repoState(widget.path);
      if (mounted) setState(() => _state = got);
    } on Object catch (e) {
      // 상태를 못 읽어도 목록에서만 빼기는 할 수 있다. 폴더 지우기는 숨긴다
      if (mounted) setState(() => _error = 'git 상태를 읽지 못했어요: $e');
    }
  }

  Future<void> _do(Future<void> Function() job) async {
    setState(() => _busy = true);
    try {
      await job();
      if (mounted) Navigator.of(context).pop();
    } on Object catch (e) {
      if (mounted) setState(() => _error = '하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final s = _state;
    final clean = s?['clean'] == true;
    final blocked = s?['blocked'] as String?;
    final dirty = ((s?['dirty'] as List?) ?? const []).cast<String>();
    final dirtyCount = (s?['dirty_count'] as num?)?.toInt() ?? 0;
    final unpushed = ((s?['unpushed'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final stash = (s?['stash'] as num?)?.toInt() ?? 0;
    final leftovers = dirtyCount > 0 || unpushed.isNotEmpty || stash > 0;
    final mono = TextStyle(fontFamily: 'Consolas', fontSize: 12.5, color: c.text);
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 620),
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
          Text('${widget.name} 목록에서 빼기', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: c.text)),
          const SizedBox(height: 4),
          Text(widget.path, style: TextStyle(fontSize: 12.5, color: c.muted)),
          const SizedBox(height: 12),
          if (s == null && _error == null)
            const Padding(padding: EdgeInsets.all(12), child: Center(child: CircularProgressIndicator()))
          else if (blocked != null)
            Text('$blocked. 목록에서만 뺄 수 있어요.', style: TextStyle(color: c.text))
          else if (leftovers) ...[
            Text('남은 변경이 있어요. 폴더를 지우려면 커밋 · push 한 뒤 다시 해 주세요.', style: TextStyle(fontWeight: FontWeight.w700, color: c.danger)),
            const SizedBox(height: 8),
            Flexible(
              child: SingleChildScrollView(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  if (dirtyCount > 0) ...[
                    Text('커밋하지 않은 변경 $dirtyCount개', style: TextStyle(fontWeight: FontWeight.w700, color: c.text)),
                    for (final line in dirty) Text(line, style: mono),
                    if (dirtyCount > dirty.length) Text('외 ${dirtyCount - dirty.length}개', style: TextStyle(color: c.muted)),
                    const SizedBox(height: 6),
                  ],
                  for (final u in unpushed) Text('올리지 않은 커밋: ${u['branch']} ${u['count']}개', style: TextStyle(color: c.text)),
                  if (stash > 0) Text('stash $stash개', style: TextStyle(color: c.text)),
                ]),
              ),
            ),
          ] else if (clean)
            Text('남은 변경이 없어요. 폴더도 지우면 윈도우 휴지통으로 보내요(휴지통에서 되살릴 수 있어요).', style: TextStyle(color: c.text)),
          if (_error != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(_error!, style: TextStyle(color: c.danger))),
          const SizedBox(height: 16),
          Wrap(alignment: WrapAlignment.end, spacing: 8, runSpacing: 8, children: [
            TextButton(key: const Key('remove-close'), onPressed: _busy ? null : () => Navigator.of(context).pop(), child: const Text('닫기')),
            OutlinedButton(
              key: const Key('remove-list-only'),
              onPressed: _busy ? null : () => unawaited(_do(() => widget.ctrl.forgetRepo(widget.path))),
              child: const Text('목록에서만 빼기'),
            ),
            if (clean)
              FilledButton(
                key: const Key('remove-trash'),
                style: FilledButton.styleFrom(backgroundColor: c.danger),
                onPressed: _busy ? null : () => unawaited(_do(() => widget.ctrl.trashRepo(widget.path))),
                child: const Text('폴더도 지우기(휴지통)'),
              ),
          ]),
        ]),
      ),
    );
  }
}
