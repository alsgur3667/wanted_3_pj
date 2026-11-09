import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';

import '../../api/host_client.dart';
import '../../state/automation_controller.dart';
import '../theme.dart';
import 'header.dart';
import 'marks.dart';

/// 끝난 뒤(시안 «끝난 뒤 · 승인하고 main 에 병합»): main 으로 보내기, 내가 볼 이슈, 합친 이슈.
/// 병합은 사람이 고른 방식과 화면에서 본 PR 커밋으로만 한다. 호스트가 병합 직전 PR 을 다시 읽어 다르면 거절한다.
class ReviewView extends StatefulWidget {
  const ReviewView({
    super.key,
    required this.ctrl,
    required this.runId,
    required this.header,
    required this.onOpenJob,
    required this.onReport,
    required this.trailing,
    this.onOpenRun,
    this.onJudge,
  });

  final AutomationController ctrl;
  final String runId;
  final HeaderBuilder header;
  final void Function(Map<String, dynamic> issue) onOpenJob;
  final ValueChanged<String> onReport;
  final List<Widget> trailing;
  /// 방향의 다른 덩어리 실행을 연다(«덩어리별 결과»의 «이 덩어리 보기»)
  final ValueChanged<String>? onOpenRun;
  /// 포기 · 막힘 이슈를 사람이 판단하는 화면을 연다(11/09)
  final void Function(Map<String, dynamic> issue)? onJudge;

  @override
  State<ReviewView> createState() => _ReviewViewState();
}

class _ReviewViewState extends State<ReviewView> {
  Map<String, dynamic>? _data;
  String? _error;
  Map<String, dynamic>? _pr;
  String? _prError;
  String _method = 'merge';
  bool _ownerOk = false;
  bool _merging = false;
  String? _mergeError;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void didUpdateWidget(ReviewView old) {
    super.didUpdateWidget(old);
    if (old.runId != widget.runId) unawaited(_load());
  }

  Future<void> _load({bool pr = true}) async {
    try {
      final data = await widget.ctrl.review(widget.runId);
      if (!mounted) return;
      setState(() {
        _data = data;
        _error = null;
        _method = data['method'] as String? ?? 'merge';
      });
    } on Object catch (e) {
      if (mounted) setState(() => _error = '$e');
      return;
    }
    if (!pr || _data?['pr'] == null || _data?['merge'] != null) return;
    try {
      final state = await widget.ctrl.prState(widget.runId);
      if (mounted) setState(() {
        _pr = state;
        _prError = null;
      });
    } on Object catch (e) {
      if (mounted) setState(() {
        _pr = null;
        _prError = '$e';
      });
    }
  }

