import 'dart:async';

import 'package:flutter/material.dart';

import '../../state/automation_controller.dart';
import '../glass.dart';
import '../theme.dart';
import 'header.dart';
import 'marks.dart';

/// 자동화 홈 네 칸(11/11 설계 2-2): 내가 할 일 → 지금 도는 것 → 대기열 → 최근 끝난 것.
/// 호스트의 /automation/home 한 번으로 그린다. 넓은 창에서는 두 줄 두 칸, 좁은 창에서는 한 줄로 쌓는다.
class AutomationHome extends StatelessWidget {
  const AutomationHome({
    super.key,
    required this.ctrl,
    required this.header,
    required this.onOpenRun,
    required this.onJudge,
    required this.onProgress,
    required this.onAssign,
    required this.onNewDirection,
  });

  final AutomationController ctrl;
  final HeaderBuilder header;

  /// 실행의 끝난 뒤 화면(기록 탭)
  final ValueChanged<String> onOpenRun;

  /// 포기한 작업의 판단 화면
  final ValueChanged<String> onJudge;

  /// 진행 탭(방향 카드도 거기 있다)
  final VoidCallback onProgress;
  final VoidCallback onAssign;
  final VoidCallback onNewDirection;

  List<Map<String, dynamic>> _rows(String key) => ((ctrl.home?[key] as List?) ?? const []).cast<Map<String, dynamic>>();

