import 'dart:async';

import 'package:flutter/material.dart';

import '../../state/automation_controller.dart';
import '../theme.dart';

/// 방향 진행 줄과 사람을 부르는 카드(11/08 설계 «앱 화면»). 기록을 읽어 그리고, 단추는 호스트에 요청만 보낸다.
class DirectionBar extends StatelessWidget {
  const DirectionBar({super.key, required this.ctrl, this.onJudge});

  final AutomationController ctrl;
  final ValueChanged<int>? onJudge;

  @override
  Widget build(BuildContext context) {
    final d = ctrl.direction;
    if (d == null) return const SizedBox.shrink();
    final c = context.colors;
    final chunks = ((d['chunks'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final issues = ((d['issues'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final done = chunks.where((x) => x['result'] != null).length;
    final merged = issues.where((i) => i['state'] == 'merged').length;
    final notices = ((d['notices'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final alive = d['alive'] as String? ?? 'dead';
    final status = d['status'] as String? ?? '';
    final wait = (d['wait'] as Map?)?.cast<String, dynamic>();
    final limit = (d['limit_reset_at'] as num?)?.toInt();
    final current = (d['current'] as num?)?.toInt();
    final word = switch (status) {
      'planning' => '총괄이 계획하는 중',
      'running' => current == null ? '진행 중' : '덩어리 $current 진행 중',
      'waiting' => '사람을 기다리는 중',
      'limit' => '사용 한도 대기',
      'queued' => '다른 실행이 끝나기를 기다리는 중',
      'stopped' => '멈춤',
      'done' => '끝남',
      'failed' => '실행기 오류로 멈춤',
      _ => status,
    };
    final runnerGone = alive == 'dead' && const {'planning', 'running', 'limit', 'queued'}.contains(status);
    // 11/09 실시험 3: 총괄이 계획하는 동안 · 덩어리 끝 점검 동안 «지금» 탭이 비어 진행 중인지 알 수 없었다
    final phase = (d['phase'] as Map?)?.cast<String, dynamic>();
    final phaseText = switch (phase?['kind']) {
      'planning' => '총괄이 다음 묶음을 계획하는 중',
      'checking' => '묶음 끝 점검 중(통합 리뷰 · 화면 대조)',
      'reporting' => '방향 마무리 보고를 쓰는 중',
      _ => null,
    };
    final since = DateTime.tryParse('${phase?['at'] ?? ''}');
    final phaseWord = phaseText == null ? null : since == null ? phaseText : '$phaseText · ${_hm(since)}부터';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Container(
          key: const Key('direction-bar'),
          margin: const EdgeInsets.fromLTRB(28, 0, 28, 10),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          decoration: BoxDecoration(border: Border.all(color: c.border), borderRadius: BorderRadius.circular(10), color: c.card),
          child: Wrap(
            spacing: 14,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 420),
                child: Text(d['text'] as String? ?? '', maxLines: 1, overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontWeight: FontWeight.w700, color: c.text)),
              ),
              _chip(context, chunks.isEmpty ? '계획 전' : '덩어리 $done/${chunks.length}'),
              _chip(context, '합친 이슈 $merged'),
              _chip(context, word),
              if (status == 'limit' && limit != null) _chip(context, '풀리는 시각 ${_clock(limit)}'),
              if (alive == 'silent') _chip(context, '응답 없음', danger: true),
              if (notices.isNotEmpty)
                TextButton(onPressed: () => _showNotices(context, notices), child: Text('알림 ${notices.length}')),
              if (runnerGone || status == 'stopped' || status == 'failed')
                FilledButton(key: const Key('direction-resume'), onPressed: () => unawaited(ctrl.resumeDirection()), child: const Text('이어 가기'))
              else if (alive != 'dead')
                PopupMenuButton<String>(
                  key: const Key('direction-stop'),
                  tooltip: '멈춤',
                  onSelected: (w) => unawaited(ctrl.stopDirection(w)),
                  itemBuilder: (_) => const [
                    PopupMenuItem(value: 'after_step', child: Text('지금 단계 뒤에 멈춤')),
                    PopupMenuItem(value: 'now', child: Text('즉시 멈춤')),
                  ],
                  child: Padding(padding: const EdgeInsets.all(6), child: Text('멈춤 ▾', style: TextStyle(color: c.text))),
                ),
            ],
          ),
        ),
        if (phaseWord != null)
          Padding(
            key: const Key('direction-phase'),
            padding: const EdgeInsets.fromLTRB(30, 0, 28, 10),
            child: Text(phaseWord, style: TextStyle(fontSize: 13.5, color: c.text)),
          ),
        if (runnerGone)
          _note(context, '실행기가 멈췄어요. «이어 가기»를 누르면 기록에서 이어서 진행해요.'),
        if (wait != null && wait['kind'] == 'approval') ApprovalPanel(ctrl: ctrl, chunk: (wait['chunk'] as num).toInt()),
        if (wait != null && (wait['kind'] == 'switch' || wait['kind'] == 'failed')) SwitchCard(ctrl: ctrl, wait: wait, onJudge: onJudge),
      ],
    );
  }

  Widget _chip(BuildContext context, String text, {bool danger = false}) {
    final c = context.colors;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
      decoration: BoxDecoration(color: (danger ? c.danger : c.accent).withValues(alpha: 0.12), borderRadius: BorderRadius.circular(20)),
      child: Text(text, style: TextStyle(fontSize: 12.5, color: c.text)),
    );
  }

  Widget _note(BuildContext context, String text) => Container(
        margin: const EdgeInsets.fromLTRB(28, 0, 28, 10),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
        decoration: BoxDecoration(color: context.colors.danger.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(8)),
        child: Text(text, style: TextStyle(fontSize: 13.5, color: context.colors.text)),
      );

  static String _hm(DateTime t) => '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

  static String _clock(int unix) {
    final t = DateTime.fromMillisecondsSinceEpoch(unix * 1000);
    String two(int v) => v.toString().padLeft(2, '0');
    return '${two(t.month)}/${two(t.day)} ${two(t.hour)}:${two(t.minute)}';
  }

  Future<void> _showNotices(BuildContext context, List<Map<String, dynamic>> notices) => showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('알림'),
          content: SizedBox(
            width: 560,
            child: ListView(shrinkWrap: true, children: [for (final n in notices.reversed) ListTile(dense: true, title: Text(n['text'] as String? ?? ''))]),
          ),
          actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('닫기'))],
        ),
      );
}