  Future<void> _merge() async {
    final pr = _pr!;
    final commit = pr['head'] as String;
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('main 에 병합할까요?'),
        content: SelectableText('PR ${pr['url']}\n방식 ${_method == 'squash' ? 'squash' : 'merge 커밋'}\n승인할 커밋 $commit\n\n병합한 뒤에는 되돌리기 어려워요.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('취소')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('병합')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() {
      _merging = true;
      _mergeError = null;
    });
    try {
      await widget.ctrl.merge(widget.runId, _method, commit, ownerOk: _ownerOk);
      await _load(pr: false);
    } on HostException catch (e) {
      if (mounted) setState(() => _mergeError = '병합하지 못했어요: ${e.message}');
    } on Object catch (e) {
      if (mounted) setState(() => _mergeError = '병합하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _merging = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final data = _data;
    final issues = ((data?['issues'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final chunks = ((data?['chunks'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final status = data?['status'] as String?;
    final ran = chunks.where((ch) => ch['state'] == 'ran').length;
    final subtitle = data == null
        ? null
        : chunks.isNotEmpty
            ? '덩어리 ${chunks.length}개 중 $ran개를 했고 합친 이슈는 모두 ${(data['direction'] as Map?)?['merged'] ?? 0}개입니다'
            : status == 'stopped'
                ? '맡긴 이슈 ${issues.length}개 중 일부를 남기고 멈췄습니다'
                : '맡긴 이슈 ${issues.length}개를 모두 시도하고 끝났습니다';
    final hasReport = data != null && (data['report'] != null || (data['direction'] as Map?)?['report'] != null);
    final trailing = [
      if (hasReport) TextButton(onPressed: () => widget.onReport(widget.runId), child: const Text('실행 보고서')),
      ...widget.trailing,
    ];
    // 시안 순서: 합침 → 포기 · 막힘 → 건너뜀
    final merged = issues.where((i) => _rank(i) == 0).toList();
    final mine = [...issues.where((i) => _rank(i) == 1), ...issues.where((i) => _rank(i) == 2)];
    return Column(
      key: const Key('review-view'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        widget.header(subtitle, trailing),
        Expanded(
          child: data == null
              ? Center(child: Text(_error == null ? '기록을 읽는 중이에요' : '끝난 뒤 기록을 읽지 못했어요: $_error', style: TextStyle(color: c.muted)))
              : ListView(
                  padding: const EdgeInsets.fromLTRB(28, 4, 28, 24),
                  children: [
                    _mergeCard(context, data, issues),
                    if (chunks.isNotEmpty) ...[
                      // 11/09 실시험 3: 방향을 열면 마지막 덩어리의 이슈만 보여 앞 덩어리의 PR · 포기를 찾을 수 없었다
                      const SizedBox(height: 16),
                      _Title(title: '덩어리별 결과', count: chunks.length),
                      _Rows(key: const Key('review-chunks'), children: [for (final ch in chunks) _chunkRow(context, ch)]),
                    ],
                    const SizedBox(height: 16),
                    _Title(title: chunks.isEmpty ? '내가 볼 것' : '이 덩어리에서 내가 볼 것', count: mine.length),
                    if (mine.isEmpty)
                      Text('포기하거나 막힌 이슈가 없어요.', style: TextStyle(fontSize: 13, color: softText(context)))
                    else
                      _Rows(key: const Key('review-mine'), children: [for (final i in mine) _mineRow(context, i)]),
                    const SizedBox(height: 16),
                    _Title(title: chunks.isEmpty ? '합친 이슈' : '이 덩어리에서 합친 이슈', count: merged.length),
                    if (merged.isNotEmpty) _Rows(key: const Key('review-merged'), children: [for (final i in merged) _mergedRow(context, i)]),
                    const SizedBox(height: 16),
                    Text('포기하거나 건너뛴 이슈는 병합에 들어가지 않습니다. 병합한 뒤 바로 다음 자동화를 시작할 수 있습니다.',
                        style: TextStyle(fontSize: 12.5, color: softText(context))),
                  ],
                ),
        ),
      ],
    );
  }

  Widget _mergeCard(BuildContext context, Map<String, dynamic> data, List<Map<String, dynamic>> issues) {
    final c = context.colors;
    final counts = (data['counts'] as Map?)?.cast<String, dynamic>() ?? const {};
    final branch = data['branch'] as String? ?? '';
    final url = data['pr'] as String?;
    final record = (data['merge'] as Map?)?.cast<String, dynamic>();
    final failed = ((data['final_failed'] as List?) ?? const []).isNotEmpty;
    final pr = _pr;
    final tip = data['tip'] as String?;
    final headDiffers = pr != null && tip != null && pr['head'] != tip;
    final notOwner = pr != null && pr['is_owner'] != true;
    final open = pr?['state'] == 'OPEN';
    final canMerge = record == null && url != null && pr != null && open && !headDiffers && !failed && (!notOwner || _ownerOk) && !_merging;
    final facts = [
      '합친 이슈 ${counts['merged'] ?? 0}개',
      failed ? '합친 뒤 프로젝트 시험 실패' : (url == null ? '합친 뒤 시험 기록 없음' : '합친 뒤 프로젝트 시험 통과'),
      data['main_conflict'] == true ? 'main 과 충돌 있음' : 'main 과 충돌 없음',
    ];
    final chunk = ((data['chunks'] as List?) ?? const []).cast<Map<String, dynamic>>().where((ch) => ch['current'] == true).firstOrNull;
    final title = Text.rich(
      TextSpan(children: [
        if (chunk != null) TextSpan(text: '덩어리 ${chunk['n']} · '),
        TextSpan(text: branch, style: const TextStyle(fontFamily: mono, fontFamilyFallback: monoFallback, fontWeight: FontWeight.w600)),
        const TextSpan(text: ' 를 main 으로 보내기'),
      ]),
      style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: c.text),
    );
    final controls = <Widget>[
      if (url != null) OutlinedButton(key: const Key('open-pr'), style: lineButton(context, height: 40, size: 14), onPressed: () => unawaited(openGithub(url)), child: const Text('PR 열기')),
      if (record == null)
        Row(mainAxisSize: MainAxisSize.min, children: [
          Text('방식', style: TextStyle(fontSize: 13, color: c.text)),
          const SizedBox(width: 6),
          SmallSelect<String>(
            key: const Key('merge-method'),
            height: 40,
            value: _method,
            items: const {'merge': 'merge 커밋', 'squash': 'squash'},
            onChanged: (v) => setState(() => _method = v),
          ),
        ]),
      if (record == null)
        FilledButton(
          key: const Key('merge-button'),
          style: inkButton(context),
          onPressed: canMerge ? () => unawaited(_merge()) : null,
          child: Text(_merging ? '병합하는 중…' : '승인하고 main 에 병합'),
        )
      else
        Pill(text: '병합함 · ${record['method'] == 'squash' ? 'squash' : 'merge 커밋'} · ${shortTime(record['at'])}', tone: Tone.ok(context)),
    ];
    final notes = <Widget>[
      if (url == null) _note(context, 'main 으로 보낼 PR 이 없어요. 합친 이슈가 없거나 PR 을 열지 못한 실행이에요.', Tone.gray(context)),
      if (record == null && _prError != null) _note(context, 'PR 상태를 읽지 못했어요. 병합 전에 PR 을 다시 읽어야 해요. ($_prError)', Tone.bad(context)),
      if (record == null && url != null && pr == null && _prError == null) _note(context, 'GitHub 에서 PR 상태를 읽는 중이에요', Tone.gray(context)),
      if (record == null && pr != null && !open) _note(context, 'PR 이 열려 있지 않아요(${pr['state']}). GitHub 에서 확인해 주세요.', Tone.bad(context)),
      if (record == null && headDiffers)
        _note(context, 'PR 의 마지막 커밋(${_short(pr['head'])})이 실행이 남긴 커밋(${_short(tip)})과 달라요. 실행 뒤에 커밋이 더해졌어요. GitHub 에서 확인해 주세요.', Tone.bad(context)),
      if (record == null && failed) _note(context, '통합 브랜치 최종 시험에서 떨어진 이슈가 있어 병합하지 않아요. 실행 보고서의 맨 위를 확인해 주세요.', Tone.bad(context)),
      if (record == null && notOwner)
        Row(children: [
          Checkbox(key: const Key('owner-ok'), value: _ownerOk, onChanged: (v) => setState(() => _ownerOk = v == true)),
          Expanded(
            child: Text('이 저장소의 주인(${pr['owner']})이 아니에요. 주인에게 확인받은 뒤 표시하고 병합해요.', style: TextStyle(fontSize: 13, color: Tone.warn(context).fg)),
          ),
        ]),
      if (_mergeError != null) _note(context, _mergeError!, Tone.bad(context)),
    ];
    return Panel(
      key: const Key('merge-card'),
      strong: true,
      radius: 16,
      padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 18),
      child: LayoutBuilder(
        builder: (context, size) {
          final head = Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            title,
            const SizedBox(height: 3),
            Text(facts.join(' · '), style: TextStyle(fontSize: 13, color: softText(context))),
          ]);
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (size.maxWidth >= 860)
                Row(children: [Expanded(child: head), for (final w in controls) ...[const SizedBox(width: 12), w]])
              else ...[
                head,
                const SizedBox(height: 10),
                Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: controls),
              ],
              const SizedBox(height: 12),
              Wrap(spacing: 7, runSpacing: 7, children: [
                for (final i in [...issues.where((i) => _rank(i) == 0), ...issues.where((i) => _rank(i) == 1), ...issues.where((i) => _rank(i) == 2)])
                  Builder(builder: (context) {
                    final (word, tone) = issueMark(context, i);
                    return Pill(text: '#${i['number']} $word', tone: tone);
                  }),
              ]),
              for (final n in notes) ...[const SizedBox(height: 10), n],
            ],
          );
        },
      ),
    );
  }