  @override
  Widget build(BuildContext context) {
    final todo = _rows('todo'), running = _rows('running'), queue = _rows('queue'), recent = _rows('recent'), held = _rows('held');
    final cards = [
      _Card(title: '내가 할 일', count: todo.length, empty: '할 일이 없어요', children: [for (final t in todo) _todoLine(context, t)]),
      _Card(title: '지금 도는 것', count: running.length, empty: '지금 도는 것이 없어요', children: [for (final r in running) _runningLine(context, r)]),
      _Card(title: '대기열', count: queue.where((q) => q['state'] == 'waiting').length, empty: '대기열이 비어 있어요',
          children: [for (final q in queue) _queueLine(context, q)]),
      _Card(title: '최근 끝난 것', empty: '끝난 실행이 없어요', children: [for (final r in recent) _recentLine(context, r)]),
    ];
    return Column(
      key: const Key('automation-home'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        header(null, [
          OutlinedButton.icon(
            key: const Key('new-direction'),
            style: lineButton(context, height: 36),
            onPressed: onNewDirection,
            icon: const Icon(Icons.add, size: 18),
            label: const Text('새 방향'),
          ),
          FilledButton.icon(key: const Key('assign-open'), onPressed: onAssign, icon: const Icon(Icons.playlist_add, size: 18), label: const Text('이슈 맡기기')),
        ]),
        Expanded(
          child: LayoutBuilder(
            builder: (context, size) {
              final wide = size.maxWidth >= 900;
              final body = wide
                  ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      _pair(cards[0], cards[1]),
                      const SizedBox(height: 16),
                      _pair(cards[2], cards[3]),
                    ])
                  : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      for (final card in cards) Padding(padding: const EdgeInsets.only(bottom: 14), child: card),
                    ]);
              final top = held.isEmpty
                  ? body
                  : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      _Card(key: const Key('held-card'), title: '앱을 끄면서 멈춘 작업', empty: '', children: [for (final h in held) _heldLine(context, h)]),
                      const SizedBox(height: 16),
                      body,
                    ]);
              final withCheck = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                _GithubCheck(ctrl: ctrl),
                const SizedBox(height: 10),
                top,
              ]);
              return SingleChildScrollView(padding: EdgeInsets.fromLTRB(wide ? 28 : 16, 4, wide ? 28 : 16, 28), child: withCheck);
            },
          ),
        ),
      ],
    );
  }

  // 두 칸이 서로 높이를 맞추지 않는다. 할 일이 길어도 옆 칸이 늘어나 아래 칸을 밀어내지 않게 한다(11/11 실제 데이터 18줄)
  Widget _pair(Widget a, Widget b) => Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(flex: 5, child: a),
        const SizedBox(width: 16),
        Expanded(flex: 4, child: b),
      ]);

  Widget _todoLine(BuildContext context, Map<String, dynamic> t) {
    final c = context.colors;
    final kind = t['kind'] as String?;
    final (word, dot) = switch (kind) {
      'merge' => ('main 에 병합 승인', const Color(0xFFE8B45A)),
      'judge' => ('포기한 작업 판단', c.danger),
      'pending' => ('확인 필요', c.muted),
      _ => ('방향 결정', c.accent),
    };
    final sub = [t['repo'], t['title'], t['reason']].where((x) => x != null && '$x'.isNotEmpty).join(' · ');
    return _Line(
      lead: Container(width: 9, height: 9, margin: const EdgeInsets.only(top: 6), decoration: BoxDecoration(color: dot, shape: BoxShape.circle)),
      title: word,
      sub: sub,
      chip: t['main_conflict'] == true ? 'main 과 충돌 있음' : null,
      action: kind == 'pending' ? 'GitHub 에서 열기' : '열기',
      onAction: () => switch (kind) {
        'pending' => unawaited(openGithub('${t['url'] ?? ''}')),
        'merge' => onOpenRun(t['run'] as String),
        'judge' => onJudge(t['job'] as String),
        _ => () {
            unawaited(ctrl.showDirection(t['direction'] as String)); // 그 방향의 카드를 진행 탭에 보인다
            onProgress();
          }(),
      },
    );
  }

  Widget _runningLine(BuildContext context, Map<String, dynamic> r) {
    final counts = (r['counts'] as Map?)?.cast<String, dynamic>();
    final parts = [
      r['kind'] == 'direction' ? '방향' : '맡긴 이슈',
      '이슈 ${r['issues'] ?? 0}개',
      if (r['phase'] != null) _phaseWord(r['phase'] as String),
      if (counts != null) '합침 ${counts['merged'] ?? 0} · 포기 ${counts['gave_up'] ?? 0} · 막힘 ${counts['blocked'] ?? 0}',
    ];
    return _Line(title: '${r['repo'] ?? ''}', sub: parts.join(' · '), action: '진행 보기', onAction: onProgress);
  }

  Widget _queueLine(BuildContext context, Map<String, dynamic> q) {
    final issues = ((q['issues'] as List?) ?? const []).map((n) => '#$n').join(' · ');
    final title = q['kind'] == 'direction' ? '${q['title'] ?? '방향'}' : issues;
    if (q['state'] == 'decision') {
      return _Line(title: title, sub: '결정 대기 — 내가 할 일에서 결정하면 다시 차례가 와요', faded: true);
    }
    if (q['state'] == 'failed') {
      // 같은 묶음이 세 번 터지거나 멈춰 더 돌리지 않는다. 뒤 묶음은 그대로 돈다(최종 검토 2)
      return _Line(
        title: title,
        sub: '세 번 실패해 멈췄어요 — ${q['error'] ?? ''}',
        faded: true,
        action: q['kind'] == 'bundle' ? '빼기' : null,
        onAction: q['kind'] == 'bundle' ? () => unawaited(ctrl.removeQueued(q['repo'] as String, q['entry'] as String)) : null,
      );
    }
    final ahead = (q['ahead'] as num?)?.toInt() ?? 0;
    final when = ahead == 0 ? '앞 작업이 끝나면 시작' : '앞에 $ahead개';
    return _Line(
      title: title,
      sub: '${q['repo'] ?? ''} · ${q['kind'] == 'direction' ? '방향' : '맡긴 이슈'} · $when',
      action: q['kind'] == 'bundle' ? '빼기' : null,
      onAction: q['kind'] == 'bundle' ? () => unawaited(ctrl.removeQueued(q['repo'] as String, q['entry'] as String)) : null,
    );
  }

  /// 앱을 완전히 종료하며 멈춘 저장소 하나(11/13). 끊긴 이슈와 멈춘 단계를 보이고, 다음에 할 일을 고르게 한다
  Widget _heldLine(BuildContext context, Map<String, dynamic> h) {
    final c = context.colors;
    final slug = '${h['repo'] ?? ''}';
    final issues = ((h['issues'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final cut = (h['interrupted'] as num?)?.toInt() ?? 0;
    final stamp = h['at'] as num?;
    final at = stamp == null ? null : DateTime.fromMillisecondsSinceEpoch((stamp * 1000).round());
    final when = at == null ? '' : '${_two(at.month)}-${_two(at.day)} ${_two(at.hour)}:${_two(at.minute)} 에 멈춤 · ';
    String issueLine(Map<String, dynamic> i) {
      final now = '${i['now'] ?? ''}';
      return '#${i['number']} ${i['title'] ?? ''}${now.isEmpty ? '' : ' — $now'}';
    }

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(slug, style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: c.text)),
        const SizedBox(height: 2),
        Text('$when대기열 ${h['waiting'] ?? 0}개 · 이어서 하면 멈춘 단계부터, 처음부터 하면 끊긴 이슈를 새로 시작해요',
            style: TextStyle(fontSize: 12.5, color: c.muted, height: 1.4)),
        for (final i in issues)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(issueLine(i), style: TextStyle(fontSize: 13, color: c.text, height: 1.4)),
          ),
        const SizedBox(height: 8),
        _HeldActions(ctrl: ctrl, slug: slug, fresh: issues.isNotEmpty, discard: cut > 0),
      ]),
    );
  }

  Widget _recentLine(BuildContext context, Map<String, dynamic> r) {
    final counts = (r['counts'] as Map?)?.cast<String, dynamic>() ?? const {};
    final at = _when(r['at'] as String?);
    return _Line(
      title: '${r['repo'] ?? ''}${at.isEmpty ? '' : ' · $at'}',
      sub: '합침 ${counts['merged'] ?? 0} · 포기 ${counts['gave_up'] ?? 0} · 건너뜀 ${counts['skipped'] ?? 0} · ${r['merged'] == true ? '병합함' : '병합 전'}',
      action: '기록에서 보기',
      onAction: () => onOpenRun(r['run'] as String),
    );
  }
}

