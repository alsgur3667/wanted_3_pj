import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../api/host_client.dart';
import '../../state/automation_controller.dart';
import '../theme.dart';
import 'marks.dart';

/// 포기 작업 판단 화면(11/09 설계 «사람 판단 화면»).
/// 원본 그림과 마지막 촬영 그림을 나란히 보고, 단계별 이유 · 바뀐 파일을 읽은 뒤 «이대로 합치기(PR 열기)» · «버리기»를 정한다.
/// 사용자 말: «사람이 생각하기엔 허용범위인데 포기 시킨 걸 수도 있잖아 … 사용자가 확인하고 삭제, 병합을 결정하는 거지.»
class JudgeView extends StatefulWidget {
  const JudgeView({super.key, required this.ctrl, required this.jobId, required this.onBack, required this.backLabel});

  final AutomationController ctrl;
  final String jobId;
  final VoidCallback onBack;
  final String backLabel;

  @override
  State<JudgeView> createState() => _JudgeViewState();
}

class _JudgeViewState extends State<JudgeView> {
  Map<String, dynamic>? _data;
  String? _error;
  Map<String, dynamic>? _result;
  String? _actError;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final data = await widget.ctrl.judge(widget.jobId);
      if (mounted) setState(() => _data = data);
    } on Object catch (e) {
      if (mounted) setState(() => _error = '$e');
    }
  }

  Future<void> _decide(String decision) async {
    final d = _data!;
    final merge = decision == 'merge';
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(merge ? 'PR 을 열까요?' : '브랜치를 지울까요?'),
        content: Text(merge
            ? '«${d['branch']}» 를 «${d['target']}» 으로 보내는 PR 을 엽니다. 인수 시험 · 화면 대조가 실패한 상태라고 PR 첫 줄에 적습니다. 병합은 GitHub 에서 직접 합니다.'
            : '«${d['branch']}» 를 GitHub 에서 지우고, 이 PC 에서도 지울 수 있으면 지웁니다. 작업 기록과 촬영 그림은 남습니다. 지운 브랜치는 되살리기 어려워요.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('취소')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: Text(merge ? 'PR 열기' : '지우기')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() {
      _busy = true;
      _actError = null;
    });
    try {
      final r = await widget.ctrl.judgeDecide(widget.jobId, decision);
      if (mounted) setState(() => _result = r);
    } on HostException catch (e) {
      if (mounted) setState(() => _actError = e.message);
    } on Object catch (e) {
      if (mounted) setState(() => _actError = '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final d = _data;
    return Column(
      key: const Key('judge-view'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 4),
          child: Align(alignment: Alignment.centerLeft, child: LinkText(widget.backLabel, onTap: widget.onBack)),
        ),
        Expanded(
          child: d == null
              ? Center(child: Text(_error == null ? '판단 자료를 읽는 중이에요' : '판단 자료를 읽지 못했어요: $_error', style: TextStyle(color: c.muted)))
              : ListView(
                  padding: const EdgeInsets.fromLTRB(20, 4, 20, 24),
                  children: [
                    Text('#${d['number']} ${d['title'] ?? ''} 판단하기', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: c.text)),
                    const SizedBox(height: 4),
                    Text('포기한 작업이에요. 그림과 이유를 보고 이대로 합칠지 버릴지 정해 주세요.', style: TextStyle(color: softText(context))),
                    const SizedBox(height: 14),
                    _pictures(context, d),
                    const SizedBox(height: 16),
                    _section(context, '떨어진 이유'),
                    for (final r in ((d['reasons'] as List?) ?? const []).cast<Map<String, dynamic>>()) _reason(context, r),
                    if (((d['reasons'] as List?) ?? const []).isEmpty) Text('기록된 이유가 없어요.', style: TextStyle(color: c.muted)),
                    const SizedBox(height: 16),
                    _section(context, '바뀐 파일'),
                    for (final f in ((d['files'] as List?) ?? const []).cast<String>())
                      Text(f, style: const TextStyle(fontFamily: mono, fontFamilyFallback: monoFallback, fontSize: 13)),
                    if (((d['files'] as List?) ?? const []).isEmpty) Text('파일 목록을 읽지 못했어요. GitHub 비교 화면에서 보세요.', style: TextStyle(color: c.muted)),
                    if (d['compare_url'] != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 6),
                        child: Align(
                          alignment: Alignment.centerLeft,
                          child: LinkText('GitHub 에서 비교 보기', key: const Key('judge-compare'), onTap: () => unawaited(openGithub(d['compare_url'] as String))),
                        ),
                      ),
                    if (((d['skipped_after'] as List?) ?? const []).isNotEmpty) ...[
                      const SizedBox(height: 12),
                      Text('이 이슈를 기다리다 건너뛴 이슈: ${((d['skipped_after'] as List).map((n) => '#$n')).join(' · ')}',
                          style: TextStyle(color: Tone.warn(context).fg)),
                    ],
                    const SizedBox(height: 18),
                    _decisionArea(context, d),
                  ],
                ),
        ),
      ],
    );
  }

  Widget _section(BuildContext context, String title) => Padding(
        padding: const EdgeInsets.only(bottom: 6),
        child: Text(title, style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: context.colors.text)),
      );

  Widget _reason(BuildContext context, Map<String, dynamic> r) {
    final lines = '${r['note'] ?? ''}'.trim().split('\n');
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${r['label']} · 시도 ${r['attempt'] ?? 0}', style: TextStyle(fontWeight: FontWeight.w700, color: context.colors.text)),
        SelectableText(lines.take(8).join('\n'), style: TextStyle(fontSize: 13.5, color: context.colors.text)),
      ]),
    );
  }

  Widget _pictures(BuildContext context, Map<String, dynamic> d) {
    final refs = ((d['refs'] as List?) ?? const []).cast<String>();
    final shots = ((d['shots'] as List?) ?? const []).cast<String>();
    final before = ((d['before'] as List?) ?? const []).cast<String>();
    if (refs.isEmpty && shots.isEmpty) {
      return Text('이 이슈는 화면 기준이 없어 비교할 그림이 없어요.', style: TextStyle(color: context.colors.muted));
    }
    final columns = [
      if (refs.isNotEmpty) ('원본', 'ref', refs),
      if (shots.isNotEmpty) ('마지막 촬영 · 시도 ${d['attempt']}', 'shot', shots),
      if (before.isNotEmpty) ('이슈 전', 'before', before),
    ];
    return LayoutBuilder(builder: (context, size) {
      final cards = [
        for (final (title, kind, names) in columns)
          Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(title, style: TextStyle(fontWeight: FontWeight.w700, color: context.colors.text)),
            const SizedBox(height: 4),
            for (final n in names) _Picture(key: Key('judge-$kind-$n'), ctrl: widget.ctrl, jobId: widget.jobId, kind: kind, name: n),
          ]),
      ];
      if (size.maxWidth < 760) {
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [for (final w in cards) ...[w, const SizedBox(height: 12)]]);
      }
      return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        for (var i = 0; i < cards.length; i++) ...[if (i > 0) const SizedBox(width: 12), Expanded(child: cards[i])],
      ]);
    });
  }

  Widget _decisionArea(BuildContext context, Map<String, dynamic> d) {
    final c = context.colors;
    final done = (_result ?? (d['decision'] as Map?)?.cast<String, dynamic>());
    if (done != null) {
      final pr = done['pr'] as String?;
      return Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 10, children: [
        Pill(text: done['decision'] == 'merge' ? '합치기로 정함' : '버리기로 정함', tone: Tone.ok(context)),
        if (pr != null) LinkText('PR 보기 · $pr', onTap: () => unawaited(openGithub(pr))),
        if (pr == null)
          Text(
            done['local_left'] == true
                // 최종 검토 4: 작업 폴더가 브랜치를 쓰고 있으면 이 PC 의 브랜치는 지우지 못한다. 그대로 알린다
                ? 'GitHub 의 작업 브랜치를 지웠어요. 이 PC 의 브랜치는 남아 있어요(작업 폴더가 쓰는 중). 기록과 그림도 남아 있어요.'
                : '작업 브랜치를 지웠어요. 기록과 그림은 남아 있어요.',
            style: TextStyle(color: c.text),
          ),
      ]);
    }
    if (d['can_decide'] != true) {
      return Text('${d['why_not'] ?? ''}', style: TextStyle(fontWeight: FontWeight.w700, color: Tone.warn(context).fg));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Wrap(spacing: 12, runSpacing: 8, children: [
        FilledButton(key: const Key('judge-merge'), onPressed: _busy ? null : () => unawaited(_decide('merge')), child: const Text('이대로 합치기')),
        OutlinedButton(key: const Key('judge-discard'), onPressed: _busy ? null : () => unawaited(_decide('discard')), child: const Text('버리기')),
      ]),
      const SizedBox(height: 6),
      Text('이대로 합치기는 «${d['target']}» 으로 보내는 PR 을 여는 데까지 해요. 병합은 GitHub 에서 직접 합니다.', style: TextStyle(fontSize: 12.5, color: softText(context))),
      if (_actError != null) Padding(padding: const EdgeInsets.only(top: 6), child: Text(_actError!, style: TextStyle(color: Tone.bad(context).fg))),
    ]);
  }
}

class _Picture extends StatefulWidget {
  const _Picture({super.key, required this.ctrl, required this.jobId, required this.kind, required this.name});

  final AutomationController ctrl;
  final String jobId, kind, name;

  @override
  State<_Picture> createState() => _PictureState();
}

class _PictureState extends State<_Picture> {
  late final Future<List<int>> _bytes = widget.ctrl.jobImage(widget.jobId, widget.kind, widget.name);

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      decoration: BoxDecoration(border: Border.all(color: c.border), borderRadius: BorderRadius.circular(8)),
      clipBehavior: Clip.antiAlias,
      child: FutureBuilder<List<int>>(
        future: _bytes,
        builder: (context, snap) {
          if (snap.hasError) return Padding(padding: const EdgeInsets.all(12), child: Text('${widget.name} 을 읽지 못했어요', style: TextStyle(color: c.muted)));
          if (!snap.hasData) return const SizedBox(height: 120, child: Center(child: Text('그림을 읽는 중이에요')));
          return InteractiveViewer(maxScale: 6, child: Image.memory(Uint8List.fromList(snap.data!), fit: BoxFit.contain));
        },
      ),
    );
  }
}