  static int _rank(Map<String, dynamic> i) {
    if (i['state'] == 'done' || i['status'] == 'done') return 0;
    return i['state'] == 'skipped' || i['status'] == 'skipped' ? 2 : 1;
  }

  static String _short(Object? sha) => '$sha'.length > 7 ? '$sha'.substring(0, 7) : '$sha';

  Widget _note(BuildContext context, String text, Tone tone) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        decoration: BoxDecoration(color: tone.bg, borderRadius: BorderRadius.circular(8)),
        child: Text(text, style: TextStyle(fontSize: 13, color: tone.fg)),
      );

  Widget _mineRow(BuildContext context, Map<String, dynamic> i) {
    final c = context.colors;
    final (word, tone) = issueMark(context, i);
    final job = i['job'] as String?;
    final attempts = (i['attempts'] as num?) ?? 0;
    final meta = [
      if (attempts > 0) '시도 $attempts회',
      if (((i['problems'] as num?) ?? 0) > 0) '문제 ${i['problems']}건',
      if ((i['reason'] as String? ?? '').isNotEmpty) (i['reason'] as String).split('\n').first,
    ].join(' · ');
    return _IssueLine(
      leading: Pill(text: word, tone: tone, round: false),
      title: '#${i['number']} ${i['title'] ?? ''}',
      meta: meta,
      actions: [
        if (job != null && widget.onJudge != null && i['state'] != 'skipped')
          LinkText('판단하기', key: Key('judge-${i['number']}'), onTap: () => widget.onJudge!(i)),
        if (job != null) LinkText('로그', key: Key('log-${i['number']}'), onTap: () => widget.onOpenJob(i)),
        if (job != null)
          OutlinedButton(
            key: Key('retry-${i['number']}'),
            style: lineButton(context),
            onPressed: () => unawaited(showRetryDialog(context, widget.ctrl, job, '#${i['number']} ${i['title'] ?? ''}')),
            child: const Text('요청 적어 다시 시도'),
          ),
      ],
      metaColor: c.text,
    );
  }

  Widget _chunkRow(BuildContext context, Map<String, dynamic> ch) {
    int count(String key) => ((ch[key] as List?) ?? const []).length;
    final n = ch['n'];
    final run = ch['run'] as String?;
    final url = ch['pr'] as String?;
    final current = ch['current'] == true;
    final meta = switch (ch['state']) {
      'left' => '아직 하지 않음',
      'running' => '진행 중',
      _ => [
          '합침 ${count('merged')}',
          if (count('gave_up') > 0) '포기 ${count('gave_up')}',
          if (count('blocked') > 0) '막힘 ${count('blocked')}',
          if (count('skipped') > 0) '건너뜀 ${count('skipped')}',
          ch['merged_to_main'] == true ? 'main 에 병합함' : (url != null ? 'PR 병합 대기' : 'PR 없음'),
        ].join(' · '),
    };
    return _IssueLine(
      leading: current ? Pill(text: '지금 보는 덩어리', tone: Tone.ok(context), round: false) : null,
      title: '덩어리 $n · ${ch['title'] ?? ''}',
      meta: meta,
      actions: [
        if (url != null) LinkText('PR', key: Key('chunk-pr-$n'), onTap: () => unawaited(openGithub(url))),
        if (run != null && !current && widget.onOpenRun != null)
          LinkText('이 덩어리 보기', key: Key('chunk-open-$n'), onTap: () => widget.onOpenRun!(run)),
      ],
    );
  }

  Widget _mergedRow(BuildContext context, Map<String, dynamic> i) {
    final attempts = (i['attempts'] as num?) ?? 0;
    final meta = ['시도 $attempts회', '문제 ${(i['problems'] as num?) ?? 0}건'].join(' · ');
    return _IssueLine(
      title: '#${i['number']} ${i['title'] ?? ''}',
      meta: meta,
      actions: [if (i['job'] != null) LinkText('자세히', key: Key('log-${i['number']}'), onTap: () => widget.onOpenJob(i))],
    );
  }
}