String _two(int n) => n.toString().padLeft(2, '0');

String _when(String? at) => at == null || at.length < 16 ? '' : at.substring(5, 16).replaceFirst('T', ' ');

String _phaseWord(String kind) => switch (kind) {
      'planning' => '계획 중',
      'checking' => '묶음 끝 점검 중',
      'reporting' => '보고 쓰는 중',
      'waiting_lock' => '다른 실행이 끝나기를 기다리는 중',
      'starting' => '시작하는 중',
      _ => '이슈 진행 중',
    };

/// 할 일 위 한 줄(11/13): GitHub 를 언제 읽었는지 · 이미 끝나 뺀 것 · 다시 맞춰 보기 · 못 읽은 저장소
class _GithubCheck extends StatefulWidget {
  const _GithubCheck({required this.ctrl});

  final AutomationController ctrl;

  @override
  State<_GithubCheck> createState() => _GithubCheckState();
}

class _GithubCheckState extends State<_GithubCheck> {
  bool _open = false, _busy = false;
  String? _error;

  Future<void> _check() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.ctrl.checkGithub();
    } on Object catch (e) {
      if (mounted) setState(() => _error = '맞춰 보지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final home = widget.ctrl.home ?? const {};
    final hidden = ((home['hidden'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final checked = (home['checked'] as Map?)?.cast<String, dynamic>() ?? const {};
    final stamp = checked['at'] as num?;
    final at = stamp == null ? null : DateTime.fromMillisecondsSinceEpoch((stamp * 1000).round());
    final failed = ((checked['repos'] as Map?) ?? const {}).entries.where((e) => e.value != 'ok').toList();
    final small = TextStyle(fontSize: 12.5, color: c.muted, height: 1.4);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Wrap(spacing: 10, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text(at == null ? 'GitHub 와 아직 맞춰 보지 않았어요' : 'GitHub 기준 ${_two(at.hour)}:${_two(at.minute)}', style: small),
        if (hidden.isNotEmpty)
          LinkText('이미 끝나 뺀 것 ${hidden.length}개', key: const Key('gh-hidden-toggle'), size: 12.5, onTap: () => setState(() => _open = !_open)),
        TextButton.icon(
          key: const Key('gh-check'),
          onPressed: _busy ? null : () => unawaited(_check()),
          icon: _busy ? const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.sync, size: 16),
          label: const Text('GitHub 와 맞춰 보기'),
        ),
      ]),
      for (final f in failed)
        Text('GitHub 를 읽지 못한 저장소: ${f.key} — ${f.value}. 이 저장소는 기록대로 보여요', style: small.copyWith(color: c.danger)),
      if (_error != null) Text(_error!, style: small.copyWith(color: c.danger)),
      if (_open)
        Padding(
          padding: const EdgeInsets.only(top: 4, left: 2),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final h in hidden) Text('${h['repo'] ?? ''} · ${h['title'] ?? ''} · ${h['reason'] ?? ''}', style: small),
          ]),
        ),
    ]);
  }
}