/// 덩어리 이슈 목록을 보고 고치거나 빼고 승인한다. 다시 계획을 요청할 수도 있다.
class ApprovalPanel extends StatefulWidget {
  const ApprovalPanel({super.key, required this.ctrl, required this.chunk});

  final AutomationController ctrl;
  final int chunk;

  @override
  State<ApprovalPanel> createState() => _ApprovalPanelState();
}

class _ApprovalPanelState extends State<ApprovalPanel> {
  final Map<String, TextEditingController> _titles = {}, _bodies = {};
  final Set<String> _dropped = {};
  final _replan = TextEditingController();
  bool _busy = false;

  List<Map<String, dynamic>> get _issues => ((widget.ctrl.direction?['issues'] as List?) ?? const [])
      .cast<Map<String, dynamic>>()
      .where((i) => i['chunk'] == widget.chunk && i['number'] == null && i['state'] == 'planned')
      .toList();

  TextEditingController _t(Map<String, dynamic> i) => _titles.putIfAbsent(i['key'] as String, () => TextEditingController(text: i['title'] as String? ?? ''));
  TextEditingController _b(Map<String, dynamic> i) => _bodies.putIfAbsent(i['key'] as String, () => TextEditingController(text: i['body'] as String? ?? ''));

  @override
  void dispose() {
    for (final x in [..._titles.values, ..._bodies.values, _replan]) {
      x.dispose();
    }
    super.dispose();
  }