class _Title extends StatelessWidget {
  const _Title({required this.title, required this.count});

  final String title;
  final int count;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Text.rich(
        TextSpan(children: [TextSpan(text: title), TextSpan(text: '  $count', style: TextStyle(color: softText(context), fontWeight: FontWeight.w400))]),
        style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: c.text),
      ),
    );
  }
}

class _Rows extends StatelessWidget {
  const _Rows({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(14)),
      clipBehavior: Clip.antiAlias,
      child: Column(children: [
        for (var k = 0; k < children.length; k++)
          Container(
            decoration: BoxDecoration(border: k == children.length - 1 ? null : Border(bottom: BorderSide(color: c.border))),
            child: children[k],
          ),
      ]),
    );
  }
}

class _IssueLine extends StatelessWidget {
  const _IssueLine({this.leading, required this.title, required this.meta, required this.actions, this.metaColor});

  final Widget? leading;
  final String title, meta;
  final List<Widget> actions;
  final Color? metaColor;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
      child: LayoutBuilder(builder: (context, size) {
        final titleText = Text(title, style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: c.text));
        final metaText = Text(meta, maxLines: 2, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: softText(context)));
        if (size.maxWidth < 640) {
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [if (leading != null) ...[leading!, const SizedBox(width: 10)], Expanded(child: titleText)]),
            const SizedBox(height: 4),
            metaText,
            const SizedBox(height: 6),
            Wrap(spacing: 14, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: actions),
          ]);
        }
        return Row(children: [
          if (leading != null) ...[leading!, const SizedBox(width: 14)],
          Expanded(child: titleText),
          const SizedBox(width: 14),
          ConstrainedBox(constraints: BoxConstraints(maxWidth: size.maxWidth * 0.42), child: metaText),
          for (final a in actions) ...[const SizedBox(width: 14), a],
        ]);
      }),
    );
  }
}