/// «앱을 끄면서 멈춘 작업» 의 단추 셋. 보내는 동안은 모두 막아 두 번 눌러도 한 번만 보내고,
/// 호스트가 거절하면 이유를 단추 아래에 보인다(11/13 최종 검토 3)
class _HeldActions extends StatefulWidget {
  const _HeldActions({required this.ctrl, required this.slug, required this.fresh, required this.discard});

  final AutomationController ctrl;
  final String slug;
  final bool fresh, discard;

  @override
  State<_HeldActions> createState() => _HeldActionsState();
}

class _HeldActionsState extends State<_HeldActions> {
  bool _busy = false;
  String? _error;

  Future<void> _run(Future<void> Function() act) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await act();
    } on Object catch (e) {
      if (mounted) setState(() => _error = '하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final slug = widget.slug, ctrl = widget.ctrl;
    VoidCallback? go(Future<void> Function() act) => _busy ? null : () => unawaited(_run(act));
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
        FilledButton(
          key: Key('held-resume-$slug'),
          onPressed: go(() => ctrl.releaseHeld(slug, fresh: false)),
          child: const Text('이어서 하기'),
        ),
        if (widget.fresh)
          OutlinedButton(
            key: Key('held-fresh-$slug'),
            style: lineButton(context, height: 36),
            onPressed: go(() => ctrl.releaseHeld(slug, fresh: true)),
            child: const Text('처음부터 다시'),
          ),
        if (widget.discard)
          OutlinedButton(
            key: Key('held-discard-$slug'),
            style: lineButton(context, height: 36),
            onPressed: go(() => ctrl.discardHeld(slug)),
            child: const Text('대기열에서 빼기'),
          ),
        if (_busy) const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
      ]),
      if (_error != null)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text(_error!, style: TextStyle(fontSize: 12.5, color: c.danger, height: 1.4)),
        ),
    ]);
  }
}

/// 칸 하나. 줄은 다섯 개까지 보이고 나머지는 «나머지 n개 더 보기» 로 펼친다
class _Card extends StatefulWidget {
  const _Card({super.key, required this.title, required this.empty, required this.children, this.count});

  final String title, empty;
  final int? count;
  final List<Widget> children;

  @override
  State<_Card> createState() => _CardState();
}

class _CardState extends State<_Card> {
  static const shown = 5;
  bool _all = false;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final title = widget.title, empty = widget.empty, count = widget.count, children = widget.children;
    final rest = children.length - shown;
    final visible = _all || rest <= 0 ? children : children.take(shown).toList();
    return Container(
      padding: const EdgeInsets.fromLTRB(18, 14, 18, 14),
      decoration: glass(context, radius: 14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(children: [
            Text(title, style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: c.text)),
            if (count != null && count > 0) ...[
              const SizedBox(width: 8),
              Text('$count', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: c.muted)),
            ],
          ]),
          const SizedBox(height: 8),
          if (children.isEmpty) Text(empty, style: TextStyle(color: c.muted, fontSize: 13)) else ...visible,
          if (rest > 0)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton(onPressed: () => setState(() => _all = !_all), child: Text(_all ? '접기' : '나머지 $rest개 더 보기')),
            ),
        ],
      ),
    );
  }
}

class _Line extends StatelessWidget {
  const _Line({required this.title, required this.sub, this.lead, this.chip, this.action, this.onAction, this.faded = false});

  final String title, sub;
  final Widget? lead;
  final String? chip, action;
  final VoidCallback? onAction;
  final bool faded;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final ink = faded ? c.muted : c.text;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (lead != null) ...[lead!, const SizedBox(width: 10)],
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  Text(title, style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: ink)),
                  if (chip != null)
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                      decoration: glass(context, radius: 20, tint: c.danger, rim: c.danger.withValues(alpha: 0.5), shadow: false),
                      child: Text(chip!, style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: c.danger)),
                    ),
                ]),
                const SizedBox(height: 2),
                Text(sub, style: TextStyle(fontSize: 12.5, color: c.muted, height: 1.4)),
              ],
            ),
          ),
          if (action != null) ...[
            const SizedBox(width: 10),
            OutlinedButton(style: lineButton(context, height: 30, size: 12.5), onPressed: onAction, child: Text(action!)),
          ],
        ],
      ),
    );
  }
}