  Future<void> _go(Future<void> Function() call) async {
    setState(() => _busy = true);
    try {
      await call();
    } on Object catch (e) {
      if (mounted) ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text('요청하지 못했어요: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final d = widget.ctrl.direction!;
    final chunk = ((d['chunks'] as List?) ?? const []).cast<Map<String, dynamic>>().where((x) => x['n'] == widget.chunk).firstOrNull;
    final issues = _issues;
    return Container(
      key: const Key('approval-panel'),
      margin: const EdgeInsets.fromLTRB(28, 0, 28, 10),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(border: Border.all(color: c.accent), borderRadius: BorderRadius.circular(10)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('덩어리 ${widget.chunk} 승인 대기${chunk == null ? '' : ' · ${chunk['title']}'}',
              style: TextStyle(fontWeight: FontWeight.w800, color: c.text)),
          if ((d['understood'] as String?)?.isNotEmpty == true && widget.chunk == 1)
            Padding(padding: const EdgeInsets.only(top: 6), child: Text('총괄이 이해한 내용: ${d['understood']}', style: TextStyle(color: c.muted))),
          if ((d['pr_reason'] as String?)?.isNotEmpty == true && widget.chunk == 1)
            Padding(padding: const EdgeInsets.only(top: 4), child: Text('PR 단위 추천: ${d['pr_unit_now']} — ${d['pr_reason']}', style: TextStyle(color: c.muted))),
          if (widget.chunk == 1)
            for (final x in ((d['chunks'] as List?) ?? const []).cast<Map<String, dynamic>>())
              Text('${x['n']}. ${x['title']} — ${x['goal']}', style: TextStyle(fontSize: 13, color: c.muted)),
          const SizedBox(height: 8),
          for (final i in issues)
            Opacity(
              opacity: _dropped.contains(i['key']) ? 0.4 : 1,
              child: ExpansionTile(
                key: Key('issue-${i['key']}'),
                tilePadding: EdgeInsets.zero,
                title: TextField(key: Key('title-${i['key']}'), controller: _t(i), decoration: const InputDecoration(isDense: true)),
                trailing: IconButton(
                  tooltip: _dropped.contains(i['key']) ? '되살리기' : '빼기',
                  icon: Icon(_dropped.contains(i['key']) ? Icons.undo : Icons.remove_circle_outline),
                  onPressed: () => setState(() => _dropped.contains(i['key']) ? _dropped.remove(i['key']) : _dropped.add(i['key'] as String)),
                ),
                children: [TextField(controller: _b(i), maxLines: 8, minLines: 3, style: const TextStyle(fontSize: 13))],
              ),
            ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 10,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              SizedBox(
                width: 320,
                child: TextField(controller: _replan, decoration: const InputDecoration(isDense: true, hintText: '다시 계획 요청 (예: 2번은 더 잘게)')),
              ),
              OutlinedButton(
                onPressed: _busy || _replan.text.trim().isEmpty ? null : () => _go(() => widget.ctrl.replan(_replan.text.trim())),
                child: const Text('다시 계획'),
              ),
              FilledButton(
                key: const Key('approve'),
                onPressed: _busy
                    ? null
                    : () => _go(() => widget.ctrl.approveChunk(widget.chunk, [
                          for (final i in issues)
                            if (!_dropped.contains(i['key']))
                              {'key': i['key'], 'title': _t(i).text.trim(), 'body': _b(i).text, 'after': i['after'] ?? []},
                        ])),
                child: const Text('승인하고 시작'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// 방향 전환 · 계획 실패 카드. 사람이 다음을 고른다.
class SwitchCard extends StatefulWidget {
  const SwitchCard({super.key, required this.ctrl, required this.wait, this.onJudge});

  final AutomationController ctrl;
  final Map<String, dynamic> wait;
  /// 카드의 이슈 칩(«#번호 이름»)을 누르면 그 이슈의 판단 화면을 연다
  final ValueChanged<int>? onJudge;

  @override
  State<SwitchCard> createState() => _SwitchCardState();
}

/// 11/09 실시험 3: «방향을 바꿔야 할 것 같아요» · «대안으로 진행» 같은 문장을 이해하기 어려웠다(사용자).
/// 제목은 정해 달라는 것(ask), 이어서 무슨 일 · 고르면 어떻게 되나, 근거는 접어 둔다.
class _SwitchCardState extends State<SwitchCard> {
  final _note = TextEditingController();
  bool _showEvidence = false;

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final w = widget.wait;
    final failed = w['kind'] == 'failed';
    final issues = ((w['issues'] as List?) ?? const []).whereType<Map>().map((m) => m.cast<String, dynamic>()).where((m) => m['number'] is num).toList();
    return Container(
      key: const Key('switch-card'),
      margin: const EdgeInsets.fromLTRB(28, 0, 28, 10),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(border: Border.all(color: c.danger), borderRadius: BorderRadius.circular(10), color: c.danger.withValues(alpha: 0.06)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text((w['ask'] as String?)?.isNotEmpty == true ? w['ask'] as String : (failed ? '계획을 세우지 못했어요' : '방향을 바꿔야 할 것 같아요'),
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: c.text)),
          const SizedBox(height: 6),
          if ((w['reason'] as String?)?.isNotEmpty == true) Text('무슨 일: ${w['reason']}', style: TextStyle(color: c.text)),
          if (issues.isNotEmpty) ...[
            const SizedBox(height: 6),
            Wrap(spacing: 8, runSpacing: 6, children: [
              for (final i in issues)
                ActionChip(
                  key: Key('judge-${i['number']}'),
                  label: Text('#${i['number']} ${i['name'] ?? ''}'),
                  tooltip: '판단하기 · 원본과 촬영 그림 · 이유 보기',
                  onPressed: widget.onJudge == null ? null : () => widget.onJudge!((i['number'] as num).toInt()),
                ),
            ]),
          ],
          if ((w['proposal'] as String?)?.isNotEmpty == true) ...[
            const SizedBox(height: 6),
            Text('고르면 어떻게 되나', style: TextStyle(fontWeight: FontWeight.w700, color: c.text)),
            Text(w['proposal'] as String, style: TextStyle(color: c.text)),
          ],
          if ((w['evidence'] as String?)?.isNotEmpty == true)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton(onPressed: () => setState(() => _showEvidence = !_showEvidence), child: Text(_showEvidence ? '근거 접기' : '근거 보기')),
            ),
          if (_showEvidence) Text('${w['evidence']}', style: TextStyle(color: c.muted)),
          const SizedBox(height: 8),
          TextField(key: const Key('switch-note'), controller: _note, decoration: const InputDecoration(isDense: true, hintText: '덧붙일 한 줄 (선택)')),
          const SizedBox(height: 8),
          Wrap(
            spacing: 10,
            runSpacing: 8,
            children: [
              if (!failed && (w['proposal'] as String?)?.isNotEmpty == true)
                FilledButton(
                  key: const Key('choice-alternative'),
                  onPressed: () => unawaited(widget.ctrl.chooseSwitch('alternative', _note.text.trim())),
                  child: const Text('제안대로 계속'),
                ),
              OutlinedButton(
                key: const Key('choice-retry'),
                onPressed: () => unawaited(widget.ctrl.chooseSwitch('retry', _note.text.trim())),
                child: Text(failed ? '다시 계획' : '같은 일 다시'),
              ),
              TextButton(
                key: const Key('choice-end'),
                onPressed: () => unawaited(widget.ctrl.chooseSwitch('end', _note.text.trim())),
                child: const Text('여기서 끝내기'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