/// 요청을 적어 다시 시도(시안 «이슈 자세히»의 칸). 방향이 선택을 기다리면 «같은 방향으로 다시»로 넘어가고,
/// 아니면 호스트가 요청을 기록한다. 지금 실행기는 기록한 요청을 스스로 읽지 않으므로 그 사실을 그대로 알린다.
Future<void> showRetryDialog(BuildContext context, AutomationController ctrl, String jobId, String title) {
  return showDialog<void>(context: context, builder: (context) => _RetryDialog(ctrl: ctrl, jobId: jobId, title: title));
}

class _RetryDialog extends StatefulWidget {
  const _RetryDialog({required this.ctrl, required this.jobId, required this.title});

  final AutomationController ctrl;
  final String jobId, title;

  @override
  State<_RetryDialog> createState() => _RetryDialogState();
}

class _RetryDialogState extends State<_RetryDialog> {
  final _note = TextEditingController();
  String _attempts = '3';
  bool _sending = false;
  String? _done;
  String? _error;

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final note = _note.text.trim();
    if (note.isEmpty) {
      setState(() => _error = '무엇을 바꿔 다시 할지 적어 주세요.');
      return;
    }
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      final r = await widget.ctrl.retry(widget.jobId, note, int.parse(_attempts));
      if (!mounted) return;
      setState(() => _done = r['how'] == 'direction'
          ? '방향에 «같은 방향으로 다시»를 전했어요. 실행기가 이 요청으로 다시 계획해 이어 갑니다.'
          : '요청을 남겼어요. 지금 실행기는 남긴 요청을 스스로 읽지 않아요. 다음 실행을 시작할 때 이 요청을 함께 맡겨 주세요.');
    } on HostException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } on Object catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return AlertDialog(
      title: Text('요청을 적어 다시 시도 · ${widget.title}', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: c.text)),
      content: SizedBox(
        width: 520,
        child: _done != null
            ? Text(_done!, style: TextStyle(color: c.text))
            : Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  TextField(
                    key: const Key('retry-note'),
                    controller: _note,
                    minLines: 3,
                    maxLines: 6,
                    decoration: const InputDecoration(
                      hintText: '예: 극단값 처리는 이대로 두고, 앞뒤 추력을 놓았을 때 더 부드럽게 멈추게 해 줘',
                      border: OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Row(children: [
                    Text('시도', style: TextStyle(fontSize: 13, color: c.text)),
                    const SizedBox(width: 6),
                    SmallSelect<String>(
                      key: const Key('retry-attempts'),
                      height: 32,
                      value: _attempts,
                      items: const {'3': '3회 더', '1': '1회 더', '5': '5회 더'},
                      onChanged: (v) => setState(() => _attempts = v),
                    ),
                  ]),
                  const SizedBox(height: 8),
                  Text('같은 브랜치에서 이어 고치고, 인수 시험을 다시 통과해야 합칩니다.', style: TextStyle(fontSize: 12.5, color: softText(context))),
                  if (_error != null) ...[const SizedBox(height: 8), Text(_error!, style: TextStyle(fontSize: 13, color: Tone.bad(context).fg))],
                ],
              ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: Text(_done != null ? '닫기' : '취소')),
        if (_done == null)
          FilledButton(
            key: const Key('retry-send'),
            style: inkButton(context, height: 36),
            onPressed: _sending ? null : () => unawaited(_send()),
            child: Text(_sending ? '보내는 중…' : '이 요청으로 다시 시도'),
          ),
      ],
    );
  }
}

