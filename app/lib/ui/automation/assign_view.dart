import 'dart:async';

import 'package:flutter/material.dart';

import '../../state/automation_controller.dart';
import '../glass.dart';
import '../theme.dart';
import 'marks.dart';
import 'repo_picker.dart';
import 'report_markdown.dart';

/// 이슈 맡기기 화면(11/11 설계 2-3). 있는 이슈를 고르거나 새 이슈를 써서, 고른 이슈들을 «맡긴 묶음» 하나로 맡긴다.
/// 저장소가 바쁘면 호스트가 대기열에 넣는다. 체크한 이슈만 돈다(«전에 승인함» 이슈도 체크하지 않으면 돌지 않는다).
/// 같은 날 사용자 요청으로 대화상자에서 전체 화면 2단으로 바꿨다: 왼쪽 목록(체크), 오른쪽 본문 미리보기(줄을 누름), 아래 맡기기 줄.
class AssignView extends StatefulWidget {
  const AssignView({super.key, required this.ctrl, required this.onClose});

  final AutomationController ctrl;

  /// 자동화 홈으로 돌아간다(뒤로 가기 · 맡긴 뒤)
  final VoidCallback onClose;

  @override
  State<AssignView> createState() => _AssignViewState();
}

class _AssignViewState extends State<AssignView> {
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
  int? _shown; // 미리보기로 연 이슈
  final Map<int, Map<String, dynamic>> _previews = {};
  final Map<int, String> _previewErrors = {};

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
      // 11/12: gh 의 영어 오류 대신 쉬운 말로. 이슈 기능을 꺼 둔 저장소는 gh 가 «has disabled issues» 로 답한다
      final text = '$e';
      if (mounted) setState(() => _error = text.contains('has disabled issues') ? '이 저장소는 GitHub에 이슈가 없거나 이슈를 꺼 두었어요' : '이슈를 읽지 못했어요: $text');
    }
  }

  List<String> _tags(Map<String, dynamic> i) => ((i['tags'] as List?) ?? const []).cast<String>();

  bool _locked(Map<String, dynamic> i) => _tags(i).any((t) => t == 'queued' || t == 'running');

  /// 앱을 끄면서 멈춘 저장소면 맡겨도 돌지 않는다(11/13)
  bool get _held {
    final slug = _slug;
    return slug != null && ((widget.ctrl.home?['held'] as List?) ?? const []).any((h) => h is Map && h['repo'] == slug);
  }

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
      if (mounted) widget.onClose();
    } on Object catch (e) {
      setState(() => _error = '맡기지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _preview(int n) async {
    final repo = _repo;
    setState(() => _shown = n);
    if (repo == null || _previews.containsKey(n)) return;
    _previewErrors.remove(n);
    try {
      final got = await widget.ctrl.issuePreview(repo, n);
      if (mounted) setState(() => _previews[n] = got);
    } on Object catch (e) {
      if (mounted) setState(() => _previewErrors[n] = '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final bundles = ((widget.ctrl.options?['bundles'] as Map?) ?? const {'권장': {}}).keys.cast<String>().toList();
    final ahead = _ahead;
    final n = _checked.length;
    final word = ahead == null ? '$n개 맡기기' : '$n개 대기열에 넣기';
    return Column(
      key: const Key('assign-view'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(28, 18, 28, 4),
          child: Align(alignment: Alignment.centerLeft, child: LinkText('자동화 홈으로 돌아가기', onTap: widget.onClose)),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(28, 6, 28, 12),
          child: Wrap(
            spacing: 16,
            runSpacing: 10,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text('이슈 맡기기', style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: c.text)),
              // 11/12: 이름만 크게 보이는 공용 저장소 칸. 이 화면에서 바로 폴더를 골라 더하고 목록을 관리한다
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 360),
                child: RepoPicker(
                  key: const Key('assign-repo'),
                  ctrl: widget.ctrl,
                  value: _repo,
                  compact: true,
                  onChanged: (v) {
                    if (v == _repo) return;
                    setState(() {
                      _repo = v;
                      _issues = [];
                      _checked.clear();
                      _shown = null;
                      _previews.clear();
                      _previewErrors.clear();
                      _error = null;     // 앞 저장소의 안내를 남기지 않는다(11/12)
                    });
                    unawaited(_loadIssues());
                  },
                ),
              ),
              SegmentedButton<String>(
                key: const Key('assign-mode'),
                showSelectedIcon: false,
                segments: const [ButtonSegment(value: 'pick', label: Text('있는 이슈')), ButtonSegment(value: 'write', label: Text('새 이슈 쓰기'))],
                selected: {_mode},
                onSelectionChanged: (s) => setState(() => _mode = s.first),
              ),
            ],
          ),
        ),
        Expanded(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 28),
            child: _mode == 'pick'
                ? LayoutBuilder(builder: (context, box) {
                    // 넓으면 왼쪽 목록 · 오른쪽 미리보기, 좁으면 위아래로 놓는다
                    if (box.maxWidth >= 900) {
                      return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        SizedBox(width: 440, child: _list(context)),
                        const SizedBox(width: 16),
                        Expanded(child: _previewPane(context)),
                      ]);
                    }
                    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      Expanded(child: _list(context)),
                      const SizedBox(height: 12),
                      Expanded(child: _previewPane(context)),
                    ]);
                  })
                : SingleChildScrollView(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: _writePart(context))),
          ),
        ),
        // 아래 맡기기 줄: 목록이 길어도 늘 보인다
        Container(
          margin: const EdgeInsets.fromLTRB(28, 12, 28, 18),
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
          decoration: glass(context, radius: 12, shadow: false),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
            if (_held)
              Padding(
                key: const Key('assign-held'),
                padding: const EdgeInsets.only(bottom: 8),
                child: Text(
                  '이 저장소 대기열은 앱을 끄면서 멈춰 있어요. 맡기면 대기열에 들어가고, 홈의 «앱을 끄면서 멈춘 작업» 에서 «이어서 하기» 를 누르면 돌아요.',
                  style: TextStyle(fontSize: 13, color: c.text, height: 1.5),
                ),
              )
            else if (ahead != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Text(
                  '이 저장소는 지금 다른 작업이 도는 중이에요(이슈 ${ahead.issues}개, ${ahead.minutes}분째). 대기열에 넣으면 앞 작업이 끝나는 대로 시작해요. 창을 닫아도 알림 영역에서 계속 돌아요.',
                  style: TextStyle(fontSize: 13, color: c.text, height: 1.5),
                ),
              ),
            Wrap(
              spacing: 14,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              alignment: WrapAlignment.end,
              children: [
                Text('체크 $n개', style: TextStyle(fontSize: 13, color: c.muted)),
                Row(mainAxisSize: MainAxisSize.min, children: [
                  Text('모델  ', style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: c.muted)),
                  DropdownButton<String>(
                    key: const Key('assign-bundle'),
                    value: bundles.contains(_bundle) ? _bundle : bundles.first,
                    items: [for (final b in bundles) DropdownMenuItem(value: b, child: Text(b))],
                    onChanged: (v) => setState(() => _bundle = v ?? _bundle),
                  ),
                ]),
                if (n > 1)
                  Row(mainAxisSize: MainAxisSize.min, children: [
                    // 11/12: «동시에» 만으로는 뜻을 알기 어렵다는 사용자 질문 → 이름을 풀고 설명 말풍선을 단다
                    Tooltip(
                      message: '체크한 이슈 가운데 몇 개를 같은 시간에 돌릴지 정해요. 하나가 끝나면 다음 이슈가 들어가요.\n'
                          '크게 고를수록 빨리 끝나지만 사용 한도를 빨리 쓰고, 같은 파일을 고치는 이슈끼리는 합칠 때 부딪힐 수 있어요.\n'
                          '앞 이슈의 결과가 있어야 하는 이슈가 섞여 있으면 1 을 고르세요(체크한 순서대로 돌아요).',
                      waitDuration: const Duration(milliseconds: 300),
                      child: Padding(
                        padding: const EdgeInsets.only(right: 8),
                        child: Text('동시에 돌릴 이슈 수', style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: c.muted)),
                      ),
                    ),
                    SegmentedButton<String>(
                      key: const Key('assign-parallel'),
                      showSelectedIcon: false,
                      segments: const [ButtonSegment(value: '1', label: Text('1')), ButtonSegment(value: '2', label: Text('2')), ButtonSegment(value: '3', label: Text('3'))],
                      selected: {'$_parallel'},
                      onSelectionChanged: (s) => setState(() => _parallel = int.parse(s.first)),
                    ),
                  ]),
                FilledButton(key: const Key('assign-go'), onPressed: _busy || n == 0 ? null : _go, child: Text(word)),
              ],
            ),
            if (_error != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(_error!, style: TextStyle(color: c.danger))),
          ]),
        ),
      ],
    );
  }

  Widget _list(BuildContext context) {
    final c = context.colors;
    final q = _search.text.trim();
    final shown = _issues.where((i) => q.isEmpty || '${i['title']}'.contains(q) || '${i['number']}'.contains(q)).toList();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      TextField(key: const Key('assign-search'), controller: _search, decoration: const InputDecoration(isDense: true, hintText: '제목이나 번호로 찾기')),
      const SizedBox(height: 8),
      Expanded(
        child: Container(
          decoration: glass(context, radius: 10, shadow: false),
          child: _loading
              ? const Center(child: CircularProgressIndicator())
              : shown.isEmpty
                  ? Padding(padding: const EdgeInsets.all(14), child: Text('열린 이슈가 없어요', style: TextStyle(color: c.muted)))
                  : ListView.builder(itemCount: shown.length, itemBuilder: (context, k) => _issueRow(context, shown[k])),
        ),
      ),
      Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Text('줄을 누르면 오른쪽에서 본문을 봅니다. 체크한 이슈만 돌립니다(«전에 승인함» 이슈도 체크해야 돕니다).',
            style: TextStyle(fontSize: 12.5, color: c.muted)),
      ),
    ]);
  }

  Widget _issueRow(BuildContext context, Map<String, dynamic> i) {
    final c = context.colors;
    final n = (i['number'] as num).toInt();
    final locked = _locked(i);
    final on = _checked.contains(n);
    void toggle() => setState(() => on ? _checked.remove(n) : _checked.add(n));
    return Material(
      color: _shown == n ? c.accent.withValues(alpha: 0.14) : Colors.transparent,
      child: InkWell(
        key: Key('assign-issue-$n'),
        onTap: () => unawaited(_preview(n)), // 줄은 미리보기, 체크는 체크박스(11/11)
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
          child: Row(children: [
            Checkbox(key: Key('assign-check-$n'), value: on, onChanged: locked ? null : (_) => toggle()),
            SizedBox(width: 40, child: Text('#$n', style: TextStyle(color: c.muted, fontSize: 13))),
            // 목록은 요약 자리라 두 줄까지. 전체 제목은 오른쪽 미리보기에서 본다
            Expanded(child: Text('${i['title'] ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 14, color: locked ? c.muted : c.text))),
            for (final t in _tags(i)) ...[const SizedBox(width: 6), _tag(context, t)],
          ]),
        ),
      ),
    );
  }

  Widget _previewPane(BuildContext context) {
    final c = context.colors;
    final n = _shown;
    final data = n == null ? null : _previews[n];
    final err = n == null ? null : _previewErrors[n];
    Widget body;
    if (n == null) {
      body = Center(child: Text('이슈를 누르면 본문이 여기에 보여요', style: TextStyle(color: c.muted)));
    } else if (err != null) {
      body = Padding(padding: const EdgeInsets.all(16), child: Text('#$n 본문을 읽지 못했어요: $err', style: TextStyle(color: c.danger)));
    } else if (data == null) {
      body = const Center(child: CircularProgressIndicator());
    } else {
      final labels = ((data['labels'] as List?) ?? const []).cast<String>();
      final updated = '${data['updated_at'] ?? ''}';
      final meta = [
        if (labels.isNotEmpty) '라벨 ${labels.join(', ')}',
        if (data['author'] != null) '작성 ${data['author']}',
        if (updated.length >= 10) '갱신 ${updated.substring(0, 10)}',
        '댓글 ${data['comments'] ?? 0}',
      ].join(' · ');
      final text = '${data['body'] ?? ''}'.trim();
      final url = data['url'] as String?;
      body = SingleChildScrollView(
        padding: const EdgeInsets.all(18),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('#$n ${data['title'] ?? ''}', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: c.text)),
          const SizedBox(height: 6),
          Text(meta, style: TextStyle(fontSize: 12.5, color: c.muted)),
          Divider(height: 24, color: c.border),
          if (text.isEmpty) Text('본문이 없어요', style: TextStyle(color: c.muted)) else ReportMarkdown(text, panels: false),
          if (url != null) ...[
            const SizedBox(height: 16),
            Align(alignment: Alignment.centerLeft, child: OutlinedButton(onPressed: () => unawaited(openGithub(url)), child: const Text('GitHub 에서 열기'))),
          ],
        ]),
      );
    }
    return Container(key: const Key('assign-preview'), decoration: glass(context, radius: 10, shadow: false), child: body);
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