/// 실행 보고서(시안 «실행 보고서»). report.md 를 원문 그대로 찍지 않고 제목 · 표 · 목록으로 그린다.
class ReportView extends StatefulWidget {
  const ReportView({super.key, required this.ctrl, required this.runId, required this.onBack, required this.backLabel});

  final AutomationController ctrl;
  final String runId;
  final VoidCallback onBack;
  final String backLabel;

  @override
  State<ReportView> createState() => _ReportViewState();
}

class _ReportViewState extends State<ReportView> {
  String? _text;
  String? _chief;
  String? _error;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    String? chief;
    try {
      chief = ((await widget.ctrl.review(widget.runId))['direction'] as Map?)?['report'] as String?;
    } on Object {
      // 끝난 뒤 기록이 없는 옛 호스트다. 실행 보고서만 보인다
    }
    try {
      final text = await widget.ctrl.reportText(widget.runId);
      if (mounted) setState(() {
        _text = text;
        _chief = chief;
      });
    } on Object catch (e) {
      if (mounted) setState(() {
        _error = '$e';
        _chief = chief;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final sheet = MarkdownStyleSheet.fromTheme(Theme.of(context)).copyWith(
      h1: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: c.text),
      h2: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: c.text),
      h3: TextStyle(fontSize: 14, fontWeight: FontWeight.w800, color: c.text),
      p: TextStyle(fontSize: 14, height: 1.6, color: c.text),
      listBullet: TextStyle(fontSize: 13, color: c.text),
      tableHead: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: softText(context)),
      tableBody: TextStyle(fontSize: 13, color: c.text),
      tableBorder: TableBorder(horizontalInside: BorderSide(color: c.border), bottom: BorderSide(color: c.border), top: BorderSide(color: c.border)),
      tableCellsPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
      code: TextStyle(fontFamily: mono, fontFamilyFallback: monoFallback, fontSize: 12.5, color: c.text, backgroundColor: c.sidebar),
      a: TextStyle(color: linkColor(context), decoration: TextDecoration.underline),
      h2Padding: const EdgeInsets.only(bottom: 4),
      tableHeadAlign: TextAlign.left,
    );
    Widget markdown(String text) => MarkdownBody(
          data: text,
          styleSheet: sheet,
          onTapLink: (text, href, title) {
            if (href != null) unawaited(openGithub(href));
          },
        );
    Widget section(String text) {
      final parts = splitSections(text);
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (parts.head.trim().isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 4), child: markdown(parts.head)),
        for (final s in parts.sections) ...[
          const SizedBox(height: 13),
          Panel(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 13), child: markdown(s)),
        ],
      ]);
    }
    return Column(
      key: const Key('report-view'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(28, 18, 28, 8),
          child: Align(alignment: Alignment.centerLeft, child: LinkText(widget.backLabel, onTap: widget.onBack)),
        ),
        Expanded(
          child: _text == null && _error == null
              ? Center(child: Text('보고서를 읽는 중이에요', style: TextStyle(color: c.muted)))
              : SingleChildScrollView(
                  padding: const EdgeInsets.fromLTRB(28, 0, 28, 28),
                  child: Center(
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 980),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          if (_chief != null && _chief!.trim().isNotEmpty) ...[section(_chief!), const SizedBox(height: 22)],
                          if (_text != null) section(_text!) else Text('실행 보고서를 읽지 못했어요: $_error', style: TextStyle(color: c.muted)),
                        ],
                      ),
                    ),
                  ),
                ),
        ),
      ],
    );
  }
}

/// 마크다운을 맨 앞 머리(첫 «## » 앞)와 «## » 절들로 나눈다. 코드 블록 안의 «## »는 나누지 않는다
({String head, List<String> sections}) splitSections(String text) {
  final head = StringBuffer();
  final sections = <StringBuffer>[];
  var fence = false;
  for (final line in text.split('\n')) {
    if (line.trimLeft().startsWith('```')) fence = !fence;
    if (!fence && line.startsWith('## ')) sections.add(StringBuffer());
    (sections.isEmpty ? head : sections.last).writeln(line);
  }
  return (head: head.toString(), sections: [for (final s in sections) s.toString()]);
}
